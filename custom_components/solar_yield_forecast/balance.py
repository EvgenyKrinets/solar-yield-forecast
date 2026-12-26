"""Read-only energy balance. No dependency on the forecast store or its schema."""

from datetime import datetime, timedelta, timezone
from .import_archive import allocation, changes, read_detail
from .tariff import RATES, calendar_for, compare_snapshot, day_windows, off_peak, rates_at, sem_schedule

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


def hourly_changes(rows):
    """Difference adjacent hourly sums only. Ignore unknown baselines and gaps."""
    return changes(rows, 3600)


def aggregate(rows, options, tz, first, stop, detail=None, readings=None):
    keys = (*METERS, "pv_meter")
    changes = {key: hourly_changes(rows.get(options.get(key), [])) for key in keys}
    result = {}
    detail = detail or {}
    spans = {}
    for stamp in range(int(first.timestamp()), int(stop.timestamp()), 3600):
        local = datetime.fromtimestamp(stamp, tz)
        day = local.date().isoformat()
        rec = result.setdefault(day, dict(hours=0, cheap=0, estimated_kwh=0, **dict.fromkeys(keys, 0)))
        rec["hours"] += 1
        # Preserve direction and tariff boundaries. DST hours stay in UTC order.
        if all(stamp in changes[k] for k in METERS):
            rec.setdefault("flows", []).append([
                local.hour, *(changes[k][stamp] if k == "grid_import" else round(changes[k][stamp], 6) for k in keys
                              if k != "pv_meter"),
                changes["pv_meter"].get(stamp),
            ])
        for key, series in changes.items():
            if stamp not in series or rec[key] is None:
                rec[key] = None
            else:
                rec[key] += series[stamp]
        if rec["grid_import"] is None:
            rec["cheap"] = rec["estimated_kwh"] = None
        else:
            if day not in spans:
                spans[day] = day_windows(options, local.date())
            cheap, quality, estimated = allocation(
                stamp, changes["grid_import"][stamp], local.hour * 60 + local.minute,
                spans[day], detail, readings,
            )
            rec["estimated_kwh"] += estimated
            rec["cheap"] += cheap
            if quality != "hour":
                rec[quality] = rec.get(quality, 0) + 1
            if rec["hours"] == len(rec.get("flows", ())):
                rec.setdefault("hourly_cheap", []).append(cheap)
    for rec in result.values():
        if rec["cheap"] is not None:
            rec["cheap"] = min(rec["cheap"], rec["grid_import"])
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

            sensor = options.get("grid_import")
            archive = getattr(coordinator, "import_archive", None)
            saved_detail = archive.hours if archive and archive.sensor == sensor else {}
            samples = getattr(coordinator, "tariff_samples", None)
            readings = dict(samples.readings.get(sensor, {})) if samples else {}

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
                detail = saved_detail
                if sensor and any(r.get("start_minute") or r.get("end_minute")
                                  for r in (*options.get("rates", {}).values(),
                                            *options.get("schedules", {}).values())):
                    try:
                        fresh = read_detail(coordinator.hass, sensor, first.astimezone(timezone.utc),
                                            stop.astimezone(timezone.utc))
                        detail = {**saved_detail, **fresh}
                    except Exception:
                        import logging
                        logging.getLogger(__name__).warning("Using archived or hourly imports", exc_info=True)
                return aggregate(rows, options, tz, first, stop, detail, readings)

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
    timeline = {}
    calendar, clocks = calendar_for(year, tz, options, timeline)
    midnight = datetime.combine(now.date(), datetime.min.time(), tz)
    completed = int((now.replace(minute=0, second=0, microsecond=0).timestamp()
                     - midnight.timestamp()) // 900)
    sem_status, sem = sem_schedule(getattr(coordinator, "hass", None), tz)
    return dict(
        year=year,
        tariff_windows=calendar,
        clocks=clocks,
        timeline=timeline,
        completed_quarters=completed,
        sem_check=compare_snapshot(sem_status, sem, options, now.date()),
        sem_schedule=sem,
        site_zone=str(tz),
        today=now.date().isoformat(),
        climate=await climate_for(coordinator, now.date()),
        **seasonal_report(coordinator, year, now),
        profiles={
            day:[point["power_w"]/1000 for point in points]
            for day,points in data.get("power_profiles_by_date",{}).items()
            if day.startswith(prefix) and day>=now.date().isoformat()
            and not coordinator.weather_error and len(points) == (len(clocks[day]) if day in clocks else 96)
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
