from __future__ import annotations

import csv
import io
import json
from datetime import date, datetime, UTC
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import pandas as pd
import yfinance as yf

from nlpbacktest.symbols import normalize_symbol_alias

DEFAULT_CACHE_DIR = Path(".cache") / "price_data"
YAHOO_CHART_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?interval=1d&includePrePost=false&events=div%2Csplits"


def resolve_price_data(
    data_path: str | Path | None = None,
    *,
    symbol: str | None = None,
    start: str | None = None,
    end: str | None = None,
    use_cache: bool = True,
) -> tuple[list[dict[str, float | str]], str]:
    if data_path:
        return load_price_data(data_path), f"csv:{Path(data_path)}"
    if not symbol:
        raise ValueError("Provide either --data or --symbol")
    resolved_symbol = normalize_symbol_alias(symbol)
    rows = fetch_price_data(resolved_symbol, start=start, end=end, use_cache=use_cache)
    return rows, f"symbol:{resolved_symbol}"


def load_price_data(path: str | Path) -> list[dict[str, float | str]]:
    rows: list[dict[str, float | str]] = []
    with Path(path).open("r", encoding="utf-8", newline="") as handle:
        rows = _read_csv_rows(handle.read())
    if not rows:
        raise ValueError("CSV contains no rows")
    return rows


def fetch_price_data(
    symbol: str,
    *,
    start: str | None = None,
    end: str | None = None,
    use_cache: bool = True,
    cache_dir: Path = DEFAULT_CACHE_DIR,
) -> list[dict[str, float | str]]:
    resolved_symbol = normalize_symbol_alias(symbol)
    normalized_symbol = _normalize_symbol(resolved_symbol)
    start_date = _parse_optional_date(start)
    end_date = _parse_optional_date(end)
    if start_date and end_date and start_date > end_date:
        raise ValueError("--start must be on or before --end")

    cache_path = cache_dir / f"{normalized_symbol}_daily.csv"
    cached_payload: str | None = None

    if use_cache and cache_path.exists():
        cached_payload = cache_path.read_text(encoding="utf-8")

    if cached_payload is not None:
        try:
            rows = _read_price_rows(cached_payload)
            filtered = _filter_by_date(rows, start=start_date, end=end_date)
            if filtered:
                return filtered
        except ValueError:
            cached_payload = None

    if cached_payload is None:
        try:
            raw_payload = _download_yfinance_history(_normalize_yahoo_symbol(resolved_symbol))
        except Exception:
            try:
                raw_payload = _download_yahoo_chart(_normalize_yahoo_symbol(resolved_symbol))
            except (HTTPError, URLError, TimeoutError) as exc:
                if use_cache and cache_path.exists():
                    cached_payload = cache_path.read_text(encoding="utf-8")
                else:
                    raise RuntimeError(
                        f"Could not fetch market data for {resolved_symbol.upper()}. "
                        "Check your network connection or use --data with a local CSV."
                    ) from exc
            else:
                cache_path.parent.mkdir(parents=True, exist_ok=True)
                cache_path.write_text(raw_payload, encoding="utf-8")
                cached_payload = raw_payload
        else:
            if use_cache and cache_path.exists():
                pass
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            cache_path.write_text(raw_payload, encoding="utf-8")
            cached_payload = raw_payload

    rows = _read_price_rows(cached_payload)
    filtered = _filter_by_date(rows, start=start_date, end=end_date)
    if not filtered:
        raise ValueError(f"No price data found for {resolved_symbol.upper()} in the requested date range")
    return filtered


def _read_price_rows(raw_data: str) -> list[dict[str, float | str]]:
    stripped = raw_data.lstrip()
    if stripped.startswith("{"):
        return _read_yahoo_chart_rows(raw_data)
    return _read_csv_rows(raw_data)


def _read_csv_rows(raw_csv: str) -> list[dict[str, float | str]]:
    rows: list[dict[str, float | str]] = []
    reader = csv.DictReader(io.StringIO(raw_csv))
    required = {"date", "open", "high", "low", "close", "volume"}
    if reader.fieldnames is None:
        raise ValueError("Price data is missing headers")

    normalized_fieldnames = {field.strip().lower() for field in reader.fieldnames}
    if not required.issubset(normalized_fieldnames):
        raise ValueError("CSV must include date, open, high, low, close, volume columns")

    for row in reader:
        normalized = {key.strip().lower(): value for key, value in row.items() if key is not None}
        if not normalized.get("date") or normalized["close"] in {"", "N/D"}:
            continue
        rows.append(
            {
                "date": normalized["date"],
                "open": float(normalized["open"]),
                "high": float(normalized["high"]),
                "low": float(normalized["low"]),
                "close": float(normalized["close"]),
                "volume": float(normalized["volume"]),
            }
        )
    if not rows:
        raise ValueError("CSV contains no rows")
    return rows


def _read_yahoo_chart_rows(raw_json: str) -> list[dict[str, float | str]]:
    payload = json.loads(raw_json)
    chart = payload.get("chart", {})
    error = chart.get("error")
    if error:
        raise ValueError(error.get("description", "Yahoo Finance returned an error"))

    results = chart.get("result") or []
    if not results:
        raise ValueError("Yahoo Finance returned no chart data")

    result = results[0]
    timestamps = result.get("timestamp") or []
    quote_list = (result.get("indicators") or {}).get("quote") or []
    if not timestamps or not quote_list:
        raise ValueError("Yahoo Finance chart data is missing price series")

    quote = quote_list[0]
    opens = quote.get("open") or []
    highs = quote.get("high") or []
    lows = quote.get("low") or []
    closes = quote.get("close") or []
    volumes = quote.get("volume") or []

    rows: list[dict[str, float | str]] = []
    for timestamp, open_, high, low, close, volume in zip(
        timestamps, opens, highs, lows, closes, volumes
    ):
        if None in {open_, high, low, close, volume}:
            continue
        rows.append(
            {
                "date": datetime.fromtimestamp(int(timestamp), UTC).date().isoformat(),
                "open": float(open_),
                "high": float(high),
                "low": float(low),
                "close": float(close),
                "volume": float(volume),
            }
        )
    if not rows:
        raise ValueError("Yahoo Finance returned no usable rows")
    return rows


def _filter_by_date(
    rows: list[dict[str, float | str]],
    *,
    start: date | None,
    end: date | None,
) -> list[dict[str, float | str]]:
    filtered: list[dict[str, float | str]] = []
    for row in rows:
        row_date = date.fromisoformat(str(row["date"]))
        if start and row_date < start:
            continue
        if end and row_date > end:
            continue
        filtered.append(row)
    return filtered


def _normalize_symbol(symbol: str) -> str:
    cleaned = symbol.strip().lower()
    if not cleaned:
        raise ValueError("Symbol cannot be empty")
    if "." not in cleaned:
        cleaned = f"{cleaned}.us"
    return cleaned


def _normalize_yahoo_symbol(symbol: str) -> str:
    cleaned = symbol.strip().upper()
    if not cleaned:
        raise ValueError("Symbol cannot be empty")
    return cleaned


def _download_yahoo_chart(symbol: str) -> str:
    request = Request(
        YAHOO_CHART_URL.format(symbol=symbol),
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/123.0.0.0 Safari/537.36"
            )
        },
    )
    with urlopen(request, timeout=15) as response:
        return response.read().decode("utf-8")


def _download_yfinance_history(symbol: str) -> str:
    history = yf.download(
        symbol,
        interval="1d",
        period="max",
        auto_adjust=False,
        progress=False,
        threads=False,
    )
    if history.empty:
        raise ValueError(f"No data returned for {symbol}")

    if isinstance(history.columns, pd.MultiIndex):
        history.columns = [str(level0).lower() for level0, _ in history.columns]
    else:
        history.columns = [str(column).lower() for column in history.columns]

    history = history.reset_index()
    history.columns = [str(column).lower() for column in history.columns]
    if "date" not in history.columns:
        history = history.rename(columns={history.columns[0]: "date"})

    columns = ["date", "open", "high", "low", "close", "volume"]
    frame = history[columns].copy()
    frame["date"] = pd.to_datetime(frame["date"], utc=True).dt.date.astype(str)
    return frame.to_csv(index=False)


def _parse_optional_date(value: str | None) -> date | None:
    if value is None:
        return None
    return date.fromisoformat(value)
