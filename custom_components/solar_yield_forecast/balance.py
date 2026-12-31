"""Read-only energy balance. No dependency on the forecast store or its schema."""

from datetime import datetime, timedelta, timezone
from math import isfinite
from statistics import fmean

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
        "reserve_pct": 20,
        "reserve_sensor": None,
        "switch_threshold": 5,
        "solar_goal_pct": 90,
        "permitted_kw": 0,
        "soc_sensor": None,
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


def _meter_options(coordinator):
    options = settings(coordinator.config)
    options["pv_meter"] = coordinator.config.get(
        "daily_sensor", "sensor.daily_pv_generation"
    )
    return options


def _percent(raw):
    """Preserve 0% while rejecting missing, non-finite and out-of-range values."""
    if isinstance(raw, bool):
        return None
    try:
        value = float(raw)
    except (ValueError, TypeError, OverflowError):
        return None
    return value if isfinite(value) and 0 <= value <= 100 else None


def _read_percent(hass, entity_id, domains):
    states = getattr(hass, "states", None)
    if not isinstance(entity_id, str) or not entity_id.startswith(domains) or states is None:
        return None
    state = states.get(entity_id)
    if state is None or state.attributes.get("unit_of_measurement") != "%":
        return None
    return _percent(state.state)


def _sem_entity(managers, key):
    """Trust the binding of one loaded manager only, never infer an entity ID."""
    if not isinstance(managers, dict) or len(managers) != 1:
        return None
    try:
        entity_id = next(iter(managers.values())).setting(key)
    except (AttributeError, KeyError, RuntimeError, TypeError, ValueError):
        return None
    return entity_id if isinstance(entity_id, str) and entity_id else None


def _live_soc(coordinator, options):
    hass = getattr(coordinator, "hass", None)
    managers = getattr(hass, "data", {}).get("sungrow_grid_pid", {})
    soc = options.get("soc_sensor") or _sem_entity(managers, "soc_entity")
    return _read_percent(hass, soc, "sensor.")


def _reserve_binding(hass, options):
    """Explicit binding wins. A configured but offline SEM must fail closed."""
    if options.get("reserve_sensor"):
        return "entity", options["reserve_sensor"]
    managers = getattr(hass, "data", {}).get("sungrow_grid_pid", {})
    if managers:
        return "sem", _sem_entity(managers, "reserve_soc_entity")
    entries = getattr(getattr(hass, "config_entries", None), "async_entries", None)
    if entries and any(getattr(e, "source", None) != "ignore" for e in entries("sungrow_grid_pid")):
        return "unavailable", None

    # Use SEM's exact friendly-name rule only when there is no SEM binding.
    # Include unavailable matches in the count: a working namesake may be
    # a different inverter and must never silently take the missing one's place.
    states = getattr(hass, "states", None)
    if states is not None:
        matches = [
            state.entity_id
            for state in states.async_all()
            if state.entity_id.startswith(("number.", "sensor."))
            and str(state.attributes.get("friendly_name", "")).strip().casefold()
            == "Battery Reserved SoC for Backup".casefold()
        ]
        if len(matches) == 1:
            return "entity", matches[0]
        if matches:
            return "unavailable", None
    return "manual", None


def reserve_snapshot(coordinator, options):
    """Read only HA's in-memory state. No Recorder, device calls or writes."""
    hass = getattr(coordinator, "hass", None)
    try:
        source, entity = _reserve_binding(hass, options)
        if source == "manual":
            pct = _percent(options.get("reserve_pct", 20))
        else:
            pct = _read_percent(hass, entity, ("sensor.", "number.", "input_number."))
    except (AttributeError, KeyError, RuntimeError, TypeError, ValueError):
        return {"reserve_source": "unavailable", "reserve_entity": None, "reserve_pct": 100}
    # A configured reserve is a hard constraint. Never replace an unreadable
    # inverter limit with a possibly lower manual default or another device.
    return dict(
        reserve_source=source if pct is not None else "unavailable",
        reserve_entity=entity if isinstance(entity, str) and entity else None,
        reserve_pct=pct if pct is not None else 100,
    )


def _load_profile(grid, end, commissioned=None, *, high=False):
    """Estimate mean kW by wall hour over [end - 28 days, end).

    Every flow is a complete hour of counter differences (kWh). Missing PV
    cannot be inferred from the other counters. Give repeated DST hours one
    vote per date; don't assume the missing spring hour was a zero.
    """
    samples = [[] for _ in range(24)]
    days = 0
    for age in range(1, 29):
        day = (end - timedelta(days=age)).isoformat()
        if commissioned and day < commissioned:
            continue
        hours = {}
        for h, export, imported, charge, discharge, pv in grid.get(day, {}).get("flows", ()):
            if not all(isinstance(v, (int, float)) and isfinite(v) and v >= 0
                       for v in (export, imported, charge, discharge, pv)):
                continue
            load = pv + imported + discharge - export - charge
            if isfinite(load) and load >= -0.00001:
                hours.setdefault(h, []).append(max(0.0, load))
        if len(hours) < 18:
            continue
        days += 1
        for hour, values in hours.items():
            samples[hour].append(fmean(values))
    # Require a week's worth of good days and 3+ dates per reported hour.
    values = [round(fmean(row), 6) if len(row) >= 3 else None for row in samples]
    if days < 7 or sum(v is not None for v in values) < 18:
        return {"hours": [None] * 24, "days": days, "source": "fallback"}
    if high:
        # Nearest-rank upper quartile, never manufacture missing meter readings.
        values = [round(sorted(row)[(3*len(row)-1)//4], 6) if len(row)>=3 else None
                  for row in samples]
    return {"hours": values, "days": days, "source": "meters"}


def _month_export(grid, now):
    """Return kWh for every closed hour since local month start, or unknown."""
    cursor = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    stop = now.replace(minute=0, second=0, microsecond=0)
    total = 0.0
    while cursor < stop:
        end = min(cursor + timedelta(days=1), stop)
        expected = (end.timestamp() - cursor.timestamp()) / 3600
        day = grid.get(cursor.date().isoformat(), {})
        value = day.get("grid_export")
        if day.get("hours") != expected or value is None or not isfinite(value) or value < 0:
            return None
        total += value
        cursor = end
    return total


async def _read_grid(coordinator, options, first, stop, *, tariff_detail=True):
    """One bounded Recorder job, including one baseline before the interval."""
    tz = coordinator.tz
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
                if tariff_detail and sensor and any(r.get("start_minute") or r.get("end_minute")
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
    return grid, status


def hardware_snapshot(hass):
    """Read the standard linked meter pair only. Never infer a contractual cap."""
    result = {}
    try:
        peers = getattr(hass, "data", {}).get("sungrow_grid_pid", {})
        if len(peers) != 1:
            return result
        manager = next(iter(peers.values()))
        if manager.setting("export_entity") != "sensor.export_power":
            return result
        def watts(entity):
            state = hass.states.get(entity)
            if state.attributes.get("restored"):
                raise ValueError
            units = {"W": .001, "kW": 1}
            kw = float(state.state)*units[state.attributes["unit_of_measurement"]]
            if not isfinite(kw) or kw < 0:
                raise ValueError
            return kw
        enabled = hass.states.get("switch.export_power_limit")
        if enabled and enabled.state == "on" and not enabled.attributes.get("restored"):
            limit = watts("sensor.export_power_limit")
            if limit == watts("number.export_power_limit"):
                result["inverter_cap_kw"] = limit
        result["charge_cap_kw"] = watts(manager.setting("charge_entity"))
    except (AttributeError, KeyError, TypeError, ValueError, OverflowError):
        pass
    return result


def _inputs(coordinator, options, grid, now, end, year):
    return dict(
        load_profile=_load_profile(grid, end, options.get("commissioned")),
        load_high=_load_profile(grid, end, options.get("commissioned"), high=True)["hours"],
        hardware=hardware_snapshot(getattr(coordinator, "hass", None)),
        **reserve_snapshot(coordinator, options),
        live_soc=_live_soc(coordinator, options),
        live_at=now.isoformat(timespec="seconds"),
        export_mtd=_month_export(grid, now) if year == now.year and options.get("grid_export") else None,
    )


async def optimizer_inputs(coordinator, now):
    """Daily planner input without climate, annual reports or fine tariff reads."""
    now = now.astimezone(coordinator.tz)
    options = _meter_options(coordinator)
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    start = min(midnight.replace(day=1), midnight - timedelta(days=28))
    stop = now.replace(minute=0, second=0, microsecond=0)
    grid = {}
    if options.get("grid_export"):
        grid, _ = await _read_grid(coordinator, options, start, stop, tariff_detail=False)
    return _inputs(coordinator, options, grid, now, midnight.date(), now.year)


def _period(coordinator, options, grid, now, start, end):
    """Build a year or a December slice. Keep monthly arrays indexed from 0."""
    year = start.year
    tz = coordinator.tz
    data = coordinator.data or {}
    today = now.date().isoformat()
    prefix = f"{year}-12-" if start.month == 12 else f"{year}-"
    grid = {key: value for key, value in grid.items() if key.startswith(prefix)}
    pv = {k: v for k, v in coordinator.actuals.items() if k.startswith(prefix) and k <= today}
    for day, values in grid.items():
        if day < today and values["pv_meter"] is not None:
            pv.setdefault(day, round(values["pv_meter"], 3))
    timeline = {}
    calendar, clocks = calendar_for(year, tz, options, timeline)
    forecast = {
        r["date"]: r["kwh"]
        for r in data.get("daily", [])
        if r.get("source") in ("weather", "ensemble") and not coordinator.weather_error
    }
    if start.month == 12:
        # Never pass an adjacent year's readings or calendar into the bridge.
        calendar, clocks, timeline, forecast = (
            {k: v for k, v in source.items() if k.startswith(prefix)}
            for source in (calendar, clocks, timeline, forecast)
        )
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    completed = int((now.replace(minute=0, second=0, microsecond=0).timestamp()
                     - midnight.timestamp()) // 900)
    return dict(
        year=year,
        tariff_windows=calendar,
        clocks=clocks,
        timeline=timeline,
        completed_quarters=completed,
        today=today,
        profiles={
            day: [point["power_w"] / 1000 for point in points]
            for day, points in data.get("power_profiles_by_date", {}).items()
            if day.startswith(prefix) and day >= today and not coordinator.weather_error
            and len(points) == (len(clocks[day]) if day in clocks else 96)
        },
        day_offsets={
            (start + timedelta(days=i)).date().isoformat():
            (start + timedelta(days=i, hours=12)).utcoffset().total_seconds() / 3600
            for i in range((end - start).days)
        },
        hour=now.hour,
        offset=[
            datetime(year, i, 15, 12, tzinfo=tz).utcoffset().total_seconds() / 3600
            for i in range(1, 13)
        ],
        options=options,
        rates=[rates_at(options, f"{year}-{m:02}-01") for m in range(1, 13)],
        targets=[options[f"target{i}"] for i in range(1, 13)],
        grid=grid,
        pv=pv,
        forecast=forecast,
    )


async def report(coordinator, year):
    """One calendar year plus the preceding December to initialize January."""
    options = _meter_options(coordinator)
    tz = coordinator.tz
    now = datetime.now(tz)
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    first = datetime(year, 1, 1, tzinfo=tz)
    end = datetime(year + 1, 1, 1, tzinfo=tz)
    december = datetime(year - 1, 12, 1, tzinfo=tz)
    profile_end = min(midnight, end)
    # A future report can require 28 days of observations even before
    # December. Avoid reading intervening future months or a second year.
    stop = min(end, now.replace(minute=0, second=0, microsecond=0))
    start = min(december, profile_end - timedelta(days=28))
    grid, status = await _read_grid(coordinator, options, start, stop)

    inputs = _inputs(coordinator, options, grid, now, profile_end.date(), year)
    # Scope live constraints to this report and its December bridge.
    options = {**options, "reserve_pct": inputs["reserve_pct"]}

    def profile_at(month, *, high=False):
        if (month.year, month.month) >= (now.year, now.month):
            return inputs["load_high" if high else "load_profile"]
        # Never use readings from later in the year to fill a past month.
        profile = _load_profile(grid, month.date(), options.get("commissioned"), high=high)
        return profile["hours"] if high else profile

    previous = _period(coordinator, options, grid, now, december, first)
    previous["load_profile"] = profile_at(december)
    saved = {}
    for k, slots in coordinator.forecast_ledger.items():
        if k.startswith(f"{year}-"):
            snapshot = slots.get("day_ahead") or slots.get("morning") or slots.get("late_start")
            if snapshot:
                saved[k] = snapshot.get("kwh")
    sem_status, sem = sem_schedule(getattr(coordinator, "hass", None), tz)
    return dict(
        **_period(coordinator, options, grid, now, first, end),
        **inputs,
        previous_december=previous,
        load_profiles=[profile_at(first.replace(month=m)) for m in range(1, 13)],
        load_high_profiles=[profile_at(first.replace(month=m), high=True) for m in range(1, 13)],
        sem_check=compare_snapshot(sem_status, sem, options, now.date()),
        sem_schedule=sem,
        site_zone=str(tz),
        climate=await climate_for(coordinator, now.date()),
        **seasonal_report(coordinator, year, now),
        latitude=coordinator.config["latitude"],
        longitude=coordinator.config["longitude"],
        groups=[
            [g["count"], g["tilt"], g["azimuth"], g["kwp"]] for g in coordinator.groups
        ],
        saved=saved,
        status=status,
    )
