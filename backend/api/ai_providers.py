"""Server-side suggestion routing with provider failover and an offline fallback."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time
from typing import Any, Awaitable, Callable
from urllib.parse import quote

import httpx

from .discovery import suggest_scope

logger = logging.getLogger("scoutwise.ai")


DEFAULT_GEMINI_MODEL = "gemini-3.8-flash"  # current stable Flash model (checked Dec 2026); override with GEMINI_MODEL
# Lighter model tried when the main one is overloaded or fails; override with GEMINI_FALLBACK_MODEL ("none" disables).
DEFAULT_GEMINI_FALLBACK_MODEL = "gemini-3.5-flash-lite"

PostJson = Callable[[str, dict[str, str], dict[str, Any]], Awaitable[dict[str, Any]]]

# Vercel stops the function at 30 s (vercel.json maxDuration). All AI attempts for one
# request share this budget, leaving room for the Supabase reads around them. The first
# model may not use it all, so the lighter fallback still gets a real chance.
AI_TOTAL_BUDGET_S = 22.0
AI_FIRST_TRY_CAP_S = 13.0
AI_MIN_ATTEMPT_S = 3.0


async def _within_budget(make_call: Callable[[], Awaitable[dict[str, Any]]], deadline: float, is_last: bool) -> dict[str, Any]:
    """Run one provider call with whatever time is left; earlier attempts are capped so later ones can run."""
    remaining = deadline - time.monotonic()
    if remaining < AI_MIN_ATTEMPT_S:
        raise TimeoutError("no time left in the AI request budget")
    return await asyncio.wait_for(make_call(), timeout=remaining if is_last else min(remaining, AI_FIRST_TRY_CAP_S))


async def _http_post_json(url: str, headers: dict[str, str], payload: dict[str, Any]) -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=httpx.Timeout(25.0, connect=5.0)) as client:
        response = await client.post(url, headers=headers, json=payload)
        response.raise_for_status()
        return response.json()


def _failure_reason(exc: Exception, key: str) -> str:
    """Short, credential-free description of a provider failure for server logs."""
    if isinstance(exc, httpx.HTTPStatusError):
        detail = ""
        try:
            error = exc.response.json().get("error", {})
            detail = f"{error.get('status', '')} {error.get('message', '')}".strip() if isinstance(error, dict) else str(error)
        except Exception:
            detail = exc.response.text[:200]
        reason = f"HTTP {exc.response.status_code} {detail}"
    elif isinstance(exc, (httpx.TimeoutException, TimeoutError)):
        reason = "timed out"
    else:
        reason = f"{type(exc).__name__}: {exc}"
    if key:
        reason = reason.replace(key, "[redacted]")
    return " ".join(reason.split())[:300]


def _providers(environ: dict[str, str]) -> list[tuple[str, str, str]]:
    """Return configured providers as (name, key, model); never return keys to callers."""
    order = [part.strip().lower() for part in environ.get("AI_PROVIDER_ORDER", "openrouter,gemini").split(",")]
    available = {
        "openrouter": (environ.get("OPENROUTER_API_KEY", "").strip(), environ.get("OPENROUTER_MODEL", "openrouter/free").strip()),
        "gemini": (environ.get("GEMINI_API_KEY", "").strip(), environ.get("GEMINI_MODEL", "").strip() or DEFAULT_GEMINI_MODEL),
    }
    configured: list[tuple[str, str, str]] = []
    for provider in order:
        if provider not in available:
            continue
        key, model = available[provider]
        if key and model:
            configured.append((provider, key, model))
            if provider == "gemini":
                fallback = environ.get("GEMINI_FALLBACK_MODEL", "").strip() or DEFAULT_GEMINI_FALLBACK_MODEL
                if fallback.lower() != "none" and fallback != model:
                    configured.append((provider, key, fallback))
    return configured


def configured_provider_names(environ: dict[str, str] | None = None) -> list[str]:
    names: list[str] = []
    for name, _, _ in _providers(environ or os.environ):
        if name not in names:
            names.append(name)
    return names


def _json_text(provider: str, response: dict[str, Any]) -> str:
    if provider == "openrouter":
        content = response["choices"][0]["message"]["content"]
        if isinstance(content, list):
            return "".join(str(part.get("text", "")) for part in content if isinstance(part, dict))
        return str(content)
    parts = response["candidates"][0]["content"]["parts"]
    return "".join(str(part.get("text", "")) for part in parts if isinstance(part, dict))


def _parse_json(text: str) -> dict[str, Any]:
    clean = text.strip()
    clean = re.sub(r"^```(?:json)?\s*|\s*```$", "", clean, flags=re.IGNORECASE)
    result = json.loads(clean)
    if not isinstance(result, dict):
        raise ValueError("The provider response was not an object.")
    return result


def _strings(value: Any, fallback: list[str], maximum: int, max_length: int = 120) -> list[str]:
    if not isinstance(value, list):
        value = fallback
    cleaned: list[str] = []
    for item in value:
        if not isinstance(item, str):
            continue
        text = " ".join(item.split())[:max_length]
        if text and text.casefold() not in {v.casefold() for v in cleaned}:
            cleaned.append(text)
        if len(cleaned) >= maximum:
            break
    return cleaned or fallback[:maximum]


def _normalise(value: dict[str, Any], fallback: dict[str, Any]) -> dict[str, Any]:
    family = value.get("category_family")
    if not isinstance(family, str) or not family.strip():
        family = fallback["category_family"]
    summary = value.get("summary")
    summary = " ".join(summary.split())[:320] if isinstance(summary, str) and summary.strip() else fallback["summary"]
    # Shoppers type short phrases; drop research-style phrases that marketplace search cannot use.
    phrases = [p for p in _strings(value.get("search_phrases"), fallback["search_phrases"], 12, 60)
               if not re.search(r"\b(market|trends?|consumer|preferences?|demand|research|analysis|industry)\b", p, re.IGNORECASE)]
    return {
        "category_family": " ".join(family.split())[:100],
        "summary": summary,
        "suggested_segments": _strings(value.get("suggested_segments"), fallback["suggested_segments"], 8),
        "comparison_attributes": _strings(value.get("comparison_attributes"), fallback["comparison_attributes"], 10),
        "search_phrases": phrases[:10] or fallback["search_phrases"],
        "competitor_brands": _strings(value.get("competitor_brands"), [], 10, 40),
        "refinements": _strings(value.get("refinements"), [], 4, 60),
        "research_angles": fallback["research_angles"],
        "confidence": "AI suggestions; review before scanning",
        "note": fallback["note"],
    }


SUGGEST_SYSTEM = (
    "You help a founder plan a competitor price scan of Indian shopping apps: Blinkit, Zepto and Swiggy Instamart "
    "(quick commerce) and Amazon.in and Flipkart. Scoutwise will type each search phrase into those apps' search boxes "
    "and collect the products, prices and brands that come back. Return ONE JSON object with:\n"
    "- category_family: the shelf this product sits on in these apps, 2-4 words.\n"
    "- summary: one or two plain sentences on what to compare for THIS product and why; no statistics.\n"
    "- search_phrases: 8-10 phrases written exactly as Indian shoppers type them in these apps: 1-3 lowercase words, "
    "no brand names, no words like market, trends, consumer or research. Start with the product's common name, then "
    "sub-types, flavours or variants, formats and pack sizes, and close substitutes a shopper might buy instead. "
    "Use Indian names where shoppers do (for example namkeen, atta, ghee).\n"
    "- suggested_segments: 5-7 sub-categories worth comparing.\n"
    "- comparison_attributes: 5-7 things to compare across listings (for example price per 100 g, flavour, pack size).\n"
    "- competitor_brands: 5-8 brands an Indian shopper is likely to see for this product in these apps.\n"
    "- refinements: if the product is broad or ambiguous (like chips or oil), 3-4 more specific products the founder "
    "may mean, 2-4 words each; otherwise an empty list.\n"
    "Suggestions are hypotheses to check with the scan, never claims about demand, market size or success."
)


def _request_for(provider: str, key: str, model: str, product: str, industry: str, segments: list[str], audience: str = "") -> tuple[str, dict[str, str], dict[str, Any]]:
    user = json.dumps({"product": product, "industry": industry, "audience": audience, "existing_segments": segments}, ensure_ascii=False)
    return _build_request(provider, key, model, SUGGEST_SYSTEM, user, 1100)


def _build_request(provider: str, key: str, model: str, system: str, user: str, max_tokens: int) -> tuple[str, dict[str, str], dict[str, Any]]:
    if provider == "openrouter":
        return (
            "https://openrouter.ai/api/v1/chat/completions",
            {"Authorization": f"Bearer {key}", "Content-Type": "application/json", "X-Title": "Scoutwise"},
            {
                "model": model,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                "response_format": {"type": "json_object"},
                "temperature": 0.25,
                "max_tokens": max_tokens,
            },
        )
    endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{quote(model, safe='-._')}:generateContent"
    return (
        endpoint,
        {"x-goog-api-key": key, "Content-Type": "application/json"},
        {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.25, "maxOutputTokens": max_tokens * 4},
        },
    )


async def suggest_with_providers(
    brief: dict[str, Any],
    *,
    environ: dict[str, str] | None = None,
    post_json: PostJson | None = None,
) -> dict[str, Any]:
    env = os.environ if environ is None else environ
    product = str(brief.get("product", "")).strip()[:160]
    industry = str(brief.get("industry", "")).strip()[:120]
    segments = [str(item).strip()[:100] for item in brief.get("segments", []) if str(item).strip()][:8]
    audience = str(brief.get("audience", "")).strip()[:240]
    fallback = suggest_scope(product, industry, segments)
    request = post_json or _http_post_json
    providers = _providers(env)
    deadline = time.monotonic() + AI_TOTAL_BUDGET_S
    for index, (provider, key, model) in enumerate(providers):
        try:
            url, headers, payload = _request_for(provider, key, model, product, industry, segments, audience)
            response = await _within_budget(lambda: request(url, headers, payload), deadline, index == len(providers) - 1)
            result = _normalise(_parse_json(_json_text(provider, response)), fallback)
            return {**result, "source": "ai", "provider": provider}
        except Exception as exc:
            # Log only a redacted reason; never the request, headers or key.
            logger.warning("AI provider %s (%s) failed: %s", provider, model, _failure_reason(exc, key))
            continue
    return {**fallback, "source": "rule_based_fallback", "provider": None}


ANALYSIS_SYSTEM = (
    "You are a market analyst helping a founder read a competitor price scan from Indian quick-commerce and "
    "marketplace apps. Use ONLY the JSON data provided; never invent numbers, brands, platforms or trends. "
    "Prices are INR at scan time. Quick-commerce prices are for the listed localities only; Amazon and Flipkart are national. "
    "Matches between products are approximate (brand, name and pack size). Return one JSON object with: "
    "headline (one sentence), findings (3-6 short bullet strings citing the numbers), "
    "opportunities (2-4 bullets on pricing or positioning ideas worth testing, framed as hypotheses), "
    "watch_outs (1-3 bullets on data limits that affect these conclusions)."
)


def _analysis_digest(report: dict[str, Any], scope: dict[str, Any]) -> dict[str, Any]:
    """Compact, numbers-only view of a report: no URLs, no user data, bounded size."""
    keep_brand = ("brand", "listings", "platforms", "localities", "min_price", "median_price", "max_price",
                  "median_discount_pct", "median_unit_price", "unit_basis", "avg_rating", "in_stock_pct", "inferred")
    keep_market = ("platform", "locality", "listings", "brands", "median_price", "median_discount_pct", "in_stock_pct")
    gaps = []
    for gap in (report.get("price_gaps") or [])[:15]:
        gaps.append({
            "product": str(gap.get("product", ""))[:120], "brand": gap.get("brand"), "pack": gap.get("pack"),
            "min_price": gap.get("min_price"), "max_price": gap.get("max_price"), "spread_pct": gap.get("spread_pct"),
            "offers": [{"platform": o.get("platform"), "locality": o.get("locality"), "price": o.get("price"), "in_stock": o.get("in_stock")} for o in (gap.get("offers") or [])[:8]],
        })
    return {
        "search_phrases": [str(q)[:80] for q in (scope.get("queries") or [])][:10],
        "summary": report.get("summary", {}),
        "brands": [{k: b.get(k) for k in keep_brand} for b in (report.get("brands") or [])[:25]],
        "brands_total": report.get("brands_total"),
        "markets": [{k: m.get(k) for k in keep_market} for m in (report.get("markets") or [])[:30]],
        "price_gaps": gaps,
        "price_gaps_total": report.get("price_gaps_total"),
    }


def _analysis_result(value: dict[str, Any]) -> dict[str, Any]:
    headline = value.get("headline")
    if not isinstance(headline, str) or not headline.strip():
        raise ValueError("The provider response had no headline.")
    return {
        "headline": " ".join(headline.split())[:240],
        "findings": _strings(value.get("findings"), [], 6, 280),
        "opportunities": _strings(value.get("opportunities"), [], 4, 280),
        "watch_outs": _strings(value.get("watch_outs"), [], 3, 280),
    }


async def analyse_with_providers(
    report: dict[str, Any],
    scope: dict[str, Any] | None = None,
    *,
    environ: dict[str, str] | None = None,
    post_json: PostJson | None = None,
) -> dict[str, Any] | None:
    """Ask the first working provider to explain a scan report. Returns None when none is configured or all fail."""
    env = os.environ if environ is None else environ
    user = json.dumps(_analysis_digest(report, scope or {}), ensure_ascii=False, default=str)
    request = post_json or _http_post_json
    providers = _providers(env)
    deadline = time.monotonic() + AI_TOTAL_BUDGET_S
    for index, (provider, key, model) in enumerate(providers):
        try:
            url, headers, payload = _build_request(provider, key, model, ANALYSIS_SYSTEM, user, 1200)
            response = await _within_budget(lambda: request(url, headers, payload), deadline, index == len(providers) - 1)
            return {**_analysis_result(_parse_json(_json_text(provider, response))), "provider": provider, "model": model}
        except Exception as exc:
            # Log only a redacted reason; never the request, headers or key.
            logger.warning("AI provider %s (%s) failed: %s", provider, model, _failure_reason(exc, key))
            continue
    return None
