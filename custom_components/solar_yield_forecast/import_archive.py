"""Optional independent import detail. Never modify Recorder or the forecast store."""

from datetime import datetime, timedelta, timezone
import logging
from math import isfinite

from .tariff_samples import boundary_import

_LOGGER = logging.getLogger(__name__)


def changes(rows, step):
    sums = {}
    for row in rows:
        t = row["start"]
        stamp = int(t.timestamp() if isinstance(t, datetime) else t)
        value = row.get("sum")
        if value is not None and isfinite(value):
            sums[stamp] = value
    return {t: max(0, v - sums[t - step]) for t, v in sums.items()
            if t - step in sums and v >= sums[t - step] - 1e-8}


def complete_hours(rows):
    samples = changes(rows, 300)
    return {str(t): [samples[t + i] for i in range(0, 3600, 300)]
            for t in samples if t % 3600 == 0
            and all(t + i in samples for i in range(0, 3600, 300))}


def read_detail(hass, sensor, first, stop):
    from homeassistant.components.recorder.statistics import statistics_during_period
    rows = statistics_during_period(
        hass, first - timedelta(minutes=5), stop, {sensor}, "5minute",
        {"energy": "kWh"}, {"sum"},
    )
    return complete_hours(rows.get(sensor, []))


def allocate(stamp, kwh, minute, spans, detail):
    """Keep the 1.16 allocation API for callers without boundary readings."""
    cheap, quality, _ = allocation(stamp, kwh, minute, spans, detail, {})
    return cheap, quality


def allocation(stamp, kwh, minute, spans, detail, readings):
    """Use a complete, reconciled hour only. Never change the hourly total."""
    def overlap(start, length):
        return sum(max(0, min(start + length, b) - max(start, a)) for a, b in spans)

    count = overlap(minute, 60)
    if count in (0, 60) or not kwh:
        return (kwh if count else 0), "hour", 0
    parts = detail.get(str(stamp))
    valid = (isinstance(parts, list) and len(parts) == 12
            and all(type(x) in (int, float) and isfinite(x) and x >= 0 for x in parts)
            and abs(sum(parts) - kwh) <= max(1e-7, kwh * 1e-7))
    measured = boundary_import(stamp, kwh, minute, spans, readings, parts if valid else None)
    if measured is not None:
        return measured, "boundary", 0
    if valid:
        weights = [overlap(minute + i * 5, 5) for i in range(12)]
        cheap = sum(value * weight / 5 for value, weight in zip(parts, weights))
        estimated = sum(value for value, weight in zip(parts, weights) if 0 < weight < 5)
        return min(kwh, cheap), "estimated_5m" if estimated else "fine", min(kwh, estimated)
    return kwh * count / 60, "estimated_hour", kwh


class ImportArchive:
    """Keep two years of complete five-minute deltas separate from forecasts."""

    def __init__(self, coordinator):
        from homeassistant.helpers.storage import Store
        self.owner = coordinator
        self.store = Store(coordinator.hass, 1, "solar_yield_forecast_import_" + coordinator.entry.entry_id)
        self.sensor = None
        self.hours = {}
        self.busy = False
        self.unsub = None
        self.task = None

    def start(self):
        from homeassistant.helpers.event import async_track_time_interval
        if self.unsub is None:
            self.unsub = async_track_time_interval(self.owner.hass, self.refresh, timedelta(hours=6))
            self.task = self.owner.hass.async_create_task(self.refresh())

    def stop(self):
        if self.unsub is not None:
            self.unsub()
            self.unsub = None
        if self.task and not self.task.done():
            self.task.cancel()

    async def refresh(self, _now=None):
        sensor = self.owner.config.get("balance", {}).get("grid_import")
        if self.busy or not sensor:
            return
        self.busy = True
        try:
            from homeassistant.components.recorder import get_instance
            if self.sensor is None:
                saved = await self.store.async_load() or {}
                self.sensor = saved.get("sensor")
                self.hours = saved.get("hours", {})
            stop = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
            hass = self.owner.hass
            fresh = await get_instance(hass).async_add_executor_job(
                read_detail, hass, sensor, stop - timedelta(days=14), stop)
            if self.unsub is None or self.owner.config.get("balance", {}).get("grid_import") != sensor:
                return
            cutoff = (stop - timedelta(days=730)).timestamp()
            old = self.hours if self.sensor == sensor else {}
            hours = {t: v for t, v in {**old, **fresh}.items() if int(t) >= cutoff}
            if hours != self.hours or sensor != self.sensor:
                await self.store.async_save({"sensor": sensor, "hours": hours})
                self.sensor, self.hours = sensor, hours
        except Exception:
            _LOGGER.warning("Optional import detail unavailable, hourly totals retained", exc_info=True)
        finally:
            self.busy = False
