"""Build saved research scans into bounded Apify actor jobs and result rows."""
from __future__ import annotations

from typing import Any

from ..processors.field_maps import MAX_QUERIES_PER_RUN, build_input, location_issue, map_item

LOCAL_PLATFORMS = {"blinkit", "zepto", "instamart"}
SUPPORTED_PLATFORMS = {"blinkit", "zepto", "instamart", "amazon", "flipkart"}
BLINKIT_MAX_RESULTS = 500  # actor schema maximum for the whole-run maxResults


def per_query_limit(cfg: dict[str, Any], depth: int) -> int:
    """Results requested per phrase (and per locality for quick commerce)."""
    cap = cfg.get("per_query_cap")
    return min(depth, int(cap)) if isinstance(cap, (int, float)) and cap > 0 else depth


def build_actor_jobs(
    platforms: list[str],
    queries: list[str],
    locations: list[dict[str, Any]],
    depth: int,
    actor_configs: dict[str, Any],
) -> list[dict[str, Any]]:
    """Build one job per local service area and grouped query set, or per ecommerce platform."""
    if not platforms or any(item not in SUPPORTED_PLATFORMS for item in platforms):
        raise ValueError("Choose one or more supported marketplaces.")
    if not queries or not 1 <= len(queries) <= 10:
        raise ValueError("Choose between 1 and 10 search phrases.")
    if not 1 <= depth <= 100:
        raise ValueError("Results per phrase must be between 1 and 100.")
    if any(item in LOCAL_PLATFORMS for item in platforms) and not locations:
        raise ValueError("Add at least one locality for quick-commerce scans.")
    platform_configs = actor_configs.get("platforms", {})
    jobs: list[dict[str, Any]] = []

    for platform in platforms:
        cfg = platform_configs.get(platform)
        if not cfg or not cfg.get("chosen_actor"):
            raise ValueError(f"The {platform} actor is not configured.")
        if platform in LOCAL_PLATFORMS:
            for loc in locations:
                issue = location_issue(platform, loc)
                if issue:
                    raise ValueError(issue)
        template = cfg.get("input_template", {})
        per_query = per_query_limit(cfg, depth)
        query_chunk_size = MAX_QUERIES_PER_RUN.get(platform, len(queries))
        query_groups = [queries[i:i + query_chunk_size] for i in range(0, len(queries), query_chunk_size)]
        if platform == "zepto":
            # Zepto accepts every service area in one run and tags each row with its location.
            targets: list[Any] = [locations]
        elif platform in LOCAL_PLATFORMS:
            targets = list(locations)
        else:
            targets = [None]
        for target in targets:
            for group in query_groups:
                first_location = target[0] if platform == "zepto" else (target or {})
                actor_input = build_input(platform, template, group, first_location)
                if platform == "zepto":
                    actor_input["locations"] = [f"{item['name']}, {item.get('city', '')}".strip(", ") for item in target]
                _apply_depth(platform, actor_input, per_query, len(group), len(target) if platform == "zepto" else 1)
                jobs.append({
                    "platform": platform,
                    "actor_id": cfg["chosen_actor"],
                    "actor_input": actor_input,
                    "queries": group,
                    "location": target,
                })
    return jobs


def _apply_depth(platform: str, actor_input: dict[str, Any], per_query: int, query_count: int, location_count: int) -> None:
    """Set each actor's own limit fields so it returns per_query results per phrase (and locality)."""
    if platform == "blinkit":
        # maxResults caps unique products across the whole run, not per query.
        actor_input["maxResults"] = min(per_query * query_count, BLINKIT_MAX_RESULTS)
    elif platform == "zepto":
        actor_input["maxItemsPerQuery"] = per_query  # per (keyword x location)
        actor_input["maxItems"] = per_query * query_count * location_count  # whole run
    elif platform == "instamart":
        actor_input["maxResults"] = per_query  # per search term
    elif platform == "amazon":
        actor_input["maxResultsPerQuery"] = per_query
    elif platform == "flipkart":
        actor_input["maxProducts"] = per_query * query_count  # whole run


def observation_row(user_id: str, run: dict[str, Any], item_index: int, item: dict[str, Any]) -> dict[str, Any]:
    """Preserve the full actor item alongside mapped comparison fields."""
    mapped = map_item(run["platform"], item)
    return {
        "user_id": user_id,
        "run_id": run["id"],
        "platform": run["platform"],
        "item_index": item_index,
        "source_url": mapped.get("url"),
        "payload": {
            "normalized": mapped,
            "raw": item,
            "run_scope": run.get("run_scope") or {},
        },
    }
