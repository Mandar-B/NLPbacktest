from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from urllib import error, request

from nlpbacktest.dsl import parse_strategy_dsl, strategy_to_canonical, strategy_to_dsl
from nlpbacktest.pystrategy import parse_strategy_python, strategy_from_intent, strategy_to_python
from nlpbacktest.symbols import normalize_symbol_names_in_text

LLMProvider = str
LLMCompiler = str
DEFAULT_LLM_PROVIDER = "ollama"
DEFAULT_OPENAI_MODEL = "gpt-4o-mini"
DEFAULT_OLLAMA_MODEL = "gemma3:1b"
DEFAULT_OLLAMA_BASE_URL = "http://127.0.0.1:11434"
NUMBER_WORDS = {
    "one": "1",
    "two": "2",
    "three": "3",
    "four": "4",
    "five": "5",
    "six": "6",
    "seven": "7",
    "eight": "8",
    "nine": "9",
    "ten": "10",
}


@dataclass(slots=True)
class LLMTranslation:
    dsl_strategy: str
    python_strategy: str | None
    canonical_strategy: str
    explanation: str
    notes: list[str]
    assumptions: list[str]
    model: str
    provider: str


def translate_strategy(
    strategy_text: str,
    *,
    provider: LLMProvider | None = None,
    model: str | None = None,
    symbols: list[str] | None = None,
    compiler: LLMCompiler = "dsl",
) -> LLMTranslation:
    direct_translation = _translate_strategy_directly(strategy_text, compiler=compiler)
    if direct_translation is not None:
        return direct_translation

    heuristic_translation = _heuristic_translation(strategy_text, symbols=symbols, compiler=compiler)
    if heuristic_translation is not None:
        return heuristic_translation

    entity_resolution_fallback = _entity_resolution_translation(strategy_text, compiler=compiler)
    if entity_resolution_fallback is not None:
        return entity_resolution_fallback

    resolved_provider = (provider or os.getenv("LLM_PROVIDER") or DEFAULT_LLM_PROVIDER).strip().lower()
    provider_error: RuntimeError | None = None
    if resolved_provider == "openai":
        try:
            return _translate_strategy_with_openai(strategy_text, model=model, symbols=symbols, compiler=compiler)
        except RuntimeError as exc:
            provider_error = exc
    elif resolved_provider == "ollama":
        try:
            return _translate_strategy_with_ollama(strategy_text, model=model, symbols=symbols, compiler=compiler)
        except RuntimeError as exc:
            provider_error = exc
    else:
        raise RuntimeError(f"Unsupported LLM provider: {resolved_provider}")

    raise provider_error or RuntimeError("Strategy translation failed.")


def _translation_prompt(strategy_text: str, *, symbols: list[str] | None = None, compiler: LLMCompiler = "dsl") -> str:
    schema = (
        {
            "strategy_intent": "object",
            "canonical_strategy": "string",
            "explanation": "string",
            "notes": ["string"],
            "assumptions": ["string"],
        }
        if compiler == "python"
        else {
            "dsl_strategy": "string",
            "canonical_strategy": "string",
            "explanation": "string",
            "notes": ["string"],
            "assumptions": ["string"],
        }
    )
    symbol_context = ""
    if symbols:
        unique_symbols = [symbol for symbol in symbols if symbol]
        if unique_symbols:
            symbol_context = (
                f"Available symbols from the user input: {', '.join(unique_symbols)}.\n"
                f"If the strategy does not name a symbol explicitly, prefer {unique_symbols[0]} as the traded symbol.\n\n"
            )
    if compiler == "python":
        return _python_translation_prompt(strategy_text, schema=schema, symbol_context=symbol_context)
    return (
        "Convert the user's trading idea into the supported DSL for a local backtester.\n"
        "Supported families are:\n"
        "- single-asset indicator rules\n"
        "- dual long/short single-asset rules\n"
        "- pairs ratio/spread z-score\n"
        "- pairs ratio/spread momentum\n"
        "- pairs Bollinger\n"
        "- relative strength\n"
        "- leader-laggard\n"
        "- ranking rotation\n"
        "- recurring DCA investing\n"
        "- named basket streak rules\n\n"
        "- politician disclosure copy-trading\n\n"
        "- keyword-based news event strategies\n\n"
        "Supported named basket aliases include:\n"
        "- MAG7\n"
        "- FAANG\n"
        "- BIG_TECH\n"
        "- SEMIS\n"
        "- CLOUD\n"
        "- OIL_MAJORS\n"
        "- BANKS\n\n"
        "Rules:\n"
        "- Output only valid JSON.\n"
        "- The dsl_strategy must be a line-based strategy block using KEY: VALUE lines.\n"
        "- The DSL is the source of truth. The canonical_strategy should be a readable restatement of the same DSL.\n"
        "- The explanation must be a short plain-English blurb for the user describing what you mapped, simplified, or assumed.\n"
        "- Use only supported DSL fields and values.\n"
        "- Convert company names or brand names into tradable tickers when the mapping is widely known, and mention that assumption.\n"
        "- Resolve minor misspellings when the intended company or ticker is still unambiguous, and mention that assumption.\n"
        "- If you must simplify the idea, keep the intent and add assumptions.\n"
        "- If the prompt is already parser-ready, return an equivalent DSL with minimal changes.\n"
        "- For vague sector/group names, map them to one supported basket alias and mention the assumption.\n"
        "- For vague momentum language, prefer a supported ranking, relative-strength, or moving-average rule and state the defaults you chose.\n"
        "- For vague pair mean-reversion language, you may assume a 20 day ratio z-score with entry at +/-2 and exit at 0.\n"
        "- For vague relative-strength language, you may assume a 20 day window with 5% entry and 1% exit thresholds.\n"
        "- For vague ranking momentum language, you may assume 90 day momentum with monthly rebalance.\n"
        "- For DCA language, preserve the contribution schedule and hold behavior.\n"
        "- Do not add unsupported concepts like options, intraday order books, or macro data.\n\n"
        "DSL examples:\n"
        '- {"dsl_strategy":"TYPE: single_asset\\nSIDE: long\\nENTRY: SMA(10) crosses_above SMA(20) AND RSI(14) below 65\\nEXIT: SMA(10) crosses_below SMA(20) OR RSI(14) above 75","canonical_strategy":"Buy when the 10 day SMA crosses above the 20 day SMA and RSI is below 65. Sell when the 10 day SMA crosses below the 20 day SMA or RSI is above 75.","explanation":"Translated the prompt into a single-asset moving-average crossover strategy without extra assumptions.","notes":["single_asset"],"assumptions":[]}\n'
        '- {"dsl_strategy":"TYPE: relative_strength\\nSIDE: long\\nTRADE_SYMBOL: AAPL\\nREFERENCE_SYMBOL: SPY\\nPERIOD: 20\\nENTRY_THRESHOLD: 5\\nEXIT_THRESHOLD: 1","canonical_strategy":"Buy AAPL when the 20 day relative strength of AAPL versus SPY is above 5%. Sell when it is below 1%.","explanation":"Mapped the idea to a relative-strength strategy using AAPL versus SPY.","notes":["relative_strength"],"assumptions":[]}\n'
        '- {"dsl_strategy":"TYPE: ranking\\nUNIVERSE: AAPL,MSFT,SPY\\nPERIOD: 90\\nTOP_N: 2\\nREBALANCE: monthly","canonical_strategy":"Buy top 2 strongest of AAPL,MSFT,SPY each month based on 90 day momentum.","explanation":"Interpreted the prompt as a monthly ranking rotation over the provided universe.","notes":["ranking"],"assumptions":[]}\n'
        '- {"dsl_strategy":"TYPE: basket_pattern\\nALIAS: MAG7\\nSIGNAL: open_green_streak\\nSTREAK: 2\\nEXIT_SIGNAL: open_red_streak\\nEXIT_STREAK: 1","canonical_strategy":"Buy MAG7 every time it opens in the green 2 days in a row. Sell when any asset opens in the red 1 day in a row.","explanation":"Mapped Magnificent 7 to the built-in MAG7 basket alias and interpreted the signal as all names opening above the previous close for two straight sessions.","notes":["basket_pattern"],"assumptions":["Mapped Magnificent 7 to the built-in MAG7 basket alias."]}\n\n'
        '- {"dsl_strategy":"TYPE: pairs\\nSIDE: long\\nBASE: AAPL\\nQUOTE: SPY\\nSIGNAL: ratio_zscore\\nPERIOD: 20\\nENTRY_THRESHOLD: -2\\nEXIT_THRESHOLD: 0","canonical_strategy":"Long AAPL and short SPY when the 20 day ratio z-score of AAPL and SPY is below -2. Exit when it is above 0.","explanation":"Converted the idea into a pairs mean-reversion rule on the AAPL/SPY ratio z-score.","notes":["pairs"],"assumptions":[]}\n'
        '- {"dsl_strategy":"TYPE: dca\\nSYMBOL: SPY\\nFREQUENCY: weekly\\nAMOUNT_MODE: dollars\\nAMOUNT: 100\\nSTART_DATE: 2000","canonical_strategy":"Invest $100 into SPY every week starting in 2000 and hold.","explanation":"Converted the prompt into a recurring weekly dollar-cost-averaging strategy in SPY.","notes":["dca"],"assumptions":[]}\n\n'
        '- {"dsl_strategy":"TYPE: single_asset_pattern\\nSYMBOL: PEP\\nSIGNAL: green_day_streak\\nSTREAK: 2","canonical_strategy":"Buy PEP when it is in the green 2 days in a row.","explanation":"Resolved Pepsi to PepsiCo (PEP) and mapped the prompt to a supported single-asset streak rule.","notes":["single_asset_pattern"],"assumptions":["Interpreted Pepsi as PepsiCo (PEP)."]}\n'
        '- {"dsl_strategy":"TYPE: single_asset_pattern\\nSYMBOL: PEP\\nSIGNAL: green_day_streak\\nSTREAK: 2","canonical_strategy":"Buy PEP when it is in the green 2 days in a row.","explanation":"Corrected the misspelling Pepsi to PepsiCo (PEP) and mapped the prompt to a supported single-asset streak rule.","notes":["single_asset_pattern"],"assumptions":["Corrected Pepsi to PepsiCo (PEP)."]}\n\n'
        '- {"dsl_strategy":"TYPE: buy_and_hold\\nSIDE: long\\nSYMBOL: NVDA","canonical_strategy":"Buy NVDA and hold.","explanation":"Mapped the prompt to a buy-and-hold strategy that enters on the first bar and exits on the last bar.","notes":["buy_and_hold"],"assumptions":["Interpreted hold as first-bar entry through final-bar exit."]}\n\n'
        '- {"dsl_strategy":"TYPE: politician_copy\\nPOLITICIAN: Nancy Pelosi\\nACTION: buy\\nDISCLOSURE_DELAY_DAYS: 1\\nHOLD_DAYS: 30","canonical_strategy":"Copy Nancy Pelosi buys 1 trading day after disclosure and hold for 30 days.","explanation":"Mapped the idea to a politician disclosure copy-trading strategy.","notes":["politician_copy"],"assumptions":["Interpreted copy moves as following disclosed stock buys only."]}\n\n'
        '- {"dsl_strategy":"TYPE: news_keyword\\nSYMBOL: XLE\\nKEYWORD: war\\nLOOKBACK_DAYS: 30\\nSPIKE_THRESHOLD: 2\\nSENTIMENT: any\\nENTRY_DELAY_DAYS: 1\\nHOLD_DAYS: 10","canonical_strategy":"Buy XLE when news mentions of war are above 2x their 30 day average. Sell after 10 days.","explanation":"Mapped the prompt to a keyword-driven news event strategy.","notes":["news_keyword"],"assumptions":["Used a 30 day baseline, 2x spike threshold, and 1 trading day entry delay."]}\n\n'
        f"{symbol_context}"
        f"Return this JSON shape exactly:\n{json.dumps(schema)}\n\n"
        f"User strategy:\n{strategy_text}"
    )


def _normalize_translation_payload(payload: dict, *, model: str, provider: str, compiler: LLMCompiler) -> LLMTranslation:
    dsl_strategy = str(payload.get("dsl_strategy", "")).strip()
    python_strategy = str(payload.get("python_strategy", "")).strip() or None
    strategy_intent = payload.get("strategy_intent")
    canonical_strategy = _normalize_canonical_strategy_text(str(payload.get("canonical_strategy", "")).strip())
    if not dsl_strategy and not python_strategy and strategy_intent is None and not canonical_strategy:
        raise RuntimeError(f"The {provider} translation did not return a usable strategy.")
    strategy = None
    if compiler == "python" and isinstance(strategy_intent, dict):
        strategy = strategy_from_intent(strategy_intent, raw_text=canonical_strategy or "")
        python_strategy = strategy_to_python(strategy)
        dsl_strategy = strategy_to_dsl(strategy)
    elif compiler == "python" and python_strategy:
        strategy = parse_strategy_python(python_strategy)
        dsl_strategy = strategy_to_dsl(strategy)
    elif dsl_strategy:
        strategy = parse_strategy_dsl(dsl_strategy)
    elif canonical_strategy:
        from nlpbacktest.parser import parse_strategy

        strategy = parse_strategy(canonical_strategy)
        dsl_strategy = strategy_to_dsl(strategy)
        python_strategy = strategy_to_python(strategy)
    canonical_strategy = strategy_to_canonical(strategy)
    explanation = str(payload.get("explanation", "")).strip()
    raw_notes = payload.get("notes", [])
    if isinstance(raw_notes, str):
        raw_notes = [raw_notes]
    raw_assumptions = payload.get("assumptions", [])
    if isinstance(raw_assumptions, str):
        raw_assumptions = [raw_assumptions]
    notes = [str(item).strip() for item in raw_notes if str(item).strip()]
    assumptions = [str(item).strip() for item in raw_assumptions if str(item).strip()]
    if not explanation:
        explanation = _build_translation_explanation(canonical_strategy, notes, assumptions)
    return LLMTranslation(
        dsl_strategy=dsl_strategy,
        python_strategy=python_strategy or strategy_to_python(strategy),
        canonical_strategy=canonical_strategy,
        explanation=explanation,
        notes=notes,
        assumptions=assumptions,
        model=model,
        provider=provider,
    )


def _build_translation_explanation(canonical_strategy: str, notes: list[str], assumptions: list[str]) -> str:
    parts: list[str] = []
    if notes:
        parts.append(f"Mapped the idea to {', '.join(notes)}.")
    else:
        parts.append("Mapped the idea into a parser-ready strategy.")
    if assumptions:
        parts.append(f"Assumptions: {' '.join(assumptions)}")
    else:
        parts.append("No additional assumptions were needed.")
    parts.append(f"Canonical strategy: {canonical_strategy}")
    return " ".join(parts)


def _translate_strategy_directly(strategy_text: str, *, compiler: LLMCompiler) -> LLMTranslation | None:
    from nlpbacktest.parser import parse_strategy

    cleaned = _normalize_light_canonical_text(" ".join(strategy_text.strip().split()))
    if not cleaned:
        return None
    if normalize_symbol_names_in_text(cleaned) != cleaned:
        return None
    try:
        strategy = parse_strategy(cleaned)
    except Exception:  # noqa: BLE001
        return None
    strategy_type = strategy.strategy_type
    return LLMTranslation(
        dsl_strategy=strategy_to_dsl(strategy),
        python_strategy=strategy_to_python(strategy),
        canonical_strategy=strategy_to_canonical(strategy),
        explanation="The prompt already matched a supported strategy template, so the app used it directly without extra assumptions.",
        notes=[strategy_type, "direct_parse"],
        assumptions=[],
        model="direct-parser",
        provider="system",
    )


def _heuristic_translation(strategy_text: str, *, symbols: list[str] | None = None, compiler: LLMCompiler = "dsl") -> LLMTranslation | None:
    cleaned = _normalize_canonical_strategy_text(" ".join(strategy_text.strip().split()))
    if not cleaned:
        return None

    direct_symbol = _first_explicit_symbol(cleaned) or (symbols[0] if symbols else None)
    lower = cleaned.lower()

    dca_translation = _heuristic_dca_translation(cleaned)
    if dca_translation is not None:
        return dca_translation

    buy_and_hold_translation = _heuristic_buy_and_hold_translation(cleaned)
    if buy_and_hold_translation is not None:
        return buy_and_hold_translation

    pairs_translation = _heuristic_pairs_translation(cleaned)
    if pairs_translation is not None:
        return pairs_translation

    relative_strength_translation = _heuristic_relative_strength_translation(cleaned)
    if relative_strength_translation is not None:
        return relative_strength_translation

    ranking_translation = _heuristic_ranking_translation(cleaned)
    if ranking_translation is not None:
        return ranking_translation

    basket_translation = _heuristic_basket_translation(cleaned)
    if basket_translation is not None:
        return basket_translation

    politician_translation = _heuristic_politician_translation(cleaned)
    if politician_translation is not None:
        return politician_translation

    news_translation = _heuristic_news_translation(cleaned, symbols=symbols)
    if news_translation is not None:
        return news_translation

    if direct_symbol and any(keyword in lower for keyword in ["momentum", "trend", "bullish", "breakout", "rolls over", "trend rolls over"]):
        canonical = (
            f"Buy when the 20 day SMA crosses above the 50 day SMA. "
            f"Sell when the 20 day SMA crosses below the 50 day SMA."
        )
        assumptions = [
            f"Used {direct_symbol} as the traded symbol." if not _first_explicit_symbol(cleaned) and symbols else f"Kept {direct_symbol} as the traded symbol.",
            "Interpreted vague momentum/trend language as a 20/50 day SMA crossover.",
        ]
        return _validated_translation(
            canonical,
            explanation="Mapped the vague momentum idea to a standard moving-average crossover so it can be backtested.",
            notes=["single_asset", "heuristic_fallback"],
            assumptions=assumptions,
        )

    return None


def _entity_resolution_translation(strategy_text: str, *, compiler: LLMCompiler = "dsl") -> LLMTranslation | None:
    from nlpbacktest.parser import parse_strategy

    cleaned = _normalize_light_canonical_text(" ".join(strategy_text.strip().split()))
    normalized = _normalize_canonical_strategy_text(cleaned)
    if normalized == cleaned:
        return None
    try:
        strategy = parse_strategy(normalized)
    except Exception:  # noqa: BLE001
        return None
    assumptions = []
    if normalized != cleaned:
        assumptions.append(f"Resolved entity names in the prompt to tradable tickers: {normalized}")
    return LLMTranslation(
        dsl_strategy=strategy_to_dsl(strategy),
        python_strategy=strategy_to_python(strategy),
        canonical_strategy=strategy_to_canonical(strategy),
        explanation="Resolved the named company or brand references into tradable tickers after the LLM could not produce valid DSL.",
        notes=[strategy.strategy_type, "entity_resolution_fallback"],
        assumptions=assumptions,
        model="entity-resolution-fallback",
        provider="system",
    )


def _heuristic_dca_translation(strategy_text: str) -> LLMTranslation | None:
    shares_match = re.search(
        r"buy\s+(?P<amount>\d+(?:\.\d+)?)\s+shares?\s+of\s+(?P<symbol>[A-Z]+)\s+every\s+(?P<frequency>trading\s+day|day|daily|week|weekly|month|monthly)(?:\s+starting\s+(?:in|on)\s+(?P<start>\d{4}(?:-\d{2}-\d{2})?))?(?:\s+and\s+hold)?",
        strategy_text,
        re.IGNORECASE,
    )
    if shares_match:
        amount = shares_match.group("amount")
        symbol = shares_match.group("symbol").upper()
        frequency = shares_match.group("frequency").lower()
        start = shares_match.group("start")
        frequency_label = _normalized_dca_frequency(frequency)
        canonical = f"Buy {amount} share{'s' if float(amount) != 1 else ''} of {symbol} every {frequency_label}"
        if start:
            canonical += f" starting in {start}"
        canonical += " and hold."
        return _validated_translation(
            canonical,
            explanation="Converted the prompt into a recurring share-based DCA strategy.",
            notes=["dca", "heuristic_fallback"],
            assumptions=[],
        )

    dollars_match = re.search(
        r"invest\s+\$?(?P<amount>\d+(?:\.\d+)?)\s+(?:dollars?\s+)?(?:into|in)\s+(?P<symbol>[A-Z]+)\s+every\s+(?P<frequency>trading\s+day|day|daily|week|weekly|month|monthly)(?:\s+starting\s+(?:in|on)\s+(?P<start>\d{4}(?:-\d{2}-\d{2})?))?(?:\s+and\s+hold)?",
        strategy_text,
        re.IGNORECASE,
    )
    if dollars_match:
        amount = dollars_match.group("amount")
        symbol = dollars_match.group("symbol").upper()
        frequency = _normalized_dca_frequency(dollars_match.group("frequency").lower())
        start = dollars_match.group("start")
        canonical = f"Invest ${amount} into {symbol} every {frequency}"
        if start:
            canonical += f" starting in {start}"
        canonical += " and hold."
        return _validated_translation(
            canonical,
            explanation="Converted the prompt into a recurring dollar-cost-averaging strategy.",
            notes=["dca", "heuristic_fallback"],
            assumptions=[],
        )
    return None


def _heuristic_buy_and_hold_translation(strategy_text: str) -> LLMTranslation | None:
    normalized_text = _normalize_canonical_strategy_text(strategy_text)
    long_match = re.search(
        r"(?:(?:buy|go\s+long|long)\s+)(?P<symbols>[A-Z][A-Z\-\.]+(?:\s*,\s*[A-Z][A-Z\-\.]+)*(?:\s+and\s+[A-Z][A-Z\-\.]+)?)(?:\s+(?:(?:on\s+)?day\s+(?:one|1)|at\s+the\s+start|from\s+the\s+start|from\s+day\s+(?:one|1)))?\s+and\s+hold(?:\s+until\s+the\s+end)?",
        normalized_text,
        re.IGNORECASE,
    )
    if long_match:
        symbols = _clean_extracted_symbol_list(long_match.group("symbols"))
        target = " and ".join(symbols) if len(symbols) == 2 else ", ".join(symbols)
        canonical = f"Buy {target} and hold."
        assumptions = ["Interpreted the prompt as entering on the first available bar and exiting on the final bar."]
        if len(symbols) > 1:
            assumptions.append("Split capital evenly across the named symbols.")
        if normalized_text != strategy_text:
            assumptions.insert(0, f"Resolved named companies or brands to {', '.join(symbols)}.")
        return _validated_translation(
            canonical,
            explanation="Mapped the prompt to a buy-and-hold strategy.",
            notes=["buy_and_hold", "heuristic_fallback"],
            assumptions=assumptions,
        )

    short_match = re.search(
        r"(?:(?:short|go\s+short)\s+)(?P<symbols>[A-Z][A-Z\-\.]+(?:\s*,\s*[A-Z][A-Z\-\.]+)*(?:\s+and\s+[A-Z][A-Z\-\.]+)?)(?:\s+(?:(?:on\s+)?day\s+(?:one|1)|at\s+the\s+start|from\s+the\s+start|from\s+day\s+(?:one|1)))?\s+and\s+hold(?:\s+until\s+the\s+end)?",
        normalized_text,
        re.IGNORECASE,
    )
    if short_match:
        symbols = _clean_extracted_symbol_list(short_match.group("symbols"))
        target = " and ".join(symbols) if len(symbols) == 2 else ", ".join(symbols)
        canonical = f"Short {target} and hold."
        assumptions = ["Interpreted the prompt as entering on the first available bar and exiting on the final bar."]
        if len(symbols) > 1:
            assumptions.append("Split capital evenly across the named symbols.")
        if normalized_text != strategy_text:
            assumptions.insert(0, f"Resolved named companies or brands to {', '.join(symbols)}.")
        return _validated_translation(
            canonical,
            explanation="Mapped the prompt to a short-and-hold strategy.",
            notes=["buy_and_hold", "heuristic_fallback"],
            assumptions=assumptions,
        )
    return None


def _heuristic_pairs_translation(strategy_text: str) -> LLMTranslation | None:
    normalized_text = _normalize_canonical_strategy_text(strategy_text)
    long_match = re.search(
        r"(?:go\s+)?long\s+(?P<base>[A-Z]+)\s+and\s+short\s+(?P<quote>[A-Z]+).*(?:stretched\s+apart|normalize|mean\s+revert|too\s+far\s+apart)",
        normalized_text,
        re.IGNORECASE,
    )
    if long_match:
        base = long_match.group("base").upper()
        quote = long_match.group("quote").upper()
        canonical = (
            f"Long {base} and short {quote} when the 20 day ratio z-score of {base} and {quote} is below -2. "
            f"Exit when it is above 0."
        )
        return _validated_translation(
            canonical,
            explanation="Interpreted the vague pair mean-reversion idea as a 20 day ratio z-score strategy.",
            notes=["pairs", "heuristic_fallback"],
            assumptions=[
                "Used a 20 day lookback for the pair signal.",
                "Used a -2 z-score entry and 0 exit as default mean-reversion thresholds.",
            ],
        )

    short_match = re.search(
        r"(?:go\s+)?short\s+(?P<base>[A-Z]+)\s+and\s+long\s+(?P<quote>[A-Z]+).*(?:stretched\s+apart|normalize|mean\s+revert|too\s+far\s+apart)",
        normalized_text,
        re.IGNORECASE,
    )
    if short_match:
        base = short_match.group("base").upper()
        quote = short_match.group("quote").upper()
        canonical = (
            f"Short {base} and long {quote} when the 20 day ratio z-score of {base} and {quote} is above 2. "
            f"Exit when it is below 0."
        )
        return _validated_translation(
            canonical,
            explanation="Interpreted the vague pair mean-reversion idea as a 20 day ratio z-score strategy.",
            notes=["pairs", "heuristic_fallback"],
            assumptions=[
                "Used a 20 day lookback for the pair signal.",
                "Used a +2 z-score entry and 0 exit as default mean-reversion thresholds.",
            ],
        )

    generic_match = re.search(
        r"(?:do\s+)?pairs?\s+trading\s+(?:with|on|using)\s+(?P<base>[A-Z][A-Z\-\.]+)\s+(?:and|vs|versus)\s+(?P<quote>[A-Z][A-Z\-\.]+)",
        normalized_text,
        re.IGNORECASE,
    ) or re.search(
        r"(?:pair\s+trade|trade\s+the\s+pair)\s+(?P<base>[A-Z][A-Z\-\.]+)\s+(?:and|vs|versus)\s+(?P<quote>[A-Z][A-Z\-\.]+)",
        normalized_text,
        re.IGNORECASE,
    )
    if generic_match:
        base = _clean_extracted_symbol(generic_match.group("base"))
        quote = _clean_extracted_symbol(generic_match.group("quote"))
        canonical = (
            f"Long {base} and short {quote} when the 20 day ratio z-score of {base} and {quote} is below -2. "
            f"Exit when it is above 0."
        )
        assumptions = [
            "Interpreted the vague pair-trading request as a mean-reversion strategy.",
            "Used a 20 day lookback for the pair signal.",
            "Used a -2 z-score entry and 0 exit as default mean-reversion thresholds.",
            f"Assumed the pair direction starts long {base} and short {quote}.",
        ]
        if normalized_text != strategy_text:
            assumptions.insert(0, f"Resolved named companies or brands to {base} and {quote}.")
        return _validated_translation(
            canonical,
            explanation="Mapped the broad pair-trading idea to a supported default pairs mean-reversion rule.",
            notes=["pairs", "heuristic_fallback"],
            assumptions=assumptions,
        )
    return None


def _heuristic_relative_strength_translation(strategy_text: str) -> LLMTranslation | None:
    match = re.search(
        r"buy\s+(?P<trade>[A-Z]+)\s+when\s+(?:it|the\s+stock)\s+is\s+(?:outperforming|stronger\s+than)\s+(?P<reference>[A-Z]+)",
        strategy_text,
        re.IGNORECASE,
    )
    if not match:
        match = re.search(
            r"buy\s+(?P<trade>[A-Z]+).*(?:relative\s+strength).*(?:versus|vs)\s+(?P<reference>[A-Z]+)",
            strategy_text,
            re.IGNORECASE,
        )
    if match:
        trade = match.group("trade").upper()
        reference = match.group("reference").upper()
        canonical = (
            f"Buy {trade} when the 20 day relative strength of {trade} versus {reference} is above 5%. "
            f"Sell when it is below 1%."
        )
        return _validated_translation(
            canonical,
            explanation="Mapped the vague outperformance idea to a supported relative-strength rule.",
            notes=["relative_strength", "heuristic_fallback"],
            assumptions=[
                "Used a 20 day relative-strength lookback.",
                "Used 5% entry and 1% exit thresholds.",
            ],
        )
    return None


def _heuristic_ranking_translation(strategy_text: str) -> LLMTranslation | None:
    from nlpbacktest.universes import resolve_universe_alias

    top_match = re.search(
        r"(?:buy|own)\s+top\s+(?P<count>\d+)\s+strongest\s+(?:of\s+)?(?P<universe>.+?)\s+each\s+(?P<freq>week|month|weekly|monthly)(?:\s+based\s+on\s+(?P<period>\d+)\s+day\s+momentum|\s+based\s+on\s+recent\s+momentum|\s+based\s+on\s+momentum)?",
        strategy_text,
        re.IGNORECASE,
    )
    if top_match:
        count = int(top_match.group("count"))
        freq = _normalized_rebalance_frequency(top_match.group("freq"))
        period = int(top_match.group("period") or 90)
        universe_text = top_match.group("universe")
        resolved = _resolve_universe_for_ranking(universe_text)
        if resolved is not None:
            symbols, assumption = resolved
            canonical = f"Buy top {count} strongest of {','.join(symbols)} each {freq} based on {period} day momentum."
            assumptions = []
            if assumption:
                assumptions.append(assumption)
            if top_match.group("period") is None:
                assumptions.append("Used a 90 day lookback for unspecified momentum.")
            return _validated_translation(
                canonical,
                explanation="Mapped the prompt to a supported ranking rotation strategy.",
                notes=["ranking", "heuristic_fallback"],
                assumptions=assumptions,
            )

    generic_match = re.search(
        r"(?:buy|own|trade)\s+(?P<universe>.+?)\s+when\s+(?:momentum\s+improves|they(?:'re| are)\s+strong|they(?:'re| are)\s+getting\s+stronger|bullish)",
        strategy_text,
        re.IGNORECASE,
    )
    if generic_match:
        resolved = _resolve_universe_for_ranking(generic_match.group("universe"))
        if resolved is not None:
            symbols, assumption = resolved
            assumptions = [
                "Interpreted the vague momentum idea as a monthly top-2 ranking rotation.",
                "Used a 90 day momentum lookback.",
            ]
            if assumption:
                assumptions.insert(0, assumption)
            canonical = f"Buy top 2 strongest of {','.join(symbols)} each month based on 90 day momentum."
            return _validated_translation(
                canonical,
                explanation="Converted the broad group momentum idea into a supported ranking strategy.",
                notes=["ranking", "heuristic_fallback"],
                assumptions=assumptions,
            )
    return None


def _heuristic_basket_translation(strategy_text: str) -> LLMTranslation | None:
    from nlpbacktest.universes import ALIAS_TO_CANONICAL, resolve_universe_alias

    lower = strategy_text.lower()
    matched_alias = next((alias for alias in sorted(ALIAS_TO_CANONICAL, key=len, reverse=True) if alias in lower), None)
    if not matched_alias:
        return None
    canonical_alias, _, assumption = resolve_universe_alias(matched_alias)

    if re.search(r"green\s+\d+\s+days?\s+in\s+a\s+row|opens?\s+green\s+\d+\s+days?\s+in\s+a\s+row|green\s+two\s+days?\s+in\s+a\s+row", lower):
        day_match = re.search(r"green\s+(?P<days>\d+)\s+days?", lower)
        days = int(day_match.group("days")) if day_match else 2
        canonical = f"Buy {canonical_alias} every time it opens in the green {days} days in a row. Sell when any asset opens in the red 1 day in a row."
        return _validated_translation(
            canonical,
            explanation="Mapped the named basket idea to a supported basket streak rule.",
            notes=["basket_pattern", "heuristic_fallback"],
            assumptions=[assumption, "Used a 1 day red-open exit when the prompt did not specify an exit."],
        )

    if any(keyword in lower for keyword in ["bullish", "strong", "green", "uptrend", "positive"]):
        canonical = f"Buy {canonical_alias} every time it opens in the green 2 days in a row. Sell when any asset opens in the red 1 day in a row."
        return _validated_translation(
            canonical,
            explanation="Mapped the vague basket idea to a simple supported streak-based basket rule.",
            notes=["basket_pattern", "heuristic_fallback"],
            assumptions=[
                assumption,
                "Interpreted bullish group language as a 2 day green-open confirmation rule.",
                "Used a 1 day red-open exit when the prompt did not specify one.",
            ],
        )
    return None


def _heuristic_politician_translation(strategy_text: str) -> LLMTranslation | None:
    match = re.search(
        r"(?:copy|track|follow|replicate)\s+(?P<name>[A-Z][A-Z\s\.'-]+?)(?:'s)?\s+(?P<action>moves|trades|buys|purchases)",
        strategy_text,
        re.IGNORECASE,
    )
    if match is None:
        return None
    name = " ".join(part.capitalize() for part in match.group("name").replace("'s", "").split())
    hold_days_match = re.search(r"hold\s+for\s+(?P<days>\d+)\s+days?", strategy_text, re.IGNORECASE)
    delay_match = re.search(r"(?P<days>\d+)\s+trading\s+days?\s+after\s+disclosure", strategy_text, re.IGNORECASE)
    hold_days = int(hold_days_match.group("days")) if hold_days_match else 30
    delay_days = int(delay_match.group("days")) if delay_match else 1
    canonical = f"Copy {name} buys {delay_days} trading day{'s' if delay_days != 1 else ''} after disclosure and hold for {hold_days} days."
    assumptions = []
    if match.group("action").lower() in {"moves", "trades"}:
        assumptions.append("Interpreted copy moves as following disclosed stock buys only.")
    assumptions.append(f"Used a {delay_days} trading day delay after disclosure.")
    assumptions.append(f"Used a {hold_days} day holding window.")
    return _validated_translation(
        canonical,
        explanation="Mapped the idea to a politician disclosure copy-trading strategy.",
        notes=["politician_copy", "heuristic_fallback"],
        assumptions=assumptions,
    )


def _heuristic_news_translation(strategy_text: str, *, symbols: list[str] | None = None) -> LLMTranslation | None:
    normalized_text = _normalize_canonical_strategy_text(strategy_text)
    lower = normalized_text.lower()
    if not any(keyword in lower for keyword in ["news", "mentions", "sentiment", "headline", "headlines"]):
        return None

    symbol = _first_explicit_symbol(normalized_text) or (symbols[0] if symbols else None)
    if not symbol:
        return None

    quoted_keyword = re.search(r"['\"](?P<keyword>[^'\"]+)['\"]", strategy_text)
    keyword = quoted_keyword.group("keyword").strip() if quoted_keyword else None
    if keyword is None:
        between_match = re.search(
            r"(?:word|keyword|mentions?\s+of|news\s+mentions?\s+of|sentiment\s+around)\s+(?P<keyword>[A-Za-z0-9][A-Za-z0-9\s\-']+?)(?:\s+(?:appears?|spikes?|surges?|jumps?|is|are|in\s+the\s+news)|[.,]|$)",
            strategy_text,
            re.IGNORECASE,
        )
        if between_match:
            keyword = between_match.group("keyword").strip()
    if keyword is None:
        prompt_after_when = re.search(
            r"when\s+(?P<keyword>[A-Za-z0-9][A-Za-z0-9\s\-']+?)\s+(?:appears?|shows\s+up|comes\s+up)\s+in\s+the\s+news",
            strategy_text,
            re.IGNORECASE,
        )
        if prompt_after_when:
            keyword = prompt_after_when.group("keyword").strip()
    if keyword is None:
        return None

    lookback_match = re.search(r"(?P<days>\d+)\s+day\s+average", strategy_text, re.IGNORECASE)
    threshold_match = re.search(r"(?P<value>\d+(?:\.\d+)?)x\s+(?:their|the)\s+\d+\s+day\s+average", strategy_text, re.IGNORECASE)
    hold_match = re.search(r"hold\s+for\s+(?P<days>\d+)\s+days?|sell\s+after\s+(?P<alt>\d+)\s+days?", strategy_text, re.IGNORECASE)
    sentiment = "any"
    if "negative sentiment" in lower or "negative news" in lower or "bad news" in lower:
        sentiment = "negative"
    elif "positive sentiment" in lower or "positive news" in lower or "good news" in lower:
        sentiment = "positive"

    lookback = int(lookback_match.group("days")) if lookback_match else 30
    threshold = float(threshold_match.group("value")) if threshold_match else 2.0
    hold_days = int(hold_match.group("days") or hold_match.group("alt")) if hold_match else 10
    canonical = (
        f"Buy {symbol} when "
        f"{'' if sentiment == 'any' else f'{sentiment} '}news mentions of {keyword} are above "
        f"{threshold:g}x their {lookback} day average. Sell after {hold_days} days."
    )
    assumptions = [
        f"Used {symbol} as the traded symbol." if not _first_explicit_symbol(normalized_text) and symbols else f"Kept {symbol} as the traded symbol.",
        f"Used a {lookback} day rolling news baseline.",
        f"Used a {threshold:g}x spike threshold.",
        "Entered 1 trading day after the news spike to avoid same-day lookahead.",
        f"Used a {hold_days} day holding window.",
    ]
    if sentiment != "any":
        assumptions.append(f"Filtered the news series to {sentiment} tone.")
    return _validated_translation(
        canonical,
        explanation="Mapped the prompt to a keyword-driven news event strategy.",
        notes=["news_keyword", "heuristic_fallback"],
        assumptions=assumptions,
    )


def _resolve_universe_for_ranking(universe_text: str) -> tuple[list[str], str | None] | None:
    from nlpbacktest.universes import ALIAS_TO_CANONICAL, resolve_universe_alias

    compact = universe_text.strip()
    if not compact:
        return None
    lower = compact.lower()
    matched_alias = next((alias for alias in sorted(ALIAS_TO_CANONICAL, key=len, reverse=True) if alias in lower), None)
    if matched_alias:
        _, symbols, assumption = resolve_universe_alias(matched_alias)
        return symbols, assumption
    explicit_symbols = [item.strip().upper() for item in compact.split(",") if item.strip()]
    if explicit_symbols and all(re.fullmatch(r"[A-Z]+", item) for item in explicit_symbols):
        return explicit_symbols, None
    return None


def _validated_translation(
    canonical_strategy: str,
    *,
    explanation: str,
    notes: list[str],
    assumptions: list[str],
) -> LLMTranslation:
    canonical_strategy = _normalize_canonical_strategy_text(canonical_strategy)
    strategy = _validate_canonical_strategy(canonical_strategy)
    return LLMTranslation(
        dsl_strategy=strategy_to_dsl(strategy),
        python_strategy=strategy_to_python(strategy),
        canonical_strategy=canonical_strategy,
        explanation=explanation,
        notes=notes,
        assumptions=assumptions,
        model="heuristic-fallback",
        provider="system",
    )


def _normalized_dca_frequency(frequency: str) -> str:
    normalized = frequency.lower().strip()
    if normalized in {"day", "daily"}:
        return "day"
    if normalized == "trading day":
        return "trading day"
    if normalized in {"week", "weekly"}:
        return "week"
    return "month"


def _normalized_rebalance_frequency(frequency: str) -> str:
    normalized = frequency.lower().strip()
    return "month" if normalized in {"month", "monthly"} else "week"


def _first_explicit_symbol(text: str) -> str | None:
    symbols = re.findall(r"\b[A-Z]{2,5}\b", text)
    return symbols[0] if symbols else None


def _clean_extracted_symbol(text: str) -> str:
    return re.sub(r"[^A-Z\-]", "", text.upper())


def _clean_extracted_symbol_list(text: str) -> list[str]:
    normalized = re.sub(r"\s+and\s+", ",", text.strip(), flags=re.IGNORECASE)
    return [_clean_extracted_symbol(item) for item in normalized.split(",") if _clean_extracted_symbol(item)]


def _normalize_canonical_strategy_text(text: str) -> str:
    normalized = _normalize_light_canonical_text(text)
    normalized = normalize_symbol_names_in_text(normalized)
    normalized = re.sub(r"\bLong\s+([A-Z]{2,5})\s+and\s+Short\s+([A-Z]{2,5})\b", r"Long \1 and short \2", normalized)
    normalized = re.sub(r"\bShort\s+([A-Z]{2,5})\s+and\s+Long\s+([A-Z]{2,5})\b", r"Short \1 and long \2", normalized)
    return " ".join(normalized.split())


def _normalize_light_canonical_text(text: str) -> str:
    normalized = text
    replacements = {
        r"\bsimple moving average\b": "SMA",
        r"\bexponential moving average\b": "EMA",
        r"\brelative strength index\b": "RSI",
        r"\bs&p 500\b": "SPY",
        r"\bsp500\b": "SPY",
    }
    for pattern, replacement in replacements.items():
        normalized = re.sub(pattern, replacement, normalized, flags=re.IGNORECASE)
    for word, numeral in NUMBER_WORDS.items():
        normalized = re.sub(rf"\b{word}\b", numeral, normalized, flags=re.IGNORECASE)
    return " ".join(normalized.split())


def _validate_canonical_strategy(canonical_strategy: str):
    from nlpbacktest.parser import parse_strategy

    return parse_strategy(canonical_strategy)


def _repair_prompt(strategy_text: str, invalid_output: str, error_message: str) -> str:
    return (
        "Your last answer was not usable by the parser.\n"
        f"Original user strategy:\n{strategy_text}\n\n"
        f"Your invalid output:\n{invalid_output}\n\n"
        f"Parser error:\n{error_message}\n\n"
        "Return ONLY valid JSON in the requested compiler format and make sure the strategy is executable."
    )


def _python_translation_prompt(strategy_text: str, *, schema: dict[str, object], symbol_context: str) -> str:
    return (
        "Convert the user's trading idea into a structured strategy_intent object for a local backtester.\n"
        "Return valid JSON only.\n"
        "Do not return Python source in strategy_intent.\n"
        "The app will compile the strategy_intent into StrategySpec(...) itself.\n"
        "Use only fields that match supported backtester strategy families.\n"
        "Keep the expression aligned with supported backtester strategy families.\n"
        "Resolve company names and small misspellings to tradable tickers when unambiguous, and mention assumptions.\n"
        "If the user asks for a vague pair trade, you may default to a 20 day ratio z-score mean-reversion setup.\n"
        "If the user asks to buy and hold, you may use strategy_type='buy_and_hold' with hold_symbol or hold_universe.\n\n"
        "strategy_intent examples:\n"
        '- {"strategy_intent":{"strategy_type":"buy_and_hold","side":"long","hold_symbol":"NVDA","hold_universe":["NVDA"]},"canonical_strategy":"Buy NVDA and hold.","explanation":"Mapped the prompt to a buy-and-hold strategy.","notes":["buy_and_hold"],"assumptions":["Interpreted hold as first-bar entry through final-bar exit."]}\n'
        '- {"strategy_intent":{"strategy_type":"buy_and_hold","side":"long","hold_universe":["MSFT","META"]},"canonical_strategy":"Buy MSFT and META and hold.","explanation":"Mapped the prompt to a multi-asset buy-and-hold strategy.","notes":["buy_and_hold"],"assumptions":["Split capital evenly across the named symbols."]}\n'
        '- {"strategy_intent":{"strategy_type":"single_asset","side":"long","entry_conditions":[{"left":{"kind":"sma","period":10},"comparator":"crosses_above","right":{"kind":"sma","period":20}},{"left":{"kind":"rsi","period":14},"comparator":"below","right":65.0}],"exit_conditions":[{"left":{"kind":"sma","period":10},"comparator":"crosses_below","right":{"kind":"sma","period":20}},{"left":{"kind":"rsi","period":14},"comparator":"above","right":75.0}]},"canonical_strategy":"Buy when the 10 day SMA crosses above the 20 day SMA and RSI is below 65. Sell when the 10 day SMA crosses below the 20 day SMA or RSI is above 75.","explanation":"Translated the prompt into a single-asset indicator strategy.","notes":["single_asset"],"assumptions":[]}\n'
        '- {"strategy_intent":{"strategy_type":"pairs","side":"long","pair_base_symbol":"KO","pair_quote_symbol":"PEP","pair_signal_kind":"ratio_zscore","pair_zscore_period":20,"pair_entry_zscore":-2.0,"pair_exit_zscore":0.0},"canonical_strategy":"Long KO and short PEP when the 20 day ratio z-score of KO and PEP is below -2. Exit when it is above 0.","explanation":"Mapped the broad pair-trading idea to a supported default pairs mean-reversion rule.","notes":["pairs"],"assumptions":["Resolved Coke to KO and Pepsi to PEP."]}\n\n'
        '- {"strategy_intent":{"strategy_type":"politician_copy","side":"long","politician_name":"Nancy Pelosi","politician_trade_action":"buy","disclosure_delay_days":1,"max_holding_days":30},"canonical_strategy":"Copy Nancy Pelosi buys 1 trading day after disclosure and hold for 30 days.","explanation":"Mapped the prompt to a politician disclosure copy-trading strategy.","notes":["politician_copy"],"assumptions":["Interpreted copy moves as following disclosed stock buys only."]}\n\n'
        '- {"strategy_intent":{"strategy_type":"news_keyword","side":"long","news_symbol":"XLE","news_keyword":"war","news_lookback_days":30,"news_spike_threshold":2.0,"news_sentiment":"any","news_entry_delay_days":1,"max_holding_days":10},"canonical_strategy":"Buy XLE when news mentions of war are above 2x their 30 day average. Sell after 10 days.","explanation":"Mapped the prompt to a keyword-driven news event strategy.","notes":["news_keyword"],"assumptions":["Used a 30 day baseline, 2x spike threshold, and 1 trading day entry delay."]}\n\n'
        f"{symbol_context}"
        f"Return this JSON shape exactly:\n{json.dumps(schema)}\n\n"
        f"User strategy:\n{strategy_text}"
    )


def _translate_strategy_with_openai(
    strategy_text: str,
    *,
    model: str | None = None,
    symbols: list[str] | None = None,
    compiler: LLMCompiler = "dsl",
) -> LLMTranslation:
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY is not set. Add it to enable OpenAI strategy translation.")

    resolved_model = model or os.getenv("OPENAI_MODEL") or DEFAULT_OPENAI_MODEL

    try:
        from openai import OpenAI
    except ImportError as exc:
        raise RuntimeError("The OpenAI Python SDK is not installed. Install the 'openai' package to use the OpenAI provider.") from exc

    client = OpenAI(api_key=api_key)
    response = client.responses.create(
        model=resolved_model,
        input=[
            {
                "role": "system",
                "content": "You translate trading ideas into a supported canonical backtest rule language and return strict JSON.",
            },
            {
                "role": "user",
                "content": _translation_prompt(strategy_text, symbols=symbols, compiler=compiler),
            },
        ],
        text={
            "format": {
                "type": "json_schema",
                "name": "strategy_translation",
                "strict": True,
                "schema": {
                    "type": "object",
                    "properties": {
                        "canonical_strategy": {"type": "string"},
                        **({"strategy_intent": {"type": "object", "additionalProperties": True}} if compiler == "python" else {"dsl_strategy": {"type": "string"}}),
                        "explanation": {"type": "string"},
                        "notes": {"type": "array", "items": {"type": "string"}},
                        "assumptions": {"type": "array", "items": {"type": "string"}},
                    },
                    "required": [("strategy_intent" if compiler == "python" else "dsl_strategy"), "canonical_strategy", "explanation", "notes", "assumptions"],
                    "additionalProperties": False,
                },
            }
        },
    )

    output_text = getattr(response, "output_text", "") or ""
    if not output_text:
        raise RuntimeError("The OpenAI response did not contain translated strategy text.")
    try:
        payload = json.loads(output_text)
    except json.JSONDecodeError as exc:
        raise RuntimeError("The OpenAI response was not valid JSON for strategy translation.") from exc
    return _normalize_translation_payload(payload, model=resolved_model, provider="openai", compiler=compiler)


def _translate_strategy_with_ollama(
    strategy_text: str,
    *,
    model: str | None = None,
    symbols: list[str] | None = None,
    compiler: LLMCompiler = "dsl",
) -> LLMTranslation:
    resolved_model = model or os.getenv("OLLAMA_MODEL") or DEFAULT_OLLAMA_MODEL
    base_url = (os.getenv("OLLAMA_BASE_URL") or DEFAULT_OLLAMA_BASE_URL).rstrip("/")
    prompt = _translation_prompt(strategy_text, symbols=symbols, compiler=compiler)
    last_error = ""
    last_response_text = ""
    for attempt in range(2):
        response_text = _ollama_generate(base_url, resolved_model, prompt)
        last_response_text = response_text
        try:
            payload = json.loads(response_text)
        except json.JSONDecodeError as exc:
            last_error = f"Invalid JSON: {exc}"
            prompt = _repair_prompt(strategy_text, response_text, last_error)
            continue
        try:
            translation = _normalize_translation_payload(payload, model=resolved_model, provider="ollama", compiler=compiler)
        except Exception as exc:  # noqa: BLE001
            last_error = str(exc)
            prompt = _repair_prompt(strategy_text, response_text, last_error)
            continue
        try:
            _validate_canonical_strategy(translation.canonical_strategy)
            return translation
        except Exception as exc:  # noqa: BLE001
            last_error = str(exc)
            prompt = _repair_prompt(strategy_text, response_text, last_error)
    raise RuntimeError(f"Ollama returned an unusable translation. Last error: {last_error or last_response_text}")


def _ollama_generate(base_url: str, model: str, prompt: str) -> str:
    body = {
        "model": model,
        "prompt": prompt,
        "stream": False,
        "format": "json",
    }
    req = request.Request(
        f"{base_url}/api/generate",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with request.urlopen(req, timeout=90) as response:
            raw = json.loads(response.read().decode("utf-8"))
    except error.URLError as exc:
        raise RuntimeError(
            "Could not reach Ollama. Start Ollama locally and ensure OLLAMA_BASE_URL is correct."
        ) from exc
    except json.JSONDecodeError as exc:
        raise RuntimeError("Ollama returned an invalid JSON envelope.") from exc

    response_text = str(raw.get("response", "")).strip()
    if not response_text:
        raise RuntimeError("Ollama did not return translated strategy text.")
    return response_text
