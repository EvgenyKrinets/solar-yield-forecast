"""Run scheduling and read-only SOC binding in an isolated Home Assistant."""

from datetime import datetime, time, timedelta
from types import SimpleNamespace
from unittest.mock import Mock, patch
from zoneinfo import ZoneInfo

import pytest

from custom_components.solar_yield_forecast.balance import reserve_snapshot, settings
from custom_components.solar_yield_forecast.planner import DailyPlanner


TZ = ZoneInfo("Asia/Jerusalem")


def make_site(hass, now):
    hass.states.async_set("number.backup", "32", {"unit_of_measurement": "%"})
    hass.states.async_set("sensor.level", "57", {"unit_of_measurement": "%"})
    bindings = {"soc_entity": "sensor.level", "reserve_soc_entity": "number.backup"}
    hass.data["sungrow_grid_pid"] = {"entry": SimpleNamespace(setting=bindings.get)}
    profiles = {}
    for days in range(4):
        d = now.date() + timedelta(days=days)
        midnight = datetime.combine(d, time(), TZ)
        profiles[d.isoformat()] = [
            {"time": (midnight + timedelta(seconds=450 + 900 * i)).isoformat(),
             "power_w": 17200 if 32 < i < 60 else 0} for i in range(96)
        ]
    unsubscribe = Mock()
    co = SimpleNamespace(hass=hass, config={"balance": {"reserve_pct": 5}},
                         tz=TZ, data={"power_profiles_by_date": profiles},
                         weather_error=None, async_add_listener=Mock(return_value=unsubscribe))
    return co, unsubscribe


async def test_daily_without_panel_rechecks_sungrow_and_honors_unload(hass, enable_custom_integrations):
    now = datetime(2026, 12, 30, 8, 6, tzinfo=TZ)
    co, unsubscribe = make_site(hass, now)
    planner = DailyPlanner(co)
    with patch("custom_components.solar_yield_forecast.planner.datetime", wraps=datetime) as clock:
        clock.now.return_value = now
        planner.start()
        task = planner._task
        planner.check()
        assert planner._task is task
        await task
        result = planner.plan
        assert result["date"] == "2026-12-30"
        assert result["days"][0]["start_pct"] == pytest.approx(57)
        assert result["floor"] == pytest.approx(32)
        assert result["reserve_source"] == "sem"
        assert result["reserve_entity"] == "number.backup"
        assert len(result["days"]) == 3
        assert all(d["min_pct"] >= 32 - 1e-6 for d in result["days"])
        assert result["days"][2]["date"] == "2027-01-01"
        planner.check()
        assert planner._task is task
        hass.states.async_set("number.backup", "62", {"unit_of_measurement": "%"})
        planner.check()
        await planner._task
        assert planner.plan["below_reserve"]
        assert planner.plan["floor"] == pytest.approx(62)
        assert planner.plan["days"][0]["start_pct"] == pytest.approx(57)
        assert planner.plan["days"][0]["min_pct"] >= 57 - 1e-6
        assert co.config["balance"]["reserve_pct"] == 5
        clock.now.return_value = now + timedelta(days=1)
        planner.check()
        await planner._task
        assert planner.plan["date"] == "2026-12-31"
        hass.states.async_set("number.backup", "unavailable", {"unit_of_measurement": "%"})
        planner.check()
        await planner._task
        assert planner.plan["days"] == []
        assert planner.plan["reserve_source"] == "unavailable"
        assert hass.states.get("number.backup").state == "unavailable"
        assert hass.states.get("sensor.level").state == "57"
        planner.stop()
        unsubscribe.assert_called_once()
        assert await planner.refresh() is None


async def test_no_commands_on_unavailable_weather_and_conflicting_reserves(hass, enable_custom_integrations):
    co, _ = make_site(hass, datetime.now(TZ))
    co.weather_error = "Offline"
    planner = DailyPlanner(co)
    planner.start()
    assert planner._task is None and await planner.refresh() is None
    hass.data["sungrow_grid_pid"]["duplicate"] = SimpleNamespace(setting=lambda k: "number.other")
    assert reserve_snapshot(co, settings(co.config))["reserve_source"] == "unavailable"
    co.config["balance"]["reserve_sensor"] = "number.backup"
    assert reserve_snapshot(co, settings(co.config))["reserve_pct"] == 32
    planner.stop()
