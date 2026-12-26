"""Civil minute windows, migration, detail reconciliation and the SEM contract."""

from datetime import date, datetime, time, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo
from copy import deepcopy

import pytest

from test_model import BASE
from solar_yield_forecast.balance import aggregate
from solar_yield_forecast.import_archive import allocate, complete_hours
from solar_yield_forecast.tariff import (
    RATES, calendar_for, clock, compare_sem, day_windows, off_peak, rates_at,
    save_rates, sem_schedule,
)

TZ = ZoneInfo("Asia/Jerusalem")


def test_all_weekday_masks_with_arbitrary_minute_boundaries():
    for mask in range(128):
        for a, b in [(1397,463), (557,1023), (0,0), (0,90), (1397,0), (412,419), (1425,15)]:
            r = dict(RATES, start=a//60, start_minute=a%60, end=b//60, end_minute=b%60,
                     **{f"week{i}": bool(mask & (1<<i)) for i in range(7)})
            for wd in range(7):
                d = datetime(2026,12,27,tzinfo=TZ) + timedelta(days=wd)
                for m in {0,1439,a,b,(a-1)%1440,(b-1)%1440}:
                    now = d + timedelta(minutes=m)
                    start_day = (wd - (m<a)) % 7
                    expected = bool(mask & (1<<start_day)) and (m-a)%1440 < (b-a)%1440
                    assert off_peak(now,r) == expected


def test_price_and_schedule_dates_are_independent_and_legacy_is_not_mutated():
    old = {"rates":{"2026-12-01":{"start":22, "end":7, "day":0.6},
                    "2027-03-01":{"start":20, "end":5, "day":0.7}}}
    original = deepcopy(old)
    saved = save_rates(old,dict(RATES, effective="2027-01-12", schedule_effective="2027-01-14",
                               start="23:17:00",end="07:43",day=.8))
    assert original == old
    assert rates_at(saved,"2026-12-31")["start"] == 22
    assert rates_at(saved,"2027-01-01")["day"] == .8
    assert rates_at(saved,"2027-01-13")["start"] == 22
    assert rates_at(saved,"2027-01-14")["start_minute"] == 17
    assert rates_at(saved,"2027-03-12")["start"] == 20
    assert rates_at(saved,"2027-03-12")["day"] == .7
    assert clock(7.0) == time(7)
    for invalid in ("07:60","25:00","23:15:01","12:45+03:00",7.2):
        with pytest.raises(ValueError):
            clock(invalid)


def test_month_change_start_policy_and_union_without_double_counting():
    options = {"rates":{"2027-01-01":{"end":5, "day":1.0, "night":.5}}}
    jan = date(2027,1,1)
    assert day_windows(options,jan) == [(0,300)]
    options["rates"]["2027-01-01"]["carry"] = True
    assert day_windows(options,jan) == [(0,420)]
    options["rates"]["2027-01-01"].update(start=5,end=9,week5=True)
    assert day_windows(options,jan) == [(0,540)]
    assert day_windows(options,date(2027,1,2)) == []
    assert rates_at(options,jan.isoformat())["night"] == .5
    assert day_windows({},date(2027,2,1)) == [(0,420),(1380,1440)]


def test_clock_maps_and_both_folds():
    plan, clocks = calendar_for(2027,TZ,{})
    assert len(plan) == 365
    assert len(clocks["2027-03-26"]) == 92 and 120 not in clocks["2027-03-26"]
    assert len(clocks["2027-10-31"]) == 100 and clocks["2027-10-31"].count(90) == 2
    assert plan["2027-01-01"] == [(0,420)]
    for m,d,hours,cheap in [(3,26,23,6),(10,31,25,1),(1,1,24,7)]:
        first = datetime(2027,m,d,tzinfo=TZ)
        rows = [dict(start=first.timestamp()+i*3600,sum=i+1) for i in range(-1,hours)]
        opts = dict(grid_import="meter")
        result = aggregate({"meter":rows},opts,TZ,first,first+timedelta(days=1))
        day = result[first.date().isoformat()]
        assert (day["hours"],day["grid_import"],day["cheap"]) == (hours,hours,cheap)
        if hours == 25:
            opts["rates"]={"2027-10-01":dict(start=1,start_minute=30,end=2)}
            assert aggregate({"meter":rows},opts,TZ,first,first+timedelta(days=1))["2027-10-31"]["cheap"] == 1


def test_boundary_weighting_only_with_complete_reconciled_detail():
    # 6 kWh imported entirely before 23:30. Half-hour proration would give 3.
    base = int(datetime(2026,12,31,23,tzinfo=TZ).timestamp())
    samples = [dict(start=base+i*300,sum=min(6,i+1)) for i in range(-1,12)]
    fine = complete_hours(samples)
    rows = {"meter":[dict(start=base-3600,sum=0),dict(start=base,sum=6)]}
    opts = {"grid_import":"meter","rates":{"2026-12-01":{"start_minute":30}}}
    first = datetime.fromtimestamp(base,TZ)
    def report(detail):
        return aggregate(rows,opts,TZ,first,first+timedelta(hours=1),detail)["2026-12-31"]
    assert report(fine)["cheap"] == 0
    assert report(fine)["fine"] == 1
    assert report({})["cheap"] == 3
    assert report({})["estimated_hour"] == 1
    assert complete_hours(samples[:4]+samples[5:]) == {}
    assert report({str(base):[2]*12})["cheap"] == 3
    opts["rates"]["2026-12-01"]["start_minute"]=17
    assert report(fine)["cheap"] == pytest.approx(2.6)
    assert report(fine)["estimated_5m"] == 1
    assert report(fine)["grid_import"] == 6
    assert allocate(base, 6, 1380, [(1397,1403)], fine)[0] == pytest.approx(1.2)
    del rows["meter"][0]
    assert report(fine)["cheap"] is None


def test_sem_contract_and_safe_fallbacks():
    today = date(2027,1,1)
    snap = dict(schema=1, start="23:30:00", end="07:30:00", iso_weekdays=[1,2,3,4,7],
                time_zone=str(TZ),control_enabled=False)
    managers = {"a":SimpleNamespace(tariff_snapshot=lambda: snap)}
    hass = SimpleNamespace(data={"sungrow_grid_pid":managers},config=SimpleNamespace(time_zone=str(TZ)))
    assert compare_sem(hass,TZ,{},today) == "different"
    before=deepcopy(snap)
    saved=save_rates({},dict(RATES,effective="2026-12-01",copy_sem=True,schedule_only=True),sem_schedule(hass,TZ)[1])
    assert saved["rates"] == {}
    assert compare_sem(hass,TZ,saved,today) == "match" and snap==before
    assert compare_sem(hass,ZoneInfo("UTC"),saved,today) == "zone"
    managers["b"]=SimpleNamespace(tariff_start=time(23),tariff_end=time(7),tariff_days={6,0,1,2,3})
    assert compare_sem(hass,TZ,saved,today) == "ambiguous"
    del managers["a"]
    assert compare_sem(hass,TZ,{},today) == "match"
    managers.clear()
    assert compare_sem(hass,TZ,{},today) == "absent"


def test_price_only_preserves_previously_scheduled_changes():
    options = {"rates":{"2026-12-01":{"start":22,"day":.6}}}
    changed = save_rates(options,dict(RATES, effective="2027-01-01",day=.8,prices_only=True))
    jan = rates_at(changed,"2027-01-01")
    assert jan["day"] == .8 and jan["start"] == 22
    assert rates_at(changed,"2026-12-31")["day"] == .6
    with pytest.raises(ValueError):
        save_rates(options,dict(RATES,effective="2027-01-01",schedule_only=True,prices_only=True))
