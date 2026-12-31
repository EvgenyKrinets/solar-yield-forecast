"""Exercise the planner, HA admin view and complete quarterly cash flows."""
import asyncio
from datetime import datetime, timedelta
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock

import pytest
from test_planner import TZ, forecast, options
from test_today_api import Request, view
from solar_yield_forecast.adaptive import _goals, _simulate, bounded, evaluate, monthly
from solar_yield_forecast.balance import _load_profile, hardware_snapshot
from solar_yield_forecast.planner import _slots, calculate
from solar_yield_forecast.tariff import rates_at


def model(**changes):
    opts = options(capacity=40,usable=36,eff=90,charge_kw=5,limit=10,
                   reserve_pct=10,cap=14,inverter=22,wear=.06,load=28)
    opts["rates"] = {"2026-01-01":dict(start=23,start_minute=1,end=7,end_minute=0,
        day=.7,night=.50,price=.48,bonus=.06,fine=.1,
        **{f"week{i}": i < 5 for i in range(7)})}
    opts.update(changes)
    return opts


def horizon(opts, peak=8, when=None, load=1, count=3):
    when = when or datetime(2027,1,3,tzinfo=TZ)
    dates, profiles = [], {}
    for i in range(count):
        day = (when+timedelta(days=i)).date()
        key = day.isoformat()
        points = profiles[key] = forecast(day,lambda h:peak*1000 if 8<=h<17 else 0)
        rows = _slots(day,when,points,opts,dict(source="meters",hours=[load]*24))
        dates.append((key,rows,rates_at(opts,key)))
    quotas = {d[:7]:150 for d,_,_ in dates}
    return dates, quotas, profiles


def test_discount_boundary_evening_percentile_and_weekend():
    opts = model()
    dates, _, _ = horizon(opts)
    goal = _goals(dates,opts,40,4,.9,90,[1.25]*24,.8)[0]
    assert goal["discount_minute"] == 1381
    assert goal["evening_kwh"] == pytest.approx(6+1/60)
    assert goal["morning_home_kwh"] == 1
    assert goal["buffer_kwh"] == pytest.approx((7+1/60)*.25)
    assert 10 < goal["sunset_pct"] < 80
    weekend, _, _ = horizon(opts,when=datetime(2027,1,1,tzinfo=TZ))
    for day in _goals(weekend,opts,40,4,.9,90,None,.8)[:2]:
        assert day["discount_minute"] is None and day["evening_kwh"]==15


def test_real_percentile_ignores_hours_without_meter_coverage():
    from datetime import date
    end = date(2027,1,20)
    rec = {(end-timedelta(days=i)).isoformat():{
        "flows":[[h,0,float(i),0,0,0] for h in range(24) if h!=5]} for i in range(1,9)}
    top = _load_profile(rec,end,high=True)
    assert top["hours"][5] is None
    assert top["hours"][18] == 6 and _load_profile(rec,end)["hours"][18] == 4.5


def test_surplus_and_necessary_room_respect_charger_and_natural_consumption():
    opts = model(charge_kw=2,eff=100)
    dates, quotas, _ = horizon(opts,peak=24)
    day = _simulate(dates,opts,36,quotas,hold=True,release=True)["days"][0]
    g = day["goal"]
    assert g["surplus_dc"] == 18 and g["reliable_dc"] == pytest.approx(14.4)
    assert g["morning_pct"] == pytest.approx(54)
    assert 0 < day["morning_kwh"] <= g["release_dc"] < g["reliable_dc"]
    assert day["min_pct"]>=10 and day["end_pct"]<=90
    normal = _simulate(dates,opts,36,quotas,hold=True)
    assert normal["morning_kwh"]==0
    assert normal["days"][0]["goal"]["predicted_sunset_pct"]<=90
    extra = _simulate(dates,opts,36,quotas,hold=True,allow_full=True)
    assert 90 < extra["days"][0]["goal"]["predicted_sunset_pct"] <= 100
    assert extra["clip"]<normal["clip"]


@pytest.mark.parametrize("peak",[0,1,4,10,15,22,30])
@pytest.mark.parametrize("reserve",[0,10,28,70,95])
def test_physical_and_accounting_invariants(peak,reserve):
    opts = model(reserve_pct=reserve)
    dates,quotas,_ = horizon(opts,peak,datetime(2026,12,31,tzinfo=TZ))
    start = max(26,reserve*.4)
    days, result = evaluate(dates,opts,dict(load_high=[1.2]*24),start,quotas,
                            sem=(7300,False),comparisons=True,trace_start=1798710000)
    assert result["gain"]>=0
    assert result["net"]>=result["scenarios"]["base"]["net"]-1e-8
    for k,r in result["scenarios"].items():
        assert r["export_kwh"]<=3*24*opts["cap"]
        assert r["end_pct"]>=max(10,reserve)-1e-8
        assert r["net"]==pytest.approx(r["cash"]+r["stock"])
        assert r["cash"]==pytest.approx(r["bill"]-r["cost"]+r["sale"]-r["fine"]-r["wear"]-r["expenses"])
        assert r["stock"]==pytest.approx((r["end_pct"]-r["opening_pct"])*.4*r["terminal_rate"])
        assert r["sale"]==pytest.approx(r["export_kwh"]*.48+r["urban"])
        assert r["pv"]+r["import_kwh"]+start==pytest.approx(
            r["load"]+r["export_kwh"]+r["clip"]+r["losses"]+r["end_pct"]*.4)
        if k!="morning":
            assert r["morning_kwh"]==0
    for prev,cur in zip(days,days[1:]):
        assert cur["start_pct"]==pytest.approx(prev["end_pct"])
        assert cur["soc_trace"][0][0]==prev["soc_trace"][-1][0]


def test_rolling_guard_and_reduction_after_cloud_change():
    now = datetime(2027,1,3,10,tzinfo=TZ)
    opts = model(permitted_kw=12)
    dates,_,profiles = horizon(opts,18,now)
    inputs = dict(live_soc=35,reserve_source="sem",adaptive_peer=True,
                  load_profile=dict(source="meters",hours=[1]*24),
                  hardware={"charge_cap_kw":4,"inverter_cap_kw":13})
    live = calculate(now,profiles,opts,inputs,sem=(7300,False))
    assert live["adaptive"]["cap_kw"]==12 and live["adaptive"]["horizon"]==3
    assert all(d["target_w"]<=12000 and not d["sell"] and not d["grid_kwh"] for d in live["days"])
    worse = calculate(now,profiles,opts,dict(inputs,downside=.4),sem=(7300,False))
    assert worse["days"][0]["pv"] < live["days"][0]["pv"]
    for changes in (dict(adaptive_peer=False),dict(live_soc=1),dict(reserve_source="unavailable"),
                    dict(load_profile={"source":"fallback"})):
        assert not calculate(now,profiles,opts,{**inputs,**changes},sem=(7300,False))["days"]
    assert not calculate(now,{dates[0][0]:profiles[dates[0][0]]},opts,inputs,sem=(7300,False))["days"]
    assert not calculate(now,profiles,opts,inputs,sem=(13000,False))["days"]
    assert bounded(opts,inputs)["charge_kw"]==4


def test_bound_cap_does_not_infer_iec_permission():
    values = {"switch.export_power_limit":NS(state="on",attributes={})}
    for k in ("number.export_power_limit","sensor.export_power_limit","number.charge"):
        values[k]=NS(state="13700",attributes={"unit_of_measurement":"W"})
    manager = NS(setting={"export_entity":"sensor.export_power","charge_entity":"number.charge"}.get)
    hass=NS(data={"sungrow_grid_pid":{"sem":manager}},states=values)
    assert hardware_snapshot(hass)["inverter_cap_kw"]==pytest.approx(13.7)
    values["sensor.export_power_limit"].state="14600"
    assert "inverter_cap_kw" not in hardware_snapshot(hass)
    assert model()["permitted_kw"]==0


def test_read_only_month_api_is_scoped_and_rebuilds_tariff_cuts():
    report=AsyncMock()
    api=view(report)
    hass=NS(data={},states=NS(async_all=lambda:[]),async_add_executor_job=AsyncMock(side_effect=lambda f,*args:f(*args)))
    station=NS(config={"balance":model()},tz=TZ,hass=hass)
    original=repr(station.config)
    req=Request(station)
    req.content_length=99000
    payload=dict(month=1,cap=12,opening=16,days=[[[8 if 32<=j<68 else 0,1] for j in range(96)]]*31,high=[1.3]*24)
    req.json=AsyncMock(side_effect=lambda:dict(payload))
    assert asyncio.run(api.post(Request(station,False),"test","2027"))==(403,{})
    status,result=asyncio.run(api.post(req,"test","2027"))
    assert status==200
    cases=result["scenarios"]
    assert {"base","rolling","guide90","guide100","charge_hold","export_hold","morning","p75_hold"}<=cases.keys()
    for case in cases.values():
        assert case["fine"]==pytest.approx(max(0,1219.5-case["export_kwh"])*.10)
        assert case["urban"]==pytest.approx(min(1219.5,case["export_kwh"])*.06)
    assert result["rolling_delta"]==pytest.approx(cases["rolling"]["net"]-cases["base"]["net"])
    for item in ({"cap":99},{"days":[]},{"month":0},{"opening":0},{"opening":float("nan")},
                 {"high":[1]}, {"service":"number.set_value"}):
        req.json=AsyncMock(return_value={**payload,**item})
        assert asyncio.run(api.post(req,"test","2027"))==(400,{})
    assert repr(station.config)==original
    report.assert_not_called()


def test_sunset_advice_carries_chosen_energy_and_does_not_target_a_fixed_winter_soc():
    opts=model(eff=100, charge_kw=3, switch_threshold=10000)
    when=datetime(2027,1,3,21,tzinfo=TZ)
    dates,quotas,_=horizon(opts,peak=3,when=when)
    start=32
    first,summary=evaluate(dates,opts,{"load_high":[1.35]*24},start,quotas,sem=(7300,True))
    goal=summary["goal"]
    assert goal["date"]==dates[1][0] and summary["selection"]=="base"
    assert goal["carry_pct"]==pytest.approx(first[0]["end_pct"])
    assert goal["next_pct"]==pytest.approx(first[1]["end_pct"])
    assert goal["buffer_kwh"]>0
    assert goal["sunset_pct"]<goal["predicted_sunset_pct"]<80
    assert first[0]["cheap_import"]>0 and not first[0]["morning_kwh"]
    assert first[0]["end_pct"]>60
    plain=evaluate(dates,opts,{},start,quotas,sem=(7300,True))[1]["goal"]
    assert plain["sunset_pct"] < goal["sunset_pct"]
    assert plain["next_pct"] == goal["next_pct"]


def test_dynamic_charging_between_ordinary_goals_and_cloud_risk():
    opts=model(eff=100, charge_kw=4)
    dates,quotas,_=horizon(opts,peak=17)
    day=_simulate(dates,opts,20,quotas,hold=True)["days"][0]
    assert 70<day["goal"]["predicted_sunset_pct"]<90
    rainy,_,_=horizon(opts,peak=0)
    weak=[dates[0],*rainy[1:]]
    comparison=_goals(weak,opts,40,4,1,90,None,.8)[0]
    assert 0<comparison["risk_dc"]<=4
    assert comparison["sunset_pct"]>day["goal"]["sunset_pct"]


def test_today_advice_is_bound_to_a_recent_checked_revision():
    now=datetime.now(TZ)
    api=view(AsyncMock())
    plan=dict(at=now.isoformat(),date=now.date().isoformat(),reserve_pct=21,weather_revision="a",
              adaptive={"guide":90})
    station=NS(config={},tz=TZ,daily_planner=NS(plan=plan,sem_manager=lambda:None),
               data={"weather_checked_at":now.isoformat(),"weather_revision":"a"})
    def read():
        return asyncio.run(api.get(Request(station),"test","today"))[1].get("adaptive")
    assert read()["guide"]==90
    station.data["weather_revision"]="b"
    assert read() is None
    station.data["weather_revision"]="a"
    for value in (None, "invalid", (now-timedelta(hours=1)).isoformat(),
                  (now+timedelta(minutes=1)).isoformat(), now.replace(tzinfo=None).isoformat()):
        station.data["weather_checked_at"]=value
        assert read() is None
    station.data["weather_checked_at"]=now.isoformat()
    plan["at"]=(now-timedelta(minutes=20)).isoformat()
    assert read() is None


@pytest.mark.parametrize("following_peak",[0,24],ids=["cloudy","sunny"])
def test_common_next_day_removes_differential_inventory_when_energy_converges(following_peak):
    opts=model()
    first=horizon(opts,peak=10,count=1)[0]
    next_day=horizon(opts,following_peak,datetime(2027,1,4,tzinfo=TZ),load=3,count=1)[0]
    def replay(series):
        return [_simulate(series,opts,18,{"2027-01":80},target=w,hold=True) for w in (0,14000)]
    a,b=replay(first)
    assert a["opening_pct"]==b["opening_pct"]==45
    assert a["end_pct"]>b["end_pct"] and a["stock"]>b["stock"]
    x,y=replay(first+next_day)
    for before,whole in ((a,x),(b,y)):
        assert whole["days"][1]["start_pct"]==pytest.approx(before["end_pct"])
        assert whole["net"]==pytest.approx(whole["cash"]+whole["stock"])
        assert whole["cash"]+whole["wear"]==pytest.approx(
            whole["bill"]-whole["cost"]+whole["sale"]-whole["fine"]-whole["expenses"])
    assert x["end_pct"]==pytest.approx(y["end_pct"])
    assert x["stock"]==pytest.approx(y["stock"])
    assert x["net"]-y["net"]==pytest.approx(x["cash"]-y["cash"])
