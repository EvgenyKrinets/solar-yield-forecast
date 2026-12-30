"""Exercise the real HA options flow, Store and Recorder adapter."""
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from pytest_homeassistant_custom_component.common import MockConfigEntry


async def test_legacy_options_and_time_selector(hass, enable_custom_integrations):
    entry = MockConfigEntry(domain="solar_yield_forecast", title="Roof",
                            data={"time_zone":"Asia/Jerusalem"},
                            options={"balance":{"rates":{"2020-01-01":{"start":22,"end":8,"day":.62}}}})
    entry.add_to_hass(hass)
    flow = hass.config_entries.options
    result = await flow.async_init(entry.entry_id)
    # Let HA finish starting HTTP and register its delayed save before teardown.
    await hass.async_block_till_done()
    result = await flow.async_configure(result["flow_id"], {"next_step_id":"rates"})
    schema = result["data_schema"]
    suggested = next(k.description["suggested_value"] for k in schema.schema
                     if str(k) == "schedule_effective")
    from homeassistant.util import dt as dt_util
    from zoneinfo import ZoneInfo
    assert suggested == dt_util.now(ZoneInfo("Asia/Jerusalem")).date().isoformat()
    values = schema({})
    assert values["start"] == "22:00:00" and values["end"] == "08:00:00"
    assert "copy_sem" not in values
    values.update(start="23:17:00",end="07:43:00",schedule_only=True,
                  schedule_effective="2027-01-14",effective="2027-01-01")
    result = await flow.async_configure(result["flow_id"],values)
    assert result["step_id"] == "init"
    b = entry.options["balance"]
    assert b["tariff_schema"] == 2
    assert b["rates"] == {"2020-01-01":{"start":22,"end":8,"day":.62}}
    assert b["schedules"]["2027-01-14"]["start_minute"] == 17
    assert b["schedules"]["2027-01-14"]["end_minute"] == 43


async def test_archive_reloads_and_isolates_sensor(hass, enable_custom_integrations):
    from custom_components.solar_yield_forecast.import_archive import ImportArchive
    owner = SimpleNamespace(hass=hass,entry=SimpleNamespace(entry_id="archive"),
                            config={"balance":{"grid_import":"sensor.meter"}})
    archive = ImportArchive(owner)
    t = str(int(datetime.now(timezone.utc).timestamp())//3600*3600-7200)
    recorder = SimpleNamespace(async_add_executor_job=AsyncMock(return_value={t:[.1]*12}))
    with patch("homeassistant.components.recorder.get_instance",return_value=recorder):
        archive.start()
        await archive.task
        archive.stop()
        assert archive.hours[t] == [.1]*12
        restored = ImportArchive(owner)
        recorder.async_add_executor_job.return_value={}
        restored.start()
        await restored.task
        assert restored.hours[t] == [.1]*12
        owner.config["balance"]["grid_import"]="sensor.meter2"
        await restored.refresh()
        assert restored.hours == {}
        restored.stop()


async def test_copy_sem_does_not_change_prices_or_control(hass, enable_custom_integrations):
    snap = dict(schema=1, start="23:17:00", end="07:43:00", iso_weekdays=[4,7],
                time_zone="Asia/Jerusalem", control_enabled=False)
    hass.data["sungrow_grid_pid"]={"sem":SimpleNamespace(tariff_snapshot=lambda:snap)}
    entry = MockConfigEntry(domain="solar_yield_forecast", title="Roof",
                            data={"time_zone":"Asia/Jerusalem"})
    entry.add_to_hass(hass)
    flow=hass.config_entries.options
    result=await flow.async_init(entry.entry_id)
    await hass.async_block_till_done()
    result=await flow.async_configure(result["flow_id"], {"next_step_id":"rates"})
    values=result["data_schema"]({"copy_sem":True,"schedule_only":True,"schedule_effective":"2027-01-21"})
    result=await flow.async_configure(result["flow_id"], values)
    assert result["step_id"]=="init"
    b=entry.options["balance"]
    assert b["rates"]=={}
    rule=b["schedules"]["2027-01-21"]
    assert rule["start_minute"]==17 and rule["end_minute"]==43
    assert [i for i in range(7) if rule[f"week{i}"]]==[0,4]
    assert not snap["control_enabled"]


async def test_boundary_store_lifecycle(hass, enable_custom_integrations):
    from zoneinfo import ZoneInfo
    from custom_components.solar_yield_forecast.tariff_samples import TariffSamples, RETENTION
    from custom_components.solar_yield_forecast import async_remove_entry

    owner = SimpleNamespace(hass=hass, entry=SimpleNamespace(entry_id="samples"),
                            tz=ZoneInfo("Asia/Jerusalem"),
                            config={"balance":{"grid_import":"sensor.meter",
                                    "rates":{"2026-12-01":{"start_minute":17}}}})
    samples = TariffSamples(owner)
    await samples.load(0)
    now = datetime(2026, 12, 31, 21, 17, tzinfo=timezone.utc)
    stamp = int(now.timestamp())
    samples.start()
    unsub = samples.unsubscribe
    samples.start()
    assert samples.unsubscribe is unsub
    try:
        reading = SimpleNamespace(state="1500", last_updated=now,
                                  attributes={"unit_of_measurement":"Wh"})
        with patch.object(type(hass.states), "get", return_value=reading):
            await samples.observe(now.replace(second=6))
            await samples.observe(now.replace(minute=18))
            assert samples.readings == {}
            await samples.observe(now)
        assert samples.readings == {"sensor.meter": {str(stamp):1.5}}
        await samples.flush()
    finally:
        samples.stop()
    assert samples.unsubscribe is None
    reloaded = TariffSamples(owner)
    await reloaded.load(stamp)
    assert reloaded.readings == samples.readings
    reloaded.prune(stamp + RETENTION + 1)
    assert not reloaded.readings.get("sensor.meter")
    await async_remove_entry(hass, owner.entry)
    assert await TariffSamples(owner).store.async_load() is None
