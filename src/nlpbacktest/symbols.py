from __future__ import annotations

import re

SYMBOL_NAME_ALIASES: dict[str, str] = {
    "nvidia": "NVDA",
    "tesla": "TSLA",
    "apple": "AAPL",
    "microsoft": "MSFT",
    "amazon": "AMZN",
    "meta": "META",
    "facebook": "META",
    "alphabet": "GOOGL",
    "google": "GOOGL",
    "netflix": "NFLX",
    "broadcom": "AVGO",
    "qualcomm": "QCOM",
    "pepsi": "PEP",
    "pepsico": "PEP",
    "coca cola": "KO",
    "coca-cola": "KO",
    "coke": "KO",
    "mcdonalds": "MCD",
    "mcdonald's": "MCD",
    "berkshire hathaway": "BRK-B",
    "berkshire": "BRK-B",
    "visa": "V",
    "mastercard": "MA",
    "costco": "COST",
    "walmart": "WMT",
    "home depot": "HD",
    "boeing": "BA",
    "nike": "NKE",
    "disney": "DIS",
    "salesforce": "CRM",
    "oracle": "ORCL",
    "palantir": "PLTR",
    "intel": "INTC",
    "amd": "AMD",
}


def normalize_symbol_alias(symbol: str) -> str:
    cleaned = symbol.strip()
    if not cleaned:
        raise ValueError("Symbol cannot be empty")
    lowered = cleaned.lower()
    return SYMBOL_NAME_ALIASES.get(lowered, cleaned).upper()


def normalize_symbol_names_in_text(text: str) -> str:
    normalized = text
    for name, ticker in sorted(SYMBOL_NAME_ALIASES.items(), key=lambda item: len(item[0]), reverse=True):
        normalized = re.sub(rf"\b{re.escape(name)}\b", ticker, normalized, flags=re.IGNORECASE)
    return normalized
