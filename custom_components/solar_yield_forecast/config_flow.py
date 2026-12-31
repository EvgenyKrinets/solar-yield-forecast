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
from .place_names import (country_id, country_name, country_options, display_place,
                          language, normalized, same_place, saved_place)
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
    saved = all(values.get(k) is not None for k in (CONF_LATITUDE, CONF_LONGITUDE))
    methods = ['home', 'city', 'manual']
    if saved:
        methods.insert(0, 'keep')
    return vol.Schema({
        vol.Required('location_method', default='keep' if saved else 'home'):
            selector.SelectSelector(selector.SelectSelectorConfig(
                options=methods, translation_key='location_method',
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

    def _language(self):
        context = getattr(self, "context", {}) or {}
        lang = context.get("language") or getattr(self.hass.config, "language", "en")
        return str(lang or "en").lower().replace("_", "-").split("-")[0]

    def _saved_summary(self):
        current = self._current
        code = country_id(current.get("country_code") or current.get("country"))
        parts = [country_name(code, self._language()) if code else "", current.get(CONF_SITE_NAME)]
        if current.get(CONF_LATITUDE) is not None and current.get(CONF_LONGITUDE) is not None:
            parts.append(f"{current[CONF_LATITUDE]}, {current[CONF_LONGITUDE]}")
        parts.append(current.get(CONF_TIME_ZONE))
        return " · ".join(str(p) for p in parts if p) or "—"

    def _place_form(self, errors=None):
        current = getattr(self, "_current", {})
        code = country_id(getattr(self, "_place_query", {}).get("country")
                          or current.get("country_code") or current.get("country"))
        options = country_options(self._language())
        label = next((o["value"] for o in options if o["value"].split(" · ")[1] == code), None)
        if label:
            options.sort(key=lambda item: item["value"] != label)
        country = vol.Required("country", default=label) if label else vol.Required("country")
        return self.async_show_form(step_id="place", errors=errors or {}, data_schema=vol.Schema({
            country: selector.SelectSelector(selector.SelectSelectorConfig(
                options=options, custom_value=True, mode=selector.SelectSelectorMode.DROPDOWN)),
        }))

    async def _lookup(self, code, query, token):
        # Open-Meteo may return zero matches for non-Latin input in an English request.
        lang = self._language()
        script = language(query, lang)
        # Prefer localized results for Latin input, then try the English index.
        search_lang = lang if script == "en" else script
        params = {"name": query, "count": 100, "countryCode": code, "language": search_lang}
        session = async_get_clientsession(self.hass)
        async with session.get(API_GEOCODING, params=params, timeout=ClientTimeout(total=20)) as response:
            response.raise_for_status()
            payload = await response.json()
        places = {p["key"]: p for p in normalized_locations(payload) if p["country_code"] == code}
        if not places and script == "en" and lang != script and token == self._search_token:
            search_lang = params["language"] = script
            async with session.get(API_GEOCODING, params=params, timeout=ClientTimeout(total=20)) as response:
                response.raise_for_status()
                payload = await response.json()
            places = {p["key"]: p for p in normalized_locations(payload) if p["country_code"] == code}
        # Localize by stable ID. Never let a translated name override coordinates.
        if search_lang != lang and token == self._search_token and len(places) == 1:
            key, item = next(iter(places.items()))
            try:
                async with session.get(API_GEOCODING.rsplit("/", 1)[0] + "/get",
                                       params={"id": key, "language": lang},
                                       timeout=ClientTimeout(total=10)) as response:
                    response.raise_for_status()
                    matches = normalized_locations({"results": [await response.json()]})
                for match in matches:
                    if match["key"] == key and match["country_code"] == code:
                        item["aliases"] = [item["name"]]
                        item["name"] = match["name"]
            except (ClientError, asyncio.TimeoutError, ValueError):
                pass  # Keep the validated name from the primary search.
        return places

    async def async_step_place(self, user_input=None):
        token = self._search_token = object()
        self._places = {}
        self._catalog_places = {}
        self._catalog_choices = {}
        if user_input is None:
            return self._place_form()
        code = country_id(user_input.get("country"))
        if not code:
            return self._place_form({"country": "invalid_country"})
        self._place_query = {"country": code}
        if "city_query" not in user_input:
            failed = False
            try:
                catalog = await async_city_catalog(self.hass)
                places = {p["key"]: p for p in catalog.get(code, []) if p["country_code"] == code}
            except (ClientError, asyncio.TimeoutError, ValueError, BadZipFile, KeyError, UnicodeError):
                failed, places = True, {}
            if token != self._search_token:
                return self._place_form()
            self._catalog_error, self._catalog_places = failed, places
            return await self.async_step_city_picker()

        query = user_input["city_query"].strip()
        if not query:
            return self._place_form({"base": "city_not_found"})
        try:
            places = await self._lookup(code, query, token)
        except (ClientError, asyncio.TimeoutError, ValueError):
            return self._place_form({"base": "city_search_failed"} if token == self._search_token else {})
        if token != self._search_token:
            return self._place_form()
        if not places:
            return self._place_form({"base": "city_not_found"})
        self._places = places
        return await self.async_step_city_result()

    async def async_step_city_picker(self, user_input=None):
        code = self._place_query["country"]
        if user_input is not None:
            if user_input.get("search_again"):
                return await self.async_step_place()
            value = user_input["city"]
            place = self._catalog_choices.get(value) or self._catalog_places.get(value)
            if place is None:
                matches = {p["key"]: p for p in self._catalog_choices.values()
                           if normalized(value) in {normalized(n) for n in [p["name"], *p.get("aliases", [])]}}
                if not matches:
                    return await self.async_step_place({"country": code, "city_query": value})
                self._places = matches
                return await self.async_step_city_result()
            self._places = {place["key"]: place}
            return await self.async_step_city_result({"city": place["key"]})

        lang = self._language()
        saved = saved_place(getattr(self, "_current", {}))
        if saved and saved["country_code"] != code:
            saved = None
        places = []
        for place in self._catalog_places.values():
            if same_place(saved, place):
                saved["aliases"] = [place["name"], *place.get("aliases", [])]
            else:
                places.append(place)
        if saved:
            places.insert(0, saved)
        self._catalog_choices = {}
        default = None
        for place in places:
            label = display_place(place, lang)
            if label in self._catalog_choices:
                label += " · #" + place["key"]
            self._catalog_choices[label] = place
            if place is saved:
                default = label
        city = vol.Required("city", default=default) if default else vol.Required("city")
        unavailable = {"ru": "GeoNames недоступен. Введите город для поиска в Open-Meteo.",
                       "he": "GeoNames לא זמין. הקלידו עיר לחיפוש ב־Open-Meteo."}
        status = (unavailable.get(lang, "GeoNames unavailable. Enter a city to search Open-Meteo.")
                  if self._catalog_error else "GeoNames cities15000 · CC BY 4.0 · https://www.geonames.org/")
        return self.async_show_form(step_id="city_picker",
            description_placeholders={"catalog_status": status},
            data_schema=vol.Schema({
                city: selector.SelectSelector(selector.SelectSelectorConfig(
                    options=[{"value": label, "label": label} for label in self._catalog_choices],
                    custom_value=True, mode=selector.SelectSelectorMode.DROPDOWN)),
                vol.Optional("search_again", default=False): selector.BooleanSelector(),
            }))

    async def async_step_city_result(self, user_input=None):
        if user_input is not None:
            if user_input.get("search_again"):
                return await self.async_step_place()
            place = self._places.get(user_input["city"])
            if not place or place["country_code"] != self._place_query["country"]:
                return await self.async_step_place()
            self._search_token = None
            if place.get("saved"):
                self._site = {k: self._site[k] for k in ("daily_sensor", "dc_power_sensor")}
                return await self.async_step_group()
            self._site.update({CONF_SITE_NAME: place["name"],
                CONF_LATITUDE: place["latitude"], CONF_LONGITUDE: place["longitude"],
                CONF_TIME_ZONE: place["time_zone"], "country": place["country_code"],
                "city_id": place["key"], "country_code": place["country_code"],
                "location_method": "city", CONF_MANUAL_COORDINATES: True})
            return await self.async_step_city_confirm()
        return self.async_show_form(step_id="city_result", data_schema=vol.Schema({
            vol.Required("city"): selector.SelectSelector(selector.SelectSelectorConfig(
                options=[{"value": p["key"], "label": display_place(p, self._language())}
                         for p in self._places.values()],
                mode=selector.SelectSelectorMode.DROPDOWN)),
            vol.Optional("search_again", default=False): selector.BooleanSelector(),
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
            guide = user_input.get("solar_goal_pct", self._balance.get("solar_goal_pct", 90))
            cap = user_input.get("permitted_kw", self._balance.get("permitted_kw", 0))
            if (not 0 <= reserve <= 100 or not 0 <= threshold <= 10000
                    or not 50 <= guide <= 100 or not 0 <= cap <= 1000):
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
                    "solar_goal_pct": guide,
                    "permitted_kw": cap,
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
        fields[vol.Required("solar_goal_pct", default=values.get("solar_goal_pct", 90))] = _number(
            50, 100, 1, "%"
        )
        fields[vol.Required("permitted_kw", default=values.get("permitted_kw", 0))] = _number(
            0, 1000, "any", "kW"
        )
        return self.async_show_form(step_id="optimizer", data_schema=vol.Schema(fields), errors=errors)

    async def async_step_site(self, user_input=None):
        current = self._current
        if user_input is not None:
            self._existing = deepcopy(current.get(CONF_PANEL_GROUPS) or PANEL_GROUPS)
            self._groups = []
            self._index = 0
            self._place_query = {}
            self._search_token = None
            if user_input.get("location_method") == "keep" and current.get(CONF_LATITUDE) is not None:
                self._site = {k: user_input[k] for k in ("daily_sensor", "dc_power_sensor")}
                return await self.async_step_group()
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
            description_placeholders={**_home_placeholders(self.hass), "saved_location": self._saved_summary()},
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
            changes = {**self._site, CONF_PANEL_GROUPS: self._groups}
            if changes.get("location_method") in ("manual", "home") and any(
                    changes.get(k) != self._current.get(k)
                    for k in ("location_method", CONF_LATITUDE, CONF_LONGITUDE)):
                changes.update(city_id=None, country=None, country_code=None)
            if all(self._current.get(k) == value for k, value in changes.items()):
                return await self.async_step_init()
            return await self._save_section(changes)
        return self.async_show_form(
            step_id="summary",
            data_schema=vol.Schema({}),
            description_placeholders=_summary_placeholders(self._groups),
        )
