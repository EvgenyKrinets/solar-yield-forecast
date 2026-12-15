"""Site climate for the long horizon. No writes to the forecast archive."""
from __future__ import annotations

import asyncio
from datetime import date, timedelta
from math import isfinite
from statistics import mean
from time import monotonic

from .const import API_ARCHIVE


def summarize(payload, first_year, last_year):
    """Monthly daily irradiation, plus a high-irradiation sample for peak estimates."""
    daily = payload["daily"]
    months = [[] for _ in range(12)]
    seen = set()
    for stamp, radiation, temperature, wind in zip(
        daily["time"], daily["shortwave_radiation_sum"],
        daily["temperature_2m_max"], daily["wind_speed_10m_max"], strict=True
    ):
        day = date.fromisoformat(stamp)
        if stamp in seen or not first_year <= day.year <= last_year:
            continue
        if not all(isinstance(v, (float, int)) and isfinite(v)
                   for v in (radiation, temperature, wind)):
            continue
        if not (0 <= radiation <= 60 and -100 <= temperature <= 70 and wind >= 0):
            continue
        seen.add(stamp)
        months[day.month - 1].append((radiation / 3.6, temperature, wind))

    def average(rows):
        return [round(mean(column), 4) for column in zip(*rows)]

    if any(len(rows) < 120 for rows in months):
        raise ValueError("Incomplete five-year weather sample")
    return {
        "first": first_year, "last": last_year,
        "months": [
            {"normal": average(rows), "sunny": average(sorted(rows)[-max(1, len(rows)//10):])}
            for rows in months
        ],
    }


async def climate_for(site, today):
    """Load once per site and weather period. Fail independently of HA setup."""
    if not hasattr(site, "session"):
        return None
    last = (today - timedelta(days=10)).year - 1
    if not hasattr(site, "_climate_lock"):
        site._climate_lock = asyncio.Lock()
    async with site._climate_lock:
        cached = getattr(site, "_balance_climate", None)
        if cached and cached["last"] == last:
            return cached
        if monotonic() < getattr(site, "_climate_retry", 0):
            return cached
        site._climate_retry = monotonic() + 3600
        params = {
            "latitude": site.config["latitude"], "longitude": site.config["longitude"],
            "timezone": site.time_zone, "start_date": f"{last-4}-01-01",
            "end_date": f"{last}-12-31", "wind_speed_unit": "kmh",
            "daily": "shortwave_radiation_sum,temperature_2m_max,wind_speed_10m_max",
        }
        try:
            async with asyncio.timeout(10):
                async with site.session.get(API_ARCHIVE, params=params) as response:
                    response.raise_for_status()
                    payload = await response.json(content_type=None)
                site._balance_climate = await site.hass.async_add_executor_job(
                    summarize, payload, last-4, last
                )
                return site._balance_climate
        except Exception as exc:
            import logging
            logging.getLogger(__name__).debug("Climate archive unavailable: %s", exc)
            return cached
