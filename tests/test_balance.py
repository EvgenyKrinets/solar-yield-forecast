"""Regression checks for tariff history, DST and read-only imports."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import asyncio
from types import SimpleNamespace

from test_model import BASE
from solar_yield_forecast.balance import (
    rates_at,
    settings,
    report,
    aggregate,
    hourly_changes,
    TARGETS,
    RATES,
)

TZ = ZoneInfo("Asia/Jerusalem")


def test_tariffs_are_not_retroactive():
    options = {"rates": {"2027-01-01": {"price": 0.50}, "2027-08-01": {"price": 0.52}}}
    assert rates_at(options, "2026-12-31")["price"] == 0.48
    assert rates_at(options, "2027-07-31")["price"] == 0.50
    assert rates_at(options, "2027-08-01")["price"] == 0.52
    assert sum(TARGETS) == 25050 and sum(TARGETS[8:]) == 6636
    assert settings({})["target12"] == 1141.5


def test_missing_predecessor_and_counter_gap_are_not_zero():
    rows = [
        {"start": 3600 * i, "sum": v} for i, v in enumerate([2, 3, None, 4, 6, 5, 5])
    ]
    assert hourly_changes(rows) == {3600: 1, 14400: 2, 21600: 0}


def test_separate_counters_and_dst():
    for month, day, hours in [(3, 27, 23), (10, 25, 25), (12, 13, 24)]:
        first = datetime(2026, month, day, tzinfo=TZ)
        stop = first + timedelta(days=1)
        opts = dict(grid_export="a", grid_import="b")
        rows = {
            k: [
                dict(start=first.timestamp() + 3600 * i, sum=(i + 1) * n)
                for i in range(-1, hours)
            ]
            for k, n in [("a", 1), ("b", 2)]
        }
        item = aggregate(rows, opts, TZ, first, stop)[first.date().isoformat()]
        assert item["grid_export"] == hours and item["grid_import"] == hours * 2
        if month == 12:
            assert item["cheap"] == 2  # Sunday 23:00 only
        del rows["b"][2]
        item = aggregate(rows, opts, TZ, first, stop)[first.date().isoformat()]
        assert item["cheap"] is None and item["grid_export"] == hours


def test_existing_site_data_without_meters():
    actuals = {"2026-09-03": 23.4}
    ledger = {"2026-09-03": {"morning": {"kwh": 25}}}
    site = SimpleNamespace(
        config=dict(latitude=31, longitude=35),
        tz=TZ,
        actuals=actuals,
        forecast_ledger=ledger,
        groups=[dict(count=2, kwp=1.1, tilt=12, azimuth=45)],
        data={"daily": [dict(date="2026-09-04", source="weather", kwh=30)]},
        weather_error=None,
    )
    result = asyncio.run(report(site, 2026))
    assert result["pv"] == {"2026-09-03": 23.4} and result["saved"]["2026-09-03"] == 25
    assert result["forecast"]["2026-09-04"] == 30 and result["grid"] == {}
    assert result["groups"] == [[2, 12, 45, 1.1]]
    assert site.actuals == actuals and site.forecast_ledger == ledger


def test_rate_only_edit_keeps_the_coordinator_and_history():
    import ast
    from unittest.mock import AsyncMock

    tree = ast.parse((BASE / "__init__.py").read_text())
    tree.body = [
        n for n in tree.body if getattr(n, "name", "") == "_async_reload_entry"
    ]
    scope = {"DOMAIN": "solar_yield_forecast"}
    exec(compile(tree, "listener", "exec"), scope)
    site = SimpleNamespace(
        config={"daily_sensor": "sensor.pv"}, actuals={"2026-09-01": 12}
    )
    reload_entry = AsyncMock()
    hass = SimpleNamespace(
        data={scope["DOMAIN"]: {"id": site}},
        config_entries=SimpleNamespace(async_reload=reload_entry),
    )
    entry = SimpleNamespace(
        entry_id="id",
        data={"daily_sensor": "sensor.pv"},
        options={"balance": {"target1": 500}},
    )
    asyncio.run(scope["_async_reload_entry"](hass, entry))
    reload_entry.assert_not_awaited()
    assert site.config["balance"]["target1"] == 500
    assert site.actuals == {"2026-09-01": 12}
    entry.options["daily_sensor"] = "sensor.other"
    asyncio.run(scope["_async_reload_entry"](hass, entry))
    reload_entry.assert_awaited_once_with("id")


def test_meter_replay_keeps_direction_and_incomplete_hours():
    start = datetime(2026, 7, 1, tzinfo=TZ)
    opts = dict(grid_export="a", grid_import="b", battery_in="c", battery_out="d")
    rows = {k: [dict(start=start.timestamp()+i*3600, sum=(i+1)*v)
                for i in (-1,0,1)] for k,v in zip("abcd",[15,0,9,0])}
    rows["a"].pop()
    day = aggregate(rows,opts,TZ,start,start+timedelta(hours=2))["2026-07-01"]
    assert day["flows"] == [[0,15,0,9,0,None]]
    assert day["hours"] == 2
    assert day["grid_export"] is None


def test_charge_available_independent_of_legacy_discharge_setting():
    old = {"balance": {"limit": 7, "cost": 50000}}
    values = settings(old)
    assert values["limit"] == 7 and values["charge_kw"] == 28
    assert "charge_kw" not in old["balance"]
    assert settings({"balance": {"charge_kw": 0}})["charge_kw"] == 0


def test_climate_samples_conversion_high_days_and_outage():
    from solar_yield_forecast.climate import summarize, climate_for

    daily = dict(time=[], shortwave_radiation_sum=[], temperature_2m_max=[], wind_speed_10m_max=[])
    for year in range(2021, 2026):
        for month in range(1, 13):
            for day in range(1, 26):
                daily["time"].append(f"{year}-{month:02d}-{day:02d}")
                daily["shortwave_radiation_sum"].append(28.8 if day <= 5 else 18)
                daily["temperature_2m_max"].append(32)
                daily["wind_speed_10m_max"].append(14)
    result = summarize({"daily": daily}, 2021, 2025)
    assert len(result["months"]) == 12
    assert result["months"][0] == {"normal": [5.6, 32, 14], "sunny": [8, 32, 14]}
    calls = []

    def offline(*args, **kwargs):
        calls.append(kwargs)
        raise OSError("offline")

    site = SimpleNamespace(config={"latitude": 31, "longitude": 35},
                           time_zone="Asia/Jerusalem", session=SimpleNamespace(get=offline))
    for _ in range(2):
        assert asyncio.run(climate_for(site, datetime(2026, 8, 1).date())) is None
    assert len(calls) == 1
    assert calls[0]["params"]["start_date"] == "2021-01-01"


def test_configurable_panel_temperature_loss():
    from solar_yield_forecast.model import estimate_kw
    panel = {"count": 1, "panel_power_w": 670}
    auto = estimate_kw(1000, 35, 8, panel)
    assert auto == estimate_kw(1000, 35, 8, dict(panel, temp_loss=0.26))
    assert auto > estimate_kw(1000, 35, 8, dict(panel, temp_loss=0.4))


def test_seasonal_peak_calibration_and_archive_retention():
    from solar_yield_forecast.seasonal import update_days, seasonal_report
    tz = ZoneInfo("UTC")
    now = datetime(2026, 12, 15, tzinfo=tz)
    weather, bins, totals = [], {}, {}
    for n in range(1, 6):
        day = datetime(2026, 11, n, tzinfo=tz)
        totals[day.date().isoformat()] = 80
        for i in range(96):
            t = int(day.timestamp()) + i * 900
            kw = 10 if 28 <= i < 68 else 0
            weather.append(dict(end=t+900, interval_seconds=900, kw=kw))
            if n != 5:
                bins[t] = [kw * (.7 if n == 4 else .96) / 4, 900]
    saved = update_days({}, bins, weather, totals, now, tz)
    site = SimpleNamespace(seasonal_days=update_days(saved, {}, [], {}, now, tz))
    report = seasonal_report(site, 2026, now)
    assert report["observed"]["2026-11-01"] == {"kw": 9.6, "time": "07:00"}
    assert report["observed"]["2026-11-04"]["kw"] == 7
    assert report["seasons"][10] == dict(energy=.8, power=.96, energy_days=4,
                                        power_days=3, excluded=1)
    assert report["seasons"][6]["power"] == report["seasons"][6]["energy"] == 1
    assert not seasonal_report(site, 2027, now)["observed"]
    assert not update_days(saved, {}, [], {}, now+timedelta(days=740), tz)


def test_short_sample_is_not_a_peak_or_a_seasonal_correction():
    from solar_yield_forecast.seasonal import observed_peaks, seasonal_report
    tz = ZoneInfo("Asia/Jerusalem")
    now = datetime(2026, 12, 15, tzinfo=tz)
    assert not observed_peaks({int(now.timestamp()): [4, 90]}, tz)
    site = SimpleNamespace(seasonal_days={"2026-12-01": {"energy": .835, "power": .7}})
    month = seasonal_report(site, 2026, now)["seasons"][11]
    assert month["energy"] == month["power"] == 1


def test_discount_start_weekday_and_boundaries():
    from solar_yield_forecast.balance import off_peak

    def at(day, hour, **overrides):
        return off_peak(datetime(2026, 11, day, hour, tzinfo=TZ), {**RATES, **overrides})

    assert not at(1, 0) and not at(1, 6)
    assert at(1, 23) and at(2, 0) and not at(2, 7)
    assert at(5, 23) and at(6, 6) and not at(6, 7) and not at(6, 23)
    assert at(1, 1, week6=True) and not at(6, 1, week4=False)
    assert at(1, 9, start=9, end=17) and not at(1, 17, start=9, end=17)
    assert not at(2, 0, start=0, end=0)
    assert off_peak(datetime(2027, 1, 1, 6, tzinfo=TZ), RATES)


def test_month_import_preserves_total_and_classifies_by_night_start():
    first = datetime(2026, 11, 1, tzinfo=TZ)
    total = 0
    rows = []
    for i in range(-1, 720):
        total += {0: 40, 23: 10, 5*24+6: 4, 5*24+7: 1}.get(i, 0)
        rows.append(dict(start=first.timestamp()+i*3600, sum=total))
    daily = aggregate({"sensor":rows}, {"grid_import":"sensor"}, TZ, first,
                      datetime(2026, 12, 1, tzinfo=TZ))
    assert sum(x["hours"] for x in daily.values()) == 720
    assert sum(x["grid_import"] for x in daily.values()) == 55
    assert sum(x["cheap"] for x in daily.values()) == 14
