"""Solar Yield Forecast: sensors, dashboard card and managed sidebar panel."""
from __future__ import annotations

from datetime import date as calendar_date, datetime, time, timedelta
from pathlib import Path

from homeassistant.components import frontend, panel_custom
from homeassistant.components.http import StaticPathConfig
from homeassistant.components.http import HomeAssistantView
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import entity_registry as er

from .planner import DailyPlanner
from .balance import report
from .const import DOMAIN, INTEGRATION_VERSION
from .coordinator import SolarYieldCoordinator
from .tariff_watch import TariffWatch

PLATFORMS = ["sensor", "button"]
FRONTEND_URL = f"/api/{DOMAIN}/solar-comparison-card.js"
PANEL_URL = "solar-yield-forecast"
PANEL_TAG = "solar-yield-forecast-panel-v1-26-0"



class BalanceView(HomeAssistantView):
    """Financial data is only available to authenticated administrators."""

    url = f"/api/{DOMAIN}/balance/{{entry_id}}/{{year}}"
    name = f"api:{DOMAIN}:balance"
    requires_auth = True

    async def post(self, request, entry_id, year):
        """Separate administrator intent from the bounded, read-only month preview."""
        if not request["hass_user"].is_admin:
            return self.json({}, status_code=403)
        co = request.app["hass"].data.get(DOMAIN, {}).get(entry_id)
        if co is None:
            return self.json({}, status_code=404)
        if year=="control":
            if not request.content_length or request.content_length>512:
                return self.json({}, status_code=400)
            planner = getattr(co,"daily_planner",None)
            manager = planner.sem_manager() if planner else None
            if not manager or getattr(manager,"master_contract",None)!=1:
                return self.json({},status_code=409)
            try:
                intent=await request.json()
            except (TypeError,ValueError):
                return self.json({},status_code=400)
            if (not isinstance(intent,dict) or set(intent)!={"enabled","entity"}
                    or type(intent["enabled"]) is not bool or not manager.model_entity_id
                    or intent["entity"]!=manager.model_entity_id or manager is not planner.sem_manager()
                    or manager._model_source() is not planner):
                return self.json({},status_code=409)
            await manager.set_model(intent["enabled"])
            return self.json({"enabled":manager.model_enabled})
        if (len(year)!=4 or not year.isdecimal() or not request.content_length
                or request.content_length>320000 or getattr(co,"_preview_busy",False)):
            return self.json({}, status_code=400)
        from .adaptive import monthly
        from .balance import hardware_snapshot, reserve_snapshot, settings

        co._preview_busy = True
        try:
            payload = await request.json()
            if not isinstance(payload,dict) or set(payload) != {"month","opening","cap","days","high"}:
                raise ValueError
            high = payload.pop("high")
            if high is not None and (not isinstance(high,list) or len(high)!=24
                    or any(v is not None and (type(v) not in (float,int) or not 0<=v<=10000) for v in high)):
                raise ValueError
            options = settings(co.config)
            reserve = reserve_snapshot(co, options)
            if reserve["reserve_source"] == "unavailable":
                raise ValueError
            options.update(reserve)
            planner = getattr(co, "daily_planner", None)
            manager = planner.sem_manager() if planner else None
            baseline = (int(manager.params["export_target"]), bool(manager.tariff_enabled)) if manager else None
            inputs = {"load_high":high,"hardware":hardware_snapshot(co.hass)}
            result = await co.hass.async_add_executor_job(monthly,options,co.tz,int(year),payload,inputs,baseline)
            return self.json(result)
        except (KeyError, TypeError, ValueError, OverflowError, IndexError, ZeroDivisionError):
            return self.json({}, status_code=400)
        finally:
            co._preview_busy = False

    async def get(self, request, entry_id, year):
        if not request["hass_user"].is_admin:
            return self.json({}, status_code=403)
        coordinator = request.app["hass"].data.get(DOMAIN, {}).get(entry_id)
        if coordinator is None:
            return self.json({}, status_code=404)
        if year == "today":
            # Small admin-only view. Never generate a financial report or start a plan.
            from .balance import TARGETS, settings

            options = settings(coordinator.config)
            planner = getattr(coordinator, "daily_planner", None)
            manager = planner.sem_manager() if planner else None
            setting = getattr(manager, "setting", None)
            standard = all(options.get(f"target{i}") == value
                           for i, value in enumerate(TARGETS, 1))
            context = {}
            advice = getattr(planner,"plan",None)
            if advice and advice.get("adaptive") and not getattr(coordinator,"weather_error",None):
                now = datetime.now(coordinator.tz)
                raw = (coordinator.data or {}).get("weather_checked_at")
                def recent(value, seconds):
                    try:
                        when = datetime.fromisoformat(value)
                        return when.tzinfo is not None and 0 <= now.timestamp()-when.timestamp() < seconds
                    except (TypeError, ValueError, OSError, OverflowError):
                        return False
                if (recent(advice.get("at"),1200) and recent(raw,3600)
                        and advice.get("weather_revision")==coordinator.data.get("weather_revision")
                        and advice.get("date")==now.date().isoformat()):
                    context["adaptive"] = dict(advice["adaptive"], at=advice["at"], checked=raw,
                                               reserve_pct=advice.get("reserve_pct"))
            if getattr(manager,"master_contract",None)==1:
                context["permitted_kw"]=options.get("permitted_kw",0)
            proposal = None
            if getattr(manager,"paired_master",False) and callable(getattr(planner,"sem_policy",None)):
                proposal=planner.sem_policy(manager)
                if proposal and proposal["window"] and not proposal.get("checking"):
                    context["cost"] = dict(proposal["economics"],window=proposal["window"],
                                           expires=proposal["expires"],revision=proposal["revision"])
            if callable(getattr(planner, "plan_card", None)):
                context["current_plan"] = planner.plan_card(manager, options, proposal)
            return self.json({
                **context,
                "version": 1,
                "model_entity_id": getattr(manager, "model_entity_id", None),
                "cap_kw": options.get("cap"),
                # A schedule equivalent is not evidence of a registered limit.
                "iec_reference_kw": 15 if standard else None,
                "soc": setting("soc_entity") if callable(setting) else options.get("soc_sensor"),
                "reserve": setting("reserve_soc_entity") if callable(setting) else options.get("reserve_sensor"),
                "export": setting("export_entity") if callable(setting) else None,
            })
        if year == "current":
            year = str(datetime.now(coordinator.tz).year)
        if not year.isdecimal() or len(year) != 4 or not 2000 <= int(year) <= 2100:
            return self.json({}, status_code=400)
        result = await report(coordinator, int(year))
        planner = getattr(coordinator, "daily_planner", None)
        if planner and result["today"].startswith(f"{int(year):04d}-"):
            # Bind the admin control to the live SEM switch. Neither the
            # sandbox nor a Lovelace configuration can select its entity.
            manager = planner.sem_manager()
            entity = getattr(manager, "model_entity_id", None)
            if isinstance(entity, str) and entity.startswith("switch."):
                result["model_entity_id"] = entity
            if getattr(manager, "model_enabled", False):
                result["model_enabled"] = True
                evidence = planner.display_status(manager)
                result["daily_plan"] = (
                    planner.control_plan
                    if evidence and evidence["accepted"]
                    else None
                )
            else:
                result["daily_plan"] = await planner.refresh(result)
        return self.json(result)


class SolarForecastProfileView(HomeAssistantView):
    """Serve one requested profile without publishing every day as an entity attribute."""

    url = f"/api/{DOMAIN}/profile/{{date}}"
    name = f"api:{DOMAIN}:profile"
    requires_auth = True

    async def get(self, request, date):
        hass = request.app["hass"]
        coordinators = list((hass.data.get(DOMAIN) or {}).values())
        if not coordinators:
            return self.json({"date": date, "points": []}, status_code=404)
        try:
            day = calendar_date.fromisoformat(date)
            following_day = day + timedelta(days=1)
        except (ValueError, OverflowError):
            return self.json({"date": date, "points": []}, status_code=400)
        coordinator = coordinators[0]
        profiles = (coordinator.data or {}).get("power_profiles_by_date", {})
        slots = coordinator.forecast_ledger.get(date, {})
        original = slots.get("day_ahead") or slots.get("morning") or slots.get("late_start")
        start = datetime.combine(day, time.min, coordinator.tz)
        stop = datetime.combine(following_day, time.min, coordinator.tz)
        return self.json({
            "date": date,
            "points": profiles.get(date, []),
            "original": original,
            "snapshots": {kind: slots[kind] for kind in ("day_ahead", "morning") if kind in slots},
            "actual_points": coordinator.power_archive.profile(int(start.timestamp()), int(stop.timestamp())),
        })


async def _async_reload_entry(hass, entry):
    """Keep active history tracking intact for financial-only edits."""
    coordinator = hass.data.get(DOMAIN, {}).get(entry.entry_id)
    if coordinator is not None:
        values = {**entry.data, **entry.options}
        before = dict(coordinator.config)
        before.pop("balance", None)
        balance = values.pop("balance", {})
        old_loss = coordinator.config.get("balance", {}).get("temp_loss", 0)
        if before == values and old_loss == balance.get("temp_loss", 0):
            prior = coordinator.config.get("balance", {})
            coordinator.config["balance"] = balance
            planner = getattr(coordinator, "daily_planner", None)
            if planner and prior != balance:
                planner.plan = None
                planner.check()
            watch = getattr(coordinator, "tariff_watch", None)
            if watch and (prior.get("tariff_watch") != balance.get("tariff_watch")
                          or prior.get("rates") != balance.get("rates") and watch.enabled):
                watch.configure(force=True)
            return
    await hass.config_entries.async_reload(entry.entry_id)


async def async_setup(hass, config):
    """Register the frontend file once for all dashboards, without manual resources."""
    filepath = Path(__file__).parent / "frontend" / "solar-comparison-card.js"
    await hass.http.async_register_static_paths(
        [StaticPathConfig(FRONTEND_URL, str(filepath), cache_headers=False),
         StaticPathConfig(f"/api/{DOMAIN}/balance.html", str(filepath.with_name("balance.html")), cache_headers=False)]
    )
    frontend.add_extra_js_url(hass, f"{FRONTEND_URL}?v={INTEGRATION_VERSION}")
    hass.http.register_view(SolarForecastProfileView)
    hass.http.register_view(BalanceView)
    return True


def _panel_config(hass, entry):
    """Return exact entity IDs and source sensors for the managed frontend."""
    values = {**entry.data, **entry.options}
    registry = er.async_get(hass)
    entities = {}
    prefix = f"{entry.entry_id}_"
    for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
        if entity.unique_id.startswith(prefix):
            entities[entity.unique_id[len(prefix):]] = entity.entity_id
    return {
        "title": f"Solar Yield Forecast — {values.get('site_name', entry.title)}",
        "entry_id": entry.entry_id,
        "pv_entity": values.get("dc_power_sensor", "sensor.total_dc_power"),
        "energy_entity": values.get("daily_sensor", "sensor.daily_pv_generation"),
        "forecast_entity": entities.get(
            "power_profile_today", "sensor.solar_yield_forecast_power_profile_today"
        ),
        "day_forecast_entity": entities.get(
            "today", "sensor.solar_yield_forecast_today"
        ),
        "diagnostic_entity": entities.get(
            "model_status", "sensor.solar_yield_forecast_model_status"
        ),
        "recalculate_entity": entities.get(
            "recalculate_model", "button.solar_yield_forecast_recalculate_model"
        ),
        "time_zone": values.get("time_zone", hass.config.time_zone),
    }


async def _async_register_panel(hass, entry):
    """Create the dedicated application entry in the Home Assistant sidebar."""
    await panel_custom.async_register_panel(
        hass,
        webcomponent_name=PANEL_TAG,
        frontend_url_path=PANEL_URL,
        module_url=f"{FRONTEND_URL}?v={INTEGRATION_VERSION}",
        sidebar_title="Solar Forecast",
        sidebar_icon="mdi:solar-power-variant",
        require_admin=False,
        config=_panel_config(hass, entry),
    )


async def async_setup_entry(hass, entry):
    coordinator = SolarYieldCoordinator(hass, entry)
    await coordinator.async_initialize()
    try:
        await coordinator.async_config_entry_first_refresh()
    except ConfigEntryNotReady:
        # Keep entities and local archive tracking available through bad weather data.
        # Entity listeners will schedule another coordinator refresh.
        if coordinator.weather_error is None:
            raise
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    await _async_register_panel(hass, entry)
    coordinator.async_start_tracking()
    entry.async_on_unload(coordinator.async_stop_tracking)
    entry.async_on_unload(entry.add_update_listener(_async_reload_entry))
    coordinator.tariff_watch = TariffWatch(hass, entry, coordinator.tz)
    entry.async_on_unload(coordinator.tariff_watch.stop)
    coordinator.tariff_watch.configure()
    coordinator.daily_planner = DailyPlanner(coordinator)
    entry.async_on_unload(coordinator.daily_planner.stop)
    coordinator.daily_planner.start()
    return True


async def async_unload_entry(hass, entry):
    success = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if success:
        frontend.async_remove_panel(hass, PANEL_URL)
        coordinator = hass.data[DOMAIN][entry.entry_id]
        coordinator.daily_planner.stop()
        coordinator.async_stop_tracking()
        await coordinator.tariff_samples.flush()
        hass.data[DOMAIN].pop(entry.entry_id, None)
    return success


async def async_remove_entry(hass, entry):
    """Remove local import caches only when the entry is deleted."""
    from homeassistant.helpers.storage import Store
    from .tariff_samples import store_for
    await Store(hass, 1, f"{DOMAIN}_import_{entry.entry_id}").async_remove()
    await store_for(hass, entry.entry_id).async_remove()
    from .tariff_watch import store_for as watch_store
    from homeassistant.components import persistent_notification
    persistent_notification.async_dismiss(hass, f"{DOMAIN}_prices_{entry.entry_id}")
    await watch_store(hass, entry).async_remove()
