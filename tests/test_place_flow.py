"""Exercise the full location wizard with HA-shaped forms, no real entry or services."""
import asyncio
from copy import deepcopy
from importlib.util import module_from_spec, spec_from_file_location
import sys
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, MagicMock, Mock

import pytest
from test_model import BASE, PANEL_GROUPS
from solar_yield_forecast.place_names import country_id, country_options, saved_place

NAMES = {"en": "Dimona", "ru": "Димона", "he": "דימונה"}
CITY = dict(key="295328", name="Dimona", country_code="IL", country="IL", aliases=["Димона", "דימונה"],
            time_zone="Asia/Jerusalem", latitude=31.07079, longitude=35.03269)
SENSORS = {"daily_sensor": "sensor.energy", "dc_power_sensor": "sensor.power"}
CURRENT = dict(SENSORS, site_name="Dimona", country="IL", location_method="city",
               latitude=CITY["latitude"], longitude=CITY["longitude"], time_zone=CITY["time_zone"],
               panel_groups=PANEL_GROUPS[:1], balance={"rates": {"2025-06": {"day": 1}}})


class Flow:
    def __init_subclass__(cls, **kwargs):
        pass

    def async_show_menu(self, **kwargs):
        return kwargs

    def async_show_form(self, **kwargs):
        return kwargs


class Field:
    def __init__(self, config=None):
        self.config = config

    def __call__(self, value):
        return value


def load_flow(monkeypatch, source=None):
    selector = NS(**{name + "Selector": Field for name in ("Country", "Select", "Boolean", "Number", "Text", "Entity")},
                  EntitySelectorConfig=dict, NumberSelectorConfig=dict, SelectSelectorConfig=dict,
                  SelectSelectorMode=NS(DROPDOWN="dropdown"), NumberSelectorMode=NS(BOX="box"))
    entries = NS(OptionsFlow=Flow, ConfigFlow=Flow)
    for name, module in {
        "homeassistant": NS(config_entries=entries),
        "homeassistant.core": NS(callback=lambda f: f),
        "homeassistant.const": NS(CONF_LATITUDE="latitude", CONF_LONGITUDE="longitude"),
        "homeassistant.helpers": NS(selector=selector),
        "homeassistant.helpers.aiohttp_client": NS(async_get_clientsession=lambda hass: hass.session),
    }.items():
        monkeypatch.setitem(sys.modules, name, module)
    spec = spec_from_file_location("solar_yield_forecast.fixture_flow", source or BASE / "config_flow.py")
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    module.async_city_catalog = AsyncMock(return_value={"IL": [CITY, CITY]})
    return module


async def open_site(module, lang, current=None):
    entry = NS(entry_id="test", data={}, options=deepcopy(CURRENT if current is None else current))

    def update(item, *, options):
        assert item is entry
        entry.options = options

    flow = module.SolarYieldOptionsFlow()
    flow.config_entry = entry
    flow.hass = NS(data={}, session=MagicMock(), config_entries=NS(async_update_entry=Mock(side_effect=update)),
                   config=NS(language=lang, location_name="Home", latitude=1, longitude=2, time_zone="UTC"))
    await flow.async_step_init()
    return flow, await flow.async_step_site()


async def choose(flow):
    return await flow.async_step_site(dict(SENSORS, location_method="city"))


async def finish(flow, group):
    assert group["step_id"] == "group"
    summary = await flow.async_step_group(group["data_schema"]({}))
    assert summary["step_id"] == "summary"
    await flow.async_step_summary({})
    return flow.config_entry.options


def field(form, name):
    return next(f for k, f in form["data_schema"].schema.items() if str(k) == name)


@pytest.mark.parametrize("lang", NAMES)
def test_saved_defaults_and_multilingual_search(monkeypatch, lang):
    module = load_flow(monkeypatch)

    async def run():
        for country in (" il ", "Israel", "Израиль", "ישראל"):
            flow, site = await open_site(module, lang)
            assert "Dimona" in site["description_placeholders"]["saved_location"]
            assert not module.async_city_catalog.called
            place = await choose(flow)
            label = place["data_schema"]({})["country"]
            assert label.startswith({"ru": "Израиль", "he": "ישראל", "en": "Israel"}[lang])
            assert country_id(label) == "IL"
            picker = await flow.async_step_place({"country": country})
            label = picker["data_schema"]({})["city"]
            assert label.startswith(NAMES[lang]) and len(field(picker, "city").config["options"]) == 1
            for city in NAMES.values():
                assert city in label
                matched = await flow.async_step_city_picker({"city": city})
                assert matched["step_id"] == "city_result" and len(flow._places) == 1
            assert not flow.hass.config_entries.async_update_entry.called
            group = await flow.async_step_city_picker({"city": label})
            assert await finish(flow, group) == CURRENT
            assert not flow.hass.config_entries.async_update_entry.called
            module.async_city_catalog.reset_mock()
    asyncio.run(run())


def test_geocoder_old_reply_cannot_replace_new_choice(monkeypatch):
    module = load_flow(monkeypatch)

    async def run():
        flow, _ = await open_site(module, "he")
        gate = asyncio.Event()

        async def lookup(country, query, token):
            if query == "Old":
                await gate.wait()
                return {"old": dict(CITY, key="old")}
            return {"new": dict(CITY, key="new")}

        flow._lookup = lookup
        old = asyncio.create_task(flow.async_step_place({"country": "IL", "city_query": "Old"}))
        await asyncio.sleep(0)
        await flow.async_step_place({"country": "IL", "city_query": "New"})
        gate.set()
        await old
        assert list(flow._places) == ["new"]
        assert flow.config_entry.options == CURRENT and not flow.hass.config_entries.async_update_entry.called
    asyncio.run(run())


def test_country_labels_are_reversible():
    for lang in NAMES:
        options = country_options(lang)
        assert len({country_id(f["value"]) for f in options} - {None}) == 249
    assert country_id("Israel · US") is None and country_id("") is None


def test_custom_roof_manual_and_catalog_outage(monkeypatch):
    module = load_flow(monkeypatch)

    async def run():
        module.async_city_catalog.side_effect = asyncio.TimeoutError()
        custom = dict(CURRENT, site_name="Custom roof", latitude=31.0123456789, city_id="295328")
        flow, site = await open_site(module, "en", custom)
        assert await finish(flow, await flow.async_step_site(site["data_schema"]({}))) == custom
        place = await choose(flow)
        picker = await flow.async_step_place(place["data_schema"]({}))
        assert "Custom roof" in picker["data_schema"]({})["city"]
        assert await finish(flow, await flow.async_step_city_picker(picker["data_schema"]({}))) == custom
        coords = {k: CURRENT[k] for k in ("latitude", "longitude", "time_zone", "panel_groups", "balance")}
        flow, site = await open_site(module, "he", coords)
        assert "31.07079" in site["description_placeholders"]["saved_location"]
        assert not saved_place(coords)
        assert await finish(flow, await flow.async_step_site(site["data_schema"](SENSORS))) == dict(coords, **SENSORS)
        assert not (await choose(flow))["data_schema"]({ "country": "" })["country"]
    asyncio.run(run())


def test_change_country_cancel_reload_and_late_response(monkeypatch):
    module = load_flow(monkeypatch)
    other = dict(CITY, key="123", name="Example", country_code="GB", aliases=[],
                 time_zone="Europe/London", latitude=51.5, longitude=-0.1)

    async def run():
        flow, _ = await open_site(module, "ru")
        await choose(flow)
        gate = asyncio.Event()

        async def slow(hass):
            await gate.wait()
            return {"IL": [CITY]}
        module.async_city_catalog = slow
        old = asyncio.create_task(flow.async_step_place({"country": "IL"}))
        await asyncio.sleep(0)
        module.async_city_catalog = AsyncMock(return_value={"GB": [other, CITY]})
        new = await flow.async_step_place({"country": "GB"})
        gate.set()
        await old
        assert list(flow._catalog_places) == ["123"]
        assert not any("Dimona" in o["value"] for o in field(new, "city").config["options"])
        assert (await flow.async_step_city_picker({"city": "123"}))["step_id"] == "city_confirm"
        assert flow.config_entry.options == CURRENT
        assert (await flow.async_step_city_confirm({"search_again": True}))["step_id"] == "place"
        assert flow.config_entry.options == CURRENT
        await flow.async_step_place({"country": "GB"})
        await flow.async_step_city_picker({"city": "123"})
        updated = await finish(flow, await flow.async_step_city_confirm({}))
        assert updated["balance"] == CURRENT["balance"]
        assert updated["time_zone"] == "Europe/London" and updated["city_id"] == "123"
        assert updated["country_code"] == updated["country"] == "GB"
        reopened, _ = await open_site(module, "ru", updated)
        place = await choose(reopened)
        city = await reopened.async_step_place(place["data_schema"]({}))
        assert "Example" in city["data_schema"]({})["city"]
    asyncio.run(run())


@pytest.mark.parametrize("lang", NAMES)
def test_geocoder_language_duplicates_ambiguity_and_errors(monkeypatch, lang):
    module = load_flow(monkeypatch)
    async def run():
        for script, query in NAMES.items():
            flow, _ = await open_site(module, lang)
            await choose(flow)
            response = flow.hass.session.get.return_value.__aenter__.return_value
            response.raise_for_status = Mock()
            requested = lang if script == "en" else script
            city = dict(CITY, name=NAMES[requested], id=295328, timezone=CITY["time_zone"])
            response.json = AsyncMock(side_effect=[{"results": [city, city, dict(city, country_code="GB")]},
                                                    dict(city, name=NAMES[lang])])
            result = await flow.async_step_place({"country": "IL", "city_query": query})
            assert result["step_id"] == "city_result" and list(flow._places) == ["295328"]
            assert flow.hass.session.get.call_args_list[0].kwargs["params"]["language"] == requested
            assert flow._places["295328"]["name"] == NAMES[lang]
            response.json = AsyncMock(return_value={"results": [city, dict(city, id=55, latitude=32)]})
            result = await flow.async_step_place({"country": "IL", "city_query": query})
            assert len(field(result, "city").config["options"]) == 2
            assert flow.config_entry.options == CURRENT
            response.json = AsyncMock(return_value={})
            result = await flow.async_step_place({"country": "IL", "city_query": query})
            assert result["errors"]["base"] == "city_not_found"
            response.json.side_effect = asyncio.TimeoutError()
            result = await flow.async_step_place({"country": "IL", "city_query": query})
            assert result["errors"]["base"] == "city_search_failed"
            assert not flow.hass.config_entries.async_update_entry.called
    asyncio.run(run())
