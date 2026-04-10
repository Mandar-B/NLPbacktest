from __future__ import annotations

import json
import os
from dataclasses import dataclass
from urllib import error, request

LLMProvider = str
DEFAULT_LLM_PROVIDER = "ollama"
DEFAULT_OPENAI_MODEL = "gpt-4o-mini"
DEFAULT_OLLAMA_MODEL = "llama3.2:3b"
DEFAULT_OLLAMA_BASE_URL = "http://127.0.0.1:11434"


@dataclass(slots=True)
class LLMTranslation:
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
) -> LLMTranslation:
    resolved_provider = (provider or os.getenv("LLM_PROVIDER") or DEFAULT_LLM_PROVIDER).strip().lower()
    if resolved_provider == "openai":
        return _translate_strategy_with_openai(strategy_text, model=model, symbols=symbols)
    if resolved_provider == "ollama":
        return _translate_strategy_with_ollama(strategy_text, model=model, symbols=symbols)
    raise RuntimeError(f"Unsupported LLM provider: {resolved_provider}")


def _translation_prompt(strategy_text: str, *, symbols: list[str] | None = None) -> str:
    schema = {
        "canonical_strategy": "string",
        "explanation": "string",
        "notes": ["string"],
        "assumptions": ["string"],
    }
    symbol_context = ""
    if symbols:
        unique_symbols = [symbol for symbol in symbols if symbol]
        if unique_symbols:
            symbol_context = (
                f"Available symbols from the user input: {', '.join(unique_symbols)}.\n"
                f"If the strategy does not name a symbol explicitly, prefer {unique_symbols[0]} as the traded symbol.\n\n"
            )
    return (
        "Convert the user's trading idea into the supported canonical rule language for a local backtester.\n"
        "Supported families are:\n"
        "- single-asset indicator rules\n"
        "- dual long/short single-asset rules\n"
        "- pairs ratio/spread z-score\n"
        "- pairs ratio/spread momentum\n"
        "- pairs Bollinger\n"
        "- relative strength\n"
        "- leader-laggard\n"
        "- ranking rotation\n\n"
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
        "- The canonical_strategy must itself be a parser-ready strategy string.\n"
        "- The explanation must be a short plain-English blurb for the user describing what you mapped, simplified, or assumed.\n"
        "- Use only canonical supported phrases the parser can handle.\n"
        "- If you must simplify the idea, keep the intent and add assumptions.\n"
        "- For vague sector/group names, map them to one supported basket alias and mention the assumption.\n"
        "- Do not add unsupported concepts like options, intraday order books, or macro data.\n\n"
        "Canonical examples:\n"
        '- {"canonical_strategy":"Buy when the 10 day SMA crosses above the 20 day SMA. Sell when the 10 day SMA crosses below the 20 day SMA.","explanation":"Translated the prompt into a single-asset moving-average crossover strategy without extra assumptions.","notes":["single_asset"],"assumptions":[]}\n'
        '- {"canonical_strategy":"Buy AAPL when the 20 day relative strength of AAPL versus SPY is above 5%. Sell when it is below 1%.","explanation":"Mapped the idea to a relative-strength strategy using AAPL versus SPY.","notes":["relative_strength"],"assumptions":[]}\n'
        '- {"canonical_strategy":"Buy top 2 strongest of AAPL,MSFT,SPY each month based on 90 day momentum.","explanation":"Interpreted the prompt as a monthly ranking rotation over the provided universe.","notes":["ranking"],"assumptions":[]}\n'
        '- {"canonical_strategy":"Long AAPL and short SPY when the 20 day ratio z-score of AAPL and SPY is below -2. Exit when it is above 0.","explanation":"Converted the idea into a pairs mean-reversion rule on the AAPL/SPY ratio z-score.","notes":["pairs"],"assumptions":[]}\n\n'
        '- {"canonical_strategy":"Buy MAG7 every time it opens in the green 2 days in a row.","explanation":"Mapped Magnificent 7 to the built-in MAG7 basket alias and interpreted the signal as all names opening above the previous close for two straight sessions.","notes":["basket_pattern"],"assumptions":["Mapped Magnificent 7 to the built-in MAG7 basket alias."]}\n\n'
        f"{symbol_context}"
        f"Return this JSON shape exactly:\n{json.dumps(schema)}\n\n"
        f"User strategy:\n{strategy_text}"
    )


def _normalize_translation_payload(payload: dict, *, model: str, provider: str) -> LLMTranslation:
    canonical_strategy = str(payload.get("canonical_strategy", "")).strip()
    if not canonical_strategy:
        raise RuntimeError(f"The {provider} translation did not return a canonical strategy.")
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


def _validate_canonical_strategy(canonical_strategy: str) -> None:
    from nlpbacktest.parser import parse_strategy

    parse_strategy(canonical_strategy)


def _repair_prompt(strategy_text: str, invalid_output: str, error_message: str) -> str:
    return (
        "Your last answer was not usable by the parser.\n"
        f"Original user strategy:\n{strategy_text}\n\n"
        f"Your invalid output:\n{invalid_output}\n\n"
        f"Parser error:\n{error_message}\n\n"
        "Return ONLY valid JSON with a canonical_strategy that matches one supported template exactly."
    )


def _translate_strategy_with_openai(
    strategy_text: str,
    *,
    model: str | None = None,
    symbols: list[str] | None = None,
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
                "content": _translation_prompt(strategy_text, symbols=symbols),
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
                        "explanation": {"type": "string"},
                        "notes": {"type": "array", "items": {"type": "string"}},
                        "assumptions": {"type": "array", "items": {"type": "string"}},
                    },
                    "required": ["canonical_strategy", "explanation", "notes", "assumptions"],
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
    return _normalize_translation_payload(payload, model=resolved_model, provider="openai")


def _translate_strategy_with_ollama(
    strategy_text: str,
    *,
    model: str | None = None,
    symbols: list[str] | None = None,
) -> LLMTranslation:
    resolved_model = model or os.getenv("OLLAMA_MODEL") or DEFAULT_OLLAMA_MODEL
    base_url = (os.getenv("OLLAMA_BASE_URL") or DEFAULT_OLLAMA_BASE_URL).rstrip("/")
    prompt = _translation_prompt(strategy_text, symbols=symbols)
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
        translation = _normalize_translation_payload(payload, model=resolved_model, provider="ollama")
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
