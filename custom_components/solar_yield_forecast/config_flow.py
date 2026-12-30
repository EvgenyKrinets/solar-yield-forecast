"""UI setup and options for arbitrary PV sites and panel orientations."""
from __future__ import annotations

from copy import deepcopy
from aiohttp import ClientError, ClientTimeout
import asyncio
from zipfile import BadZipFile
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.const import CONF_LATITUDE, CONF_LONGITUDE
from homeassistant.core import callback
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from .geocoding import normalized_locations, location_label
from .const import API_GEOCODING
from .balance import METERS, MODEL, rates_at, settings
from .city_catalog import async_city_catalog
from .tariff import minutes, save_rates, sem_schedule

from .const import (
    CONF_ADD_ANOTHER,
    CONF_AZIMUTH,
    CONF_GROUP_NAME,
    CONF_INCLUDE_GROUP,
    CONF_MANUAL_COORDINATES,
    CONF_PANEL_COUNT,
    CONF_PANEL_GROUPS,
    CONF_PANEL_POWER_W,
    CONF_SITE_NAME,
    CONF_TILT,
    CONF_TIME_ZONE,
    DEFAULT_DAILY_SENSOR,
    DEFAULT_DC_SENSOR,
    DOMAIN,
    MAX_PANEL_GROUPS,
    PANEL_GROUPS,
    TIMEZONE,
)


def _number(minimum, maximum, step=1, unit=None):
    config = selector.NumberSelectorConfig(
        min=minimum,
        max=maximum,
        step=step,
        mode=selector.NumberSelectorMode.BOX,
    )
    if unit is not None:
        config["unit_of_measurement"] = unit
    return selector.NumberSelector(config)


def _location_schema(values):
    """Choose HA's configured home location or the explicit manual fallback."""
    return vol.Schema({
        vol.Required('location_method', default=values.get('location_method',
            'manual' if values.get(CONF_MANUAL_COORDINATES) else 'home')):
            selector.SelectSelector(selector.SelectSelectorConfig(
                options=['home', 'city', 'manual'], translation_key='location_method',
                mode=selector.SelectSelectorMode.DROPDOWN)),
        vol.Required("daily_sensor", default=values.get("daily_sensor", DEFAULT_DAILY_SENSOR)):
            selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor")),
        vol.Required("dc_power_sensor", default=values.get("dc_power_sensor", DEFAULT_DC_SENSOR)):
            selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor")),
    })


def _manual_location_schema(hass, values):
    """Fallback for roofs that cannot be resolved to a named place."""
    latitude = values.get(CONF_LATITUDE, getattr(hass.config, "latitude", 0.0))
    longitude = values.get(CONF_LONGITUDE, getattr(hass.config, "longitude", 0.0))
    time_zone = values.get(
        CONF_TIME_ZONE, getattr(hass.config, "time_zone", TIMEZONE)
    )
    return vol.Schema({
        vol.Required(
            CONF_SITE_NAME,
            default=values.get(
                CONF_SITE_NAME, getattr(hass.config, "location_name", "Home")
            ),
        ): selector.TextSelector(),
        vol.Required(CONF_LATITUDE, default=latitude): _number(-90, 90, "any", "°"),
        vol.Required(CONF_LONGITUDE, default=longitude): _number(-180, 180, "any", "°"),
        vol.Required(CONF_TIME_ZONE, default=time_zone): selector.TextSelector(),
    })


def _site_from_home(hass, values):
    """Use the authoritative location already configured in Home Assistant."""
    return {
        'location_method':'home',
        CONF_MANUAL_COORDINATES:False,
        CONF_SITE_NAME: str(getattr(hass.config, "location_name", "Home") or "Home"),
        CONF_LATITUDE: float(hass.config.latitude),
        CONF_LONGITUDE: float(hass.config.longitude),
        CONF_TIME_ZONE: str(getattr(hass.config, "time_zone", TIMEZONE) or TIMEZONE),
        "daily_sensor": values["daily_sensor"],
        "dc_power_sensor": values["dc_power_sensor"],
    }


def _home_placeholders(hass):
    """Show the HA home location without making its coordinates editable."""
    return {
        "home_name": str(getattr(hass.config, "location_name", "Home") or "Home"),
        "latitude": f"{float(hass.config.latitude):.5f}",
        "longitude": f"{float(hass.config.longitude):.5f}",
        "time_zone": str(getattr(hass.config, "time_zone", TIMEZONE) or TIMEZONE),
    }


def _group_schema(number, group=None, editing=False, has_more=False):
    """Build one repeatable panel-group form."""
    group = group or {}
    schema = {
        vol.Required(CONF_GROUP_NAME, default=group.get("name", f"G{number}")):
            selector.TextSelector(),
        vol.Required(CONF_PANEL_COUNT, default=int(group.get("count", 1))): _number(1, 1000, 1),
        vol.Required(CONF_PANEL_POWER_W, default=int(group.get("panel_power_w", 670))):
            _number(50, 1500, 1, "W"),
        vol.Required(CONF_TILT, default=float(group.get("tilt", 20))): _number(0, 90, 0.1, "°"),
        vol.Required(CONF_AZIMUTH, default=float(group.get("azimuth", 180))): _number(0, 359.9, 0.1, "°"),
    }
    if editing:
        schema[vol.Required(CONF_INCLUDE_GROUP, default=True)] = selector.BooleanSelector()
    schema[vol.Required(CONF_ADD_ANOTHER, default=has_more)] = selector.BooleanSelector()
    return vol.Schema(schema)


def _stored_group(values, number):
    count = int(values[CONF_PANEL_COUNT])
    panel_power = int(values[CONF_PANEL_POWER_W])
    return {
        "id": f"G{number}",
        "name": str(values[CONF_GROUP_NAME]).strip() or f"G{number}",
        "count": count,
        "panel_power_w": panel_power,
        "kwp": round(count * panel_power / 1000.0, 6),
        "tilt": round(float(values[CONF_TILT]), 1),
        "azimuth": round(float(values[CONF_AZIMUTH]) % 360, 1),
    }


def _summary_placeholders(groups):
    """Return a readable per-group capacity list and the system total."""
    lines = []
    for index, group in enumerate(groups, 1):
        capacity = float(group["kwp"])
        lines.append(
            f"- **{index}. {group['name']}:** {group['count']} × "
            f"{group['panel_power_w']} W = **{capacity:.3f} kWp** · "
            f"↗ {group['tilt']:.1f}° · 🧭 {group['azimuth']:.1f}°"
        )
    return {
        "groups": "\n".join(lines),
        "total_kwp": f"{sum(float(group['kwp']) for group in groups):.3f}",
        "panel_count": str(sum(int(group["count"]) for group in groups)),
    }


class CityLocationFlow:
    """Shared country + city search for installation and options, never country centroids."""

    async def async_step_place(self, user_input=None):
        errors = {}
        if user_input is not None:
            self._place_query = user_input
            if 'city_query' not in user_input:
                self._catalog_error = False
                try:
                    catalog = await async_city_catalog(self.hass)
                    self._catalog_places = {p['key']:p for p in catalog.get(user_input['country'].upper(),[])}
                except (ClientError, asyncio.TimeoutError, ValueError, BadZipFile, KeyError, UnicodeError):
                    self._catalog_places = {}
                    self._catalog_error = True
                return await self.async_step_city_picker()
            try:
                params = {'name':user_input['city_query'].strip(), 'count':100,
                          'countryCode':user_input['country'].upper(),
                          'language':str(getattr(self.hass.config,'language','en') or 'en').split('-')[0]}
                async with async_get_clientsession(self.hass).get(
                    API_GEOCODING, params=params, timeout=ClientTimeout(total=20)
                ) as response:
                    response.raise_for_status()
                    payload = await response.json()
                self._places = {p['key']:p for p in normalized_locations(payload)
                                if p['country_code']==params['countryCode']}
                if self._places:
                    return await self.async_step_city_result()
                errors['base'] = 'city_not_found'
            except (ClientError, asyncio.TimeoutError, ValueError):
                errors['base'] = 'city_search_failed'
        previous = getattr(self, '_place_query', {})
        return self.async_show_form(step_id='place', errors=errors, data_schema=vol.Schema({
            vol.Required('country', default=previous.get('country', '')):selector.CountrySelector(),
        }))

    async def async_step_city_picker(self, user_input=None):
        if user_input is not None:
            if user_input.get('search_again'):
                return await self.async_step_place()
            place = (getattr(self,'_catalog_choices',{}).get(user_input['city'])
                     or self._catalog_places.get(user_input['city']))
            if place is not None:
                self._places = {place['key']:place}
                return await self.async_step_city_result({'city':place['key']})
            # Custom values cover villages or localized spellings not included
            # in the major-city catalogue. Never guess their coordinates.
            return await self.async_step_place({
                'country':self._place_query['country'],'city_query':user_input['city']})
        options=[]
        self._catalog_choices={}
        for place in self._catalog_places.values():
            aliases=' / '.join(place.get('aliases',[]))
            label=location_label(place)+(f' · {aliases}' if aliases else '')
            # HA's custom-value combobox can display the raw value rather than
            # the option label. Use a readable, unambiguous value, never an ID.
            options.append({'value':label,'label':label})
            self._catalog_choices[label]=place
        return self.async_show_form(step_id='city_picker',
            description_placeholders={'catalog_status':
                'GeoNames unavailable — Open-Meteo name search remains available.' if self._catalog_error
                else 'GeoNames cities15000 · CC BY 4.0 · https://www.geonames.org/'},
            data_schema=vol.Schema({
                vol.Required('city'):selector.SelectSelector(selector.SelectSelectorConfig(
                    options=options,custom_value=True,mode=selector.SelectSelectorMode.DROPDOWN)),
                vol.Optional('search_again',default=False):selector.BooleanSelector(),
            }))

    async def async_step_city_result(self, user_input=None):
        if user_input is not None:
            if user_input.get('search_again'):
                return await self.async_step_place()
            place = self._places.get(user_input['city'])
            if place is None:
                return await self.async_step_place()
            self._site.update({CONF_SITE_NAME:place['name'],
                CONF_LATITUDE:place['latitude'], CONF_LONGITUDE:place['longitude'],
                CONF_TIME_ZONE:place['time_zone'], 'country':place['country_code'],
                'location_method':'city', CONF_MANUAL_COORDINATES:True})
            return await self.async_step_city_confirm()
        return self.async_show_form(step_id='city_result', data_schema=vol.Schema({
            vol.Required('city'):selector.SelectSelector(selector.SelectSelectorConfig(
                options=[{'value':p['key'],'label':location_label(p)} for p in self._places.values()],
                mode=selector.SelectSelectorMode.DROPDOWN)),
            vol.Optional('search_again', default=False):selector.BooleanSelector(),
        }))

    async def async_step_city_confirm(self, user_input=None):
        if user_input is not None:
            if user_input.get('search_again'):
                return await self.async_step_place()
            return await self.async_step_group()
        return self.async_show_form(step_id='city_confirm',
            description_placeholders={key:str(self._site[key]) for key in
                (CONF_SITE_NAME, CONF_LATITUDE, CONF_LONGITUDE, CONF_TIME_ZONE)},
            data_schema=vol.Schema({vol.Optional('search_again',default=False):selector.BooleanSelector()}))


class SolarYieldConfigFlow(CityLocationFlow, config_entries.ConfigFlow, domain=DOMAIN):
    """Configure a solar site without editing YAML or source files."""

    VERSION = 1

    def __init__(self):
        self._site = {}
        self._groups = []

    async def async_step_user(self, user_input=None):
        if user_input is not None:
            if user_input.get('location_method') == 'city':
                self._site = {key:user_input[key] for key in ('daily_sensor','dc_power_sensor')}
                self._groups = []
                return await self.async_step_place()
            if user_input.get(CONF_MANUAL_COORDINATES) or user_input.get('location_method') == 'manual':
                self._site = {
                    "daily_sensor": user_input["daily_sensor"],
                    "dc_power_sensor": user_input["dc_power_sensor"],
                }
                return await self.async_step_manual()
            self._site = _site_from_home(self.hass, user_input)
            self._groups = []
            return await self.async_step_group()
        return self.async_show_form(
            step_id="user",
            data_schema=_location_schema({}),
            description_placeholders=_home_placeholders(self.hass),
        )

    async def async_step_manual(self, user_input=None):
        if user_input is not None:
            try:
                ZoneInfo(user_input[CONF_TIME_ZONE])
            except (ZoneInfoNotFoundError, ValueError, TypeError):
                return self.async_show_form(
                    step_id="manual",
                    data_schema=_manual_location_schema(self.hass, user_input),
                    errors={CONF_TIME_ZONE: "invalid_time_zone"},
                )
            self._site.update(user_input)
            self._site.update(location_method='manual', manual_coordinates=True)
            self._groups = []
            return await self.async_step_group()
        return self.async_show_form(
            step_id="manual",
            data_schema=_manual_location_schema(self.hass, self._site),
        )

    async def async_step_group(self, user_input=None):
        number = len(self._groups) + 1
        if user_input is not None:
            self._groups.append(_stored_group(user_input, number))
            if user_input.get(CONF_ADD_ANOTHER) and len(self._groups) < MAX_PANEL_GROUPS:
                return await self.async_step_group()
            return await self.async_step_summary()
        return self.async_show_form(
            step_id="group",
            data_schema=_group_schema(number),
            description_placeholders={"number": str(number)},
        )

    async def async_step_summary(self, user_input=None):
        if user_input is not None:
            await self.async_set_unique_id("solar_yield_forecast_main")
            self._abort_if_unique_id_configured()
            data = {**self._site, CONF_PANEL_GROUPS: self._groups}
            title = self._site.get(CONF_SITE_NAME) or "Solar Yield Forecast"
            return self.async_create_entry(title=title, data=data)
        return self.async_show_form(
            step_id="summary",
            data_schema=vol.Schema({}),
            description_placeholders=_summary_placeholders(self._groups),
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        # Home Assistant attaches the config entry after constructing the flow.
        # Passing it into __init__ prevents the options flow from starting on
        # current HA releases and surfaces as a generic HTTP 400 in the UI.
        return SolarYieldOptionsFlow()


class SolarYieldOptionsFlow(CityLocationFlow, config_entries.OptionsFlow):
    """Edit the site and rebuild its panel groups from the UI."""

    def __init__(self):
        self._site = {}
        self._current = {}
        self._existing = []
        self._groups = []
        self._index = 0

    async def async_step_init(self, user_input=None):
        current = {**self.config_entry.data, **self.config_entry.options}
        self._current = current
        self._balance = settings(current)
        sections = ["site", "meters", "rates", "targets", "economics", "optimizer"]
        if current.get("country") == "IL" or current.get("time_zone") == "Asia/Jerusalem" or "tariff_watch" in self._balance:
            sections.append("israel_tariffs")
        return self.async_show_menu(step_id="init", menu_options=sections)

    def _watch(self):
        coordinator = self.hass.data.get(DOMAIN, {}).get(self.config_entry.entry_id)
        return getattr(coordinator, "tariff_watch", None)

    async def async_step_israel_tariffs(self, user_input=None):
        """Build the submenu from the latest local proposals without starting a scan."""
        sections = ["tariff_watch"]
        watch = self._watch()
        if watch and watch.enabled and (await watch.load()).get("pending"):
            sections.append("tariff_review")
        return self.async_show_menu(step_id="israel_tariffs", menu_options=sections)

    async def async_step_tariff_watch(self, user_input=None):
        from datetime import datetime

        watch = self._watch()
        if watch is None:
            return self.async_abort(reason="watch_unavailable")
        prefs = watch.prefs
        if user_input is not None:
            values = {k: user_input[k] for k in ("enabled", "day_discount", "night_discount")}
            values["language"] = user_input["language"]
            # Changing preferences triggers one background refresh via the entry listener.
            if values == prefs and values["enabled"] and user_input.get("check_now"):
                watch.configure(force=True)
            return await self._save_balance({"tariff_watch": values}, back=self.async_step_israel_tariffs)
        state = await watch.load()
        last = state.get("checked")
        stamp = datetime.fromtimestamp(last, watch.tz).strftime("%Y-%m-%d %H:%M") if last else "—"
        language = self.context.get("language") or getattr(self.hass.config, "language", "en")
        choices = {"ru": "Русский", "en": "English", "he": "עברית"}
        fields = {
            vol.Required("enabled", default=prefs.get("enabled", False)): selector.BooleanSelector(),
            vol.Required("day_discount", default=prefs.get("day_discount", 0)): _number(0, 100, "any", "%"),
            vol.Required("night_discount", default=prefs.get("night_discount", 0)): _number(0, 100, "any", "%"),
            vol.Required("language", default=prefs.get("language", language if language in choices else "en")):
                selector.SelectSelector(selector.SelectSelectorConfig(
                    options=[{"value": k, "label": v} for k, v in choices.items()],
                    mode=selector.SelectSelectorMode.DROPDOWN)),
            vol.Required("check_now", default=False): selector.BooleanSelector(),
        }
        return self.async_show_form(step_id="tariff_watch", data_schema=vol.Schema(fields),
                                    description_placeholders={"checked": stamp})

    async def async_step_tariff_review(self, user_input=None):
        watch = self._watch()
        if not watch or not watch.enabled:
            return await self.async_step_israel_tariffs()
        if user_input is not None:
            if user_input.get("apply") and user_input.get("ignore"):
                return self.async_abort(reason="review_conflict")
            if user_input.get("apply") or user_input.get("ignore"):
                if not await watch.decide(self._review, user_input.get("apply", False)):
                    return self.async_abort(reason="review_stale")
            return await self.async_step_israel_tariffs()
        state = await watch.load()
        if not state.get("pending"):
            return await self.async_step_israel_tariffs()
        self._review = state["pending"][0]
        fields = {}
        if self._review["safe"]:
            fields[vol.Required("apply", default=False)] = selector.BooleanSelector()
        fields[vol.Required("ignore", default=False)] = selector.BooleanSelector()
        return self.async_show_form(step_id="tariff_review", data_schema=vol.Schema(fields),
            description_placeholders={"proposal": watch.review_text(state["pending"])})

    async def _save_section(self, changes, *, back=None):
        """Commit one section immediately and keep this options flow open."""
        entry = self.config_entry
        self.hass.config_entries.async_update_entry(
            entry, options={**entry.options, **changes}
        )
        return await (back or self.async_step_init)()

    async def _save_balance(self, values, *, back=None):
        # Merge with the latest options, including other sections just saved.
        current = settings({**self.config_entry.data, **self.config_entry.options})
        return await self._save_section({"balance": {**current, **values}}, back=back)

    async def async_step_meters(self, user_input=None):
        errors = {}
        if user_input is not None:
            ids = [user_input[k] for k in METERS if user_input.get(k)]
            if len(set(ids)) != len(ids):
                errors["base"] = "duplicate_meter"
            else:
                return await self._save_balance({k:user_input.get(k) for k in METERS})
        fields = {}
        for key in METERS:
            value = self._balance.get(key)
            field = vol.Optional(key, description={"suggested_value":value}) if value else vol.Optional(key)
            fields[field] = selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor", device_class="energy"))
        return self.async_show_form(step_id="meters", data_schema=vol.Schema(fields), errors=errors)

    async def async_step_rates(self, user_input=None):
        from homeassistant.util import dt as dt_util
        zone = self._current.get(CONF_TIME_ZONE) or self.hass.config.time_zone
        try:
            tz = ZoneInfo(zone)
        except (ZoneInfoNotFoundError, ValueError):
            tz = ZoneInfo(TIMEZONE)
        now = dt_util.now(tz)
        month = now.date().replace(day=1).isoformat()
        current = rates_at(self._balance, now.date().isoformat())
        _, sem = sem_schedule(self.hass, tz)
        errors = {}
        if user_input is not None:
            if user_input.get("prices_only") and (user_input.get("schedule_only") or user_input.get("copy_sem")):
                errors["base"] = "tariff_mode_conflict"
            elif user_input.get("copy_sem") and not sem:
                errors["base"] = "sem_unavailable"
            else:
                try:
                    updated = save_rates(self._balance, user_input, sem)
                except (TypeError, ValueError, KeyError):
                    errors["base"] = "invalid_tariff_time"
                else:
                    return await self._save_balance(updated)
        fields = {vol.Required("effective", default=month): selector.DateSelector()}
        for key in ("night", "day", "price", "bonus", "fine"):
            fields[vol.Required(key, default=current[key])] = _number(0, 1000, "any")
        fields[vol.Required("prices_only", default=False)] = selector.BooleanSelector()
        # Suggest today to protect earlier days when editing a schedule mid-month.
        # Older clients may omit the date to follow the price month.
        fields[vol.Optional("schedule_effective", description={
            "suggested_value": now.date().isoformat()
        })] = selector.DateSelector()
        fields[vol.Required("schedule_only", default=False)] = selector.BooleanSelector()
        if sem:
            fields[vol.Required("copy_sem", default=False)] = selector.BooleanSelector()
        for key in ("start", "end"):
            h, m = divmod(minutes(current, key), 60)
            fields[vol.Required(key, default=f"{h:02}:{m:02}:00")] = selector.TimeSelector()
        for key in ("carry", *(f"week{i}" for i in range(7))):
            fields[vol.Required(key, default=current[key])] = selector.BooleanSelector()
        return self.async_show_form(step_id="rates", data_schema=vol.Schema(fields), errors=errors)

    async def async_step_targets(self, user_input=None):
        if user_input is not None:
            return await self._save_balance(user_input)
        return self.async_show_form(step_id="targets",data_schema=vol.Schema({
            vol.Required(k,default=self._balance[k]):_number(0.01,10000000,"any","kWh")
            for k in (f"target{i}" for i in range(1,13))
        }))

    async def async_step_economics(self, user_input=None):
        errors = {}
        if user_input is not None:
            if user_input.get("noon_load", 0) * 4 > user_input.get("load", 0):
                errors["base"] = "invalid_load"
            elif user_input["usable"] > user_input["capacity"] or user_input["bat"] > user_input["cost"]:
                errors["base"] = "invalid_balance"
            else:
                return await self._save_balance({"commissioned": None, **user_input})
        values = user_input or self._balance
        fields = {vol.Optional("commissioned",description={"suggested_value":values["commissioned"]})
                  if values.get("commissioned") else vol.Optional("commissioned"):selector.DateSelector()}
        for k in MODEL:
            fields[vol.Required(k,default=values[k])] = _number(
                0.01 if k in ("capacity","inverter","eff") else 0,
                1 if k=="temp_loss" else 100 if k in ("eff","fade") else 100000000,"any")
        return self.async_show_form(step_id="economics",data_schema=vol.Schema(fields),errors=errors)

    async def async_step_optimizer(self, user_input=None):
        """Save model constraints independently from the inverter and tariff settings."""
        errors = {}
        values = self._balance if user_input is None else user_input
        domains = {
            "reserve_sensor": ["number", "sensor", "input_number"],
            "soc_sensor": ["sensor"],
        }
        entities = {key: values.get(key) or None for key in domains}
        if user_input is not None:
            reserve = user_input["reserve_pct"]
            threshold = user_input["switch_threshold"]
            # HA number selectors validate normal range errors. Also reject NaN.
            if not 0 <= reserve <= 100 or not 0 <= threshold <= 10000:
                errors["base"] = "invalid_optimizer_limits"
            for key, entity_id in entities.items():
                if not entity_id:
                    continue
                state = self.hass.states.get(entity_id)
                unit = state.attributes.get("unit_of_measurement") if state else None
                # An existing source can be temporarily unavailable during startup.
                if entity_id.partition(".")[0] not in domains[key] or (
                    unit != "%" and not (entity_id == self._balance.get(key) and unit is None)
                ):
                    errors[key] = f"invalid_{key}"
            if not errors:
                # Keep explicit overrides separate from automatically discovered SEM sources.
                return await self._save_balance({
                    "reserve_pct": reserve,
                    "switch_threshold": threshold,
                    **entities,
                })
        fields = {}
        for key, allowed in domains.items():
            # A suggested entity can be cleared. A default would be reinserted by HA.
            entity_id = entities[key]
            field = (vol.Optional(key, description={"suggested_value": entity_id})
                     if entity_id else vol.Optional(key))
            fields[field] = selector.EntitySelector(selector.EntitySelectorConfig(domain=allowed))
        fields[vol.Required("reserve_pct", default=values.get("reserve_pct", 20))] = _number(
            0, 100, "any", "%"
        )
        fields[vol.Required("switch_threshold", default=values.get("switch_threshold", 5))] = _number(
            0, 10000, "any", "₪"
        )
        return self.async_show_form(step_id="optimizer", data_schema=vol.Schema(fields), errors=errors)

    async def async_step_site(self, user_input=None):
        current = self._current
        if user_input is not None:
            self._existing = deepcopy(current.get(CONF_PANEL_GROUPS) or PANEL_GROUPS)
            self._groups = []
            self._index = 0
            if user_input.get('location_method') == 'city':
                self._site = {key:user_input[key] for key in ('daily_sensor','dc_power_sensor')}
                return await self.async_step_place()
            if user_input.get(CONF_MANUAL_COORDINATES) or user_input.get('location_method') == 'manual':
                self._site = {
                    "daily_sensor": user_input["daily_sensor"],
                    "dc_power_sensor": user_input["dc_power_sensor"],
                }
                return await self.async_step_manual()
            self._site = _site_from_home(self.hass, user_input)
            return await self.async_step_group()
        return self.async_show_form(
            step_id="site",
            data_schema=_location_schema(current),
            description_placeholders=_home_placeholders(self.hass),
        )

    async def async_step_manual(self, user_input=None):
        if user_input is not None:
            try:
                ZoneInfo(user_input[CONF_TIME_ZONE])
            except (ZoneInfoNotFoundError, ValueError, TypeError):
                return self.async_show_form(
                    step_id="manual",
                    data_schema=_manual_location_schema(self.hass, user_input),
                    errors={CONF_TIME_ZONE: "invalid_time_zone"},
                )
            self._site.update(user_input)
            self._site.update(location_method='manual', manual_coordinates=True)
            return await self.async_step_group()
        return self.async_show_form(
            step_id="manual",
            data_schema=_manual_location_schema(
                self.hass, {**self._current, **self._site}
            ),
        )

    async def async_step_group(self, user_input=None):
        current = self._existing[self._index] if self._index < len(self._existing) else None
        errors = {}
        if user_input is not None:
            if user_input.get(CONF_INCLUDE_GROUP, True):
                self._groups.append(_stored_group(user_input, len(self._groups) + 1))
            self._index += 1
            has_existing = self._index < len(self._existing)
            wants_more = bool(user_input.get(CONF_ADD_ANOTHER))
            if (has_existing or wants_more) and self._index < MAX_PANEL_GROUPS:
                return await self.async_step_group()
            if not self._groups:
                self._index -= 1
                errors["base"] = "at_least_one_group"
                current = self._existing[self._index] if self._index < len(self._existing) else None
            else:
                return await self.async_step_summary()
        number = self._index + 1
        return self.async_show_form(
            step_id="group",
            data_schema=_group_schema(
                number,
                current,
                editing=True,
                has_more=self._index < len(self._existing) - 1,
            ),
            errors=errors,
            description_placeholders={"number": str(number)},
        )

    async def async_step_summary(self, user_input=None):
        if user_input is not None:
            return await self._save_section(
                {**self._site, CONF_PANEL_GROUPS: self._groups}
            )
        return self.async_show_form(
            step_id="summary",
            data_schema=vol.Schema({}),
            description_placeholders=_summary_placeholders(self._groups),
        )
