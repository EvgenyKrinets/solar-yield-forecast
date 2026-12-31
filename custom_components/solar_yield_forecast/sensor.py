"""Lovelace and HA energy estimate sensors."""
from __future__ import annotations
from homeassistant.components.sensor import SensorEntity, SensorDeviceClass, SensorStateClass, SensorEntityDescription
from homeassistant.const import UnitOfEnergy, UnitOfPower, PERCENTAGE
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from .const import DOMAIN, INTEGRATION_VERSION
from .freshness import usable_forecast
from datetime import datetime,timezone

SENSORS = (
    ("model_today", "Model Today", "model_today", UnitOfEnergy.KILO_WATT_HOUR, None),
    ("today", "Today", "today", UnitOfEnergy.KILO_WATT_HOUR, None),
    ("tomorrow", "Tomorrow", "tomorrow", UnitOfEnergy.KILO_WATT_HOUR, None),
    ("next_7_days", "Next 7 Days", "next_7_days", UnitOfEnergy.KILO_WATT_HOUR, None),
    ("next_30_days", "Next 30 Days", "next_30_days", UnitOfEnergy.KILO_WATT_HOUR, None),
    ("remaining_today", "Remaining Today", "remaining_today", UnitOfEnergy.KILO_WATT_HOUR, None),
    ("power_now", "Power Now", "current_kw", UnitOfPower.KILO_WATT, SensorDeviceClass.POWER),
    ("power_profile_today", "Power Profile Today", "peak_today_kw", UnitOfPower.KILO_WATT, SensorDeviceClass.POWER),
    ("power_profile_tomorrow", "Power Profile Tomorrow", "peak_tomorrow_kw", UnitOfPower.KILO_WATT, SensorDeviceClass.POWER),
    ("calibration_factor", "Calibration Factor", "factor_percent", PERCENTAGE, None),
    ("calibration_samples", "Calibration Samples", "calibration_days", None, None),
    ("training_error", "Training Error", "training_error", PERCENTAGE, None),
    ("forward_error", "Forward Forecast Error", "forward_error_percent", PERCENTAGE, None),
    ("forward_samples", "Forward Forecast Samples", "forward_error_days", None, None),
    ("model_status", "Model Status", "model_status", None, SensorDeviceClass.ENUM),
    ('recalculation_status','Recalculation status','recalculation_status',None,SensorDeviceClass.ENUM),
)

async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([SolarYieldEntity(coordinator, entry, *row) for row in SENSORS])

class SolarYieldEntity(CoordinatorEntity, SensorEntity):
    # Keep large model/graph payloads in live state, not in Recorder history.
    _unrecorded_attributes = frozenset({
        "recalculation",
        "power_archive",
        "daily_forecast",
        "daily_actuals",
        "hourly_forecast",
        "shape_calibration",
        "shape_factors_utc",
        "shape_energy_normalizers",
        "forecast_baselines",
        "forecast_ledger_history",
        "legacy_forecast_history",
        "forecast_ledger_summary",
        "power_comparisons",
        "site_configuration",
        "points",
        "daily_errors",
        "history_import",
        "last_refresh_error",
    })

    def __init__(self, coordinator, entry, key, label, field, unit, dev_class):
        super().__init__(coordinator)
        self.key = key
        self.field = field
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_has_entity_name = True
        self._attr_translation_key = key
        # A readable fallback is essential if the server language has no
        # integration translation. Never fall back to just the city/device name.
        self.entity_description = SensorEntityDescription(
            key=key, name=label, native_unit_of_measurement=unit,
            device_class=dev_class,
            state_class=None if dev_class == SensorDeviceClass.ENUM else SensorStateClass.MEASUREMENT,
        )
        if dev_class == SensorDeviceClass.ENUM:
            self._attr_options = (['idle','running','completed','completed_with_warnings','failed']
                if key=='recalculation_status' else
                ['ready','calibration_only','recalculating','history_loaded','collecting_history','no_history',
                 'weather_stale','weather_unavailable'])
        if key in {"calibration_factor", "calibration_samples", "training_error", "forward_error", "forward_samples", "model_status",'recalculation_status'}:
            self._attr_entity_category = EntityCategory.DIAGNOSTIC
        capacity = sum(float(group.get("kwp", 0)) for group in coordinator.groups)
        self._attr_device_info = {
            "identifiers": {(DOMAIN, entry.entry_id)},
            "name": coordinator.config.get("site_name", entry.title),
            "manufacturer": "Local custom integration / Open-Meteo",
            "model": f"{capacity:.2f} kWp / {len(coordinator.groups)} orientations",
        }
    @property
    def available(self):
        if self.key in ('model_status','recalculation_status'):
            return True
        return super().available or usable_forecast(
            self.coordinator.data,datetime.now(timezone.utc),self.coordinator.tz)

    @property
    def native_value(self):
        return (self.coordinator.data or {}).get(self.field)

    @property
    def extra_state_attributes(self):
        values = self.coordinator.data or {}
        attrs = {'integration_version': INTEGRATION_VERSION,
            'forecast_updated_at':values.get('weather_checked_at') or values.get('weather_updated_at'),
            'weather_status':values.get('weather_status'),
            'last_refresh_error':values.get('last_refresh_error')}
        if self.key in ('model_status','recalculation_status'):
            attrs.update({key: values.get(key) for key in (
                "weather_checked_at", "weather_received_at", "weather_changed_at",
                "weather_revision", "local_calculated_at")})
            attrs['recalculation'] = values.get('recalculation',{})
            attrs['power_archive'] = values.get('power_archive',{})
        if self.key == "today":
            attrs.update({
                "daily_forecast": values.get("daily", []),
                "daily_actuals": dict(self.coordinator.actuals),
                "hourly_forecast": values.get("hourly_today", []),
                "actual_today_kwh": values.get("actual_today"),
                "calibration_days": values.get("calibration_days"),
                "model_today_kwh": values.get("model_today"),
                "shape_calibration": values.get("shape_calibration", {}),
                "shape_factors_utc": values.get("shape_factors_utc", {}),
                "shape_profile_updated_at": values.get("shape_profile_updated_at"),
                "shape_energy_normalizers": values.get("shape_energy_normalizers", {}),
                "forecast_method": "robust_all_weather_15min_x_continuous_weather",
                "live_scale_percent": values.get("live_scale_percent"),
                "live_correction_samples": values.get("live_correction_samples"),
                "forecast_baselines": values.get("forecast_baselines", {}),
                'forecast_ledger_history': values.get('forecast_ledger_history', []),
                'legacy_forecast_history': values.get('legacy_forecast_history', []),
                'forecast_ledger_summary': values.get('forecast_ledger_summary', {}),
                "power_comparisons": values.get("comparison_history", []),
                "site_configuration": values.get("site", {}),
            })
        elif self.key == "tomorrow":
            attrs["hourly_forecast"] = values.get("hourly_tomorrow", [])
        elif self.key in ("power_profile_today", "power_profile_tomorrow"):
            which = "today" if self.key.endswith("today") else "tomorrow"
            attrs.update({
                "date": values.get(f"forecast_date_{which}"),
                "points": values.get(f"power_profile_{which}", []),
                "point_semantics": "15-minute interval means in watts; source per point; Open-Meteo may interpolate weather regionally",
            })
        elif self.key == "forward_error":
            attrs["daily_errors"] = values.get("forecast_accuracy_history", [])
            attrs["metric"] = "MAE percentage of one-or-more-day-ahead forecast snapshots"
        elif self.key == "training_error":
            attrs["error_description"] = "In-sample median error; not forward forecast accuracy"
        elif self.key == "calibration_samples":
            attrs["history_import"] = values.get("history_import", {})
            attrs["minimum_required_days"] = 3
        elif self.key == "model_status":
            attrs.update({
                "history_import": values.get("history_import", {}),
                "calibration_days": values.get("calibration_days"),
                "forward_status": values.get("forward_status"),
                "forward_samples": values.get("forward_error_days"),
                "shape_calibration": values.get("shape_calibration", {}),
            })
        return attrs
