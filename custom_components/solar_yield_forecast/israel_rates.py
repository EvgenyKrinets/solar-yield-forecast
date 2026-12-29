"""Read Israel's domestic price, system fee and VAT from official publications.

All network requests use fixed endpoints or a restricted government PDF path.
The off-loop parser fails closed on unknown layouts or ambiguous amounts.
"""
from __future__ import annotations

import asyncio
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from html import unescape
from io import BytesIO
import json
import re
from urllib.parse import urljoin

CONFIG = "https://www.gov.il/ContentpageWebApi/client-config.js"
PAGES = "https://openapi-gc.digital.gov.il/pub/cio/govil/rest/contentpage/v1/api/content-pages/"
VAT_URL = "https://www.gov.il/he/pages/vat-history"
INDEX_URL = "https://www.gov.il/he/pages/idkun_medadim"
PDF_URL = re.compile(r"https://www\.gov\.il/BlobFolder/(?:generalpage/idkun_medadim|policy/\d+)/he/[\w.-]+\.pdf", re.I)
DATE = re.compile(r"\b(\d{1,2})[./](\d{1,2})[./](20\d{2}|\d{2})\b")
MONEY = r"\d{1,3}\.\d{2}"


def _one(matches):
    if len(matches) != 1:
        raise ValueError("Missing or ambiguous publication field")
    return matches[0]


def _text(value):
    return " ".join(unescape(re.sub(r"<[^>]*>", "", value)).split())


def _date(parts):
    day, month, year = map(int, parts)
    return date(year + 2000 if year < 100 else year, month, day)


def _sections(data, office):
    if data["officeUrlName"] != office:
        raise ValueError("Unexpected authority")
    return "\n".join(s["sectionData"] for s in data["contentMain"]["htmlContents"])


def publications(data):
    """Use the effective date in the table and link, never the PDF file name."""
    rows = {}
    for row in re.findall(r"<tr\b[^>]*>(.*?)</tr>", _sections(data, "the_electricity_authority"), re.I | re.S):
        cells = re.findall(r"<td\b[^>]*>(.*?)</td>", row, re.I | re.S)
        if len(cells) < 2:
            continue
        month = re.fullmatch(r"(\d{1,2})[./](20\d{2})", _text(cells[0]))
        if not month:
            continue
        label = _text(cells[1])
        if "נספח" not in label or "שימוע" in label or "טיוט" in label:
            continue
        effective = _date(_one(DATE.findall(label)))
        if (effective.month, effective.year) != tuple(map(int, month.groups())):
            raise ValueError("Inconsistent effective month")
        href = _one(re.findall(r"""href\s*=\s*["']([^"']+)["']""", cells[1], re.I))
        url = urljoin(INDEX_URL, unescape(href))
        if not PDF_URL.fullmatch(url) or rows.setdefault(effective, url) != url:
            raise ValueError("Invalid publication link")
    if not rows:
        raise ValueError("No tariff tables")
    return rows


def vat_history(data):
    """Read dated changes newest first. Do not mistake the original 1976 rate for today's."""
    html = _sections(data, "israel_tax_authority")
    items = re.findall(r"<li\b[^>]*>(.*?)</li>", html, re.I | re.S)
    rates = {}
    for raw in items:
        line = _text(raw).replace("״", '"')
        if 'מע"מ' not in line:
            raise ValueError("Unexpected VAT line")
        parts = _one(DATE.findall(line))
        if len(parts[2]) == 2 and int(parts[2]) >= 70:
            break
        effective = _date(parts)
        value = Decimal(_one(re.findall(r"(\d{1,2}(?:\.\d+)?)\s*%", line)))
        if not 0 < value < 40 or effective in rates:
            raise ValueError("Invalid VAT change")
        rates[effective] = value
    if not rates:
        raise ValueError("VAT changes unavailable")
    return rates


def parse_tables(uniform, system):
    """Read 5.3-1 and 8.1-1. The domestic row was added to 8.1-1 in 2027."""
    uniform, system = (" ".join(s.replace("״", '"').split()) for s in (uniform, system))
    if not re.search(r"לוח\s*(?:5\.3\s*-\s*1|1\s*-\s*5\.3)\s*:", uniform):
        raise ValueError("Uniform price table missing")
    if not re.search(r"לוח\s*(?:1\s*-\s*8\.1|8\.1\s*-\s*1)\s*\)?:", system):
        raise ValueError("System tariff table missing")
    header, prices = _one(re.findall(
        r"תעריפים אחידים\s+(.*?)רכיב משתנה\s*:?\s*אגורות[^\d]+?([\d. ]+)רכיב קבוע", uniform
    ))
    fields = prices.split()
    if not header.rstrip().endswith("ביתי") or len(fields) != 6 or not all(re.fullmatch(MONEY, x) for x in fields):
        raise ValueError("Unexpected domestic columns")
    energy = Decimal(fields[-1])
    summary = uniform.split("לצרכן הביתי")[-1]
    total = Decimal(_one(re.findall(r'סה"כ\s+(' + MONEY + ')', summary)))
    if energy != total or not 10 <= energy <= 200:
        raise ValueError("Domestic price and total do not agree")
    base, split, special = _one(re.findall(
        r'סה"כ\s+(' + MONEY + r')((?:\s+' + MONEY + r'){3})\s+(.*?)תעריף חברתי', system
    ))
    if abs(sum(map(Decimal, split.split())) - Decimal(base)) > Decimal("0.03"):
        raise ValueError("System price and components do not agree")
    # A row for general customers alone is NOT the residential price.
    fee = Decimal(base)
    if special:
        if "לצרכנים" not in special or "כללי" not in special:
            raise ValueError("Unknown system tariff category")
        special_price = Decimal(_one(re.findall(MONEY, special)))
        if "ביתי" in special:
            fee = special_price
            if fee != Decimal(_one(re.findall("מערכתי (" + MONEY + ")", summary))):
                raise ValueError("Residential system fee does not agree")
        elif "בתעריף צריכה" not in special:
            raise ValueError("Unrecognised general tariff")
    if not 0 < fee < energy:
        raise ValueError("Invalid system fee")
    return energy, fee


def parse_pdf(blob, effective):
    """Called only in an executor. Layout mode avoids reordered RTL date digits."""
    from pypdf import PdfReader
    if not blob.startswith(b"%PDF-"):
        raise ValueError("Expected a PDF")
    doc = PdfReader(BytesIO(blob))
    if doc.is_encrypted or not 3 <= len(doc.pages) <= 20:
        raise ValueError("Unexpected tariff annex")
    header = doc.pages[0].extract_text(extraction_mode="layout")[:220]
    if _date(_one(DATE.findall(header))) != effective:
        raise ValueError("PDF and index dates disagree")
    pages = [p.extract_text() for p in doc.pages]
    return parse_tables(_one([p for p in pages if "תעריפים אחידים" in p]),
                        _one([p for p in pages if "התעריף המערכתי" in p]))


def _active(rows, day):
    return max(d for d in rows if d <= day)


def timeline(tariffs, vat, today):
    """Combine price and VAT changes even when only one of them changes."""
    start = max(_active(tariffs, today), _active(vat, today))
    dates = sorted({start} | {d for d in (*tariffs, *vat) if d > today})
    result = []
    for day in dates:
        price_date = _active(tariffs, day)
        energy, fee, url = tariffs[price_date]
        tax = vat[_active(vat, day)]
        result.append(dict(effective=day.isoformat(), energy=str(energy), fee=str(fee),
                           vat=format(tax.normalize(), "f"),
                           source=url))
    return result


def prices(row, day_discount, night_discount):
    """Convert agorot to ILS. Round retail price before supplier discounts."""
    multiplier = (1 + Decimal(row["vat"]) / 100) / 100
    base = (Decimal(row["energy"]) * multiplier).quantize(Decimal(".0001"), ROUND_HALF_UP)

    def discounted(percent):
        pct = Decimal(str(percent))
        if not 0 <= pct <= 100:
            raise ValueError("Invalid supplier discount")
        return float((base * (1 - pct / 100)).quantize(Decimal(".000001"), ROUND_HALF_UP))

    return dict(day=discounted(day_discount), night=discounted(night_discount),
                fine=float((Decimal(row["fee"]) * multiplier).quantize(Decimal(".000001"), ROUND_HALF_UP)))


async def _download(session, url, limit, headers=None):
    async with asyncio.timeout(22):
        async with session.get(url, headers=headers, allow_redirects=False) as response:
            if response.status != 200:
                raise ValueError(f"Government publication HTTP {response.status}")
            body = bytearray()
            async for chunk in response.content.iter_chunked(65536):
                body.extend(chunk)
                if len(body) > limit:
                    raise ValueError("Oversized publication")
            return bytes(body)


async def fetch_rates(session, executor, today):
    """Use the same public page configuration as gov.il. No station data is sent."""
    config = (await _download(session, CONFIG, 32768)).decode("utf-8-sig")
    # Read only the public client identifier. Never evaluate scripts or follow a supplied API host.
    client = _one(re.findall(r'"clientId"\s*:\s*"([A-Za-z0-9_-]{10,128})"', config))
    async def page(slug):
        return json.loads(await _download(session, PAGES + slug + "?culture=he", 1024 * 1024,
                                          {"x-client-id": client}))

    index = publications(await page("idkun_medadim"))
    vat = vat_history(await page("vat-history"))
    current = _active(index, today)
    if (today - current).days > 370:
        raise ValueError("Stale or unexpected publication index")
    tables = {}
    # Bound total traffic without restricting which future months can appear.
    remaining = 32 * 1024 * 1024
    for day, url in sorted(index.items()):
        if day >= current:
            blob = await _download(session, url, min(remaining, 5 * 1024 * 1024))
            remaining -= len(blob)
            energy, fee = await executor(parse_pdf, blob, day)
            tables[day] = energy, fee, url
    return timeline(tables, vat, today)
