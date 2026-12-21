"""Competitor price comparison built only from a scan's saved observation rows.

Nothing here calls Apify or invents values: a figure is computed only from
fields the actor returned. Products are matched across platforms and localities
by brand + normalized name + pack size, which is a heuristic, so the report
says so and keeps product links for checking.
"""
from __future__ import annotations

import csv
import io
import re
from collections import Counter, defaultdict
from statistics import median
from typing import Any, Iterable

LIMIT_BRANDS = 60
LIMIT_GAPS = 40

_NUMBER = re.compile(r"-?\d+(?:\.\d+)?")
_PACK = re.compile(
    r"(?:(?P<count>\d+)\s*[x×*]\s*)?(?P<qty>\d+(?:\.\d+)?)\s*"
    r"(?P<unit>kg|kgs|g|gm|gms|gram|grams|mg|l|ltr|litre|liter|litres|liters|ml|pcs|pc|pieces|piece|units|unit|sheets|rolls|n)\b",
    re.IGNORECASE,
)
_PACK_OF = re.compile(r"pack\s+of\s+(\d+)", re.IGNORECASE)
_UNIT_BASE = {
    "kg": ("g", 1000), "kgs": ("g", 1000), "g": ("g", 1), "gm": ("g", 1), "gms": ("g", 1),
    "gram": ("g", 1), "grams": ("g", 1), "mg": ("g", 0.001),
    "l": ("ml", 1000), "ltr": ("ml", 1000), "litre": ("ml", 1000), "liter": ("ml", 1000),
    "litres": ("ml", 1000), "liters": ("ml", 1000), "ml": ("ml", 1),
    "pcs": ("pc", 1), "pc": ("pc", 1), "pieces": ("pc", 1), "piece": ("pc", 1),
    "units": ("pc", 1), "unit": ("pc", 1), "sheets": ("pc", 1), "rolls": ("pc", 1), "n": ("pc", 1),
}
PLATFORM_NAMES = {"blinkit": "Blinkit", "zepto": "Zepto", "instamart": "Instamart", "amazon": "Amazon", "flipkart": "Flipkart"}


def to_number(value: Any) -> float | None:
    """Parse 45, '45.5', '₹1,299' -> float. Booleans and blanks are not prices."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    match = _NUMBER.search(str(value).replace(",", ""))
    return float(match.group()) if match else None


def parse_pack(text: Any, weight_g: Any = None) -> tuple[float | None, str | None]:
    """Return (quantity, base unit) with units g, ml or pc, e.g. '2 x 200 ml' -> (400, 'ml')."""
    if text:
        raw = str(text)
        match = _PACK.search(raw)
        if match:
            base, factor = _UNIT_BASE[match.group("unit").lower()]
            count = int(match.group("count") or 1)
            pack_of = _PACK_OF.search(raw)
            if not match.group("count") and pack_of:
                count = int(pack_of.group(1))
            return round(float(match.group("qty")) * factor * count, 3), base
        pack_of = _PACK_OF.search(raw)
        if pack_of:
            return float(pack_of.group(1)), "pc"
    grams = to_number(weight_g)
    if grams and grams > 0:
        return grams, "g"
    return None, None


def unit_price(price: float | None, qty: float | None, unit: str | None) -> tuple[float | None, str | None]:
    """Price per 100 g / 100 ml / piece, so different pack sizes compare fairly."""
    if price is None or not qty or not unit or qty <= 0:
        return None, None
    if unit in ("g", "ml"):
        return round(price / qty * 100, 2), f"per 100 {unit}"
    return round(price / qty, 2), "per piece"


def infer_brand(brand: Any, title: Any) -> tuple[str, bool]:
    """Use the actor's brand; otherwise take the title's first word and flag it as inferred."""
    if isinstance(brand, str) and brand.strip():
        return brand.strip(), False
    words = re.findall(r"[A-Za-z0-9&'.-]+", str(title or ""))
    return (words[0].strip(".-").title(), True) if words else ("Not reported", True)


def _locality(item: dict[str, Any]) -> str:
    fields = item.get("normalized") or {}
    if fields.get("location_raw"):
        return str(fields["location_raw"])
    location = (item.get("run_scope") or {}).get("location")
    if isinstance(location, dict) and location.get("name"):
        return ", ".join(part for part in (location.get("name"), location.get("city")) if part)
    if isinstance(location, list) and len(location) == 1 and isinstance(location[0], dict):
        return ", ".join(part for part in (location[0].get("name"), location[0].get("city")) if part)
    if isinstance(location, list) and location:
        return "Multiple localities"
    return "National"


def _in_stock(value: Any) -> bool | None:
    if value in (1, True, "1", "true", "True", "IN_STOCK", "in_stock"):
        return True
    if value in (0, False, "0", "false", "False", "OUT_OF_STOCK", "out_of_stock"):
        return False
    return None


def _name_key(text: str) -> str:
    """Lower-cased name without pack-size text, which is compared separately."""
    stripped = _PACK_OF.sub(" ", _PACK.sub(" ", text))
    return " ".join(re.sub(r"[^a-z0-9]+", " ", stripped.lower()).split())


def flatten(items: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """One comparable row per saved observation."""
    rows = []
    for item in items:
        fields = item.get("normalized") or {}
        name = str(fields.get("product_name_raw") or fields.get("title") or "").strip()
        brand, inferred = infer_brand(fields.get("brand_raw"), name)
        price, mrp = to_number(fields.get("price_raw")), to_number(fields.get("mrp_raw"))
        discount = round((mrp - price) / mrp * 100, 1) if price is not None and mrp and mrp >= price else None
        pack_text = fields.get("pack_size_raw") or (name if item.get("platform") in ("amazon", "flipkart") else None)
        qty, unit = parse_pack(pack_text, fields.get("weight_g_raw"))
        per_unit, basis = unit_price(price, qty, unit)
        rows.append({
            "platform": item.get("platform") or "",
            "locality": _locality(item),
            "query": fields.get("query") or "",
            "product": name or "Product",
            "brand": brand,
            "brand_inferred": inferred,
            "pack": fields.get("pack_size_raw") or "",
            "pack_qty": qty,
            "pack_unit": unit,
            "price": price,
            "mrp": mrp,
            "discount_pct": discount,
            "unit_price": per_unit,
            "unit_basis": basis,
            "rating": to_number(fields.get("rating_raw")),
            "reviews": to_number(fields.get("review_count_raw")),
            "in_stock": _in_stock(fields.get("stock_status_raw")),
            "sponsored": _in_stock(fields.get("is_sponsored")),
            "url": item.get("source_url") or fields.get("url") or "",
            "observed_at": item.get("observed_at") or "",
        })
    return rows


def _median(values: list[float]) -> float | None:
    return round(median(values), 2) if values else None


def _stock_share(rows: list[dict[str, Any]]) -> float | None:
    known = [row["in_stock"] for row in rows if row["in_stock"] is not None]
    return round(sum(known) / len(known) * 100) if known else None


def _unit_summary(rows: list[dict[str, Any]]) -> tuple[float | None, str | None]:
    bases = Counter(row["unit_basis"] for row in rows if row["unit_price"] is not None)
    if not bases:
        return None, None
    basis = bases.most_common(1)[0][0]
    return _median([row["unit_price"] for row in rows if row["unit_basis"] == basis]), basis


def build_report(items: Iterable[dict[str, Any]]) -> dict[str, Any]:
    rows = flatten(items)
    priced = [row for row in rows if row["price"] is not None]

    by_brand: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in priced:
        by_brand[row["brand"].lower()].append(row)
    brands = []
    for group in by_brand.values():
        prices = [row["price"] for row in group]
        per_unit, basis = _unit_summary(group)
        ratings = [row["rating"] for row in group if row["rating"] is not None]
        brands.append({
            "brand": Counter(row["brand"] for row in group).most_common(1)[0][0],
            "inferred": all(row["brand_inferred"] for row in group),
            "listings": len(group),
            "platforms": sorted({row["platform"] for row in group}),
            "localities": len({row["locality"] for row in group}),
            "min_price": min(prices), "median_price": _median(prices), "max_price": max(prices),
            "median_discount_pct": _median([row["discount_pct"] for row in group if row["discount_pct"] is not None]),
            "median_unit_price": per_unit, "unit_basis": basis,
            "avg_rating": round(sum(ratings) / len(ratings), 2) if ratings else None,
            "in_stock_pct": _stock_share(group),
        })
    brands.sort(key=lambda row: (-row["listings"], row["brand"].lower()))

    by_market: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        by_market[(row["platform"], row["locality"])].append(row)
    markets = []
    for (platform, locality), group in sorted(by_market.items()):
        priced_group = [row for row in group if row["price"] is not None]
        cheapest = min(priced_group, key=lambda row: row["price"]) if priced_group else None
        markets.append({
            "platform": platform, "locality": locality, "listings": len(group),
            "brands": len({row["brand"].lower() for row in group}),
            "median_price": _median([row["price"] for row in priced_group]),
            "median_discount_pct": _median([row["discount_pct"] for row in group if row["discount_pct"] is not None]),
            "in_stock_pct": _stock_share(group),
            "cheapest": {"product": cheapest["product"], "brand": cheapest["brand"], "price": cheapest["price"], "url": cheapest["url"]} if cheapest else None,
        })

    by_product: dict[tuple[str, str, Any, Any], list[dict[str, Any]]] = defaultdict(list)
    for row in priced:
        by_product[(row["brand"].lower(), _name_key(row["product"]), row["pack_qty"], row["pack_unit"])].append(row)
    gaps = []
    parity = 0
    for group in by_product.values():
        offers: dict[tuple[str, str], dict[str, Any]] = {}
        for row in group:  # keep the lowest price per platform x locality
            key = (row["platform"], row["locality"])
            if key not in offers or row["price"] < offers[key]["price"]:
                offers[key] = row
        if len(offers) < 2:
            continue
        ordered = sorted(offers.values(), key=lambda row: row["price"])
        low, high = ordered[0], ordered[-1]
        if high["price"] <= 0:
            continue
        if high["price"] == low["price"]:
            parity += 1  # matched, but no price difference to report
            continue
        gaps.append({
            "product": low["product"], "brand": low["brand"], "pack": low["pack"] or (f"{low['pack_qty']:g} {low['pack_unit']}" if low["pack_qty"] else ""),
            "offers": [{"platform": row["platform"], "locality": row["locality"], "price": row["price"], "mrp": row["mrp"], "in_stock": row["in_stock"], "url": row["url"]} for row in ordered],
            "min_price": low["price"], "max_price": high["price"],
            "spread": round(high["price"] - low["price"], 2),
            "spread_pct": round((high["price"] - low["price"]) / high["price"] * 100, 1),
            "cross_platform": len({row["platform"] for row in ordered}) > 1,
        })
    gaps.sort(key=lambda row: (-row["spread_pct"], -row["spread"]))

    all_prices = [row["price"] for row in priced]
    return {
        "summary": {
            "rows": len(rows), "priced_rows": len(priced),
            "platforms": sorted({row["platform"] for row in rows}),
            "localities": sorted({row["locality"] for row in rows}),
            "brands": len(by_brand),
            "median_price": _median(all_prices),
            "min_price": min(all_prices) if all_prices else None,
            "max_price": max(all_prices) if all_prices else None,
            "matched_products": len(gaps) + parity,
            "price_parity": parity,
        },
        "brands": brands[:LIMIT_BRANDS],
        "brands_total": len(brands),
        "markets": markets,
        "price_gaps": gaps[:LIMIT_GAPS],
        "price_gaps_total": len(gaps),
        "notes": [
            "Prices are as returned by each actor at scan time, in INR.",
            "Products are matched by brand, name and pack size; check the links before relying on a match.",
            "Brands marked inferred were read from the first word of the product title because the actor returned no brand.",
            "Amazon and Flipkart prices are national; quick-commerce prices are for the localities sent to each actor.",
        ],
    }


CSV_COLUMNS = ["platform", "locality", "query", "product", "brand", "brand_inferred", "pack", "pack_qty", "pack_unit",
               "price", "mrp", "discount_pct", "unit_price", "unit_basis", "rating", "reviews", "in_stock", "sponsored",
               "url", "observed_at"]


def to_csv(items: Iterable[dict[str, Any]]) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=CSV_COLUMNS, extrasaction="ignore")
    writer.writeheader()
    for row in flatten(items):
        # Neutralise spreadsheet formulas in scraped text.
        writer.writerow({key: (f"'{value}" if isinstance(value, str) and value[:1] in "=+-@" else value) for key, value in row.items()})
    return buffer.getvalue()
