"""Real elapsed time, sample reconciliation and conservative fallback."""

from datetime import datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from test_model import BASE
from solar_yield_forecast.balance import aggregate
from solar_yield_forecast.import_archive import allocation
from solar_yield_forecast.tariff_samples import meter_kwh, needed

TZ = ZoneInfo("Asia/Jerusalem")
START = datetime(2026, 12, 31, 23, tzinfo=TZ)
STAMP = int(START.timestamp())
OPTIONS = {"grid_import": "meter", "rates": {"2026-12-01": {"start_minute": 17}}}


def readings(*pairs):
    return {str(STAMP + minute * 60): value for minute, value in pairs}


def test_thursday_night_no_energy_created_at_new_year():
    stop = datetime(2027, 1, 1, 8, tzinfo=TZ)
    rows = {
        "meter": [dict(start=STAMP + h * 3600, sum=0 if h == -1 else 6 + h) for h in range(-1, 9)]
    }
    for middle, cheap in [(40, 6), (46, 0), (44.125, 1.875)]:
        samples = readings((0, 40), (17, middle), (60, 46))
        result = aggregate(rows, OPTIONS, TZ, START, stop, readings=samples)
        dec, jan = result["2026-12-31"], result["2027-01-01"]
        assert (dec["cheap"], dec["grid_import"], dec["estimated_kwh"]) == (cheap, 6, 0)
        assert dec["boundary"] == 1
        assert (jan["cheap"], jan["grid_import"], jan["estimated_kwh"]) == (7, 8, 0)
    del rows["meter"][0]
    missing = aggregate(rows, OPTIONS, TZ, START, stop, readings=samples)["2026-12-31"]
    assert missing["cheap"] is missing["estimated_kwh"] is None


def test_multiple_cuts_and_conflicting_readings():
    spans = [(1397, 1403)]
    detail = {str(STAMP): [1] * 6 + [0] * 6}
    for minute in (0, 17, 23, 60):
        assert needed(
            START + timedelta(minutes=minute),
            {"rates": {"2026-12-01": {"start_minute": 17, "end": 23, "end_minute": 23}}},
        )
    assert not needed(START + timedelta(minutes=15), OPTIONS)

    def run(samples, parts=detail):
        return allocation(STAMP, 6, 1380, spans, parts, samples)

    samples = readings((0, 80), (17, 83.25), (23, 84.75), (60, 86))
    assert run(samples) == (1.5, "boundary", 0)
    for invalid in [None, 79, 80, 85, float("nan"), "83"]:
        failed = {**samples, str(STAMP + 17 * 60): invalid}
        assert run(failed) == (pytest.approx(1.2), "estimated_5m", 2)
    for partial in [{}, readings((0, 80), (17, 83), (23, 84), (60, 85))]:
        assert run(partial, {}) == (pytest.approx(0.6), "estimated_hour", 6)
    assert allocation(
        STAMP, 6, 1380, [(1410, 1440)], detail, readings((0, 80), (30, 82), (60, 86))
    ) == (0, "fine", 0)


def test_both_occurrences_and_gap_edges_use_utc_keys():
    opts = {"rates": {"2027-01-01": {"start": 1, "start_minute": 30, "end": 2, "week5": True}}}
    one = datetime(2027, 10, 31, 1, tzinfo=TZ)
    base = int(one.timestamp())
    for offset in (0, 30, 60, 90, 120):
        assert needed(datetime.fromtimestamp(base + offset * 60, TZ), opts)
    series = [dict(start=base + i * 3600, sum=(i + 1) * 4) for i in (-1, 0, 1)]
    samples = {str(base + i * 1800): n for i, n in enumerate([10, 13, 14, 14, 18])}
    data = aggregate(
        {"meter": series},
        dict(opts, grid_import="meter"),
        TZ,
        one,
        datetime(2027, 10, 31, 2, tzinfo=TZ),
        readings=samples,
    )["2027-10-31"]
    assert (data["boundary"], data["cheap"], data["grid_import"]) == (2, 5, 8)
    assert needed(datetime(2027, 3, 26, 3, tzinfo=TZ), opts)


def test_units_age_restored_and_unavailable():
    state = SimpleNamespace(
        attributes={"unit_of_measurement": "Wh"}, state="7250", last_updated=START
    )
    assert meter_kwh(state, STAMP) == 7.25
    assert meter_kwh(state, STAMP + 121) is None
    assert meter_kwh(state, STAMP - 6) is None
    state.attributes["unit_of_measurement"] = "MWh"
    assert meter_kwh(state, STAMP) == 7250000
    for value in ("unavailable", "unknown", "-1", "inf", "nan"):
        state.state = value
        assert meter_kwh(state, STAMP) is None
    state.state = "1"
    state.attributes["restored"] = True
    assert meter_kwh(state, STAMP) is None
    assert meter_kwh(None, STAMP) is None


@pytest.mark.parametrize("year,cheap", [(2026, 2087), (2027, 2086)])
def test_default_schedule_annual_totals(year, cheap):
    first = datetime(year, 1, 1, tzinfo=TZ)
    stop = first.replace(year=year + 1)
    rows = [dict(start=int(first.timestamp()) + i * 3600, sum=i + 1) for i in range(-1, 8760)]
    result = aggregate({"meter": rows}, {"grid_import": "meter"}, TZ, first, stop)
    assert len(result) == 365
    assert sum(v["grid_import"] for v in result.values()) == 8760
    assert sum(v["cheap"] for v in result.values()) == cheap
    assert sum(v["estimated_kwh"] for v in result.values()) == 0


def test_utc_day_bounds_and_local_quarter_offsets():
    from solar_yield_forecast.tariff import calendar_for

    timeline = {}
    _, clocks = calendar_for(2027, TZ, {}, timeline)
    previous = None
    for day, record in timeline.items():
        if previous is not None:
            assert previous == record["start_utc"]
        previous = record["end_utc"]
        slots = range(record["start_utc"], previous, 900)
        assert len(slots) == len(clocks.get(day, range(96)))
        for i, stamp in enumerate(slots):
            local = datetime.fromtimestamp(stamp, TZ)
            assert local.date().isoformat() == day
            offset = record["offsets"][i] if day in clocks else record["offset_minutes"]
            assert offset * 60 == local.utcoffset().total_seconds()


@pytest.mark.parametrize(
    "old,new,missing,discount,cost",
    [
        ({}, {}, False, 8, 4.24),
        ({}, {"night": 0.45}, False, 8, 3.68),
        ({}, {"end": 6}, False, 7, 4.35),
        ({}, {"week4": False}, False, 1, 5.01),
        ({}, {}, True, None, None),
        ({"week4": False}, {}, False, 7, 4.35),
        ({}, {"week4": False, "carry": True}, False, 8, 4.24),
        ({"week4": False}, {"carry": True}, False, 0, 5.12),
    ],
)
def test_new_year_separate_reports(old, new, missing, discount, cost):
    from solar_yield_forecast.tariff import rates_at

    options = {"grid_import": "meter", "rates": {"2026-12-01": old, "2027-01-01": new}}
    midnight = START + timedelta(hours=1)
    rows = [dict(start=STAMP + i * 3600, sum=i + 1) for i in range(-1, 8)]
    dec = aggregate({"meter": rows[:2]}, options, TZ, START, midnight)
    jan = aggregate(
        {"meter": rows[2 if missing else 1 :]}, options, TZ, midnight, midnight + timedelta(hours=7)
    )
    if missing:
        assert jan["2027-01-01"]["grid_import"] is jan["2027-01-01"]["cheap"] is None
        return
    bill = total = 0
    for key, row in {**dec, **jan}.items():
        rate = rates_at(options, key)
        total += row["cheap"]
        bill += row["cheap"] * rate["night"] + (row["grid_import"] - row["cheap"]) * rate["day"]
    assert total == discount
    assert bill == pytest.approx(cost)
