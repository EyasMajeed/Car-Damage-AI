"""Repair cost estimation for detected car damage.

The prices come from three CSV files exported from the team's price sheet:

- prices.csv: repair and labour prices by part group, damage type and severity
- part_prices.csv: new part prices for four common sedans (used for replacements)
- part_mapping.csv: maps each part name from the parts model to a price group

Main entry point: estimate(part, damage_type, area_percent).
Every returned price comes from the tables. If no price is found, the result says so.
"""

import csv
import os
from functools import lru_cache

DATA_DIR = os.path.dirname(os.path.abspath(__file__))

# Severity limits, as a percentage of the part covered by the damage.
MINOR_BELOW = 20
SEVERE_ABOVE = 50

BODY_DAMAGE = {"dent", "scratch", "crack"}
ALWAYS_REPLACED = {"glass_shatter", "lamp_broken"}
GLASS_GROUPS = {"windshield", "rear_windshield"}


def _number(text):
    """Parse a price cell such as '1,000' or '494.50'. Returns None if empty or not a number."""
    text = (text or "").strip().replace(",", "").replace("٬", "").replace("٫", ".")
    try:
        return float(text)
    except ValueError:
        return None


@lru_cache(maxsize=None)
def _load(data_dir):
    def read(name):
        with open(os.path.join(data_dir, name), newline="", encoding="utf-8") as f:
            return list(csv.DictReader(f))

    mapping = {row["model_part"]: row["part_group"] for row in read("part_mapping.csv")}
    return read("prices.csv"), read("part_prices.csv"), mapping


def severity_from_area(area_percent):
    """Turn the damaged area (0 to 100 % of the part) into minor, moderate or severe."""
    if area_percent < MINOR_BELOW:
        return "minor"
    if area_percent <= SEVERE_ABOVE:
        return "moderate"
    return "severe"


def _find_price(prices, group, damage_type, severity):
    """Best matching row in prices.csv. Exact damage type and severity beat 'any'."""
    best, best_score = None, -1
    for row in prices:
        if row["part_group"] != group:
            continue
        types = [t.strip() for t in row["damage_type"].split(",")]
        if damage_type in types:
            type_score = 2
        elif "any" in types:
            type_score = 1
        else:
            continue
        if row["severity"] == severity:
            sev_score = 2
        elif row["severity"] == "any":
            sev_score = 1
        else:
            continue
        score = type_score * 10 + sev_score
        if score > best_score and _number(row["min_price_sar"]) is not None:
            best, best_score = row, score
    return best


def _part_price_range(part_prices, group):
    """Lowest aftermarket to highest genuine price for a part group, across all cars."""
    lows, highs, sources = [], [], []
    for row in part_prices:
        if row["part_group"] != group:
            continue
        low, high = _number(row["aftermarket_price_sar"]), _number(row["genuine_price_sar"])
        if low is None and high is None:
            continue
        lows.append(low if low is not None else high)
        highs.append(high if high is not None else low)
        sources.append({"source": row["source"], "url": row.get("url", ""), "car": row["car"]})
    if not lows:
        return None
    return min(lows), max(highs), sources


def _row_source(row):
    return {"source": row["source"], "url": row["url"]}


def _result(severity, action, low=None, high=None, sources=None, note=""):
    return {
        "severity": severity,
        "action": action,
        "min_sar": round(low, 2) if low is not None else None,
        "max_sar": round(high, 2) if high is not None else None,
        "sources": sources or [],
        "note": note,
    }


def _no_price(severity, note):
    return _result(severity, "no price available", note=note)


def _part_price_for(part_prices, part, group):
    """Part prices for the exact model part (e.g. rear_bumper) if listed, otherwise for its group."""
    return _part_price_range(part_prices, part) or _part_price_range(part_prices, group)


def _replace_part(part_prices, part, group, severity, note=""):
    found = _part_price_for(part_prices, part, group)
    if found is None:
        return _no_price(severity, f"No part price available for {group}.")
    low, high, sources = found
    return _result(severity, "replace", low, high, sources, note or "Part price only, fitting labour not included.")


def estimate(part, damage_type, area_percent, data_dir=DATA_DIR):
    """Estimate the repair cost of one damage.

    part: part name from the parts model, for example "front_bumper"
    damage_type: dent, scratch, crack, glass_shatter, lamp_broken or tire_flat
    area_percent: damaged area as a percentage of the part (0 to 100)

    Returns a dict with severity, action, min_sar, max_sar, sources and note.
    """
    prices, part_prices, mapping = _load(data_dir)
    severity = severity_from_area(area_percent)
    group = mapping.get(part, "generic")

    if group == "none":
        return _no_price(severity, f"{part} is not priced.")

    if damage_type in ALWAYS_REPLACED:
        return _replace_part(part_prices, part, group, severity)

    if damage_type == "tire_flat":
        row = _find_price(prices, "wheel", "tire_flat", "any")
        if row is None:
            return _no_price(severity, "No tire price available.")
        return _result(severity, row["action"], _number(row["min_price_sar"]),
                       _number(row["max_price_sar"]), [_row_source(row)], row["notes"])

    if group in GLASS_GROUPS and damage_type == "crack":
        if severity == "minor":
            row = _find_price(prices, "windshield", "crack", "minor")
            if row is not None:
                return _result(severity, "repair", _number(row["min_price_sar"]),
                               _number(row["max_price_sar"]), [_row_source(row)], row["notes"])
        return _replace_part(part_prices, part, group, severity)

    if damage_type not in BODY_DAMAGE:
        return _no_price(severity, f"Unknown damage type: {damage_type}.")

    row = _find_price(prices, group, damage_type, severity)
    note = ""
    if row is None:
        row = _find_price(prices, "generic", damage_type, severity)
        note = f"No price for {group}, general price used. "
    if row is None:
        return _no_price(severity, f"No price for {damage_type} on {group}.")

    low, high = _number(row["min_price_sar"]), _number(row["max_price_sar"])
    sources = [_row_source(row)]

    if row["action"] == "replace" and group != "generic":
        found = _part_price_for(part_prices, part, group)
        if found is None:
            return _result(severity, "replace", low, high, sources,
                           note + "Labour only, the part price is not available yet.")
        part_low, part_high, part_sources = found
        return _result(severity, "replace", low + part_low, high + part_high,
                       sources + part_sources, note + "Labour plus the new part.")

    return _result(severity, row["action"], low, high, sources, (note + row["notes"]).strip())
