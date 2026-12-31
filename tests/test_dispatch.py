"""Check the admin entry point and civil-time policy independently of PID daylight."""
import asyncio
from datetime import datetime, time, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from test_sem_plan import site, TZ
from solar_yield_forecast.dispatch import compare_cost, supplier_window
from solar_yield_forecast.balance import settings
from test_today_api import Request, view


def test_solar_admin_control_binds_only_a_unique_peer():
    manager=SimpleNamespace(model_entity_id="switch.owner",master_contract=1)
    planner=SimpleNamespace(sem_manager=lambda:manager)
    manager._model_source=lambda:planner
    manager.set_model=AsyncMock(side_effect=lambda v:setattr(manager,"model_enabled",v))
    request=Request(SimpleNamespace(daily_planner=planner))
    request.content_length=64
    handler=view(None)
    def call(**data):
        request.json=AsyncMock(return_value=data)
        return asyncio.run(handler.post(request,"test","control"))
    assert call(enabled=1,entity="switch.owner")[0]==409
    assert call(enabled=True,entity="switch.other")[0]==409
    assert call(enabled=True,entity="switch.owner",watts=40)[0]==409
    request["hass_user"].is_admin=False
    assert call(enabled=True,entity="switch.owner")[0]==403
    manager.set_model.assert_not_called()
    request["hass_user"].is_admin=True
    for intent in (True,False):
        assert call(enabled=intent,entity="switch.owner")== (200,dict(enabled=intent))
    manager.master_contract=None
    assert call(enabled=True,entity="switch.owner")[0]==409
    assert manager.set_model.await_count==2


def test_equal_terminal_energy_opportunity_cost_and_spill():
    for export,expected in [(.48,.762333333),(.39,-.237666667)]:
        result=compare_cost(.5171,export,.90,.06)
        assert result["difference"]*10==pytest.approx(expected)
        assert result["break_even"]==pytest.approx(.41139)
        assert result["preserve"] is (expected>0)
        assert result["missed"]==pytest.approx(export/.9)
    assert compare_cost(.51712,.48,.9,.06)["battery"]==pytest.approx(.59333333)
    assert compare_cost(.51712,.48,.9,.06,spill=1)["battery"]==.06
    for bad in (-1,1.01,float("nan"),True):
        with pytest.raises(ValueError):
            compare_cost(.51712,.48,.9,.06,spill=bad)


def configure(site,now):
    m=site.manager
    m.master_contract=m.adaptive_contract=1
    m.weather_contract=2
    m.start_time=time(5)
    m.params.update(discharge_power=7000)
    m.tariff_start=time(23,1)
    m.tariff_end=time(6,59)
    ids={"reserve_soc_entity":"number.backup","soc_entity":"sensor.level",
         "charge_entity":"number.charge","export_entity":"sensor.export_power"}
    m.setting=ids.get
    for key,value in (("number.charge",12000),("number.export_power_limit",16000),
                      ("sensor.export_power_limit",16000),("switch.export_power_limit","on")):
        site.co.hass.states[key]=SimpleNamespace(state=str(value),attributes={"unit_of_measurement":"W"})
    site.co.config["balance"].update(permitted_kw=14,eff=90,wear=.06,
        rates={"2026-12-01":dict(night=.508,price=.48),"2027-01-01":dict(night=.5171,price=.48)},
        schedules={"2026-12-01":dict(start=23,start_minute=1,end=6,end_minute=59,carry=True)})
    site.co.data.update(weather_revision="f"*64,weather_status="fresh",weather_checked_at=now.isoformat())
    site.clock.now.return_value=now
    plan=asyncio.run(site.planner.refresh(dict(today=now.date().isoformat(),reserve_source="sem",
        reserve_entity="number.backup",reserve_pct=20,live_soc=40,
        load_profile=dict(hours=[1.]*24,days=20,source="meters"),
        hardware=dict(inverter_cap_kw=16,charge_cap_kw=12))))
    assert plan and plan["adaptive"]["dispatch"]
    return plan


def test_year_change_new_price_same_window_and_independent_expiry(site):
    now=datetime(2026,12,31,23,54,tzinfo=TZ)
    plan=configure(site,now)
    assert site.planner.sem_plan(site.manager) is None
    first=site.planner.sem_policy(site.manager)
    assert first and first["night"] and not first["export"] and first["economics"]["purchase"]==.508
    assert first["window"]=="2026-12-31/1381/0419"
    site.clock.now.return_value=now+timedelta(minutes=7)
    after=site.planner.sem_policy(site.manager)
    assert after["window"]==first["window"] and after["economics"]["purchase"]==.5171
    assert after["revision"]==first["revision"] and after["expires"]==first["expires"]
    site.clock.now.return_value=now+timedelta(minutes=20)
    assert site.planner.sem_policy(site.manager) is None
    site.clock.now.return_value=now
    for obj,key,bad in [(site.co.data,"weather_revision","old"),(plan,"complete_load",False),
                        (plan,"reserve_source","manual"),(site.co.config["balance"],"permitted_kw",0)]:
        old=obj[key]
        obj[key]=bad
        assert site.planner.sem_policy(site.manager) is None
        obj[key]=old
    site.manager.tariff_days.clear()
    assert site.planner.sem_policy(site.manager) is None


def test_two_consecutive_windows_with_opposite_decisions(site):
    for day,marginal,expected in [(3,.48,True),(4,.39,False)]:
        now=datetime(2027,1,day,23,10,tzinfo=TZ)
        from test_sem_plan import forecast
        for delta in range(4):
            date=(now+timedelta(days=delta)).date()
            site.co.data["power_profiles_by_date"][date.isoformat()]=forecast(date,lambda h:7000 if 9<=h<15 else 0)
        plan=configure(site,now)
        # Hold terminal inventory and load risk equal, change only the synthetic price.
        site.co.config["balance"]["rates"]["2027-01-01"]["price"]=marginal
        plan["dispatch_options"]=settings(site.co.config)
        plan["adaptive"]["dispatch"].update(spill=0.,essential_pct=30.)
        policy=site.planner.sem_policy(site.manager)
        assert policy["night"] is expected and not policy["export"]
        assert policy["window"].startswith(now.date().isoformat())
        assert policy["economics"]["preserve"] is expected
        assert site.manager.tariff_enabled is False


def test_supplier_window_with_dst_and_friday(site):
    configure(site,datetime(2026,12,31,22,59,tzinfo=TZ))
    options=settings(site.co.config)
    for civil,ok in [("2026-12-31 22:59",False),("2026-12-31 23:00",False),
                     ("2026-12-31 23:01",True),("2027-01-01 00:00",True),
                     ("2027-01-01 06:58",True),("2027-01-01 06:59",False),
                     ("2027-01-01 07:00",False),("2027-01-01 23:02",False)]:
        now=datetime.fromisoformat(civil).replace(tzinfo=TZ)
        assert bool(supplier_window(now,options)) is ok
    options["schedules"]["2026-12-01"]["week6"]=True
    a=datetime(2027,10,31,1,30,tzinfo=TZ)
    assert a.utcoffset()!=a.replace(fold=1).utcoffset()
    assert supplier_window(a,options)==supplier_window(a.replace(fold=1),options)
    a=datetime(2027,3,26,1,55,tzinfo=TZ)
    assert supplier_window(a,options)==supplier_window(datetime.fromtimestamp(a.timestamp()+600,TZ),options)
