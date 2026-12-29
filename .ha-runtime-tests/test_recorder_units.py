"""Exercise Home Assistant's entity state and Recorder serialization together."""

import json
from datetime import timezone
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch

from homeassistant.components.recorder.db_schema import MAX_STATE_ATTRS_BYTES, StateAttributes
from homeassistant.core import Event, HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import entity_platform

from custom_components import solar_yield_forecast as integration
from custom_components.solar_yield_forecast.button import SolarYieldRecalculateButton
from custom_components.solar_yield_forecast.const import DOMAIN, INTEGRATION_VERSION
from custom_components.solar_yield_forecast.sensor import SENSORS, SolarYieldEntity


class RecorderTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.hass = HomeAssistant(directory.name)
        self.addAsyncCleanup(self.hass.async_stop, force=True)
        self.entry = SimpleNamespace(entry_id="test", title="Roof", options={}, data={})
        self.coordinator = SimpleNamespace(config={}, groups=[], data=None,
                                           last_update_success=False, recalculation={},
                                           tz=timezone.utc, async_add_listener=Mock())

    async def add_entity(self, entity, entity_id):
        domain = entity_id.split(".", 1)[0]
        platform = SimpleNamespace(
            platform_name=DOMAIN, config_entry=None, domain=domain,
            component_translations={}, platform_translations={},
            default_language_platform_translations={},
            object_id_component_translations={}, object_id_platform_translations={},
        )
        # HA 2025.1 predates the separate PlatformData object.
        if hasattr(entity_platform, "PlatformData"):
            platform.platform_data = entity_platform.PlatformData(
                self.hass, domain=domain, platform_name=DOMAIN
            )
        entity.entity_id = entity_id
        entity.add_to_platform_start(self.hass, platform, None)
        await entity.add_to_platform_finish()
        return entity

    def record(self, entity):
        entity.async_write_ha_state()
        state = self.hass.states.get(entity.entity_id)
        event = Event("state_changed", {"new_state": state})
        payload = StateAttributes.shared_attrs_bytes_from_event(event, None)
        self.assertLess(len(payload), MAX_STATE_ATTRS_BYTES)
        return state, json.loads(payload)

    async def test_forecast_keeps_kwh_with_or_without_data_and_live_graph_attributes(self):
        volume = "x" * (MAX_STATE_ATTRS_BYTES + 1)
        self.coordinator.actuals = {"2026-11-28": 35}
        for row in (row for row in SENSORS if row[0] in ("today", "tomorrow")):
            key = row[0]
            self.coordinator.data = None
            self.coordinator.last_update_success = False
            entity = await self.add_entity(SolarYieldEntity(self.coordinator, self.entry, *row), f"sensor.{DOMAIN}_{key}")
            state, stored = self.record(entity)
            self.assertEqual(state.state, "unavailable")
            self.assertEqual(state.attributes["unit_of_measurement"], "kWh")
            self.assertEqual(stored["unit_of_measurement"], "kWh")

            self.coordinator.data = {key: 37.5, f"hourly_{key}": [{"metadata": volume}],
                                     "daily": [{"metadata": volume}],
                                     "last_refresh_error": {"message": volume}}
            self.coordinator.last_update_success = True
            state, stored = self.record(entity)
            self.assertEqual(state.state, "37.5")
            self.assertEqual(state.attributes["integration_version"], INTEGRATION_VERSION)
            self.assertEqual(state.attributes["hourly_forecast"][0]["metadata"], volume)
            self.assertNotIn("hourly_forecast", stored)
            self.assertNotIn("daily_forecast", stored)
            self.assertNotIn("last_refresh_error", stored)
            self.assertEqual(stored["unit_of_measurement"], "kWh")
            self.assertEqual(stored["state_class"], "measurement")

    async def test_recalculate_button_preserves_live_diagnostics(self):
        self.coordinator.data = {"shape_calibration": {"details": "x" * MAX_STATE_ATTRS_BYTES}}
        entity = SolarYieldRecalculateButton(self.coordinator, self.entry)
        with patch.object(entity, "async_get_last_state", AsyncMock(return_value=None)):
            button = await self.add_entity(entity, f"button.{DOMAIN}_test")
        state, stored = self.record(button)
        self.assertIn("shape_calibration", state.attributes)
        self.assertNotIn("shape_calibration", stored)

    async def test_known_weather_failure_does_not_block_setup(self):
        self.entry.async_on_unload = Mock()
        self.entry.add_update_listener = Mock()
        self.hass.config_entries = SimpleNamespace(async_forward_entry_setups=AsyncMock())
        coordinator = Mock(async_initialize=AsyncMock(),
                           async_config_entry_first_refresh=AsyncMock(side_effect=ConfigEntryNotReady()))
        coordinator.weather_error = {"message": "Weather provider unavailable"}
        with patch.object(integration, "SolarYieldCoordinator", return_value=coordinator), \
                patch.object(integration, "_async_register_panel", new_callable=AsyncMock):
            self.assertTrue(await integration.async_setup_entry(self.hass, self.entry))
        self.assertIs(self.hass.data[DOMAIN][self.entry.entry_id], coordinator)
        coordinator.async_start_tracking.assert_called_once()
