"""Input quality, date boundaries and single-query budget for the planner."""

import asyncio
from datetime import date, datetime, timedelta, timezone
import json
import sys
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from test_model import BASE  # bootstrap package without an HA installation
from solar_yield_forecast import balance


TZ = ZoneInfo("Asia/Jerusalem")


class States(dict):
    def async_all(self):
        return [SimpleNamespace(entity_id=key, attributes=value.attributes)
                for key, value in self.items()]


def site():
    sensor = SimpleNamespace(state="46.5", attributes={"unit_of_measurement": "%"})
    return SimpleNamespace(
        tz=TZ,
        config={
            "latitude": 31, "longitude": 35, "daily_sensor": "sensor.pv",
            "balance": {
                "grid_export": "sensor.export", "grid_import": "sensor.import",
                "battery_in": "sensor.charge", "battery_out": "sensor.out",
                "soc_sensor": "sensor.soc", "rates": {"2027-01-01": {"night": .47}},
            },
        },
        hass=SimpleNamespace(states=States({"sensor.soc": sensor})),
        data={}, groups=[], weather_error=None, forecast_ledger={}, actuals={},
    )


def recorder(monkeypatch, now):
    """Supply counters for exactly the requested hours, varying load by month."""
    calls = []

    class LocalDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return now.astimezone(tz)

    async def executor(fn):
        return fn()

    def hourly(hass, start, stop, ids, interval, units, types):
        calls.append((start.astimezone(TZ), stop.astimezone(TZ), interval))
        assert interval == "hour" and units["energy"] == "kWh" and types == {"sum"}
        rows = {sensor: [] for sensor in ids}
        totals = dict.fromkeys(ids, 0)
        while start < stop:
            day = start.astimezone(TZ)
            # PV + import + discharge - export - charge = local month index.
            step = {"sensor.pv": 3, "sensor.export": 2, "sensor.import": day.month,
                    "sensor.charge": 1.5, "sensor.out": .5}
            for sensor in ids:
                totals[sensor] += step[sensor]
                rows[sensor].append({"start": start.timestamp(), "sum": totals[sensor]})
            start += timedelta(hours=1)
        return rows

    monkeypatch.setattr(balance, "datetime", LocalDateTime)
    monkeypatch.setitem(sys.modules, "homeassistant.components.recorder", SimpleNamespace(
        get_instance=lambda _: SimpleNamespace(async_add_executor_job=executor)))
    monkeypatch.setitem(sys.modules, "homeassistant.components.recorder.statistics",
                        SimpleNamespace(statistics_during_period=hourly))
    return calls


def test_partial_and_invalid_meter_data_are_not_zero_filled():
    end = date(2027, 1, 2)
    rows = {}
    for i in range(8):
        day = (end - timedelta(days=i)).isoformat()
        flows = [[h, 1, 2, 3, 4, 5] for h in range(24)]
        for hour, value in enumerate((None, float("nan"), float("inf"), -1)):
            flows[hour][5] = value
        flows[4][1] = 100  # Negative residual load.
        flows[5] = [5, 0, 0, 0, 0, 0]  # A real measured zero must survive.
        if not i:
            flows[6][5] = 1000  # Ignore today's partial day.
        rows[day] = {"flows": flows}
    profile = balance._load_profile(rows, end)
    assert profile == {"days": 7, "source": "meters", "hours": [None] * 5 + [0] + [7] * 18}
    assert balance._load_profile(rows, end, "2026-12-27")["source"] == "fallback"
    del rows["2026-12-26"]["flows"][6:10]
    assert balance._load_profile(rows, end) == {
        "source": "fallback", "days": 6, "hours": [None] * 24,
    }


def test_profile_weights_dates_equally_across_fall_back():
    end = date(2026, 10, 26)
    rows = {(end - timedelta(days=i)).isoformat(): {
        "flows": [[h, 0, 1, 0, 0, 0] for h in range(24)]} for i in range(1, 8)}
    rows["2026-10-25"]["flows"].append([1, 0, 15, 0, 0, 0])
    for key in list(rows)[:5]:
        rows[key]["flows"][4][5] = None
    result = balance._load_profile(rows, end)
    assert result["hours"][1] == 2  # Average 1 and 15 on the repeated date alone.
    assert result["hours"][4] is None  # Only two independent observations.


def test_sensor_requires_an_explicit_valid_percentage():
    ha = site()
    opts = balance.settings(ha.config)
    test_sensor = ha.hass.states["sensor.soc"]
    assert balance._live_soc(ha, {}) is None
    assert balance._live_soc(ha, {"soc_sensor": "sensor.missing"}) is None
    for value in ("unknown", "unavailable", "nan", "Infinity", "-0.1", "101", ""):
        test_sensor.state = value
        assert balance._live_soc(ha, opts) is None
    for value in ("0", "38.6", "100"):
        test_sensor.state = value
        assert balance._live_soc(ha, opts) == float(value)
    test_sensor.attributes["unit_of_measurement"] = "kWh"
    assert balance._live_soc(ha, opts) is None
    defaults = balance.settings({})
    assert defaults["reserve_pct"] == 20 and defaults["switch_threshold"] == 5
    assert defaults["soc_sensor"] is None


def test_current_year_query_includes_only_previous_december_and_no_open_hour(monkeypatch):
    now = datetime(2027, 1, 2, 3, 30, tzinfo=TZ)
    calls = recorder(monkeypatch, now)
    ha = site()
    ha.actuals["2026-12-30"] = 75
    result = asyncio.run(balance.report(ha, 2027))
    assert calls == [(datetime(2026, 11, 30, 23, tzinfo=TZ), now.replace(minute=0), "hour")]
    assert result["live_soc"] == 46.5
    assert result["live_at"] == "2027-01-02T03:30:00+02:00"
    assert result["export_mtd"] == 54
    assert result["load_profile"]["days"] == 28
    assert result["load_profile"]["hours"] == [round((27 * 12 + 1) / 28, 6)] * 24
    assert set(result["grid"]) == {"2027-01-01", "2027-01-02"}
    previous = result["previous_december"]
    assert previous["year"] == 2026 and previous["today"] == "2027-01-02"
    assert len(previous["timeline"]) == len(previous["tariff_windows"]) == 31
    assert len(previous["grid"]) == len(previous["pv"]) == 31
    assert previous["pv"]["2026-12-30"] == 75
    assert previous["pv"]["2026-12-31"] == 72
    assert previous["rates"][11]["night"] == .53 and result["rates"][0]["night"] == .47
    assert previous["targets"][11] == 1141.5
    assert previous["tariff_windows"]["2026-12-31"][-1] == (1380, 1440)
    assert result["tariff_windows"]["2027-01-01"] == [(0, 420)]
    json.dumps(result, allow_nan=False)


def test_next_year_gets_december_profiles_and_actuals_but_no_future_readings(monkeypatch):
    now = datetime(2026, 12, 17, 17, 26, tzinfo=TZ)
    calls = recorder(monkeypatch, now)
    ha = site()
    ha.data["daily"] = [{"source": "weather", "date": "2026-12-19", "kwh": 51},
                        {"source": "weather", "date": "2027-01-02", "kwh": 102}]
    ha.data["power_profiles_by_date"] = {"2026-12-19": [{"power_w": 2000}] * 96}
    result = asyncio.run(balance.report(ha, 2027))
    assert len(calls) == 1 and calls[0][1] == now.replace(minute=0)
    assert result["export_mtd"] is None and result["grid"] == {}
    assert result["load_profile"]["days"] == 28
    previous = result["previous_december"]
    assert previous["forecast"] == {"2026-12-19": 51}
    assert previous["profiles"] == {"2026-12-19": [2.0] * 96}
    assert min(previous["grid"]) == "2026-12-01" and max(previous["grid"]) == "2026-12-17"
    assert previous["grid"]["2026-12-17"]["hours"] == 17
    assert result["forecast"]["2027-01-02"] == 102


def test_past_uses_only_measurements_before_cutoff(monkeypatch):
    calls = recorder(monkeypatch, datetime(2027, 7, 11, tzinfo=TZ))
    result = asyncio.run(balance.report(site(), 2026))
    assert len(calls) == 1 and calls[0][1] == datetime(2027, 1, 1, tzinfo=TZ)
    assert result["load_profile"]["hours"] == [12] * 24
    assert result["load_profiles"][0]["hours"] == [12] * 24  # December 2025
    assert result["load_profiles"][6]["hours"] == [6] * 24  # June 2026
    assert result["load_profiles"][11]["hours"] == [11] * 24
    assert result["export_mtd"] is None


def test_daily_planner_bounded_query_uses_local_time_and_no_fine_read(monkeypatch):
    ha = site()
    ha.config["balance"]["rates"]["2027-01-01"]["start_minute"] = 17
    now = datetime(2027, 1, 31, 23, 51, tzinfo=TZ)
    calls = recorder(monkeypatch, now)
    result = asyncio.run(balance.optimizer_inputs(ha, now.astimezone(timezone.utc)))
    assert calls == [(datetime(2026, 12, 31, 23, tzinfo=TZ), now.replace(minute=0), "hour")]
    assert result["export_mtd"] == 2 * (30 * 24 + 23)
    assert result["load_profile"]["hours"] == [1] * 24
    assert result["live_at"] == now.isoformat()
    assert result["live_soc"] == 46.5


def test_incomplete_month_export_and_dst():
    start = datetime(2026, 10, 1, tzinfo=TZ)
    stop = datetime(2026, 10, 26, tzinfo=TZ)
    grid = {(start + timedelta(days=d)).date().isoformat():
            {"hours": 24, "grid_export": 24} for d in range(25)}
    assert balance._month_export(grid, stop) is None
    grid["2026-10-25"] = {"hours": 25, "grid_export": 25}
    assert balance._month_export(grid, stop) == 25 * 24 + 1
    grid["2026-10-03"]["grid_export"] = None
    assert balance._month_export(grid, stop) is None


def _sem(site):
    bindings = {"reserve_soc_entity": "number.backup", "soc_entity": "sensor.actual"}
    manager = SimpleNamespace(setting=bindings.get)
    site.hass.data = {"sungrow_grid_pid": {"one": manager}}
    site.hass.states["number.backup"] = SimpleNamespace(
        state="27.5", attributes={"unit_of_measurement": "%"})
    site.hass.states["sensor.actual"] = SimpleNamespace(
        state="74.5", attributes={"unit_of_measurement": "%"})
    return manager


def test_sem_reserve_and_soc_are_shared_between_report_bridge_and_planner(monkeypatch):
    ha = site()
    _sem(ha)
    options = ha.config["balance"]
    options.pop("soc_sensor")
    options.update(reserve_pct=12, usable=25)
    now = datetime(2026, 12, 29, 17, tzinfo=TZ)
    calls = recorder(monkeypatch, now)
    snap = balance.reserve_snapshot(ha, options)
    assert snap == {"reserve_source": "sem", "reserve_entity": "number.backup", "reserve_pct": 27.5}
    assert not calls
    report = asyncio.run(balance.report(ha, 2026))
    daily = asyncio.run(balance.optimizer_inputs(ha, now))
    assert len(calls) == 2
    for payload in (daily, report):
        assert payload["live_soc"] == 74.5
        assert snap.items() <= payload.items()
    assert report["options"]["reserve_pct"] == 27.5
    assert report["previous_december"]["options"]["reserve_pct"] == 27.5
    assert report["options"]["usable"] == 25
    assert options["reserve_pct"] == 12 and "soc_sensor" not in options
    ha.hass.states["number.backup"].state = "0"
    assert balance.reserve_snapshot(ha, options)["reserve_pct"] == 0
    assert len(calls) == 2


@pytest.mark.parametrize("domain", ["number", "sensor", "input_number"])
def test_explicit_bindings_win_without_replacing_invalid_values(domain):
    ha = site()
    _sem(ha)
    key = domain + ".chosen"
    ha.hass.states[key] = SimpleNamespace(state="0", attributes={"unit_of_measurement": "%"})
    opts = balance.settings(ha.config) | {"reserve_sensor": key}
    assert balance.reserve_snapshot(ha, opts) == {
        "reserve_source": "entity", "reserve_entity": key, "reserve_pct": 0,
    }
    assert balance._live_soc(ha, opts) == 46.5
    ha.hass.states["sensor.soc"].state = "unavailable"
    assert balance._live_soc(ha, opts) is None
    ha.hass.states[key].state = "unknown"
    assert balance.reserve_snapshot(ha, opts) == {
        "reserve_source": "unavailable", "reserve_entity": key, "reserve_pct": 100,
    }


def test_ambiguous_sem_never_guesses_but_explicit_binding_still_works():
    ha = site()
    manager = _sem(ha)
    opts = {"reserve_pct": 10}
    ha.hass.data["sungrow_grid_pid"]["two"] = manager
    assert balance.reserve_snapshot(ha, opts) == {
        "reserve_source": "unavailable", "reserve_entity": None, "reserve_pct": 100,
    }
    assert balance._live_soc(ha, opts) is None
    opts["reserve_sensor"] = "number.backup"
    assert balance.reserve_snapshot(ha, opts)["reserve_pct"] == 27.5


def test_invalid_or_unconfigured_sem_reserve_disables_model_battery():
    ha = site()
    manager = _sem(ha)
    opts = {"reserve_pct": 10}
    for value, unit in [("unavailable", "%"), ("nan", "%"), ("0", "kWh"),
                        ("101", "%"), ("-2", "%"), ("40", None), ("40", "W")]:
        ha.hass.states["number.backup"] = SimpleNamespace(
            state=value, attributes={"unit_of_measurement": unit})
        snap = balance.reserve_snapshot(ha, opts)
        assert snap["reserve_pct"] == 100 and snap["reserve_source"] == "unavailable"
    manager.setting = lambda _: ""
    assert balance.reserve_snapshot(ha, opts)["reserve_pct"] == 100
    assert balance._live_soc(ha, opts) is None


def test_exact_name_fallback_obeys_domain_uniqueness_and_unloaded_sem():
    ha = site()
    opts = {"reserve_pct": 17}
    snap = lambda: balance.reserve_snapshot(ha, opts)
    label = "Battery Reserved SoC for Backup"
    def add(key, name, value="31"):
        ha.hass.states[key] = SimpleNamespace(
            state=value, attributes={"unit_of_measurement": "%", "friendly_name": name})
    add("number.battery_reserved_soc_for_backup", label + " two")
    add("input_number.backup", label)
    assert snap() == {"reserve_source": "manual", "reserve_pct": 17, "reserve_entity": None}
    add("sensor.first", "  " + label.upper())
    assert snap() == {"reserve_source": "entity", "reserve_pct": 31, "reserve_entity": "sensor.first"}
    add("number.second", label, "unavailable")
    assert snap() == {"reserve_source": "unavailable", "reserve_pct": 100, "reserve_entity": None}
    del ha.hass.states["number.second"]
    ha.hass.config_entries = SimpleNamespace(
        async_entries=lambda domain: [SimpleNamespace(source="user")] if domain == "sungrow_grid_pid" else [])
    assert snap()["reserve_source"] == "unavailable"
    del ha.hass.states["sensor.first"]
    assert snap()["reserve_pct"] == 100
