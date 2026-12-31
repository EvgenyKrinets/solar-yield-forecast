"""Resolve user input to stable IDs. Never use a translated label as a location."""
from __future__ import annotations

import unicodedata

from .countries import COUNTRIES
from .geocoding import location_label


def normalized(text):
    value = unicodedata.normalize("NFKD", str(text or "")).casefold()
    return " ".join("".join(c for c in value if unicodedata.category(c) not in ("Mn", "Cf")).split())


def language(text, fallback="en"):
    if any("\u0590" <= c <= "\u05ff" for c in text):
        return "he"
    if any("а" <= c <= "я" or c == "ё" for c in text.casefold()):
        return "ru"
    if any("a" <= c <= "z" for c in normalized(text)):
        return "en"
    return fallback


def country_name(code, lang):
    names = COUNTRIES.get(code)
    return names[{"ru": 1, "he": 2}.get(lang, 0)] if names else code


def country_options(lang):
    results = []
    for code, names in COUNTRIES.items():
        parts = dict.fromkeys((country_name(code, lang), code, *names))
        label = " · ".join(parts)
        results.append({"value": label, "label": label})
    return sorted(results, key=lambda item: normalized(item["label"]))


def country_id(text):
    parts = str(text or "").split(" · ")
    key = normalized(parts[0])
    if len(parts) > 1:
        code = parts[1]
        if code not in COUNTRIES or set(parts) != {code, *COUNTRIES[code]}:
            return None
        return code
    if key.upper() in COUNTRIES:
        return key.upper()
    matches = {code for code, names in COUNTRIES.items()
               if key in (normalized(name) for name in (code, *names))}
    return next(iter(matches)) if len(matches) == 1 else None


def display_place(place, lang):
    """Prefer a supplied alias in the requested script, retaining every searchable spelling."""
    names = list(dict.fromkeys([place["name"], *place.get("aliases", [])]))
    name = next((n for n in names if language(n, "") == lang), names[0])
    other = " / ".join(n for n in names if n != name)
    return location_label(dict(place, name=name + (" / " + other if other else ""),
                               country=country_name(place["country_code"], lang)))


def saved_place(current):
    """Coordinates or HA home alone cannot identify a city."""
    if current.get("location_method") != "city":
        return None
    code = country_id(current.get("country_code") or current.get("country"))
    if not code or not current.get("site_name") or not current.get("time_zone"):
        return None
    if any(current.get(k) is None for k in ("latitude", "longitude")):
        return None
    return dict(key=str(current.get("city_id") or "saved"), name=current["site_name"],
                country_code=code, time_zone=current["time_zone"], saved=True,
                latitude=current["latitude"], longitude=current["longitude"])


def same_place(saved, item):
    if not saved or saved["country_code"] != item["country_code"]:
        return False
    if saved["key"] != "saved":
        return saved["key"] == item["key"]
    names = [item["name"], *item.get("aliases", [])]
    return (normalized(saved["name"]) in {normalized(n) for n in names}
            and saved["time_zone"] == item["time_zone"]
            and all(saved[k] == item[k] for k in ("latitude", "longitude")))
