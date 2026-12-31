"""Independent, short-lived Forecast decisions. Never invokes a Home Assistant service."""
from datetime import datetime, timedelta
from math import isfinite
from .tariff import compare_sem, day_windows, minutes, rates_at


def compare_cost(import_price, export_price, efficiency, wear, *, spill=0.):
    """Cost per delivered AC kWh. Only otherwise lost PV has zero opportunity cost."""
    if (not all(type(v) in (int,float) and isfinite(v) and v >= 0 for v in
                (import_price,export_price,efficiency,wear,spill)) or not 0 < efficiency <= 1 or spill > 1):
        raise ValueError("Invalid night economics")
    missed = export_price * (1-spill) / efficiency
    return dict(purchase=import_price, missed=missed, wear=wear, battery=missed+wear,
                break_even=max(0.,(import_price-wear)*efficiency),
                difference=missed+wear-import_price, spill=spill,
                preserve=missed+wear >= import_price-1e-9)


def supplier_window(local, options):
    """An overnight window belongs to the starting local date even on a price change."""
    day = local.date()
    minute = local.hour*60 + local.minute
    if not any(a<=minute<b for a,b in day_windows(options,day)):
        return None
    rate = rates_at(options, day.isoformat())
    if minute < minutes(rate,"start"):
        day -= timedelta(days=1)
        rate = rates_at(options,day.isoformat())
    start = minutes(rate,"start")
    return f"{day.isoformat()}/{start:04d}/{minutes(rate,'end'):04d}"


def offer(planner, manager, now):
    """Freshness is independent of the daylight PID offer. Use the current civil price."""
    from .balance import settings, reserve_snapshot, _live_soc, hardware_snapshot
    from .planner import reserve_kwh

    co = planner.coordinator
    if (planner._stopped or manager is None or planner.sem_manager() is not manager
            or not manager.model_enabled or getattr(manager,"master_contract",None)!=1):
        return None
    data, plan = co.data or {}, planner.plan or {}
    source = planner._source_status(manager,now)
    options = settings(co.config)
    decision = plan.get("adaptive",{}).get("dispatch")
    if (not decision or source["weather"] not in ("fresh","checking") or data.get("weather_revision")!=plan.get("weather_revision")
            or plan.get("reserve_source") not in ("sem","entity")
            or plan.get("source")!="sensor" or not plan.get("dispatch_id")
            or not plan.get("complete_load") or not 0 < options.get("permitted_kw",0)
            or plan.get("dispatch_options")!=options
            or compare_sem(co.hass,co.tz,options,now.date())!="match"):
        return None
    at = datetime.fromisoformat(plan["at"])
    stamp = now.timestamp()
    if not at.tzinfo or not 0<=stamp-at.timestamp()<1200:
        return None
    if plan.get("date")!=now.date().isoformat():
        if (not supplier_window(now,options) or supplier_window(now,options)!=supplier_window(at,options)
                or plan.get("date")!=at.date().isoformat()):
            return None
    measured = hardware_snapshot(co.hass)
    reserve = reserve_snapshot(co,options)
    live = _live_soc(co,options)
    if (reserve.get("reserve_entity")!=manager.setting("reserve_soc_entity")
            or reserve.get("reserve_pct")!=plan.get("reserve_pct")
            or reserve.get("reserve_source") not in ("sem","entity")
            or options.get("soc_sensor") and options["soc_sensor"]!=manager.setting("soc_entity")
            or live is None or abs(live-decision["initial_pct"])>=5
            or not measured.get("inverter_cap_kw") or not measured.get("charge_cap_kw")):
        return None
    cap = min(options["permitted_kw"],options["cap"],measured["inverter_cap_kw"])
    if cap!=plan["adaptive"]["cap_kw"] or not 0<cap or manager.params["export_target"]>cap*1000:
        return None
    size = options["capacity"]
    floor = 100*reserve_kwh(dict(options,reserve_pct=reserve["reserve_pct"]))/size
    if live < floor:
        return None
    window = supplier_window(now,options)
    rates = rates_at(options,now.date().isoformat())
    price = compare_cost(rates["night"],rates["price"],options["eff"]/100,
                         options["wear"],spill=decision["spill"])
    # Keep charge for higher priced consumption if projected usable energy is scarce.
    preserve = price["preserve"] or live <= decision["essential_pct"]
    expiry = min(at.timestamp()+1200, source["updated"]+3600+planner.weather_hold_seconds)
    morning = None
    configured = manager.start_time
    start = now.replace(hour=configured.hour,minute=configured.minute,second=0,microsecond=0,fold=0)
    start_stamp = start.timestamp()
    power = manager.params["discharge_power"]
    if (source["weather"]=="fresh" and decision["morning_dc"]>0 and decision["morning_gain"]>0 and 0<power<=cap*1000
            and start_stamp<=stamp<start_stamp+60 and now.fold==0
            and (now.hour,now.minute)==(configured.hour,configured.minute)
            and decision["dawn"]>stamp and not window):
        budget = min(decision["morning_dc"],max(0.,(live-floor)*size/100))
        target = max(floor,live-100*budget/size)
        until = min(expiry,source["updated"]+3600,decision["dawn"],start_stamp+900,
                    stamp+budget*(options["eff"]/100)**.5*3600000/power)
        if until-stamp>60:
            morning = dict(id=now.date().isoformat(), start=start_stamp, end=until,
                           stop_pct=target, energy_dc=budget, watts=power)
    return dict(schema=1, source=co.entry.entry_id, revision=plan["dispatch_id"],
                issued=at.timestamp(), checked=source["updated"], expires=expiry, checking=source["weather"]=="checking",
                window=window, night=bool(window and preserve), economics=price,
                export=bool(source.get("until",0)>stamp), permitted_w=int(cap*1000),
                reserve=reserve["reserve_pct"], floor=floor, soc=live, capacity=size,
                morning=morning)
