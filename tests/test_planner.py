"""Deterministic three-day planning tests with no network or running HA."""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from test_model import BASE  # bootstrap package without HA
from solar_yield_forecast.balance import settings
from solar_yield_forecast.planner import (
    _dispatch, _slots, calculate, reserve_kwh, value_per_kwh,
)
from solar_yield_forecast.tariff import RATES


TZ = ZoneInfo("Asia/Jerusalem")


def options(**changes):
    return settings({"balance": {"load": 0, "eff": 100, **changes}})


def forecast(day, power=lambda hour: 0):
    """Return an actual-length local day with the same midpoints as model.py."""
    start = datetime.combine(day, datetime.min.time(), TZ)
    end = start + timedelta(days=1)
    result = []
    for stamp in range(int(start.timestamp()), int(end.timestamp()), 900):
        point = datetime.fromtimestamp(stamp + 450, TZ)
        result.append({"time": point.isoformat(), "power_w": power(point.hour)})
    return result


def test_reserve_is_stricter_floor_not_sum():
    assert reserve_kwh(options(capacity=40, usable=36, reserve_pct=20)) == 8
    assert reserve_kwh(options(capacity=40, usable=30, reserve_pct=20)) == 10
    assert reserve_kwh(options(capacity=40, usable=40, reserve_pct=0)) == 0
    assert reserve_kwh(options(reserve_pct=100)) == 40


def test_replacement_value_is_dc_to_ac_after_wear_and_clipped_at_zero():
    assert value_per_kwh(options(eff=81, wear=.03), RATES) == pytest.approx(.45)
    assert value_per_kwh(options(wear=.10), dict(RATES, day=.32)) == pytest.approx(.22)
    assert value_per_kwh(options(eff=81, wear=.8), RATES) == 0


@pytest.mark.parametrize("month,day,length", [(3, 27, 23), (10, 25, 25)])
def test_slots_follow_elapsed_quarters_for_israel_dst(month, day, length):
    now = datetime(2026, month, day, tzinfo=TZ)
    rows = _slots(now.date(), now, forecast(now.date(), lambda _: 1000), options(), {})
    assert len(rows) == length * 4
    assert sum(r[2] for r in rows) == length
    if length == 25:
        assert sum(r[4] == 60 for r in rows) == 2
    else:
        assert not any(r[4] == 120 for r in rows)


def test_first_partial_quarter_and_discount_boundary_do_not_double_count():
    now = datetime(2026, 12, 31, 23, 8, 30, tzinfo=TZ)
    opt = options(rates={"2026-12-01": {"start_minute": 12}})
    points = forecast(now.date())
    rows = _slots(now.date(), now, points, opt, {})
    assert sum(r[2] for r in rows) == pytest.approx(51.5 / 60)
    assert rows[0][2] == pytest.approx(3.5 / 60)
    assert [r[3] for r in rows] == [False, True, True, True, True]
    assert rows[1][4] == 23 * 60 + 12
    on_boundary = now.replace(minute=15, second=0)
    rows = _slots(now.date(), on_boundary, points, opt, {})
    assert len(rows) == 3 and all(r[3] for r in rows)


def test_january_first_early_discount_is_from_thursday_night():
    now = datetime(2027, 1, 1, tzinfo=TZ)
    rows = _slots(now.date(), now, forecast(now.date()), options(), {})
    assert all(r[3] == (r[4] < 420) for r in rows)
    assert sum(r[2] for r in rows if r[3]) == 7


def test_load_uses_meter_zero_but_fills_unknown_hours_with_demand_model():
    now = datetime(2026, 12, 30, tzinfo=TZ)
    readings = {"hours": [0, None] + [2] * 22, "days": 15, "source": "meters"}
    opt = options(load=37.8)
    points = forecast(now.date())
    rows = _slots(now.date(), now, points, opt, readings)
    assert (rows[0][1], rows[4][1], rows[8][1]) == pytest.approx((0, 2.7, 2))
    inputs = {"load_profile": readings, "live_soc": 20}
    result = calculate(now, {now.date().isoformat(): points}, opt, inputs)
    assert result["load_source"] == "meters"
    assert result["days"][0]["import_kwh"] == pytest.approx(46.7)


def test_full_reserve_never_discharges_and_does_not_offer_morning_sale():
    now = datetime(2026, 12, 29, tzinfo=TZ)
    data = {now.date().isoformat(): forecast(now.date(), lambda h: 20000 if h == 11 else 0)}
    result = calculate(now, data, options(reserve_pct=100, load=37.8), {"live_soc": 100})
    day = result["days"][0]
    assert day["s"] == 0 and not day["sell"]
    assert day["start_pct"] == day["min_pct"] == day["end_pct"] == 100
    assert day["wear"] == day["morning_kwh"] == 0
    assert day["home_kwh"] == 0 and day["min_time"] is None
    assert day["morning_gain"] is None and day["morning_effect"] is None


def test_below_reserve_does_not_create_phantom_charge_or_discharge():
    rows = [(0, 3, 1, False, 60), (2, 0, 1, False, 500), (0, 1, 1, False, 900)]
    item = _dispatch(rows, options(), RATES, 4, 6, True)
    assert item["start_pct"] == item["min_pct"] == 10
    assert item["energy"] == 6 and item["import_kwh"] == 4
    assert item["export_kwh"] == item["wear"] == 0
    now = datetime(2026, 12, 30, tzinfo=TZ)
    result = calculate(now, {now.date().isoformat(): forecast(now.date())},
                       options(), {"live_soc": 10})
    assert result["below_reserve"] and result["source"] == "sensor"


def test_morning_sale_reserves_household_demand_and_uses_last_available_hour():
    # Start at 35 kWh, make space for 10 kWh at dawn. Two kWh are for the
    # house so only the remaining 3 kWh may be sold immediately before dawn.
    rows = [(0, 1, 1, False, 240), (0, 1, 1, False, 300), (25, 0, 1, False, 360)]
    sell = _dispatch(rows, options(), RATES, 35, 0, True)
    assert sell["morning_slots"] == ["05:00"]
    assert sell["morning_kwh"] == 3 and sell["export_kwh"] == 18
    assert sell["energy"] == 40 and sell["min_pct"] == 75
    assert sell["home_kwh"] == 2 and sell["min_time"] == "06:00"
    assert sell["import_kwh"] == 0
    keep = _dispatch(rows, options(), RATES, 35, 0, False)
    assert keep["export_kwh"] == 15 and keep["energy"] == 40
    assert not _dispatch(rows, options(), RATES, 32, 0, True)["sell"]


def test_no_morning_sale_without_clipping_and_no_grid_refill_before_sale():
    rows = [(0, 1, .5, True, 300), (15, 0, 1, False, 360)]
    assert not _dispatch(rows, options(), RATES, 40, 5, True)["sell"]
    rows[1] = (20, 0, 1, False, 360)
    item = _dispatch(rows, options(), RATES, 40, 5, True)
    assert item["morning_kwh"] == pytest.approx(4.5)
    assert item["energy"] == 40 and item["grid_kwh"] == 0


def test_hold_and_grid_charge_are_distinct_during_cheap_hours():
    rows = [(0, 2, 1, True, 60)]
    opt = options(charge_kw=3)
    hold = _dispatch(rows, opt, RATES, 12, 4, False)
    charge = _dispatch(rows, opt, RATES, 12, 5, False)
    self_use = _dispatch(rows, opt, RATES, 12, 0, False)
    assert hold["energy"] == 12 and hold["grid_kwh"] == 0
    assert charge["energy"] == 15 and charge["grid_kwh"] == 3
    assert charge["cost"] == pytest.approx(5 * .53)
    assert self_use["energy"] == 10 and self_use["cost"] == 0
    assert not _dispatch(rows, options(eff=90), RATES, 12, 4, False)["hold"]


def test_priority_modes_share_one_budget_for_pv_and_load():
    rows = [(16, 1, 1, False, 720)]
    for mode, sold in [(0, 0), (6, 15), (8, 7.5), (9, 11.25)]:
        item = _dispatch(rows, options(), RATES, 8, mode, False)
        assert item["export_kwh"] == sold
        assert item["energy"] - 8 + sold == 15
        assert item["target_w"] == sold * 1000


def test_missing_invalid_or_nonconsecutive_profiles_cannot_extend_horizon():
    now = datetime(2026, 12, 29, tzinfo=TZ)
    key = now.date().isoformat()
    assert calculate(now, {}, options(), {})["days"] == []
    points = forecast(now.date())
    assert calculate(now, {key: points[:-1]}, options(), {})["days"] == []
    next_day = forecast(date(2026, 12, 30))
    next_day[55]["power_w"] = float("nan")
    data = {key: points, "2026-12-30": next_day, "2026-12-31": forecast(date(2026, 12, 31))}
    result = calculate(now, data, options(), {})
    assert result["source"] == "floor" and len(result["days"]) == 1
    assert result["days"][0]["start_pct"] == 20
    points[0]["time"] = points[1]["time"]
    assert calculate(now, data, options(), {})["days"] == []


def test_month_boundary_resets_quota_without_resetting_battery_energy():
    now = datetime(2026, 12, 31, 23, tzinfo=TZ)
    dates = [date(2026, 12, 31), date(2027, 1, 1)]
    data = {d.isoformat(): forecast(d, lambda hour: 1000 if hour == 23 else 0) for d in dates}
    prices = {"2026-12-01": {"price": .70}, "2027-01-01": {"price": .43}}
    inputs = {"live_soc": 25, "export_mtd": 2000}
    result = calculate(now, data, options(target1=31, rates=prices, switch_threshold=0), inputs)
    december, january = result["days"]
    assert [r["date"] for r in result["days"]] == [d.isoformat() for d in dates]
    assert december["export_kwh"] == january["export_kwh"] == 1
    assert january["start_pct"] == december["end_pct"] == 25
    # Without a January target the 0.43 export is worth less than retained SOC.
    alternative = calculate(now, data, options(target1=0, rates=prices, switch_threshold=0), inputs)
    assert alternative["days"][1]["export_kwh"] == 0
    assert alternative["days"][1]["energy"] == 11


def test_switch_threshold_rejects_small_advantage_when_target_already_met():
    now = datetime(2026, 12, 31, 23, tzinfo=TZ)
    data = {"2026-12-31": forecast(now.date(), lambda _: 1000)}
    opts = options(switch_threshold=5)
    def day(total):
        return calculate(now, data, opts, {"live_soc": 20, "export_mtd": total})["days"][0]
    met, short = day(2000), day(0)
    assert met["threshold"] == pytest.approx(5 / 31)
    assert met["delta"] == pytest.approx(.01)
    assert met["s"] == 0 and met["held"]
    assert met["morning_gain"] is met["morning_effect"] is None
    assert short["delta"] == pytest.approx(.17)
    assert short["s"] == 6 and not short["held"]


def test_three_day_limit_and_hourly_soc_continuity():
    now = datetime(2026, 12, 29, tzinfo=TZ)
    data = {}
    for i in range(4):
        day = now.date() + timedelta(days=i)
        data[day.isoformat()] = forecast(day, lambda h: 2000 if h == 12 else 0)
    result = calculate(now, data, options(cap=0), {"live_soc": 20})
    days = result["days"]
    assert len(days) == 3
    assert [d["start_pct"] for d in days] == [20, 25, 30]
    assert [d["end_pct"] for d in days] == [25, 30, 35]


@pytest.mark.parametrize("month,day,hour,minute,expected", [
    (3, 27, 1, 45, "03:00"), (10, 25, 1, 45, "01:00"),
    (12, 30, 23, 10, "23:12"), (12, 30, 23, 45, "24:00"),
])
def test_minimum_time_uses_first_physical_interval_end(month, day, hour, minute, expected):
    now = datetime(2026, month, day, hour, minute, 37, tzinfo=TZ)
    opt = options(rates={"2026-12-01": {"start_minute": 12}})
    profile = {"source": "meters", "hours": [1] * 24}
    rows = _slots(now.date(), now, forecast(now.date()), opt, profile)
    item = _dispatch(rows, opt, RATES, 8.01, 0, False)
    assert item["min_time"] == expected
    assert item["min_pct"] == 20
    assert item["home_kwh"] == pytest.approx(.01)


def test_morning_gain_compares_same_mode_and_accounts_for_quota_wear_and_storage():
    now = datetime(2026, 12, 30, tzinfo=TZ)
    pv = {7: 100, 12: 25000}
    data = {"2026-12-30": forecast(now.date(), lambda h: pv.get(h, 0))}
    profile = {"source": "meters", "hours": [2 if h in (6, 8) else 0 for h in range(24)]}
    inputs = {"live_soc": 100, "load_profile": profile}
    day = calculate(now, data, options(target12=18 * 31), inputs, prior=0)["days"][0]
    # The overall change includes a switch from battery priority to export.
    assert (day["s"], day["baseline"], day["held"], day["sell"]) == (6, 0, False, True)
    assert day["delta"] == pytest.approx(3.844)
    assert day["home_kwh"] == 4 and day["morning_kwh"] == 8
    assert day["min_time"] == "09:00"
    # Without the sale, mode 6 exports 15.1 kWh and stores 2 kWh more.
    # Only 2.9 of the extra 8 kWh receive quota credit.
    assert day["morning_effect"] == pytest.approx({
        "export": 8 * .48 + 2.9 * (.06 + .10), "imports": 0,
        "wear": -8 * .06, "storage": -2 * (.53 - .06),
    })
    assert day["morning_gain"] == pytest.approx(2.884)
    assert sum(day["morning_effect"].values()) == pytest.approx(day["morning_gain"])
    # Losses reduce AC sale volume without changing the AC load served.
    lossy = calculate(now, data, options(eff=90), inputs)["days"][0]
    assert lossy["morning_kwh"] == pytest.approx(7)
    assert lossy["home_kwh"] == pytest.approx(4)
    assert lossy["morning_gain"] == pytest.approx(7 * (.64 - .06) - 2 * .47)


def test_morning_gain_includes_replanned_next_day_imports_at_new_year_rates():
    now = datetime(2026, 12, 31, tzinfo=TZ)
    pv = {7: 100, 12: 25000}
    data = {"2026-12-31": forecast(now.date(), lambda h: pv.get(h, 0)),
            "2027-01-01": forecast(date(2027, 1, 1))}
    demand = {8: 2, 18: 10, 19: 10, 20: 10}
    profile = {"source": "meters", "hours": [demand.get(h, 0) for h in range(24)]}
    opts = options(rates={"2027-01-01": {"day": .75}})
    first, second = calculate(now, data, opts, {"live_soc": 100, "load_profile": profile})["days"]
    assert first["morning_kwh"] == 10
    assert first["end_pct"] == second["start_pct"] == 20
    assert not second["sell"] and second["morning_gain"] is None
    # Selling 10 kWh today leaves 2 kWh less for tomorrow's home load.
    # Both alternatives reach the same final SOC, so only 8 kWh add wear.
    assert first["morning_effect"] == pytest.approx({
        "export": 10 * .64, "imports": -2 * .75, "wear": -8 * .06, "storage": 0,
    })
    assert first["morning_gain"] == pytest.approx(4.42)


@pytest.mark.parametrize("month,day,hours", [(3, 27, 23), (10, 25, 25)])
def test_selected_soc_trace_follows_physical_time_and_tariff_splits(month, day, hours):
    now = datetime(2026, month, day, 0, 8, 30, 500000, tzinfo=TZ)
    tomorrow = now.date() + timedelta(days=1)
    pv = lambda h: 25000 if h == 11 else 0
    data = {d.isoformat(): forecast(d, pv) for d in (now.date(), tomorrow)}
    opts = options(load=12, rates={"2026-01-01": {"start": 0, "start_minute": 12,
                                                 "week5": True, "week6": True}})
    first, second = calculate(now, data, opts, {"live_soc": 100})["days"]
    points = first["soc_trace"]
    assert len(points) == hours * 4 + 2  # initial point + one tariff split
    assert points[0] == [now.timestamp(), 100]
    assert points[1][0] == now.replace(minute=12, second=0, microsecond=0).timestamp()
    assert points[-1][0] == datetime.combine(tomorrow, datetime.min.time(), TZ).timestamp()
    assert points[-1] == second["soc_trace"][0]
    for item in (first, second):
        assert "_morning" not in item
        trace = item["soc_trace"]
        assert all(a[0] < b[0] for a, b in zip(trace, trace[1:]))
        assert min(pct for _, pct in trace) == item["min_pct"]
        assert trace[-1][1] == item["end_pct"]
