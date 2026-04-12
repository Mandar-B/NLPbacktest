from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, timedelta
from typing import Any

from nlpbacktest.politician_import import ImportedPoliticianTrade
from nlpbacktest.symbols import normalize_symbol_alias


DEFAULT_POLITICIAN_TRACKER_HOST = "politician-trade-tracker1.p.rapidapi.com"
DEFAULT_POLITICIAN_TRACKER_BASE_URL = f"https://{DEFAULT_POLITICIAN_TRACKER_HOST}"

_ENDPOINTS = {
    "latest": "/api/trades/latest",
    "profile": "/politicians/profile",
    "chamber": "/api/trades/chamber",
    "party": "/api/trades/party",
    "sector": "/api/trades/sector",
    "asset": "/api/trades/asset",
    "state": "/api/states/trades",
    "committee": "/api/committees/info",
}

_QUERY_PARAM_BY_ENDPOINT = {
    "latest": None,
    "profile": "name",
    "chamber": "chamber",
    "party": "party",
    "sector": "sector",
    "asset": "asset",
    "state": "state",
    "committee": "committee_name",
}


def load_politician_tracker_trades(
    *,
    endpoint: str = "latest",
    value: str | None = None,
    api_key: str | None = None,
    host: str = DEFAULT_POLITICIAN_TRACKER_HOST,
    timeout: float = 20.0,
) -> list[ImportedPoliticianTrade]:
    payload = fetch_politician_tracker_payload(
        endpoint=endpoint,
        value=value,
        api_key=api_key,
        host=host,
        timeout=timeout,
    )
    return normalize_politician_tracker_payload(
        payload,
        source_label=_source_label(endpoint, value),
    )


def fetch_politician_tracker_payload(
    *,
    endpoint: str = "latest",
    value: str | None = None,
    api_key: str | None = None,
    host: str = DEFAULT_POLITICIAN_TRACKER_HOST,
    timeout: float = 20.0,
) -> dict[str, Any]:
    endpoint_key = endpoint.strip().lower()
    if endpoint_key not in _ENDPOINTS:
        supported = ", ".join(sorted(_ENDPOINTS))
        raise ValueError(f"Unsupported politician API endpoint '{endpoint}'. Expected one of: {supported}")

    resolved_api_key = (api_key or os.getenv("POLITICIAN_TRACKER_API_KEY") or "").strip()
    if not resolved_api_key:
        raise ValueError("Set POLITICIAN_TRACKER_API_KEY or pass api_key explicitly")

    query_name = _QUERY_PARAM_BY_ENDPOINT[endpoint_key]
    if query_name and not (value or "").strip():
        raise ValueError(f"Endpoint '{endpoint_key}' requires a value for '{query_name}'")

    query = ""
    if query_name and value:
        query = "?" + urllib.parse.urlencode({query_name: value})

    paths_to_try = [_ENDPOINTS[endpoint_key]]
    if _ENDPOINTS[endpoint_key].startswith("/api/"):
        paths_to_try.append(_ENDPOINTS[endpoint_key][4:])

    last_error: Exception | None = None
    for path in paths_to_try:
        url = f"https://{host}{path}{query}"
        request = urllib.request.Request(
            url,
            headers={
                "X-RapidAPI-Key": resolved_api_key,
                "X-RapidAPI-Host": host,
                "Accept": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                body = response.read().decode("utf-8", errors="replace")
            return json.loads(body)
        except urllib.error.HTTPError as exc:
            last_error = exc
            if exc.code != 404:
                raise

    if last_error is not None:
        raise last_error
    raise ValueError("No API path candidates were available for the requested endpoint")


def normalize_politician_tracker_payload(
    payload: dict[str, Any],
    *,
    source_label: str,
) -> list[ImportedPoliticianTrade]:
    raw_trades = (
        payload.get("trades")
        or payload.get("trade_data")
        or payload.get("Trade Data")
        or payload.get("tradeData")
    )
    if not isinstance(raw_trades, list):
        return []

    normalized: list[ImportedPoliticianTrade] = []
    seen: set[tuple[str, str, str, str | None, str]] = set()
    for item in raw_trades:
        if not isinstance(item, dict):
            continue
        politician = (
            _deep_get(item, "politician", "name")
            or _deep_get(item, "politician_name")
            or _deep_get(payload, "name")
            or _deep_get(payload, "politician", "name")
            or _deep_get(item, "name")
        )
        ticker = (
            _deep_get(item, "issuer", "ticker")
            or _deep_get(item, "ticker")
            or _deep_get(item, "symbol")
            or _deep_get(item, "issuer_ticker")
        )
        action = _deep_get(item, "trade_type") or _deep_get(item, "action") or _deep_get(item, "type")
        disclosed_date = _normalize_human_date(
            _deep_get(item, "published_date")
            or _deep_get(item, "disclosed_date")
            or _deep_get(item, "filing_date")
        )
        traded_date = _normalize_human_date(
            _deep_get(item, "traded_date")
            or _deep_get(item, "transaction_date")
            or _deep_get(item, "trade_date")
        )
        if not disclosed_date and traded_date:
            disclosed_date = _derive_disclosed_date(traded_date, _deep_get(item, "days_until_disclosure"))
        owner = _deep_get(item, "owner") or _deep_get(item, "owner_type")

        clean_symbol = _normalize_market_ticker(ticker)
        clean_action = _normalize_trade_action(action)
        if not politician or not clean_symbol or not disclosed_date or not clean_action:
            continue

        dedupe_key = (
            str(politician).strip().lower(),
            clean_symbol,
            disclosed_date,
            traded_date,
            clean_action,
        )
        if dedupe_key in seen:
            continue
        seen.add(dedupe_key)

        normalized.append(
            ImportedPoliticianTrade(
                politician=str(politician).strip(),
                symbol=clean_symbol,
                disclosed_date=disclosed_date,
                transaction_date=traded_date,
                action=clean_action,
                owner=str(owner).strip() if owner else None,
                source=source_label,
            )
        )
    return normalized


def _normalize_market_ticker(raw: Any) -> str | None:
    text = str(raw or "").strip()
    if not text or text.upper() == "N/A":
        return None
    ticker = text.split(":", 1)[0].strip().upper()
    normalized = normalize_symbol_alias(ticker) or ticker
    if not normalized or normalized == "N/A":
        return None
    return normalized


def _normalize_trade_action(raw: Any) -> str | None:
    value = str(raw or "").strip().lower()
    if not value:
        return None
    if value.startswith(("buy", "purchase")):
        return "buy"
    if value.startswith(("sell", "sale")):
        return "sell"
    return None


def _normalize_human_date(raw: Any) -> str | None:
    text = str(raw or "").strip()
    if not text:
        return None
    parts = text.replace(",", "").split()
    if len(parts) == 3 and parts[1].isdigit() and parts[2].isdigit():
        month = _MONTHS.get(parts[0].lower())
        if month:
            return f"{parts[2]}-{month:02d}-{int(parts[1]):02d}"
    return text if len(text) == 10 and text[4] == "-" and text[7] == "-" else None


def _derive_disclosed_date(traded_date: str, days_until_disclosure: Any) -> str | None:
    try:
        lag = int(str(days_until_disclosure).strip())
    except (TypeError, ValueError):
        return None
    try:
        traded = date.fromisoformat(traded_date)
    except ValueError:
        return None
    return (traded + timedelta(days=lag)).isoformat()


def _deep_get(item: dict[str, Any], *keys: str) -> Any:
    current: Any = item
    for key in keys:
        if not isinstance(current, dict):
            return None
        current = current.get(key)
    return current


def _source_label(endpoint: str, value: str | None) -> str:
    if value:
        return f"politiciantradetracker:{endpoint}:{value}"
    return f"politiciantradetracker:{endpoint}"


_MONTHS = {
    "january": 1,
    "february": 2,
    "march": 3,
    "april": 4,
    "may": 5,
    "june": 6,
    "july": 7,
    "august": 8,
    "september": 9,
    "october": 10,
    "november": 11,
    "december": 12,
}
