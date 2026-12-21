"""Transparent, conservative scan estimates based on the supplied actor tests."""
from __future__ import annotations

import math
import os
import re
from pathlib import Path
from typing import Any

import yaml

from ..processors.field_maps import MAX_QUERIES_PER_RUN, location_issue
from .research import per_query_limit

BACKEND_ROOT = Path(__file__).resolve().parents[1]
PLATFORM_ORDER = ("blinkit", "zepto", "instamart", "amazon", "flipkart")
LOCAL_PLATFORMS = frozenset(("blinkit", "zepto", "instamart"))
ESTIMATE_BUFFER = 1.5


def load_config(name: str) -> dict[str, Any]:
    path = BACKEND_ROOT / "config" / name
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def _actor_rate(actor: dict[str, Any]) -> float:
    """USD per result: the current listed price, else the pilot-measured rate."""
    evaluation = actor.get("eval", {})
    if isinstance(evaluation.get("price_usd_per_result"), (int, float)):
        return max(0.0, float(evaluation["price_usd_per_result"]))
    for key, value in evaluation.items():
        match = re.fullmatch(r"cost_usd_per_(\d+)", key)
        if match and int(match.group(1)) > 0:
            return max(0.0, float(value) / int(match.group(1)))
    return 0.0


def _run_count(platform: str, query_count: int, location_count: int) -> int:
    """Actor runs the scan will start; mirrors research.build_actor_jobs."""
    query_runs = math.ceil(query_count / MAX_QUERIES_PER_RUN.get(platform, query_count))
    if platform == "zepto":
        return query_runs if location_count else 0
    if platform in LOCAL_PLATFORMS:
        return location_count * query_runs
    return query_runs


def estimate_scan(
    platforms: list[str],
    queries: list[str],
    locations: list[dict[str, Any]],
    max_items_per_query: int,
    spend_cap_usd: float,
) -> dict[str, Any]:
    """Estimate a run without claiming location-level coverage for national actors."""
    if not platforms or len(set(platforms)) != len(platforms):
        raise ValueError("Choose one or more unique platforms.")
    if any(platform not in PLATFORM_ORDER for platform in platforms):
        raise ValueError("One or more platforms are not supported.")
    if not queries or len(queries) > 10:
        raise ValueError("Choose between 1 and 10 search phrases.")
    if not 1 <= max_items_per_query <= 100:
        raise ValueError("Results per phrase must be between 1 and 100.")
    if not 0 < spend_cap_usd <= 100:
        raise ValueError("Budget must be greater than $0 and at most $100.")
    if any(platform in LOCAL_PLATFORMS for platform in platforms) and not locations:
        raise ValueError("Add at least one city locality for quick-commerce scans.")

    config = load_config("actors.yaml")
    actors = config.get("platforms", {})
    configured_cap = float(
        os.environ.get("SCOUTWISE_DEFAULT_RUN_CAP_USD")
        or config.get("guardrails", {}).get("spend_cap_usd", 5.0)
    )
    cap = min(float(spend_cap_usd), configured_cap)
    rows: list[dict[str, Any]] = []
    issues: list[str] = []
    estimated_total = 0.0
    buffered_total = 0.0

    for platform in PLATFORM_ORDER:
        if platform not in platforms:
            continue
        actor = actors[platform]
        request_limit = per_query_limit(actor, max_items_per_query)
        local = platform in LOCAL_PLATFORMS
        skipped = [issue for issue in (location_issue(platform, loc) for loc in locations) if issue] if local else []
        issues.extend(skipped)
        location_count = (len(locations) - len(skipped)) if local else 1
        runs = _run_count(platform, len(queries), location_count)
        estimated_results = request_limit * len(queries) * location_count
        rate = _actor_rate(actor)
        start_fee = float(actor.get("eval", {}).get("start_usd_per_run") or 0.0)
        estimated = rate * estimated_results + start_fee * runs
        buffered = estimated * ESTIMATE_BUFFER
        estimated_total += estimated
        buffered_total += buffered
        rows.append({
            "platform": platform,
            "actor_id": actor["chosen_actor"],
            "scope": "city/locality" if local else "national",
            "queries": len(queries),
            "locations": location_count,
            "actor_runs": runs,
            "max_items_per_query": request_limit,
            "estimated_results": estimated_results,
            "usd_per_result": round(rate, 6),
            "start_usd_per_run": start_fee,
            "price_verified": actor.get("eval", {}).get("price_verified", True) is not False,
            "price_checked": str(actor.get("eval", {}).get("price_checked") or "pilot"),
            "estimated_cost_usd": round(estimated, 4),
            "buffered_estimate_usd": round(buffered, 4),
            "skipped_locations": skipped,
        })

    unverified = [row["platform"] for row in rows if not row["price_verified"]]
    return {
        "estimated_cost_usd": round(estimated_total, 4),
        "buffered_estimate_usd": round(buffered_total, 4),
        "spend_cap_usd": round(cap, 4),
        "within_cap": buffered_total <= cap,
        "ready": not issues,
        "issues": issues,
        "buffer_factor": ESTIMATE_BUFFER,
        "cost_basis": "Listed Apify pay-per-result prices at the free tier, plus actor start fees"
                      + (f"; {', '.join(unverified)} uses the September pilot rate because its current price could not be confirmed" if unverified else "")
                      + ". Actual charges can vary.",
        "coverage_note": "Amazon and Flipkart scans use national scope. Quick-commerce localities are actor inputs, not verified serviceability or dark-store-density data.",
        "platforms": rows,
    }
