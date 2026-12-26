"""Sparse local meter readings for tariffs that split a Recorder hour."""

import asyncio
import logging
from datetime import datetime, timezone
from itertools import pairwise
from math import isfinite

from .tariff import day_windows

_LOGGER = logging.getLogger(__name__)
RETENTION = 730 * 86400


def edges(minute, spans):
    """Offsets of real tariff changes strictly inside this hour."""
    return sorted({v - minute for pair in spans for v in pair if minute < v < minute + 60})


def boundary_import(stamp, total, minute, spans, samples, parts=None):
    """Reconcile every subinterval with the authoritative hourly total."""
    inside = edges(minute, spans)
    if not samples or not inside:
        return None
    cuts = [0, *inside, 60]
    values = [samples.get(str(stamp + m * 60)) for m in cuts]
    if not all(type(x) in (int, float) and isfinite(x) and x >= 0 for x in values):
        return None
    deltas = [b - a for a, b in pairwise(values)]
    if min(deltas) < 0 or abs(sum(deltas) - total) > max(1e-7, total * 1e-7):
        return None
    if parts is not None:
        # Reject a stale boundary that contradicts the adjacent Recorder buckets.
        tolerance = max(1e-7, total * 1e-7)
        for offset, value in zip(inside, values[1:-1]):
            low = sum(parts[: offset // 5])
            high = sum(parts[: (offset + 4) // 5])
            if not low - tolerance <= value - values[0] <= high + tolerance:
                return None
    return min(
        total, sum(v for m, v in zip(cuts, deltas) if any(a <= minute + m < b for a, b in spans))
    )


def needed(local, options):
    """Sample both hour endpoints even when the local clock skips or repeats."""
    stamp = int(local.timestamp())
    starts = (stamp, stamp - 3600) if local.minute == 0 else (stamp - local.minute * 60,)
    for start in starts:
        hour = datetime.fromtimestamp(start, local.tzinfo)
        changes = edges(hour.hour * 60, day_windows(options, hour.date()))
        if changes and (not local.minute or local.minute in changes):
            return True
    return False


def meter_kwh(state, stamp):
    if state is None or state.attributes.get("restored"):
        return None
    reported = getattr(state, "last_reported", None) or getattr(state, "last_updated", None)
    if reported is None or not -5 <= stamp - reported.timestamp() <= 120:
        return None
    try:
        unit = state.attributes["unit_of_measurement"].lower()
        value = float(state.state) * {"wh": 0.001, "kwh": 1, "mwh": 1000}[unit]
    except (ValueError, TypeError, KeyError, AttributeError):
        return None
    return value if isfinite(value) and value >= 0 else None


def store_for(hass, entry_id):
    from homeassistant.helpers.storage import Store

    return Store(hass, 1, "solar_yield_forecast_boundaries_" + entry_id)


class TariffSamples:
    """Persist only readings at relevant boundaries, separate from forecast history."""

    def __init__(self, owner):
        self.owner = owner
        self.store = store_for(owner.hass, owner.entry.entry_id)
        self.readings = {}
        self.writing = asyncio.Lock()
        self.unsubscribe = None

    def prune(self, stamp):
        self.readings = {
            sensor: {t: v for t, v in rows.items() if int(t) >= stamp - RETENTION}
            for sensor, rows in self.readings.items()
        }

    async def load(self, stamp):
        try:
            self.readings = await self.store.async_load() or {}
            self.prune(stamp)
        except Exception:
            self.readings = {}
            _LOGGER.warning("Boundary readings unavailable, using Recorder", exc_info=True)

    def start(self):
        from homeassistant.helpers.event import async_track_utc_time_change

        if self.unsubscribe is None:

            async def tick(now):
                if (
                    self.unsubscribe is not None
                    and abs(datetime.now(timezone.utc).timestamp() - now.timestamp()) < 5
                ):
                    await self.observe(now)

            self.unsubscribe = async_track_utc_time_change(self.owner.hass, tick, second=0)

    def stop(self):
        if self.unsubscribe is not None:
            self.unsubscribe()
            self.unsubscribe = None

    async def flush(self):
        """Wait for an in-flight boundary write before reload or deletion."""
        async with self.writing:
            pass

    async def observe(self, now):
        options = self.owner.config.get("balance", {})
        sensor = options.get("grid_import")
        if not sensor or now.second >= 5:
            return
        when = now.replace(second=0, microsecond=0)
        local = when.astimezone(self.owner.tz)
        if not needed(local, options):
            return
        stamp = int(when.timestamp())
        value = meter_kwh(self.owner.hass.states.get(sensor), stamp)
        if value is None:
            return
        self.prune(stamp)
        self.readings.setdefault(sensor, {})[str(stamp)] = value
        async with self.writing:
            try:
                await self.store.async_save(self.readings)
            except Exception:
                _LOGGER.warning("Could not persist meter boundaries", exc_info=True)
