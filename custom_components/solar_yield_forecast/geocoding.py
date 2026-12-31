"""Validation and presentation helpers for Open-Meteo place search."""
from __future__ import annotations

from math import isfinite
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def normalized_locations(payload):
    """Return only complete, safe WGS84/IANA location results."""
    if not isinstance(payload, dict):
        return []
    results = []
    seen = set()
    items = payload.get("results")
    for item in items if isinstance(items, list) else []:
        try:
            latitude = float(item["latitude"])
            longitude = float(item["longitude"])
            if not isinstance(item["name"], str) or not isinstance(item["timezone"], str):
                continue
            name = item["name"].strip()
            timezone = str(item["timezone"]).strip()
            country_code = str(item["country_code"]).strip().upper()
            ZoneInfo(timezone)
            city_id = str(item["id"])
        except (KeyError, TypeError, ValueError, OverflowError, ZoneInfoNotFoundError):
            continue
        if (
            not city_id.isascii() or not city_id.isdecimal() or int(city_id) <= 0
            or not name
            or not timezone
            or len(country_code) != 2 or not country_code.isascii() or not country_code.isalpha()
            or not isfinite(latitude)
            or not isfinite(longitude)
            or not -90 <= latitude <= 90
            or not -180 <= longitude <= 180
        ):
            continue
        key = city_id
        if (country_code, key) in seen:
            continue
        seen.add((country_code, key))
        results.append({
            "key": key,
            "name": name,
            "latitude": latitude,
            "longitude": longitude,
            "time_zone": timezone,
            "country_code": country_code,
            "country": str(item.get("country") or country_code).strip(),
            "admin1": str(item.get("admin1") or "").strip(),
        })
    return results


def location_label(location):
    """Build an unambiguous label for the Home Assistant result selector."""
    area = ", ".join(
        part for part in (location.get("admin1"), location.get("country")) if part
    )
    suffix = f" — {area}" if area else ""
    return (
        f"{location['name']}{suffix} · "
        f"{location['latitude']:.5f}, {location['longitude']:.5f} · "
        f"{location['time_zone']}"
    )
