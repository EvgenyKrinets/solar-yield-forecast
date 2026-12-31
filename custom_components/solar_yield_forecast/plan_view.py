"""Compact, admin-only Solar recommendations and independent SEM acknowledgements.

All energy shown for a civil day starts at the calculation time. Only the
supplier's discount window can extend past midnight. No services, storage,
Recorder queries, control requests or on-demand optimizer runs.
"""
from __future__ import annotations

from datetime import datetime, time, timedelta
from math import isfinite


def _numeric(value):
    return type(value) in (float, int) and isfinite(value)


def _local(stamp, tz):
    if _numeric(stamp):
        return datetime.fromtimestamp(stamp, tz).isoformat()
    return None


def _windows(now, rows, flows):
    """Merge adjacent real slots, with local offsets preserved across clock jumps."""
    grouped = {}
    stamp = now.timestamp()

    def append(kind, end, amount=None):
        items = grouped.setdefault(kind, [])
        if items and items[-1][1] == stamp:
            items[-1][1] = end
            if amount is not None:
                items[-1][2] += amount
        else:
            items.append([stamp, end, amount])

    for row, energy in zip(rows[0], flows, strict=True):
        end = round(stamp + row[2]*3600)
        for kind, kwh in zip(("pv", "charge", "discharge", "export"), energy, strict=True):
            if kwh > 1e-9:
                append(kind, end, kwh)
        if row[3]:
            append("discount", end)
        stamp = end
    # Only extend an already open tariff period across midnight. Never add
    # tomorrow's battery actions to today's energy budget.
    if len(rows) > 1 and rows[0][-1][3]:
        for row in rows[1]:
            if not row[3]:
                break
            end = round(stamp + row[2]*3600)
            append("discount", end)
            stamp = end
    spans = []
    omitted = {}
    for kind, periods in grouped.items():
        if len(periods)>3:
            omitted[kind] = len(periods)-3
        for start, end, amount in periods[:3]:
            window = dict(kind=kind, start=_local(start, now.tzinfo), end=_local(end, now.tzinfo))
            if amount is not None:
                window["kwh"] = round(amount, 6)
            spans.append((start, window))
    return [window for _, window in sorted(spans, key=lambda x:x[0])], omitted


def recommendation(now, plan, day, rows):
    """Snapshot only the chosen trajectory. Leave the independent SEM offer untouched."""
    model = plan.get("adaptive", {})
    selection = model.get("selection", "fixed")
    flows = day["_flows"]
    spans, omitted = _windows(now, rows, flows)
    goal = day.get("goal", {})
    # The horizon-level goal may refer to tomorrow, or to a different P75
    # sensitivity run. Use only today's actual winner and label its prediction.
    sunset = goal.get("predicted_sunset_pct")
    return dict(
        revision=plan["dispatch_id"], at=plan["at"], date=day["date"],
        strategy=selection, mode=day["s"] if not model else None,
        reason=("fixed" if not model else "baseline" if selection=="base" else "gain"),
        gain=model.get("gain"), threshold=model.get("threshold"),
        horizon=len(plan["days"]), source=plan["load_source"],
        soc_pct=day["start_pct"] if plan["source"]=="sensor" else None,
        reserve_pct=plan["reserve_pct"], reserve_source=plan["reserve_source"],
        floor_pct=plan["floor"], target_w=day["target_w"], base_w=model.get("base_w"),
        hold=day["hold"], end_pct=day["end_pct"], predicted_sunset_pct=sunset,
        sunset_pct=goal.get("sunset_pct") if sunset is not None else None,
        charge_kwh=sum(x[1] for x in flows), discharge_kwh=sum(x[2] for x in flows),
        pv_kwh=day["pv"], export_kwh=day["export_kwh"], import_kwh=day["import_kwh"],
        grid_kwh=day["grid_kwh"], morning_kwh=day["morning_kwh"],
        windows=spans, windows_more=omitted,
    )


def _fresh_until(planner, now, options):
    """Classify the calculation, independent of SEM or an ON/OFF toggle."""
    co, card, plan = planner.coordinator, planner._recommendation, planner.plan
    data = co.data or {}
    if (planner._stopped or not card or not plan or card["revision"] != plan.get("dispatch_id")
            or card["date"] != now.date().isoformat() or plan.get("dispatch_options") != options
            or co.weather_error or not getattr(co,"last_update_success",True)
            or data.get("weather_status","fresh") != "fresh" or not data.get("weather_revision")
            or data["weather_revision"] != plan.get("weather_revision")):
        return None
    at = datetime.fromisoformat(card["at"])
    checked = datetime.fromisoformat(data["weather_checked_at"])
    if not at.tzinfo or not checked.tzinfo or max(at.timestamp(), checked.timestamp()) > now.timestamp():
        return None
    stop = datetime.combine(now.date()+timedelta(days=1), time.min, now.tzinfo)
    until = min(at.timestamp()+1200, checked.timestamp()+3600, stop.timestamp())
    return _local(until, now.tzinfo) if until > now.timestamp() else None


def _revision(value):
    return (value if isinstance(value, str) and len(value)==32
            and all(c in "0123456789abcdef" for c in value) else None)


def _confirmed_until(owner, kind, until, now, night=False):
    """Modern SEM reports accepted outputs separately from effective switch defaults."""
    if owner and kind == "day":
        expires = owner.get("expires")
        if (owner.get("schema") != 1 or owner.get("paired") is not True
                or owner.get("owner") != "solar" or owner.get("policy") != "verified"
                or owner.get("grid") is not True or owner.get("morning") is not False
                or not _numeric(expires) or expires <= now):
            return None
        until = min(until, expires)
    if "outputs" not in owner:
        return until
    outputs, expires = owner["outputs"], owner.get("outputs_until")
    if (not isinstance(outputs, dict) or not _numeric(expires) or expires <= now
            or outputs.get("grid") is not (kind == "day")
            or outputs.get("morning") is not (kind == "morning")
            or outputs.get("night") is not night):
        return None
    return min(until, expires)


def _execution(planner, manager, policy, now):
    """Keep the last SEM claim distinct from the latest Solar offer.

    A matching load, price or power is not acknowledgement. The separate night
    lease is not a daytime export offer. Neither proves a physical command.
    """
    if manager is None:
        return None
    if getattr(manager,"model_enabled",None) is False:
        return dict(status="manual", reason="off")
    if getattr(manager,"model_enabled",None) is not True:
        return None
    stamp, tz = now.timestamp(), now.tzinfo
    status = getattr(manager,"model_status",None)
    reason = getattr(manager,"model_reason",None) or "waiting"
    owner = manager.owner_display() if callable(getattr(manager, "owner_display", None)) else {}
    if (owner.get("schema")==1 and owner.get("paired") is True and owner.get("owner")=="solar" and policy
            and _revision(policy.get("revision")) and _revision(owner.get("revision"))
            and policy["issued"]<=stamp<policy["expires"] and stamp<owner["expires"]
            and not policy.get("checking") and not policy["export"] and owner.get("grid") is False):
        same = owner["revision"]==policy["revision"] and owner["expires"]==policy["expires"]
        if (status=="paused" and reason=="night" and owner.get("morning") is False
                and owner.get("night_verified") is True and owner.get("policy")=="verified"
                and policy.get("night_only") is True and type(owner.get("night")) is bool
                and owner.get("night_until")==owner["expires"]):
            end = _confirmed_until(owner, "night", owner["expires"], stamp, owner["night"])
            if (end and same and owner["night"] is policy["night"]
                    and owner.get("night_window")==policy["window"]):
                return dict(status="accepted", kind="night", reason="verified", night=policy["night"],
                            revision=policy["revision"], night_window=policy["window"],
                            at=_local(policy["issued"],tz),
                            until=_local(end,tz))
            if end and owner["revision"]!=policy["revision"]:
                return dict(status="pending", kind="night", reason="pending", night=owner["night"],
                            revision=owner["revision"], night_window=owner.get("night_window"),
                            until=_local(end,tz), offer_revision=policy["revision"])
        sale = policy.get("morning")
        if (same and sale and owner.get("policy")=="morning" and owner.get("morning") is True
                and owner.get("confirmed") is True and owner.get("night") is False
                and sale["start"] <= stamp < sale["end"] <= policy["expires"]):
            end = _confirmed_until(owner, "morning", sale["end"], stamp)
            if end:
                return dict(status="accepted", kind="morning", reason="verified",
                            revision=policy["revision"], at=_local(policy["issued"],tz),
                            start=_local(sale["start"],tz), until=_local(end,tz),
                            power_w=sale["watts"], stop_pct=sale["stop_pct"], energy_dc=sale["energy_dc"])
    result = dict(status="pending" if status=="waiting" or reason in ("pending","waiting") else "paused",
                  reason=reason)
    offer = planner.sem_plan(manager)
    if offer and _revision(offer.get("revision")) and offer["issued_at"]<=stamp<offer["expires_at"]:
        result.update(offer_revision=offer["revision"],offer_target_w=offer["target_w"])
    if status=="active":
        result.update(status="pending",reason="pending")
        revision = _revision(getattr(manager,"model_revision",None))
        until = getattr(manager,"model_expires_at",None)
        target = getattr(manager,"model_target_w",None)
        if (revision and _numeric(until) and stamp<until and _numeric(target) and target>=0
                and "offer_revision" in result):
            result.update(kind="day",revision=revision,until=_local(until,tz),target_w=target)
            end = _confirmed_until(owner, "day", until, stamp)
            if (end and revision == offer["revision"]
                    and (planner.display_status(manager) or {}).get("accepted")):
                result.update(status="accepted",reason="active",
                              at=_local(offer["issued_at"],tz),until=_local(end,tz))
    return result


def current_plan(planner, manager, options, proposal, now):
    """Read only an already paired manager. Suppress unsupported or incomplete evidence."""
    try:
        until = _fresh_until(planner, now, options)
    except (AttributeError, TypeError, ValueError, OverflowError, OSError, KeyError):
        until = None
    try:
        sem = _execution(planner, manager, proposal, now)
    except (AttributeError, TypeError, ValueError, OverflowError, OSError, KeyError, IndexError):
        sem = None
    return dict(version=1, timezone=str(now.tzinfo), valid_until=until,
                fresh=bool(until), current=planner._recommendation, previous=planner._previous, sem=sem)
