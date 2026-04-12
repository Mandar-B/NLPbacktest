from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from pathlib import Path

from nlpbacktest.symbols import SYMBOL_NAME_ALIASES, normalize_symbol_alias


@dataclass(slots=True)
class ImportedPoliticianTrade:
    politician: str
    symbol: str
    disclosed_date: str
    transaction_date: str | None
    action: str
    owner: str | None = None
    source: str | None = None


_FIELD_ALIASES = {
    "politician": [
        "politician",
        "member",
        "representative",
        "representative name",
        "senator",
        "officeholder",
        "filer",
        "name",
    ],
    "symbol": [
        "symbol",
        "ticker",
        "asset_ticker",
    ],
    "asset": [
        "asset",
        "asset description",
        "description",
        "issuer",
        "security",
        "asset_name",
    ],
    "disclosed_date": [
        "disclosed_date",
        "disclosure date",
        "filing_date",
        "filing date",
        "report_date",
        "report date",
        "received_date",
    ],
    "transaction_date": [
        "transaction_date",
        "transaction date",
        "tx_date",
        "trade_date",
        "traded",
        "date",
    ],
    "action": [
        "action",
        "transaction_type",
        "transaction type",
        "type",
    ],
    "owner": [
        "owner",
        "owner_type",
        "owner type",
    ],
    "source": [
        "source",
        "filing_source",
        "report_url",
        "url",
    ],
}

_HOUSE_FIELD_ALIASES = {
    **_FIELD_ALIASES,
    "politician": [
        "representative",
        "representative name",
        "member",
        "politician",
        "name",
    ],
    "asset": [
        "asset description",
        "description",
        "asset",
        "issuer",
        "security",
    ],
    "disclosed_date": [
        "filing date",
        "filing_date",
        "disclosure date",
        "report date",
    ],
    "transaction_date": [
        "transaction date",
        "transaction_date",
        "trade_date",
        "date",
    ],
    "action": [
        "transaction type",
        "transaction_type",
        "action",
        "type",
    ],
}

_SENATE_FIELD_ALIASES = {
    **_FIELD_ALIASES,
    "politician": [
        "senator",
        "senator name",
        "filer",
        "officeholder",
        "politician",
        "name",
    ],
    "asset": [
        "asset",
        "asset description",
        "asset_name",
        "description",
        "issuer",
    ],
    "disclosed_date": [
        "received_date",
        "filing date",
        "filing_date",
        "report_date",
        "report date",
    ],
    "transaction_date": [
        "transaction date",
        "transaction_date",
        "traded",
        "date",
    ],
    "action": [
        "type",
        "transaction type",
        "transaction_type",
        "action",
    ],
}

_BUY_TERMS = ("purchase", "buy", "bought")
_SELL_TERMS = ("sale", "sell", "sold")
_OPTION_TERMS = ("call option", "put option", "option")


def import_politician_csv(
    input_path: str | Path,
    *,
    output_path: str | Path | None = None,
    source_label: str | None = None,
    source_format: str = "generic",
) -> list[ImportedPoliticianTrade]:
    resolved_input = Path(input_path)
    if not resolved_input.exists():
        raise ValueError(f"Input file not found: {resolved_input}")

    with resolved_input.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            raise ValueError("Import CSV is missing a header row")
        rows = list(reader)

    imported = normalize_import_rows(
        rows,
        fieldnames=reader.fieldnames,
        source_label=source_label or resolved_input.name,
        source_format=source_format,
    )
    if output_path is not None:
        write_imported_politician_csv(imported, output_path)
    return imported


def normalize_import_rows(
    rows: list[dict[str, str]],
    *,
    fieldnames: list[str],
    source_label: str,
    source_format: str = "generic",
) -> list[ImportedPoliticianTrade]:
    field_map = _resolve_field_map(fieldnames, source_format=source_format)
    required = {"politician", "disclosed_date", "action"}
    missing = sorted(key for key in required if key not in field_map)
    if missing:
        raise ValueError(f"Could not map required columns: {', '.join(missing)}")

    normalized: list[ImportedPoliticianTrade] = []
    for row in rows:
        politician = _clean_value(row.get(field_map["politician"]))
        if not politician:
            continue
        symbol = _extract_symbol(
            _clean_value(row.get(field_map.get("symbol", ""))),
            _clean_value(row.get(field_map.get("asset", ""))),
        )
        disclosed_date = _normalize_date(_clean_value(row.get(field_map["disclosed_date"])))
        transaction_date = _normalize_date(_clean_value(row.get(field_map.get("transaction_date", ""))))
        action = _normalize_action(_clean_value(row.get(field_map["action"])))
        owner = _clean_value(row.get(field_map.get("owner", ""))) or None
        source = _clean_value(row.get(field_map.get("source", ""))) or source_label
        if not symbol or not disclosed_date or not action:
            continue
        normalized.append(
            ImportedPoliticianTrade(
                politician=politician,
                symbol=symbol,
                disclosed_date=disclosed_date,
                transaction_date=transaction_date,
                action=action,
                owner=owner,
                source=source,
            )
        )
    return normalized


def write_imported_politician_csv(items: list[ImportedPoliticianTrade], output_path: str | Path) -> Path:
    resolved_output = Path(output_path)
    resolved_output.parent.mkdir(parents=True, exist_ok=True)
    with resolved_output.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["politician", "symbol", "disclosed_date", "transaction_date", "action", "owner", "source"],
        )
        writer.writeheader()
        for item in items:
            writer.writerow(
                {
                    "politician": item.politician,
                    "symbol": item.symbol,
                    "disclosed_date": item.disclosed_date,
                    "transaction_date": item.transaction_date or "",
                    "action": item.action,
                    "owner": item.owner or "",
                    "source": item.source or "",
                }
            )
    return resolved_output


def _resolve_field_map(fieldnames: list[str], *, source_format: str = "generic") -> dict[str, str]:
    alias_map = _alias_map_for_format(source_format)
    lowered = {_canonical_header(name): name for name in fieldnames}
    field_map: dict[str, str] = {}
    for target, aliases in alias_map.items():
        for alias in aliases:
            candidate = lowered.get(_canonical_header(alias))
            if candidate:
                field_map[target] = candidate
                break
    return field_map


def _alias_map_for_format(source_format: str) -> dict[str, list[str]]:
    normalized = source_format.strip().lower()
    if normalized == "house":
        return _HOUSE_FIELD_ALIASES
    if normalized == "senate":
        return _SENATE_FIELD_ALIASES
    return _FIELD_ALIASES


def _canonical_header(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", value.strip().lower()).strip("_")


def _clean_value(value: object) -> str:
    return str(value or "").strip()


def _normalize_date(value: str) -> str | None:
    if not value:
        return None
    cleaned = value.strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", cleaned):
        return cleaned
    month_first = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", cleaned)
    if month_first:
        month, day, year = month_first.groups()
        return f"{year}-{int(month):02d}-{int(day):02d}"
    return None


def _normalize_action(value: str) -> str | None:
    lowered = value.lower()
    if any(term in lowered for term in _OPTION_TERMS):
        return None
    if any(term in lowered for term in _BUY_TERMS):
        return "purchase"
    if any(term in lowered for term in _SELL_TERMS):
        return "sale"
    if "exchange" in lowered:
        return "exchange"
    return None


def _extract_symbol(symbol_text: str, asset_text: str) -> str | None:
    if symbol_text:
        try:
            return normalize_symbol_alias(symbol_text)
        except ValueError:
            pass
    if asset_text:
        paren_match = re.search(r"\(([A-Z][A-Z\.\-]{0,8})\)", asset_text)
        if paren_match:
            return paren_match.group(1).upper()
        normalized_asset = asset_text.lower()
        for alias, ticker in sorted(SYMBOL_NAME_ALIASES.items(), key=lambda item: len(item[0]), reverse=True):
            if alias in normalized_asset:
                return ticker
    return None
