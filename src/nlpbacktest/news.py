from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from statistics import mean, pstdev
from urllib.error import HTTPError, URLError
from urllib.parse import quote_plus, urlencode
from urllib.request import urlopen

from nlpbacktest.engine import (
    _benchmark_comparison,
    _cagr,
    _entry_execution_price,
    _exit_execution_price,
    _max_drawdown,
    _position_notional,
)
from nlpbacktest.indicators import annualized_sharpe
from nlpbacktest.models import BacktestResult, PositionSizingMode, StrategySpec, Trade

DEFAULT_GDELT_BASE_URL = "https://api.gdeltproject.org/api/v2/doc/doc"
DEFAULT_THENEWSAPI_BASE_URL = "https://api.thenewsapi.com/v1/news/all"
DEFAULT_CACHE_DIR = Path(".cache") / "news"
DEFAULT_THENEWSAPI_PAGE_LIMIT = 20


@dataclass(slots=True)
class NewsMentionPoint:
    date: str
    value: float


def fetch_keyword_news_series(
    keyword: str,
    *,
    start: str,
    end: str,
    sentiment: str = "any",
    cache_dir: Path = DEFAULT_CACHE_DIR,
    base_url: str = DEFAULT_GDELT_BASE_URL,
) -> list[NewsMentionPoint]:
    cache_dir.mkdir(parents=True, exist_ok=True)
    provider = preferred_news_provider(sentiment=sentiment)
    cache_path = cache_dir / f"{provider}_{_slugify(keyword)}_{sentiment}_{start}_{end}.json"
    if cache_path.exists():
        payload = json.loads(cache_path.read_text(encoding="utf-8"))
        return _parse_cached_series(payload)

    if provider == "thenewsapi":
        payload = _fetch_thenewsapi_payload(keyword, start=start, end=end)
        cache_path.write_text(json.dumps(payload), encoding="utf-8")
        return _parse_thenewsapi_series(payload)

    query = f'"{keyword}"'
    if sentiment == "positive":
        query += " tone>2"
    elif sentiment == "negative":
        query += " tone<-2"

    url = (
        f"{base_url}?query={quote_plus(query)}&mode=timelinevolraw&format=json"
        f"&STARTDATETIME={_gdelt_datetime(start, is_start=True)}"
        f"&ENDDATETIME={_gdelt_datetime(end, is_start=False)}"
    )
    try:
        with urlopen(url, timeout=20) as response:
            raw_body = response.read().decode("utf-8")
    except HTTPError as exc:
        if exc.code == 429:
            raise RuntimeError(
                "The public GDELT news API rate-limited this request. Wait a bit and try again."
            ) from exc
        raise RuntimeError("Could not fetch the public news series from GDELT.") from exc
    except URLError as exc:
        raise RuntimeError(
            "Could not reach the public GDELT news API. Check the network connection and try again."
        ) from exc
    try:
        payload = json.loads(raw_body)
    except json.JSONDecodeError as exc:
        lower_body = raw_body.lower()
        if "please limit requests" in lower_body or "rate limit" in lower_body:
            raise RuntimeError(
                "The public GDELT news API rate-limited this request. Wait a bit and try again."
            ) from exc
        raise RuntimeError(
            "The public GDELT news API returned a non-JSON response. Wait a bit and try again."
        ) from exc
    cache_path.write_text(json.dumps(payload), encoding="utf-8")
    return _parse_gdelt_series(payload)


def preferred_news_provider(*, sentiment: str = "any") -> str:
    if os.getenv("THE_NEWS_API_KEY") and sentiment == "any":
        return "thenewsapi"
    return "gdelt"


def run_news_backtest(
    rows: list[dict[str, float | str]],
    mentions: list[NewsMentionPoint],
    strategy: StrategySpec,
    *,
    initial_cash: float = 10_000.0,
    benchmark_rows: list[dict[str, float | str]] | None = None,
    benchmark_symbol: str | None = None,
    risk_free_rate_pct: float = 0.0,
    commission_pct: float = 0.0,
    slippage_bps: float = 0.0,
    position_sizing_mode: PositionSizingMode = "all_in",
    position_sizing_value: float | None = None,
    source_label: str | None = None,
) -> BacktestResult:
    if strategy.strategy_type != "news_keyword":
        raise ValueError("News backtest requires a news_keyword strategy")
    if not strategy.news_symbol or not strategy.news_keyword:
        raise ValueError("News strategy is missing the symbol or keyword")

    lookback = strategy.news_lookback_days or 30
    threshold = strategy.news_spike_threshold or 2.0
    hold_days = strategy.max_holding_days or 10
    entry_delay_days = strategy.news_entry_delay_days or 1
    mention_by_date = {item.date: item.value for item in mentions}
    all_dates = [str(row["date"]) for row in rows]

    signal_curve: list[tuple[str, float]] = []
    trigger_dates: set[str] = set()
    history: list[float] = []
    for current_date in all_dates:
        value = mention_by_date.get(current_date, 0.0)
        if len(history) >= lookback:
            baseline = mean(history[-lookback:])
            ratio = (value / baseline) if baseline > 0 else 0.0
            if ratio >= threshold:
                trigger_dates.add(current_date)
        else:
            ratio = 0.0
        signal_curve.append((current_date, ratio))
        history.append(value)

    cash = initial_cash
    shares = 0.0
    entry_price = 0.0
    entry_date = ""
    entry_index = -1
    entry_commission_paid = 0.0
    planned_exit_date: str | None = None
    trades: list[Trade] = []
    equity_curve: list[tuple[str, float]] = []
    drawdown_curve: list[tuple[str, float]] = []
    daily_returns: list[float] = []
    total_commissions_paid = 0.0
    previous_equity: float | None = None
    running_peak = initial_cash
    event_count = 0

    scheduled_entries = {
        shifted: source_date
        for source_date in sorted(trigger_dates)
        if (shifted := _shift_to_trading_day(all_dates, source_date, entry_delay_days)) is not None
    }

    for index, row in enumerate(rows):
        current_date = str(row["date"])
        close_price = float(row["close"])

        if shares > 0 and planned_exit_date == current_date:
            exit_price = _exit_execution_price(close_price, "long", slippage_bps)
            gross_value = shares * exit_price
            exit_commission = gross_value * (commission_pct / 100)
            invested_capital = shares * entry_price
            pnl = (exit_price - entry_price) * shares
            cash += gross_value - exit_commission
            trades.append(
                Trade(
                    symbol=strategy.news_symbol,
                    side="long",
                    entry_date=entry_date,
                    exit_date=current_date,
                    entry_price=entry_price,
                    exit_price=exit_price,
                    shares=shares,
                    pnl=pnl - entry_commission_paid - exit_commission,
                    return_pct=((pnl - entry_commission_paid - exit_commission) / invested_capital) * 100 if invested_capital > 0 else 0.0,
                    bars_held=index - entry_index,
                    exit_reason="max_holding_period",
                    commissions_paid=entry_commission_paid + exit_commission,
                )
            )
            total_commissions_paid += exit_commission
            shares = 0.0
            entry_price = 0.0
            entry_date = ""
            entry_index = -1
            entry_commission_paid = 0.0
            planned_exit_date = None

        if shares == 0 and current_date in scheduled_entries:
            entry_execution_price = _entry_execution_price(close_price, "long", slippage_bps)
            gross_position_value = _position_notional(
                cash,
                entry_execution_price,
                position_sizing_mode,
                position_sizing_value,
                strategy.stop_loss_pct,
            )
            entry_commission = gross_position_value * (commission_pct / 100)
            total_required_cash = gross_position_value + entry_commission
            if total_required_cash > cash and total_required_cash > 0:
                scale = cash / total_required_cash
                gross_position_value *= scale
                entry_commission = gross_position_value * (commission_pct / 100)
            shares = gross_position_value / entry_execution_price if entry_execution_price > 0 else 0.0
            cash -= gross_position_value + entry_commission
            total_commissions_paid += entry_commission
            entry_commission_paid = entry_commission
            entry_price = entry_execution_price
            entry_date = current_date
            entry_index = index
            planned_exit_date = _shift_to_trading_day(all_dates, current_date, hold_days) or all_dates[-1]
            event_count += 1

        equity = cash if shares == 0 else cash + (shares * close_price)
        equity_curve.append((current_date, equity))
        running_peak = max(running_peak, equity)
        drawdown_curve.append((current_date, 0.0 if running_peak == 0 else ((equity / running_peak) - 1) * 100))
        if previous_equity and previous_equity > 0:
            daily_returns.append((equity / previous_equity) - 1)
        previous_equity = equity

    if shares > 0:
        final_row = rows[-1]
        final_date = str(final_row["date"])
        final_close = float(final_row["close"])
        exit_price = _exit_execution_price(final_close, "long", slippage_bps)
        gross_value = shares * exit_price
        exit_commission = gross_value * (commission_pct / 100)
        invested_capital = shares * entry_price
        pnl = (exit_price - entry_price) * shares
        cash += gross_value - exit_commission
        total_commissions_paid += exit_commission
        trades.append(
            Trade(
                symbol=strategy.news_symbol,
                side="long",
                entry_date=entry_date,
                exit_date=final_date,
                entry_price=entry_price,
                exit_price=exit_price,
                shares=shares,
                pnl=pnl - entry_commission_paid - exit_commission,
                return_pct=((pnl - entry_commission_paid - exit_commission) / invested_capital) * 100 if invested_capital > 0 else 0.0,
                bars_held=len(rows) - 1 - entry_index,
                exit_reason="final_bar",
                commissions_paid=entry_commission_paid + exit_commission,
            )
        )
        equity_curve[-1] = (final_date, cash)
        running_peak = max(running_peak, cash)
        drawdown_curve[-1] = (final_date, 0.0 if running_peak == 0 else ((cash / running_peak) - 1) * 100)

    final_equity = cash
    total_return_pct = ((final_equity / initial_cash) - 1) * 100
    benchmark_stats = _benchmark_comparison(
        initial_cash,
        total_return_pct,
        equity_curve,
        benchmark_rows,
        risk_free_rate_pct,
    )

    return BacktestResult(
        initial_cash=initial_cash,
        final_equity=final_equity,
        total_return_pct=total_return_pct,
        cagr_pct=_cagr(initial_cash, final_equity, str(rows[0]["date"]), str(rows[-1]["date"])),
        max_drawdown_pct=_max_drawdown([equity for _, equity in equity_curve]),
        win_rate_pct=(sum(1 for trade in trades if trade.pnl > 0) / len(trades) * 100) if trades else 0.0,
        sharpe_ratio=annualized_sharpe(daily_returns),
        total_commissions_paid=total_commissions_paid,
        trades=trades,
        equity_curve=equity_curve,
        drawdown_curve=drawdown_curve,
        benchmark_symbol=benchmark_symbol,
        risk_free_rate_pct=risk_free_rate_pct,
        benchmark_return_pct=benchmark_stats["benchmark_return_pct"],
        excess_return_pct=benchmark_stats["excess_return_pct"],
        beta=benchmark_stats["beta"],
        capm_alpha_pct=benchmark_stats["capm_alpha_pct"],
        alpha_pct=benchmark_stats["capm_alpha_pct"],
        side="long",
        position_sizing_mode=position_sizing_mode,
        position_sizing_value=position_sizing_value,
        benchmark_equity_curve=benchmark_stats["benchmark_equity_curve"],
        signal_curve=signal_curve,
        signal_label=f'News spike ratio: "{strategy.news_keyword}"',
        signal_entry_level=threshold,
        signal_exit_level=None,
        signal_mean=mean([value for _, value in signal_curve]) if signal_curve else None,
        signal_stddev=pstdev([value for _, value in signal_curve]) if len(signal_curve) > 1 else 0.0 if signal_curve else None,
        signal_last=signal_curve[-1][1] if signal_curve else None,
        event_count=event_count,
        event_source_label=source_label or f"{preferred_news_provider(sentiment=strategy.news_sentiment or 'any')}_news_keyword",
    )


def _parse_gdelt_series(payload: dict[str, object]) -> list[NewsMentionPoint]:
    raw_items = payload.get("timeline") or payload.get("timelines") or []
    if not isinstance(raw_items, list):
        raise ValueError("Unexpected GDELT response format")
    aggregated: dict[str, float] = {}
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        raw_date = str(item.get("date") or item.get("datetime") or "").strip()
        if not raw_date:
            continue
        day = _normalize_gdelt_date(raw_date)
        if day is None:
            continue
        value = item.get("value")
        if value is None:
            value = item.get("norm")
        try:
            count = float(value)
        except (TypeError, ValueError):
            continue
        aggregated[day] = aggregated.get(day, 0.0) + count
    return [NewsMentionPoint(date=day, value=aggregated[day]) for day in sorted(aggregated)]


def _parse_thenewsapi_series(payload: dict[str, object]) -> list[NewsMentionPoint]:
    raw_items = payload.get("data") or []
    if not isinstance(raw_items, list):
        raise ValueError("Unexpected TheNewsAPI response format")
    aggregated: dict[str, float] = {}
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        published = str(item.get("published_at") or "").strip()
        if not published:
            continue
        day = _normalize_iso_datetime(published)
        if day is None:
            continue
        aggregated[day] = aggregated.get(day, 0.0) + 1.0
    return [NewsMentionPoint(date=day, value=aggregated[day]) for day in sorted(aggregated)]


def _parse_cached_series(payload: dict[str, object]) -> list[NewsMentionPoint]:
    provider = str(payload.get("_provider", "gdelt")).strip().lower()
    if provider == "thenewsapi":
        return _parse_thenewsapi_series(payload)
    return _parse_gdelt_series(payload)


def _fetch_thenewsapi_payload(keyword: str, *, start: str, end: str) -> dict[str, object]:
    api_key = os.getenv("THE_NEWS_API_KEY")
    if not api_key:
        raise RuntimeError("THE_NEWS_API_KEY is not set in the backend environment.")

    aggregated_data: list[dict[str, object]] = []
    page = 1
    limit = 3
    max_pages = DEFAULT_THENEWSAPI_PAGE_LIMIT
    while page <= max_pages:
        params = {
            "api_token": api_key,
            "search": f'"{keyword}"',
            "search_fields": "title,description,keywords,main_text",
            "published_after": start,
            "published_before": end,
            "sort": "published_at",
            "sort_order": "asc",
            "limit": str(limit),
            "page": str(page),
        }
        url = f"{DEFAULT_THENEWSAPI_BASE_URL}?{urlencode(params)}"
        try:
            with urlopen(url, timeout=20) as response:
                raw_body = response.read().decode("utf-8")
        except HTTPError as exc:
            error_body = ""
            try:
                error_body = exc.read().decode("utf-8")
            except Exception:  # noqa: BLE001
                error_body = ""
            if exc.code == 429:
                raise RuntimeError(
                    "TheNewsAPI free tier rate-limited this request. Wait a bit and try again."
                ) from exc
            if exc.code in {401, 403}:
                raise RuntimeError(
                    "TheNewsAPI rejected the API key or account access. Check THE_NEWS_API_KEY and the plan limits."
                ) from exc
            if error_body:
                try:
                    error_payload = json.loads(error_body)
                except json.JSONDecodeError:
                    error_message = error_body.strip()
                else:
                    error_message = str(error_payload.get("message") or error_payload.get("error") or error_body).strip()
                raise RuntimeError(
                    f"TheNewsAPI request failed ({exc.code}): {error_message}"
                ) from exc
            raise RuntimeError(f"TheNewsAPI request failed with HTTP {exc.code}.") from exc
        except URLError as exc:
            raise RuntimeError(
                "Could not reach TheNewsAPI. Check the network connection and try again."
            ) from exc
        try:
            payload = json.loads(raw_body)
        except json.JSONDecodeError as exc:
            raise RuntimeError("TheNewsAPI returned a non-JSON response. Wait a bit and try again.") from exc

        error_payload = payload.get("error")
        if isinstance(error_payload, dict):
            message = str(error_payload.get("message", "TheNewsAPI request failed.")).strip()
            raise RuntimeError(message)

        items = payload.get("data") or []
        if not isinstance(items, list):
            raise RuntimeError("TheNewsAPI returned an unexpected response format.")
        aggregated_data.extend(item for item in items if isinstance(item, dict))
        meta = payload.get("meta") or {}
        returned = int(meta.get("returned", len(items))) if isinstance(meta, dict) else len(items)
        if returned < limit or not items:
            break
        page += 1

    return {
        "_provider": "thenewsapi",
        "data": aggregated_data,
        "meta": {
            "pages_fetched": page,
            "page_limit": max_pages,
        },
    }


def _normalize_gdelt_date(raw_date: str) -> str | None:
    text = raw_date.strip()
    if not text:
        return None


def _normalize_iso_datetime(raw_text: str) -> str | None:
    try:
        return datetime.fromisoformat(raw_text.replace("Z", "+00:00")).date().isoformat()
    except ValueError:
        return None
    if len(text) >= 8 and text[:8].isdigit():
        return f"{text[:4]}-{text[4:6]}-{text[6:8]}"
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).date().isoformat()
    except ValueError:
        return None


def _gdelt_datetime(value: str, *, is_start: bool) -> str:
    parsed = date.fromisoformat(value)
    suffix = "000000" if is_start else "235959"
    return parsed.strftime("%Y%m%d") + suffix


def _shift_to_trading_day(dates: list[str], start_date: str, delay_days: int) -> str | None:
    for index, trade_date in enumerate(dates):
        if trade_date >= start_date:
            target_index = index + max(delay_days, 0)
            if target_index >= len(dates):
                return None
            return dates[target_index]
    return None


def _slugify(value: str) -> str:
    text = "".join(char.lower() if char.isalnum() else "_" for char in value.strip())
    return "_".join(part for part in text.split("_") if part) or "keyword"
