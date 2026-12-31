"""Exercise the SEM offer without Home Assistant, device calls or a dashboard."""

import asyncio
from datetime import datetime, time, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import pytest

from test_planner import TZ, forecast, options
from solar_yield_forecast.planner import DailyPlanner, _dispatch, calculate
from solar_yield_forecast.tariff import RATES


NOW = datetime(2026, 12, 31, 9, 5, tzinfo=TZ)


@pytest.fixture
def site():
    ids = {"soc_entity": "sensor.level", "reserve_soc_entity": "number.backup"}
    manager = SimpleNamespace(
        model_enabled=True, enabled=True, forced=False, tariff_enabled=False,
        tariff_start=time(23), tariff_end=time(7), tariff_days={6, 0, 1, 2, 3},
        params={"export_target": 9300.0}, setting=ids.get)
    level = SimpleNamespace(state="40", attributes={"unit_of_measurement": "%"}, last_reported=NOW)
    reserve = SimpleNamespace(state="20", attributes={"unit_of_measurement": "%"})
    hass = SimpleNamespace(
        states={"sensor.level": level, "number.backup": reserve},
        config=SimpleNamespace(time_zone=str(TZ)), async_create_task=asyncio.create_task,
        async_add_executor_job=AsyncMock(side_effect=lambda fn, *args: fn(*args)), data={})
    profiles = {}
    for n in range(4):
        day = NOW.date() + timedelta(days=n)
        profiles[day.isoformat()] = forecast(day, lambda h: 16000 if 8 <= h < 15 else 0)
    co = SimpleNamespace(
        hass=hass, config={"balance": {}}, entry=SimpleNamespace(entry_id="station"),
        tz=TZ, data={"power_profiles_by_date": profiles, "weather_updated_at": NOW.isoformat()},
        weather_error=None, async_add_listener=Mock(return_value=Mock()))
    hass.data.update(solar_yield_forecast={"station": co}, sungrow_grid_pid={"sem": manager})
    planner = DailyPlanner(co)
    with patch("solar_yield_forecast.planner.datetime", wraps=datetime) as clock:
        clock.now.return_value = NOW
        yield SimpleNamespace(co=co, manager=manager, level=level, reserve=reserve, clock=clock,
                              planner=planner, points=profiles[NOW.date().isoformat()])
    planner.stop()


def test_autonomous_plan_separate_from_advisor_and_fast_reads(site):
    async def run():
        p = site.planner
        p.start()
        assert p.control_reason == "pending" and p.sem_plan(site.manager) is None
        await asyncio.gather(p._task, p._sem_task)
        assert p.sem_manager() is site.manager
        assert p.control_reason == "active"
        offer = p.sem_plan(site.manager)
        assert offer["version"] == 1 and offer["source"] == "station"
        assert offer["date"] == "2026-12-31" and offer["issued_at"] == NOW.timestamp()
        assert offer["expires_at"] == NOW.timestamp() + 1800
        assert offer["reserve_pct"] == 20 and offer["soc_pct"] == 40
        assert type(offer["baseline_w"]) is int and offer["baseline_w"] == 9300
        assert type(offer["target_w"]) is int and offer["target_w"] in (9300, 0, 7500, 11200, 15000)
        assert (offer["target_w"] == 9300) == (offer["gain"] == 0)
        site.manager.model_status = "active"
        site.manager.model_target_w = offer["target_w"]
        site.manager.model_gain = offer["gain"]
        site.manager.model_expires_at = offer["expires_at"]
        site.manager.model_revision = offer["revision"]
        assert p.display_status(site.manager)["accepted"]
        site.manager.model_expires_at -= 1
        assert not p.display_status(site.manager)["accepted"]
        assert p.control_plan["control"] and "control" not in p.plan
        assert p.control_plan["days"][2]["date"] == "2027-01-02"
        for day in p.control_plan["days"]:
            assert not day["sell"] and not day["morning_slots"]
            assert day["morning_kwh"] == day["grid_kwh"] == 0 and not day["hold"]
        task = p._sem_task
        for _ in range(5):
            assert p.sem_plan(site.manager) == offer and p.sem_plan(object()) is None
            p.request_sem_plan()
            assert p._sem_task is task
        assert site.co.hass.async_add_executor_job.await_count == 2
        site.manager.model_enabled = False
        assert p.control_reason == "disabled" and p.control_plan is None
        p.request_sem_plan()
        site.manager.model_enabled = True
        assert p.sem_plan(site.manager) is None
        p.request_sem_plan()
        await p._sem_task
        assert p.sem_plan(site.manager)
        p.stop()
        assert p.sem_plan(site.manager) is None

    asyncio.run(run())


@pytest.mark.parametrize("change,reason", [
    (lambda s: setattr(s.manager, "enabled", False), "disabled"),
    (lambda s: setattr(s.manager, "forced", True), "disabled"),
    (lambda s: s.co.hass.data["solar_yield_forecast"].update(other=s.co), "binding"),
    (lambda s: s.co.hass.data["sungrow_grid_pid"].update(other=s.manager), "binding"),
    (lambda s: s.co.config["balance"].update(soc_sensor="sensor.alternate"), "binding"),
    (lambda s: s.co.config["balance"].update(reserve_sensor="number.other"), "binding"),
    (lambda s: setattr(s.level, "state", "NaN"), "battery"),
    (lambda s: setattr(s.level, "last_reported", NOW - timedelta(seconds=601)), "battery"),
    (lambda s: setattr(s.reserve, "state", "42"), "battery"),
    (lambda s: setattr(s.reserve, "state", "unavailable"), "battery"),
    (lambda s: setattr(s.co, "weather_error", "offline"), "weather"),
    (lambda s: setattr(s.co, "last_update_success", False), "weather"),
    (lambda s: s.co.data.update(weather_updated_at=(NOW - timedelta(minutes=30)).isoformat()), "weather"),
    (lambda s: s.points.pop(), "weather"),
    (lambda s: s.points[36].update(power_w=float("nan")), "weather"),
    (lambda s: s.points[36].update(power_w=99), "night"),
    (lambda s: setattr(s.manager, "tariff_end", time(8)), "tariff"),
    (lambda s: setattr(s.co.hass.config, "time_zone", "UTC"), "tariff"),
    (lambda s: s.manager.params.update(export_target=9301), "target"),
    (lambda s: s.manager.params.update(export_target=15100), "target"),
    (lambda s: s.manager.params.update(export_target=5000), "pending"),
    (lambda s: setattr(s.manager, "tariff_enabled", True), "pending"),
    (lambda s: setattr(s.reserve, "state", "25"), "pending"),
    (lambda s: setattr(s.level, "state", "45"), "pending"),
])
def test_existing_offer_rechecked_on_each_read(site, change, reason):
    async def run():
        p = site.planner
        p.request_sem_plan()
        await p._sem_task
        assert p.sem_plan(site.manager)
        change(site)
        assert p.sem_plan(site.manager) is None and p.control_plan is None
        assert p.control_reason == reason

    asyncio.run(run())

@pytest.mark.parametrize("age,expected", [(-1, "clock"), (1799, "fresh"), (1800, "age"), (11000, "age")])
def test_display_weather_gate(site, age, expected):
    site.co.data["weather_updated_at"] = (NOW - timedelta(seconds=age)).isoformat()
    assert site.planner.display_status(site.manager)["weather"] == expected
    assert site.planner.display_status(object()) is None
    if expected != "fresh":
        assert site.planner.control_reason == "weather"
    site.co.weather_error = "timeout"
    assert site.planner.display_status(site.manager)["weather"] == "error"


@pytest.mark.parametrize("minutes,failed,reason", [
    (59, False, "active"), (60, False, "weather"), (59, True, "cached"),
    (60, True, "cached"), (179, True, "cached"), (180, True, "weather"),
])
def test_verified_source_and_short_lease(site, minutes, failed, reason):
    async def run():
        p, co, m = site.planner, site.co, site.manager
        m.weather_contract = 2
        stamp = NOW - timedelta(minutes=minutes)
        co.data.update(weather_checked_at=stamp.isoformat(), weather_revision="a" * 64,
                       weather_status="stale" if failed else "fresh")
        if failed:
            co.weather_error = {"stage": "forecast_weather", "failed_at": NOW.isoformat()}
            co.last_update_success = False
        p.request_sem_plan()
        if p._sem_task:
            await p._sem_task
        assert p.control_reason == reason
        offer = p.sem_plan(m)
        if reason == "cached":
            assert offer["valid_until"] <= stamp.timestamp() + 10800
            assert offer["mode"] == "cached" and "target_w" not in offer
            assert not p.control_plan and not p.display_status(m)["accepted"]
            with patch.dict(site.points[60], power_w=None):
                assert p.sem_plan(m) is None
            with patch.dict(co.weather_error, stage="profile_training"):
                assert p.sem_plan(m) is None
        elif reason == "active":
            assert offer["version"] == 2 and offer["mode"] == "fresh"
            assert offer["expires_at"] == NOW.timestamp() + 60
            co.data.update(weather_checked_at=NOW.isoformat())
            assert p.sem_plan(m) is None
        else:
            assert offer is None
        m.weather_contract = 3
        assert p.sem_plan(m) is None
    asyncio.run(run())


def test_hourly_request_holds_only_an_accepted_unexpired_offer(site):
    async def run():
        p, co, m = site.planner, site.co, site.manager
        m.weather_contract, m.weather_hold_seconds = 2, 30
        checked = NOW - timedelta(seconds=3599)
        co.data.update(weather_checked_at=checked.isoformat(), weather_revision="a" * 64)
        p.request_sem_plan()
        await p._sem_task
        offer = p.sem_plan(m)
        assert offer["expires_at"] == checked.timestamp() + 3630
        m.model_status, m.model_revision = "active", offer["revision"]
        m.model_target_w, m.model_gain = offer["target_w"], offer["gain"]
        m.model_expires_at = offer["expires_at"]
        due = checked + timedelta(hours=1)
        site.clock.now.return_value = due
        assert p.sem_plan(m) is None
        co._forecast_request = (checked.isoformat(), due.timestamp())
        for elapsed in (0, 1, 29):
            site.clock.now.return_value = due + timedelta(seconds=elapsed)
            p.request_sem_plan()
            assert p.sem_plan(m) == dict(offer, mode="checking")
            assert p.display_status(m)["accepted"]
            assert p._sem_task.done()
        with patch.object(m, "model_revision", "0" * 32):
            assert p.sem_plan(m) is None
        with patch.dict(site.points[60], power_w=None):
            assert p.sem_plan(m) is None
        with patch.object(co, "_forecast_request", ("different", due.timestamp())):
            assert p.sem_plan(m) is None
        with patch.object(co, "weather_error", {"stage": "forecast_weather",
                                                "failed_at": due.isoformat()}), patch.dict(
                co.data, weather_status="stale"):
            assert p.sem_plan(m)["mode"] == "cached"
        site.clock.now.return_value = due + timedelta(seconds=30)
        assert p.sem_plan(m) is None
        assert co.data["weather_checked_at"] == checked.isoformat()

    asyncio.run(run())


def test_new_peer_never_infers_check_time_from_local_work(site):
    site.manager.weather_contract = 2
    site.co.data.update(local_calculated_at=NOW.isoformat(), weather_revision="a" * 64)
    assert site.planner.control_reason == "weather"
    site.co.data.update(weather_checked_at=(NOW + timedelta(seconds=1)).isoformat())
    assert site.planner.control_reason == "weather"
    site.co.data.update(weather_checked_at=NOW.isoformat())
    assert site.planner.control_reason == "pending"


def test_display_profile_gaps_do_not_trigger_refresh(site):
    site.points.pop()
    assert site.planner.display_status(site.manager)["weather"] == "profile"
    site.co.data["weather_updated_at"] = "bad"
    assert site.planner.display_status(site.manager)["weather"] == "missing"
    assert site.planner._sem_task is None

def test_equal_target_gain_and_expiry_are_not_an_acknowledgement(site):
    async def run():
        p, manager = site.planner, site.manager
        manager.params["export_target"] = 2000
        p.request_sem_plan()
        await p._sem_task
        snapshot, plan = p._control
        # A and B are both 2 kW holds with the same monetary result.
        day = dict(plan["days"][0], target_w=2000, baseline_w=2000, held=True)
        plan["days"][0] = day
        first = p.sem_plan(manager)
        manager.model_status = "active"
        manager.model_revision = first["revision"]
        manager.model_expires_at = first["expires_at"]
        manager.model_target_w, manager.model_gain = 2000, 0
        assert p.display_status(manager)["accepted"]
        trace = day["soc_trace"][:-1] + [[day["soc_trace"][-1][0], 49]]
        p._control = snapshot, dict(plan, revision="b"*32, days=[dict(day, soc_trace=trace)])
        assert not p.display_status(manager)["accepted"]
        manager.model_revision = "b"*32
        assert p.display_status(manager)["accepted"]
        manager.model_gain = 0.01
        assert not p.display_status(manager)["accepted"]

    asyncio.run(run())


def test_refresh_after_weather_or_soc_deviation_and_expiry_at_dusk(site):
    async def run():
        p = site.planner
        p.request_sem_plan()
        await p._sem_task
        task = p._sem_task
        now = NOW + timedelta(minutes=1)
        site.clock.now.return_value = now
        site.level.state = "43"
        p.request_sem_plan()
        assert p._sem_task is not task
        assert p.sem_plan(site.manager)  # Small drift does not suspend control.
        await p._sem_task
        assert p.sem_plan(site.manager)["soc_pct"] == 43
        site.points[37]["power_w"] = 0
        site.co.data["weather_updated_at"] = now.isoformat()
        p.check()
        await asyncio.gather(p._task, p._sem_task)
        assert p.sem_plan(site.manager)["expires_at"] == NOW.replace(minute=15).timestamp()
        site.clock.now.return_value = NOW.replace(minute=15)
        assert p.sem_plan(site.manager) is None and p.control_reason == "night"

    asyncio.run(run())


def test_job_failure_invalidates_old_offer_and_retries_are_bounded(site):
    async def run():
        p = site.planner
        p.request_sem_plan()
        await p._sem_task
        assert p.sem_plan(site.manager)
        site.manager.tariff_enabled = True
        site.co.hass.async_add_executor_job.side_effect = ValueError("missing data")
        p.request_sem_plan()
        await p._sem_task
        assert p.control_reason == "error" and p.sem_plan(site.manager) is None
        task = p._sem_task
        p.request_sem_plan()
        assert p._sem_task is task

    asyncio.run(run())


def test_sem_dispatch_keeps_absolute_export_watts_and_original_tariff_switch():
    rows = [(20, 5, 1, False, 720), (0, 3, 1, True, 1400)]
    opts = options(inverter=16, wear=.3)
    held = _dispatch(rows, opts, RATES, 20, 7, False, control=(9300, True))
    assert held["export_kwh"] == pytest.approx(9.3)
    assert held["energy"] == pytest.approx(25.7)
    assert held["import_kwh"] == 3 and held["grid_kwh"] == 0
    used = _dispatch(rows, opts, RATES, 20, 6, False, control=(9300, False))
    assert used["energy"] == pytest.approx(22.7) and used["import_kwh"] == 0


def test_real_baseline_threshold_and_reduced_target():
    # Existing SEM exports energy in the morning. With an expensive evening
    # the planner can instead keep the solar surplus to avoid imports.
    points = forecast(NOW.date(), lambda h: 6000 if 9 <= h < 11 else 0)
    profiles = {NOW.date().isoformat(): points}
    inputs = {"live_soc": 20}
    for threshold, target in ((5, 0), (5000, 9300)):
        opts = options(load=38, switch_threshold=threshold, rates={"2026-12-01": {"day": 2}})
        day = calculate(NOW, profiles, opts, inputs, sem=(9300, False))["days"][0]
        assert day["baseline_w"] == 9300 and day["target_w"] == target
        assert day["held"] == (target == 9300)
        assert day["soc_trace"][-1][1] == pytest.approx(day["end_pct"])
        assert day["delta"] > 1


def test_off_during_refresh_discards_inflight_result_and_on_uses_new_inputs(site):
    async def run():
        entered = asyncio.Event()

        async def slow_job(*args):
            entered.set()
            await asyncio.Event().wait()

        p = site.planner
        executor = site.co.hass.async_add_executor_job
        executor.side_effect = slow_job
        p.request_sem_plan()
        await entered.wait()
        old = p._sem_task
        site.manager.model_enabled = False
        p.request_sem_plan()
        executor.side_effect = lambda fn, *args: fn(*args)
        site.manager.model_enabled = True
        site.level.state = "51"
        p.request_sem_plan()
        await p._sem_task
        assert old.cancelled()
        assert p.sem_plan(site.manager)["soc_pct"] == 51

    asyncio.run(run())


def test_unverified_future_schedule_ends_horizon_and_missing_timestamp_fails_closed(site):
    async def run():
        p = site.planner
        site.co.config["balance"]["schedules"] = {"2027-01-01": {"start": 22}}
        p.request_sem_plan()
        await p._sem_task
        assert [d["date"] for d in p.control_plan["days"]] == ["2026-12-31"]
        site.points[66].pop("time")
        site.co.data["weather_updated_at"] = (NOW - timedelta(seconds=1)).isoformat()
        p.request_sem_plan()
        await p._sem_task
        assert p.sem_plan(site.manager) is None and p.control_reason == "weather"

    asyncio.run(run())


def test_weather_outage_does_not_revive_an_old_offer(site):
    async def run():
        p = site.planner
        p.request_sem_plan()
        await p._sem_task
        assert p.sem_plan(site.manager)
        site.co.weather_error = {"message": "offline"}
        p.check()
        assert p.control_reason == "weather" and p.sem_plan(site.manager) is None
        site.co.weather_error = None
        site.co.data["weather_status"] = "stale"
        assert p.control_reason == "weather"
        now = NOW + timedelta(minutes=11)
        site.clock.now.return_value = now
        site.co.data.update(weather_updated_at=now.isoformat(), weather_status="fresh")
        p.request_sem_plan()
        assert p.control_reason == "battery"  # No fresh SOC yet.
        site.level.last_reported = now
        site.level.state = "47"
        assert p.control_reason == "pending" and p.sem_plan(site.manager) is None
        p.request_sem_plan()
        await p._sem_task
        assert p.sem_plan(site.manager)["issued_at"] == now.timestamp()
        assert p.sem_plan(site.manager)["soc_pct"] == 47

    asyncio.run(run())
