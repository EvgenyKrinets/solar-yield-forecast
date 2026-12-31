"""Regression tests for the Home Assistant options-flow lifecycle."""

from __future__ import annotations

import ast
from pathlib import Path


CONFIG_FLOW = (
    Path(__file__).parents[1]
    / "custom_components"
    / "solar_yield_forecast"
    / "config_flow.py"
)


def _class(tree: ast.Module, name: str) -> ast.ClassDef:
    return next(
        node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == name
    )


def test_options_flow_uses_config_entry_injected_by_home_assistant() -> None:
    """The flow must not expect ConfigEntry during object construction."""
    tree = ast.parse(CONFIG_FLOW.read_text(encoding="utf-8"))
    config_flow = _class(tree, "SolarYieldConfigFlow")
    options_flow = _class(tree, "SolarYieldOptionsFlow")

    factory = next(
        node
        for node in config_flow.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name == "async_get_options_flow"
    )
    created = next(
        node.value
        for node in ast.walk(factory)
        if isinstance(node, ast.Return) and isinstance(node.value, ast.Call)
    )
    assert created.args == []
    assert created.keywords == []

    constructor = next(
        node
        for node in options_flow.body
        if isinstance(node, ast.FunctionDef) and node.name == "__init__"
    )
    assert [argument.arg for argument in constructor.args.args] == ["self"]

    init_step = next(
        node
        for node in options_flow.body
        if isinstance(node, ast.AsyncFunctionDef) and node.name == "async_step_init"
    )
    assert any(
        isinstance(node, ast.Attribute)
        and isinstance(node.value, ast.Name)
        and node.value.id == "self"
        and node.attr == "config_entry"
        for node in ast.walk(init_step)
    )


def test_number_selectors_use_home_assistant_compatible_configuration() -> None:
    """Coordinate precision and optional units must pass HA selector validation."""
    source = CONFIG_FLOW.read_text(encoding="utf-8")

    assert '_number(-90, 90, "any", "°")' in source
    assert '_number(-180, 180, "any", "°")' in source
    assert "0.00001" not in source
    assert 'if unit is not None:' in source


def test_home_assistant_location_is_default_and_manual_fallback_remains() -> None:
    source = CONFIG_FLOW.read_text(encoding="utf-8")

    assert "options = country_options(" in source
    assert "API_GEOCODING" in source
    assert "async_step_city_result" in source
    assert "async_step_city_confirm" in source
    assert 'place["latitude"]' in source
    assert 'p["country_code"] == code' in source
    assert "_site_from_home" in source
    assert "hass.config.latitude" in source
    assert "hass.config.longitude" in source
    assert "_home_placeholders" in source
    assert "async_step_manual" in source
    assert "CONF_MANUAL_COORDINATES" in source
    assert 'step_id="user"' in source
    assert 'step_id="init"' in source


def _options_flow(**extra):
    from types import SimpleNamespace
    from test_model import BASE
    from solar_yield_forecast.balance import METERS, settings

    cls = _class(ast.parse(CONFIG_FLOW.read_text(encoding="utf-8")), "SolarYieldOptionsFlow")
    cls.bases = []
    env = {"settings": settings, "METERS": METERS, "CONF_PANEL_GROUPS": "panel_groups", **extra}
    exec(compile(ast.Module([cls], type_ignores=[]), str(CONFIG_FLOW), "exec"), env)
    flow = env["SolarYieldOptionsFlow"]()
    entry = SimpleNamespace(data={"daily_sensor": "sensor.original"},
                            options={"site_name": "roof", "balance": {"target1": 800}})
    flow.config_entry = entry
    flow.async_show_menu = lambda **kwargs: kwargs
    def update(item, *, options):
        assert item is entry
        item.options = options
    flow.hass = SimpleNamespace(config_entries=SimpleNamespace(async_update_entry=update))
    return flow


def test_confirm_saves_each_section_before_returning_to_menu():
    """Exercise the options methods with HA's synchronous entry update contract."""
    import asyncio
    flow = _options_flow()
    entry = flow.config_entry
    menu = asyncio.run(flow.async_step_init())
    assert menu["step_id"] == "init"
    economics = dict(cost=90000, bat=30000, capacity=40, usable=36, commissioned="2026-01-01")
    assert asyncio.run(flow.async_step_economics(economics)) == menu
    assert entry.options["balance"]["usable"] == 36
    assert asyncio.run(flow.async_step_targets({"target2": 900})) == menu
    assert asyncio.run(flow.async_step_meters({"grid_import": "sensor.in"})) == menu
    assert flow._balance["target1"] == 800
    assert flow._balance["target2"] == 900
    assert flow._balance["cost"] == 90000
    assert flow._balance["grid_import"] == "sensor.in"
    assert entry.options["site_name"] == "roof"
    flow._site = {"site_name": "west"}
    flow._groups = [{"count": 5}]
    assert asyncio.run(flow.async_step_summary({})) == menu
    assert entry.options["site_name"] == "west"
    assert entry.options["balance"]["cost"] == 90000
    assert entry.data == {"daily_sensor": "sensor.original"}


def test_israel_tariffs_menu_localization():
    import json
    folder = CONFIG_FLOW.parent
    for path in [folder / "strings.json", *(folder / "translations").glob("*.json")]:
        steps = json.loads(path.read_text(encoding="utf-8"))["options"]["step"]
        main = steps["init"]["menu_options"]
        assert not {"tariff_watch", "tariff_review"}.intersection(main)
        group = steps["israel_tariffs"]
        assert main["israel_tariffs"] == group["title"]
        assert group["menu_options"] == {
            key: steps[key]["title"] for key in ("tariff_watch", "tariff_review")
        }
        if path.stem == "ru":
            assert group["title"] == "Тарифы Израиля"
            assert list(group["menu_options"].values()) == [
                "Настройки мониторинга", "Подтверждение новых тарифов"
            ]


def test_all_fields_have_localized_help():
    import json
    folder = CONFIG_FLOW.parent
    for path in [folder / "strings.json", *(folder / "translations").glob("*.json")]:
        catalog = json.loads(path.read_text(encoding="utf-8"))
        for section in ("config", "options"):
            for step in catalog[section]["step"].values():
                for key in step.get("data", {}):
                    assert step["data_description"][key].strip(), (path, key)


def test_optimizer_options_preserve_legacy_rates_and_support_explicit_zero():
    """The model options should survive unrelated saves, even without an SOC sensor."""
    import asyncio

    async def run():
        flow = _options_flow()
        menu = await flow.async_step_init()
        assert "optimizer" in menu["menu_options"]
        assert "optimizer" not in flow.config_entry.data
        values = {"reserve_pct": 0, "switch_threshold": 0}
        assert await flow.async_step_optimizer(values) == menu
        await flow.async_step_targets({"target2": 950})
        options = flow.config_entry.options["balance"]
        assert options["target1"] == 800
        assert options["target2"] == 950
        assert options["reserve_pct"] == 0
        assert options["switch_threshold"] == 0
        assert options["soc_sensor"] is None
        assert options["reserve_sensor"] is None

    asyncio.run(run())


def test_optimizer_menu_labels_help_and_validation_are_translated():
    import json

    base = CONFIG_FLOW.parent
    for path in [base / "strings.json", *(base / "translations").glob("*.json")]:
        options = json.loads(path.read_text(encoding="utf-8"))["options"]
        steps = options["step"]
        optimizer = steps["optimizer"]
        assert steps["init"]["menu_options"]["optimizer"] == optimizer["title"]
        assert set(optimizer["data"]) == {"reserve_pct", "reserve_sensor", "switch_threshold", "soc_sensor",
                                          "solar_goal_pct", "permitted_kw"}
        assert set(optimizer["data_description"]) == set(optimizer["data"])
        assert not set(optimizer["data"]).intersection(steps["economics"]["data"])
        for error in ("invalid_optimizer_limits", "invalid_soc_sensor", "invalid_reserve_sensor"):
            assert options["error"][error]
