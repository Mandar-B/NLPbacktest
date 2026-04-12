from __future__ import annotations

import re

UNIVERSE_DEFINITIONS: dict[str, dict[str, object]] = {
    "MAG7": {
        "aliases": ["mag7", "mag 7", "magnificent 7"],
        "symbols": ["AAPL", "MSFT", "NVDA", "AMZN", "META", "GOOGL", "TSLA"],
        "assumption": "Assumed MAG7 = AAPL, MSFT, NVDA, AMZN, META, GOOGL, TSLA.",
    },
    "FAANG": {
        "aliases": ["faang"],
        "symbols": ["META", "AAPL", "AMZN", "NFLX", "GOOGL"],
        "assumption": "Assumed FAANG = META, AAPL, AMZN, NFLX, GOOGL.",
    },
    "BIG_TECH": {
        "aliases": ["big tech", "mega cap tech", "megacap tech", "mega-cap tech"],
        "symbols": ["AAPL", "MSFT", "NVDA", "AMZN", "META", "GOOGL"],
        "assumption": "Assumed big tech = AAPL, MSFT, NVDA, AMZN, META, GOOGL.",
    },
    "SEMIS": {
        "aliases": ["semis", "semiconductors", "semiconductor", "semiconductor names", "chips", "chip stocks", "chip names"],
        "symbols": ["NVDA", "AMD", "AVGO", "QCOM", "MU", "INTC", "TSM", "ASML", "AMAT", "LRCX"],
        "assumption": "Assumed semis = NVDA, AMD, AVGO, QCOM, MU, INTC, TSM, ASML, AMAT, LRCX.",
    },
    "CLOUD": {
        "aliases": ["cloud", "cloud software"],
        "symbols": ["MSFT", "AMZN", "GOOGL", "CRM", "NOW", "ORCL"],
        "assumption": "Assumed cloud = MSFT, AMZN, GOOGL, CRM, NOW, ORCL.",
    },
    "OIL_MAJORS": {
        "aliases": ["oil majors", "supermajors", "integrated oil"],
        "symbols": ["XOM", "CVX", "SHEL", "BP", "TTE"],
        "assumption": "Assumed oil majors = XOM, CVX, SHEL, BP, TTE.",
    },
    "BANKS": {
        "aliases": ["banks", "bank", "bank stocks", "bank names", "big banks", "money center banks"],
        "symbols": ["JPM", "BAC", "C", "WFC", "GS", "MS"],
        "assumption": "Assumed banks = JPM, BAC, C, WFC, GS, MS.",
    },
}

ALIAS_TO_CANONICAL = {
    alias.lower(): canonical
    for canonical, config in UNIVERSE_DEFINITIONS.items()
    for alias in config["aliases"]
}

UNIVERSE_ALIAS_PATTERN = "|".join(
    re.escape(alias)
    for alias in sorted(ALIAS_TO_CANONICAL, key=len, reverse=True)
)


def resolve_universe_alias(alias: str) -> tuple[str, list[str], str]:
    normalized = alias.lower().strip()
    if normalized not in ALIAS_TO_CANONICAL:
        raise ValueError(f"Unknown universe alias: {alias}")
    canonical = ALIAS_TO_CANONICAL[normalized]
    config = UNIVERSE_DEFINITIONS[canonical]
    return canonical, list(config["symbols"]), str(config["assumption"])
