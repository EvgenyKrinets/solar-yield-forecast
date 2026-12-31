"""Run the actual coordinator callbacks against a clock, HA event stubs and fake HTTP."""
import asyncio
from datetime import datetime, timedelta, timezone
import importlib.util
import sys
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock

import pytest
from aiohttp import ClientResponseError

from test_model import BASE
from solar_yield_forecast.weather_source import next_check


class Coordinator:
    def __init__(self, hass, logger, name, update_interval):
        self.hass = hass
        self.update_interval = update_interval
        self.data = None
        self.async_update_listeners = Mock()
        self.last_update_success = True

    def async_set_updated_data(self, data):
        raise AssertionError("A local meter event resets HA's network timer")


class Request:
    def __init__(self, feed, headers):
        self.feed = feed
        self.status = feed.status
        self.headers = feed.headers
        feed.requests.append(headers)

    async def __aenter__(self):
        if self.feed.block:
            await self.feed.block.wait()
        if self.status == 0:
            raise asyncio.TimeoutError
        return self

    async def __aexit__(self, *args):
        pass

    def raise_for_status(self):
        if self.status >= 400:
            raise ClientResponseError(NS(real_url="mock"), (), status=self.status, headers=self.headers)

    async def json(self, **kwargs):
        start = int(self.feed.start.timestamp())
        payload = {"generationtime_ms": len(self.feed.requests)}
        for key, step in (("hourly", 3600), ("minutely_15", 900)):
            times = list(range(start, start + (3600 if self.feed.partial else 4 * 86400), step))
            payload[key] = {"time": times, "cloud_cover": [self.feed.cloud] * len(times),
                            "global_tilted_irradiance": [
                                (800 - self.feed.cloud * 6) if 6 <= (t // 3600) % 24 < 18 else 0
                                for t in times]}
        return payload


@pytest.fixture
def source(monkeypatch):
    start = datetime(2026, 8, 10, tzinfo=timezone.utc)
    feed = NS(now=start + timedelta(hours=9), start=start, status=200, requests=[],
              partial=False, cloud=20, headers={}, block=None)
    cancel = Mock()
    modules = {
        "const": NS(CONF_LATITUDE="latitude", CONF_LONGITUDE="longitude"),
        "helpers.aiohttp_client": NS(async_get_clientsession=lambda hass: hass.session),
        "helpers.event": NS(async_track_state_change_event=Mock(return_value=Mock()),
                            async_track_time_interval=Mock(return_value=cancel)),
        "helpers.storage": NS(Store=Mock()),
        "helpers.update_coordinator": NS(DataUpdateCoordinator=Coordinator, UpdateFailed=RuntimeError),
        "core": NS(callback=lambda fn: fn), "exceptions": NS(HomeAssistantError=RuntimeError),
    }
    for name, module in modules.items():
        monkeypatch.setitem(sys.modules, "homeassistant." + name, module)
    spec = importlib.util.spec_from_file_location("solar_yield_forecast.weather_test", BASE / "coordinator.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return feed.now.astimezone(tz)

    module.datetime = Clock
    hass = NS(config=NS(time_zone="UTC", components=set()), states={},
              async_create_task=asyncio.create_task,
              async_add_executor_job=AsyncMock(side_effect=lambda fn, *args: fn(*args)),
              session=NS(get=lambda url, **kw: Request(feed, kw["headers"])))
    entry = NS(entry_id="fixture", data={"latitude": 35, "longitude": 15}, options={}, title="Mock")

    def create():
        co = module.SolarYieldCoordinator(hass, entry)
        co.groups = co.groups[:1]
        co.tariff_samples = co.import_archive = Mock()
        co._maybe_refresh_ensemble = co._maybe_refresh_archive = AsyncMock()
        co._learn_shape = AsyncMock()
        return co

    return create(), feed, create, cancel


async def refresh(co):
    try:
        co.data = await co._async_update_data()
        co.last_update_success = True
    except RuntimeError:
        co.last_update_success = False
        raise


def test_request_evidence_is_transient_and_bound_to_last_success(source):
    co, feed, _, _ = source

    async def run():
        await refresh(co)
        checked = co.weather_updated_at
        feed.now += timedelta(hours=1)
        feed.status, feed.block = 0, asyncio.Event()
        task = asyncio.create_task(refresh(co))
        while len(feed.requests) < 2 and not task.done():
            await asyncio.sleep(0)
        assert co._forecast_request == (checked, feed.now.timestamp())
        assert co.weather_updated_at == checked
        feed.block.set()
        with pytest.raises(RuntimeError):
            await task
        assert co._forecast_request is None and co.weather_updated_at == checked
        assert co.weather_error["stage"] == "forecast_weather"
    asyncio.run(run())


def test_continuous_energy_power_clouds_and_single_flight(source):
    co, feed, _, _ = source

    async def run():
        co.async_start_tracking()
        await asyncio.gather(*(refresh(co) for _ in range(12)))
        assert len(feed.requests) == 1
        revisions = {co.weather_revision}
        due = feed.now + co.update_interval
        for i in range(1, 211):
            feed.now += timedelta(minutes=1)
            state = NS(state=str(i / 10), last_updated=feed.now, attributes={"unit_of_measurement": "kW"})
            co._energy_changed(NS(data={"new_state": state}))
            co._power_changed(NS(data={"new_state": state}))
            if feed.now >= due:
                feed.cloud += 10
                await refresh(co)
                revisions.add(co.weather_revision)
                due = feed.now + co.update_interval
        assert len(feed.requests) == len(revisions) == 4
        assert len(co.live_comparisons) > 30 and co.async_update_listeners.call_count >= 210
        assert co.data["local_calculated_at"] == feed.now.isoformat()
        assert co.data["weather_checked_at"] == (feed.now - timedelta(minutes=30)).isoformat()
    asyncio.run(run())


def test_clock_separation_304_rollover_and_full_comparison(source):
    co, feed, _, _ = source

    async def run():
        feed.headers = {"ETag": '"a"'}
        await refresh(co)
        rows, original = co.forecast_rows, co.weather_updated_at
        feed.now += timedelta(hours=1)
        feed.status = 304
        await refresh(co)
        assert feed.requests[-1] == {"If-None-Match": '"a"'}
        assert co.weather_changed_at == co.weather_received_at == original
        assert co.weather_updated_at == feed.now.isoformat() and co.forecast_rows is rows
        feed.now += timedelta(hours=5)
        feed.status = 200
        await refresh(co)
        assert not feed.requests[-1] and co.weather_received_at == feed.now.isoformat()
        assert co.weather_changed_at == original and co.forecast_rows is rows
        feed.now = feed.start + timedelta(hours=23)
        await refresh(co)
        feed.now += timedelta(hours=1)
        await refresh(co)
        assert not feed.requests[-1]
    asyncio.run(run())


def test_backoff_timeout_partial_recovery_and_evening(source):
    co, feed, _, _ = source

    async def run():
        feed.now = feed.start + timedelta(hours=19, minutes=42)
        await refresh(co)
        original, rows = co.weather_updated_at, co.forecast_rows
        assert co.update_interval == timedelta(minutes=18)
        for status, delay in [(0, 300), (429, 780), (200, 1200)]:
            feed.now += co.update_interval
            feed.partial = status == 200
            feed.status = status
            feed.headers = {"Retry-After": "780"} if status == 429 else {}
            with pytest.raises(RuntimeError):
                await refresh(co)
            assert co.update_interval.total_seconds() == delay
            count = len(feed.requests)
            with pytest.raises(RuntimeError):
                await refresh(co)
            co._local_update()
            assert len(feed.requests) == count and co.weather_updated_at == original
            assert not co.last_update_success and co.data["weather_status"] == "stale"
            assert co.forecast_rows is rows and "2026-08-11" not in co.forecast_ledger
        feed.partial = False
        feed.now += co.update_interval
        await refresh(co)
        snap = co.forecast_ledger["2026-08-11"]["day_ahead"]
        assert snap["weather_updated_at"] == feed.now.isoformat()
        assert not co.weather_error and co.update_interval.total_seconds() == 3600
        feed.now += co.update_interval
        await refresh(co)
        assert co.forecast_ledger["2026-08-11"]["day_ahead"] is snap
        assert next_check(feed.now, co.tz, {}, 8, {}, feed.now) == feed.now + timedelta(hours=1)
    asyncio.run(run())


def test_stop_during_request_and_new_instance(source):
    co, feed, create, cancel = source

    async def run():
        co.async_start_tracking()
        feed.block = asyncio.Event()
        task = asyncio.create_task(refresh(co))
        while not feed.requests:
            await asyncio.sleep(0)
        co.async_stop_tracking()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert co._weather_task.cancelled() and co.weather_updated_at is None
        cancel.assert_called_once()
        co._local_update()
        co.async_update_listeners.assert_not_called()
        feed.block = None
        new = create()
        assert not new._responses and not new.forecast_rows
        await refresh(new)
        assert new.weather_updated_at and len(feed.requests) == 2
    asyncio.run(run())
