"""Read-only energy balance. No dependency on the forecast store or its schema."""

from datetime import datetime, timedelta, timezone
from math import isfinite

from .climate import climate_for
from .seasonal import seasonal_report

TARGETS = [
    1219.5,
    1300.5,
    1860,
    2448,
    2866.5,
    2914.5,
    3006,
    2799,
    2347.5,
    1780.5,
    1366.5,
    1141.5,
]
RATES = dict(
    night=0.53,
    day=0.64,
    price=0.48,
    bonus=0.06,
    fine=0.10,
    start=23,
    end=7,
    **{f"week{i}": i < 5 for i in range(7)},
)
MODEL = dict(
    cost=0,
    bat=0,
    eff=90,
    wear=0.06,
    cap=15,
    inverter=25,
    capacity=40,
    usable=36,
    limit=10,
    charge_kw=28,
    load=38,
    temp_loss=0,
    noon_load=0,
    fade=1,
    annual=0,
)
METERS = ("grid_export", "grid_import", "battery_in", "battery_out")


def settings(config):
    """Construct independent defaults even for entries created before 1.8."""
    return {
        **MODEL,
        **{f"target{i+1}": x for i, x in enumerate(TARGETS)},
        **config.get("balance", {}),
    }


def rates_at(options, day):
    history = options.get("rates", {})
    key = max((k for k in history if k <= day), default=None)
    return {**RATES, **history.get(key, {})}


def off_peak(local, rates):
    start, end = rates["start"], rates["end"]
    hour = local.hour
    # ISO weekday modulo 7 is Sunday=0. Keep each kWh on its actual
    # billing date, but select overnight eligibility by the starting day.
    weekday = local.isoweekday() % 7
    if start > end and hour < end:
        weekday = (weekday - 1) % 7
    inside = start <= hour < end if start <= end else hour >= start or hour < end
    return inside and rates[f"week{weekday}"]


def hourly_changes(rows):
    """Difference adjacent hourly sums only. Ignore unknown baselines and gaps."""
    sums = {}
    for row in rows:
        stamp = row["start"]
        stamp = int(stamp.timestamp() if isinstance(stamp, datetime) else stamp)
        value = row.get("sum")
        if value is not None and isfinite(value):
            sums[stamp] = value
    return {
        t: max(0, v - sums[t - 3600])
        for t, v in sums.items()
        if t - 3600 in sums and v >= sums[t - 3600] - 1e-8
    }


def aggregate(rows, options, tz, first, stop):
    keys = (*METERS, "pv_meter")
    changes = {key: hourly_changes(rows.get(options.get(key), [])) for key in keys}
    result = {}
    for stamp in range(int(first.timestamp()), int(stop.timestamp()), 3600):
        local = datetime.fromtimestamp(stamp, tz)
        day = local.date().isoformat()
        rec = result.setdefault(day, dict(hours=0, cheap=0, **dict.fromkeys(keys, 0)))
        rec["hours"] += 1
        # Preserve direction and tariff boundaries. DST hours stay in UTC order.
        if all(stamp in changes[k] for k in METERS):
            rec.setdefault("flows", []).append([
                local.hour, *(round(changes[k][stamp], 6) for k in keys
                              if k != "pv_meter"),
                changes["pv_meter"].get(stamp),
            ])
        for key, series in changes.items():
            if stamp not in series or rec[key] is None:
                rec[key] = None
            else:
                rec[key] += series[stamp]
        if rec["grid_import"] is None:
            rec["cheap"] = None
        elif off_peak(local, rates_at(options, day)):
            rec["cheap"] += changes["grid_import"][stamp]
    return result


async def report(coordinator, year):
    """Query at most one calendar year, outside coordinator refresh and startup."""
    options = settings(coordinator.config)
    tz = coordinator.tz
    now = datetime.now(tz)
    first = datetime(year, 1, 1, tzinfo=tz)
    stop = min(
        datetime(year + 1, 1, 1, tzinfo=tz),
        now.replace(minute=0, second=0, microsecond=0),
    )
    options["pv_meter"] = coordinator.config.get(
        "daily_sensor", "sensor.daily_pv_generation"
    )
    ids = {options[k] for k in METERS if options.get(k)}
    grid = {}
    status = "not_configured" if not ids else "ok"
    if options["pv_meter"]:
        ids.add(options["pv_meter"])
    if ids and first < stop and hasattr(coordinator, "hass"):
        try:
            from homeassistant.components.recorder import get_instance
            from homeassistant.components.recorder.statistics import (
                statistics_during_period,
            )

            def read():
                rows = statistics_during_period(
                    coordinator.hass,
                    first.astimezone(timezone.utc) - timedelta(hours=1),
                    stop.astimezone(timezone.utc),
                    ids,
                    "hour",
                    {"energy": "kWh"},
                    {"sum"},
                )
                return aggregate(rows, options, tz, first, stop)

            grid = await get_instance(coordinator.hass).async_add_executor_job(read)
        except Exception:
            import logging

            logging.getLogger(__name__).exception(
                "Energy balance statistics unavailable"
            )
            status = "unavailable"
    data = coordinator.data or {}
    prefix = str(year) + "-"
    pv = {k: v for k, v in coordinator.actuals.items() if k.startswith(prefix)}
    # Preserve recorded daily totals. Hourly statistics only fill missing past days
    # for resettable production counters with a complete series of sum changes.
    for day, values in grid.items():
        if day < now.date().isoformat() and values["pv_meter"] is not None:
            pv.setdefault(day, round(values["pv_meter"], 3))
    saved = {}
    for k, slots in coordinator.forecast_ledger.items():
        if k.startswith(prefix):
            snapshot = (
                slots.get("day_ahead")
                or slots.get("morning")
                or slots.get("late_start")
            )
            if snapshot:
                saved[k] = snapshot.get("kwh")
    return dict(
        year=year,
        today=now.date().isoformat(),
        climate=await climate_for(coordinator, now.date()),
        **seasonal_report(coordinator, year, now),
        profiles={
            day:[point["power_w"]/1000 for point in points]
            for day,points in data.get("power_profiles_by_date",{}).items()
            if day.startswith(prefix) and day>=now.date().isoformat()
            and not coordinator.weather_error and len(points)==96
        },
        day_offsets={
            (first+timedelta(days=i)).date().isoformat():
            (first+timedelta(days=i,hours=12)).utcoffset().total_seconds()/3600
            for i in range((datetime(year+1,1,1,tzinfo=tz)-first).days)
        },
        hour=now.hour,
        offset=[
            datetime(year, i, 15, 12, tzinfo=tz).utcoffset().total_seconds() / 3600
            for i in range(1, 13)
        ],
        latitude=coordinator.config["latitude"],
        longitude=coordinator.config["longitude"],
        groups=[
            [g["count"], g["tilt"], g["azimuth"], g["kwp"]] for g in coordinator.groups
        ],
        options=options,
        rates=[rates_at(options, f"{year}-{m:02}-01") for m in range(1, 13)],
        targets=[options[f"target{i}"] for i in range(1, 13)],
        grid=grid,
        pv=pv,
        saved=saved,
        status=status,
        forecast={
            r["date"]: r["kwh"]
            for r in data.get("daily", [])
            if r.get("source") in ("weather", "ensemble")
            and not coordinator.weather_error
        },
    )
