"""Exercise the optimizer through the real Home Assistant options manager."""

import pytest
import voluptuous as vol

from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry


async def open_optimizer(hass, *, country="IL", balance=None):
    entry = MockConfigEntry(
        domain="solar_yield_forecast",
        data={"country": country},
        options={"balance": balance or {}, "site_name": "Roof"},
    )
    entry.add_to_hass(hass)
    options = hass.config_entries.options
    menu = await options.async_init(entry.entry_id)
    # Let HA finish starting HTTP and register its delayed save before teardown.
    await hass.async_block_till_done()
    assert menu["type"] == FlowResultType.MENU
    assert "optimizer" in menu["menu_options"]
    form = await options.async_configure(menu["flow_id"], {"next_step_id": "optimizer"})
    assert form["type"] == FlowResultType.FORM
    assert form["step_id"] == "optimizer"
    return entry, options, form


@pytest.mark.parametrize("country", ["IL", "US"])
async def test_legacy_defaults_and_input_limits(hass, enable_custom_integrations, country):
    entry, _, form = await open_optimizer(hass, country=country, balance={"usable": 30})
    schema = form["data_schema"]
    assert schema({}) == {"reserve_pct": 20, "switch_threshold": 5}
    assert schema({"reserve_pct": 0, "switch_threshold": 0}) == {
        "reserve_pct": 0, "switch_threshold": 0
    }
    assert schema({"reserve_pct": 100, "switch_threshold": 10000}) == {
        "reserve_pct": 100, "switch_threshold": 10000
    }
    for invalid in [{"reserve_pct": -1}, {"reserve_pct": 101},
                    {"switch_threshold": -0.01}, {"switch_threshold": 10000.01},
                    {"soc_sensor": "number.charge_limit"}, {"reserve_sensor": "switch.backup"}]:
        with pytest.raises(vol.Invalid):
            schema(invalid)
    # Reading an old entry must not migrate or overwrite it.
    assert entry.options["balance"] == {"usable": 30}


async def test_soc_percentage_and_clearing(hass, enable_custom_integrations):
    old = {"usable": 27, "target1": 1250, "rates": {"2026-01-01": {"night": .51}}}
    entry, options, form = await open_optimizer(hass, balance=old)
    flow_id = form["flow_id"]
    hass.states.async_set("sensor.energy", "45", {"unit_of_measurement": "kWh"})
    hass.states.async_set("sensor.charge", "72.5", {"unit_of_measurement": "%"})
    values = {"reserve_pct": 23.5, "switch_threshold": 8.25}
    for sensor in ("sensor.energy", "sensor.missing"):
        invalid = await options.async_configure(flow_id, {**values, "soc_sensor": sensor})
        assert invalid["errors"]["soc_sensor"] == "invalid_soc_sensor"
        assert entry.options["balance"] == old
    valid = {**values, "soc_sensor": "sensor.charge"}
    result = await options.async_configure(flow_id, valid)
    assert result["step_id"] == "init"
    for k, v in {**old, **valid}.items():
        assert entry.options["balance"][k] == v
    economics = await options.async_configure(flow_id, {"next_step_id": "economics"})
    assert not set(valid).intersection(economics["data_schema"]({}))
    await options.async_configure(flow_id, economics["data_schema"]({"wear": .07}))
    form = await options.async_configure(flow_id, {"next_step_id": "optimizer"})
    schema = form["data_schema"]
    suggested = next(key.description["suggested_value"] for key in schema.schema
                     if str(key) == "soc_sensor")
    assert suggested == valid["soc_sensor"]
    # The suggested entity must not be re-inserted when the user clears it.
    assert schema({}) == values
    await options.async_configure(flow_id, schema({}))
    saved = entry.options["balance"]
    assert saved["soc_sensor"] is None
    assert saved["reserve_pct"] == 23.5
    assert saved["switch_threshold"] == 8.25
    assert saved["wear"] == .07
    assert entry.options["site_name"] == "Roof"
    assert hass.states.get("sensor.charge").state == "72.5"


async def test_unavailable_existing_sensor_does_not_block_reserve_edit(
    hass, enable_custom_integrations
):
    sources = {"soc_sensor": "sensor.soc", "reserve_sensor": "number.backup"}
    entry, options, form = await open_optimizer(hass, balance=sources)
    await options.async_configure(
        form["flow_id"], {"reserve_pct": 100, "switch_threshold": 0, **sources}
    )
    assert entry.options["balance"]["reserve_pct"] == 100
    for key, entity in sources.items():
        assert entry.options["balance"][key] == entity


@pytest.mark.parametrize("domain", ["number", "sensor", "input_number"])
async def test_explicit_reserve_overrides_and_independent_clearing(
    hass, enable_custom_integrations, domain
):
    """Persist only choices the user made. Leave the actual device value unchanged."""
    old = {"reserve_pct": 35, "switch_threshold": 8, "soc_sensor": "sensor.charge"}
    entry, options, form = await open_optimizer(hass, balance=old)
    flow_id = form["flow_id"]
    reserve_id = f"{domain}.backup"
    hass.states.async_set("sensor.charge", "73", {"unit_of_measurement": "%"})
    hass.states.async_set(reserve_id, "12.5", {"unit_of_measurement": "%"})
    hass.states.async_set("number.power", "120", {"unit_of_measurement": "W"})

    for source in ("number.power", "sensor.missing"):
        invalid = await options.async_configure(flow_id, {**old, "reserve_sensor": source})
        assert invalid["errors"] == {"reserve_sensor": "invalid_reserve_sensor"}
        assert entry.options["balance"] == old

    saved = await options.async_configure(flow_id, {**old, "reserve_sensor": reserve_id})
    assert saved["step_id"] == "init"
    assert entry.options["balance"]["reserve_sensor"] == reserve_id
    assert entry.options["balance"]["reserve_pct"] == 35

    form = await options.async_configure(flow_id, {"next_step_id": "optimizer"})
    schema = form["data_schema"]
    suggested = {str(key): key.description["suggested_value"] for key in schema.schema
                 if str(key) in ("soc_sensor", "reserve_sensor")}
    assert suggested == {"soc_sensor": "sensor.charge", "reserve_sensor": reserve_id}
    await options.async_configure(flow_id, schema({"soc_sensor": "sensor.charge"}))
    assert entry.options["balance"]["reserve_sensor"] is None
    for key, value in old.items():
        assert entry.options["balance"][key] == value
    assert hass.states.get(reserve_id).state == "12.5"
