"""The live card is a projection of the winning path, not a control endpoint."""

import asyncio
from datetime import datetime, timedelta
import json
from unittest.mock import AsyncMock, patch

import pytest

from test_dispatch import configure
from test_sem_plan import NOW, TZ, site
from test_today_api import Request, view
from solar_yield_forecast.balance import settings
from solar_yield_forecast.planner import calculate
from solar_yield_forecast.plan_view import _windows


def today(site):
    site.co.daily_planner = site.planner
    status, payload = asyncio.run(view(None).get(Request(site.co), "test", "today"))
    assert status == 200
    card = payload["current_plan"]
    encoded = json.dumps(card, allow_nan=False)
    assert len(encoded) < 8000
    assert not any(k in encoded for k in ("soc_trace", "dispatch_options", "weather_revision",
                                          "load_profile", "_flows", "_card_day", "scenarios"))
    return card


def test_admin_view_uses_real_winner_manual_and_just_one_previous_result(site):
    co, p, m = site.co, site.planner, site.manager
    m.model_enabled = False
    assert today(site)["current"] is None
    first = configure(site, NOW, paired=True)
    assert "_card_day" not in first and "_card_rows" not in first
    card = today(site)
    d = card["current"]
    assert card["timezone"] == "Asia/Jerusalem" and card["fresh"]
    assert card["sem"] == {"status":"manual","reason":"off"} and card["previous"] is None
    assert d["strategy"] == first["adaptive"]["selection"]
    assert d["at"] == NOW.isoformat() and d["revision"] == first["dispatch_id"]
    assert d["target_w"] == first["adaptive"]["target_w"]
    assert d["end_pct"] == first["adaptive"]["carry_pct"]
    assert d["soc_pct"] == 40 and d["reserve_pct"] == 20 and d["reserve_source"] == "sem"
    assert d["horizon"] == 3 and d["gain"] == first["adaptive"]["gain"]
    assert d["pv_kwh"] == pytest.approx(16*(6-5/60))
    assert d["charge_kwh"] == pytest.approx(6-5/60)
    assert d["discharge_kwh"] == pytest.approx(8+1/60)
    assert d["export_kwh"] == pytest.approx(14*(6-5/60))
    assert d["export_kwh"] != first["adaptive"]["export_kwh"]  # full horizon
    intervals = {x["kind"]:x for x in d["windows"]}
    assert intervals["pv"]["start"] == NOW.isoformat()
    assert intervals["discharge"]["end"] == "2026-12-31T23:01:00+02:00"
    assert intervals["discount"] == dict(kind="discount",start="2026-12-31T23:01:00+02:00",
                                         end="2027-01-01T06:59:00+02:00")
    assert sum(x["kwh"] for x in d["windows"] if x["kind"]=="charge") == pytest.approx(d["charge_kwh"])
    report = AsyncMock()
    with patch.object(p,"refresh") as refresh, patch.object(p,"request_sem_plan") as request:
        assert asyncio.run(view(report).get(Request(co, False), "test", "today")) == (403,{})
        assert today(site) == card
        refresh.assert_not_called()
        request.assert_not_called()
        report.assert_not_called()
    second = configure(site, NOW+timedelta(minutes=15), paired=True)
    assert today(site)["previous"] == d
    third = configure(site, NOW+timedelta(minutes=30), paired=True)
    new = today(site)
    assert new["previous"]["revision"] == second["dispatch_id"]
    assert new["current"]["revision"] == third["dispatch_id"]
    assert first["dispatch_id"] not in json.dumps(new)


def test_advisory_flow_capture_is_observational_only(site):
    configure(site, NOW, paired=True)
    options = settings(site.co.config)
    source = dict(today=NOW.date().isoformat(), live_soc=40, reserve_pct=20,
                  load_profile=dict(hours=[1.3]*24,source="meters"), load_high=[2]*24,
                  reserve_source="sem",reserve_entity="number.backup",
                  hardware={"inverter_cap_kw":16,"charge_cap_kw":12},
                  downside=.56,adaptive_peer=True)
    for sem in (None,(9300,False)):
        args = (NOW, site.co.data["power_profiles_by_date"], options)
        expected = calculate(*args,source,sem=sem)
        actual = calculate(*args,dict(source,plan_card=True),sem=sem)
        if sem is None:
            daily = actual.pop("_card_day")
            rows = actual.pop("_card_rows")
            assert len(rows[0]) == len(daily["_flows"])
            assert sum(v[0] for v in daily["_flows"]) == pytest.approx(daily["pv"])
            assert sum(v[2] for v in daily["_flows"]) == pytest.approx(daily["out"])
        assert actual == expected


def test_recommendation_is_not_fresh_on_old_weather_or_calculation(site):
    plan = configure(site,NOW,paired=True)
    for change in ({"weather_revision":"different"},{"weather_status":"stale"},
                   {"weather_checked_at":(NOW-timedelta(hours=1)).isoformat()},
                   {"weather_checked_at":(NOW+timedelta(seconds=1)).isoformat()},
                   {"weather_checked_at":None}):
        with patch.dict(site.co.data,change):
            stale = today(site)
            assert stale["fresh"] is False and stale["valid_until"] is None
            assert stale["current"]["revision"] == plan["dispatch_id"]
    site.clock.now.return_value = NOW+timedelta(minutes=20)
    assert not today(site)["fresh"]
    site.clock.now.return_value = NOW
    with patch.dict(site.co.config["balance"],cap=9):
        assert not today(site)["fresh"]
    with patch.object(site.co,"weather_error","offline"):
        assert not today(site)["fresh"]
        assert asyncio.run(site.planner.refresh()) is None
        assert today(site)["previous"] is None


def test_last_day_fixed_fallback_no_invented_soc_or_price_advantage(site):
    configure(site,NOW,paired=True)
    site.co.data["power_profiles_by_date"] = {NOW.date().isoformat():site.points}
    plan = asyncio.run(site.planner.refresh(dict(today=NOW.date().isoformat(),
        reserve_source="manual",reserve_pct=20,live_soc=None)))
    card = today(site)["current"]
    assert card["strategy"] == "fixed" and card["mode"] == plan["days"][0]["s"]
    assert card["soc_pct"] is None and card["gain"] is None and card["sunset_pct"] is None
    assert card["source"] == "fallback" and card["reserve_source"] == "manual"
    assert card["discharge_kwh"] == pytest.approx(
        plan["days"][0]["home_kwh"] + plan["days"][0]["morning_kwh"])


def test_night_requires_independent_acknowledgement_and_not_tomorrows_goal(site):
    now = NOW.replace(hour=23,minute=5)
    configure(site,now,paired=True)
    m = site.manager
    m.paired_master = True
    m.model_status,m.model_reason = "paused","night"
    policy = site.planner.sem_policy(m)
    evidence = dict(schema=1,owner="solar",paired=True,policy="verified",grid=False,morning=False,
                    night=True,night_verified=True,night_until=policy["expires"],
                    expires=policy["expires"],night_window=policy["window"],revision=policy["revision"],
                    outputs=dict(grid=False,night=True,morning=False),outputs_until=policy["expires"])
    m.owner_display = lambda:evidence
    card = today(site)
    assert site.planner.plan["adaptive"]["goal"]["date"] == "2027-01-01"
    assert card["current"]["sunset_pct"] is None and card["current"]["predicted_sunset_pct"] is None
    assert card["sem"]["kind"] == "night" and card["sem"]["status"] == "accepted"
    assert card["sem"]["revision"] == policy["revision"] and card["sem"]["night"]
    assert card["sem"]["night_window"] == "2026-12-31/1381/0419"
    assert "target_w" not in card["sem"]
    with patch.dict(evidence,revision="d"*32):
        pending = today(site)["sem"]
        assert pending["status"] == "pending" and pending["revision"] == "d"*32
        assert pending["offer_revision"] == policy["revision"]
    for key, value in (("night_verified",False),("night_until",now.timestamp()),("revision","d"*32),
                       ("outputs",dict(grid=False,night=False,morning=False)),("outputs_until",now.timestamp()),
                       ("night_window",None),("morning",True),("policy","telemetry")):
        with patch.dict(evidence,{key:value}):
            assert today(site)["sem"]["status"] != "accepted"
    m.model_reason = "telemetry"
    assert today(site)["sem"] == dict(status="paused",reason="telemetry")
    site.clock.now.return_value = now+timedelta(minutes=20)
    assert today(site)["sem"]["status"] != "accepted"


def test_verified_dark_without_discount_is_not_a_discount_instruction(site):
    now = NOW.replace(hour=22, minute=45)
    configure(site, now, paired=True)
    manager = site.manager
    manager.paired_master = True
    manager.model_status, manager.model_reason = "paused", "night"
    policy = site.planner.sem_policy(manager)
    assert policy["night_only"] and policy["window"] is None
    manager.owner_display = lambda: dict(
        schema=1,owner="solar",paired=True,policy="verified",grid=False,morning=False,
        night=False,night_verified=True,night_until=policy["expires"],expires=policy["expires"],
        night_window=None,revision=policy["revision"])
    sem = today(site)["sem"]
    assert sem["status"]=="accepted" and not sem["night"] and sem["night_window"] is None


def test_morning_needs_confirmation_before_showing_its_budget(site):
    now = NOW.replace(hour=5, minute=0)
    plan = configure(site, now, paired=True)
    manager = site.manager
    manager.paired_master = True
    manager.model_status, manager.model_reason = "paused", "morning"
    manager.tariff_end = now.replace(hour=4, minute=59).time()
    site.co.config["balance"]["schedules"]["2026-12-01"]["end"] = 4
    plan["dispatch_options"] = settings(site.co.config)
    plan["adaptive"]["dispatch"].update(morning_dc=2, morning_gain=1, dawn=now.timestamp()+3600)
    proposal = site.planner.sem_policy(manager)
    assert proposal["morning"] and proposal["morning"]["energy_dc"] == 2
    evidence = dict(
        schema=1,owner="solar",paired=True,policy="morning",grid=False,morning=True,
        night=False,confirmed=False,expires=proposal["expires"],revision=proposal["revision"],
        outputs=dict(grid=False,night=False,morning=True),outputs_until=proposal["morning"]["end"])
    manager.owner_display = lambda:evidence
    assert "energy_dc" not in today(site)["sem"]
    evidence["confirmed"] = True
    sem = today(site)["sem"]
    assert sem["status"]=="accepted" and sem["kind"]=="morning"
    assert sem["energy_dc"]==2 and sem["power_w"]==7000
    assert sem["stop_pct"]==proposal["morning"]["stop_pct"]
    assert datetime.fromisoformat(sem["until"]).timestamp() == proposal["morning"]["end"]
    evidence["outputs"]["morning"] = None
    assert "energy_dc" not in today(site)["sem"]


def test_day_sem_ack_uses_revision_and_expiration_not_just_watts(site):
    configure(site,NOW,paired=True)
    m, p = site.manager, site.planner
    m.effective_night = False
    m.model_status,m.model_reason = "active","active"
    inputs = dict(load_profile=dict(hours=[1.]*24,source="meters"),
                  hardware=dict(inverter_cap_kw=16,charge_cap_kw=12))

    async def offer():
        with patch("solar_yield_forecast.balance.optimizer_inputs",AsyncMock(return_value=inputs)):
            p.request_sem_plan()
            await p._sem_task
        return p.sem_plan(m)

    result = asyncio.run(offer())
    m.model_target_w = result["target_w"]
    m.model_revision = result["revision"]
    m.model_gain = result["gain"]
    m.model_expires_at = result["expires_at"]
    end = NOW.timestamp()+300
    evidence = dict(schema=1, paired=True, owner="solar", policy="verified", grid=True,
                    morning=False, expires=end, outputs=dict(grid=True,night=False,morning=False),
                    outputs_until=end)
    m.owner_display = lambda:evidence
    card = today(site)
    sem = card["sem"]
    assert sem["status"] == "accepted" and sem["kind"] == "day"
    assert sem["until"] == (NOW+timedelta(minutes=5)).isoformat()
    assert sem["revision"] == result["revision"] != card["current"]["revision"]
    with patch.dict(evidence,outputs_until=NOW.timestamp()):
        assert today(site)["sem"]["status"] != "accepted"
    with patch.dict(evidence,policy="telemetry"):
        assert today(site)["sem"]["status"] != "accepted"
    with patch.dict(evidence,expires=NOW.timestamp()):
        assert today(site)["sem"]["status"] != "accepted"
    m.model_revision = "a"*32
    sem = today(site)["sem"]
    assert sem["revision"] == "a"*32 and sem["offer_revision"] == result["revision"]
    assert sem["status"] == "pending"
    m.model_expires_at = NOW.timestamp()
    assert "revision" not in today(site)["sem"]
    m.model_status,m.model_reason = "paused","telemetry"
    sem = today(site)["sem"]
    assert sem["status"]=="paused" and not sem.get("target_w") and not sem.get("revision")


def test_intervals_are_bounded_and_use_real_instants_through_dst():
    now = datetime(2027,10,31,1,45,tzinfo=TZ)
    rows = [[(4.,0.,.25,False,0)]*12]
    spans, omitted = _windows(now, rows, [(1.,i%2,0.,1.) for i in range(12)])
    assert omitted == {"charge":3}
    assert sum(x["kind"]=="charge" for x in spans)==3
    assert spans[0]["start"].endswith("+03:00") and spans[0]["end"].endswith("+02:00")
    assert datetime.fromisoformat(spans[0]["end"]).timestamp() == now.timestamp()+12*900
