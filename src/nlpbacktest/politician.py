from __future__ import annotations

import csv
import os
from dataclasses import dataclass
from pathlib import Path

from nlpbacktest.politician_api import load_politician_tracker_trades
from nlpbacktest.politician_import import write_imported_politician_csv
from nlpbacktest.engine import _benchmark_comparison, _cagr, _entry_execution_price, _exit_execution_price, _max_drawdown
from nlpbacktest.indicators import annualized_sharpe
from nlpbacktest.models import BacktestResult, StrategySpec, Trade
from nlpbacktest.symbols import normalize_symbol_names_in_text


@dataclass(slots=True)
class PoliticianTradeEvent:
    politician: str
    symbol: str
    disclosed_date: str
    transaction_date: str | None
    action: str
    owner: str | None = None
    source: str | None = None


def default_politician_data_path() -> Path:
    return Path("data") / "politician_trades.csv"


def politician_datasets_dir() -> Path:
    path = Path("data") / "politician_datasets"
    path.mkdir(parents=True, exist_ok=True)
    return path


def load_politician_events(path: str | Path | None = None) -> list[PoliticianTradeEvent]:
    resolved = Path(path) if path else default_politician_data_path()
    if not resolved.exists():
        raise ValueError(
            f"Could not find politician trade data at {resolved}. "
            f"Add a CSV there or pass a custom politician data path."
        )
    events: list[PoliticianTradeEvent] = []
    with resolved.open("r", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        required = {"politician", "symbol", "disclosed_date", "action"}
        if not reader.fieldnames or not required.issubset({field.strip() for field in reader.fieldnames}):
            raise ValueError(
                "Politician trade CSV must include: politician, symbol, disclosed_date, action"
            )
        for row in reader:
            politician = str(row.get("politician", "")).strip()
            symbol = normalize_symbol_names_in_text(str(row.get("symbol", "")).strip()).upper()
            disclosed_date = str(row.get("disclosed_date", "")).strip()
            action = str(row.get("action", "")).strip().lower()
            if not politician or not symbol or not disclosed_date or not action:
                continue
            events.append(
                PoliticianTradeEvent(
                    politician=politician,
                    symbol=symbol,
                    disclosed_date=disclosed_date,
                    transaction_date=str(row.get("transaction_date", "")).strip() or None,
                    action=action,
                    owner=str(row.get("owner", "")).strip() or None,
                    source=str(row.get("source", "")).strip() or None,
                )
            )
    return events


def resolve_politician_data_path(strategy: StrategySpec) -> Path:
    actor = (strategy.politician_name or "").strip()
    if not actor:
        raise ValueError("Politician strategy is missing the politician name")

    explicit = Path(strategy.politician_data_path) if strategy.politician_data_path else None
    actor_lower = actor.lower()

    if explicit is not None and explicit.exists():
        try:
            events = load_politician_events(explicit)
        except Exception:  # noqa: BLE001
            events = []
        if any(event.politician.strip().lower() == actor_lower for event in events):
            return explicit

    has_api_key = bool(os.getenv("POLITICIAN_TRACKER_API_KEY"))
    if has_api_key:
        auto_path = politician_datasets_dir() / f"auto_{_slugify(actor)}_profile.csv"
        if auto_path.exists():
            try:
                events = load_politician_events(auto_path)
            except Exception:  # noqa: BLE001
                pass
            else:
                if any(event.politician.strip().lower() == actor_lower for event in events):
                    return auto_path
        synced = _sync_politician_profile_dataset(actor)
        if synced is not None:
            return synced

    candidate_paths: list[Path] = []
    if explicit is not None:
        candidate_paths.append(explicit)
    candidate_paths.append(default_politician_data_path())
    candidate_paths.extend(sorted(politician_datasets_dir().glob("*.csv")))

    for path in candidate_paths:
        if not path.exists():
            continue
        try:
            events = load_politician_events(path)
        except Exception:  # noqa: BLE001
            continue
        if any(event.politician.strip().lower() == actor_lower for event in events):
            return path

    if explicit is not None:
        raise ValueError(
            f"The selected politician dataset at {explicit} does not contain {actor}. "
            "Choose a different dataset or clear the active dataset so the app can auto-sync a profile."
        )

    if has_api_key:
        raise ValueError(
            f"Could not find or auto-sync a usable politician profile dataset for {actor}. "
            "The API may not have profile data for that politician, or the free-tier request may have been rate-limited."
        )

    raise ValueError(
        f"Could not find a local dataset for {actor}, and POLITICIAN_TRACKER_API_KEY is not set in the backend environment. "
        "Set the API key or import a politician dataset first."
    )


def _sync_politician_profile_dataset(actor: str) -> Path | None:
    try:
        items = load_politician_tracker_trades(endpoint="profile", value=actor)
    except Exception:  # noqa: BLE001
        return None
    if not items:
        return None
    output_path = politician_datasets_dir() / f"auto_{_slugify(actor)}_profile.csv"
    write_imported_politician_csv(items, output_path)
    return output_path


def _slugify(value: str) -> str:
    text = "".join(char.lower() if char.isalnum() else "_" for char in value.strip())
    collapsed = "_".join(part for part in text.split("_") if part)
    return collapsed or "politician_dataset"


def run_politician_backtest(
    symbol_rows: dict[str, list[dict[str, float | str]]],
    events: list[PoliticianTradeEvent],
    strategy: StrategySpec,
    *,
    initial_cash: float = 10_000.0,
    benchmark_rows: list[dict[str, float | str]] | None = None,
    benchmark_symbol: str | None = None,
    risk_free_rate_pct: float = 0.0,
    commission_pct: float = 0.0,
    slippage_bps: float = 0.0,
) -> BacktestResult:
    if strategy.strategy_type != "politician_copy":
        raise ValueError("Politician backtest requires a politician_copy strategy")
    if not strategy.politician_name:
        raise ValueError("Politician strategy is missing the politician name")

    actor = strategy.politician_name.strip().lower()
    filtered = [
        event for event in events
        if event.politician.strip().lower() == actor and event.symbol in symbol_rows and _is_buy_action(event.action)
    ]
    if not filtered:
        raise ValueError(f"No matching buy disclosures found for {strategy.politician_name}")

    symbols = sorted({event.symbol for event in filtered})
    if not symbols:
        raise ValueError("No tradable symbols were found in the politician disclosure data")

    date_index_by_symbol = {
        symbol: [str(row["date"]) for row in rows]
        for symbol, rows in symbol_rows.items()
    }
    row_map_by_symbol = {
        symbol: {str(row["date"]): row for row in rows}
        for symbol, rows in symbol_rows.items()
    }
    close_map_by_symbol = {
        symbol: {str(row["date"]): float(row["close"]) for row in rows}
        for symbol, rows in symbol_rows.items()
    }
    all_dates = sorted({trade_date for dates in date_index_by_symbol.values() for trade_date in dates})
    if len(all_dates) < 2:
        raise ValueError("Not enough price history to run the politician strategy")

    disclosure_delay = strategy.disclosure_delay_days or 1
    hold_days = strategy.max_holding_days or 30
    entry_schedule: dict[str, list[PoliticianTradeEvent]] = {}
    scheduled_symbols: set[tuple[str, str]] = set()
    pending_sell_events = _sell_events_by_symbol(events, actor)
    event_count = 0
    for event in filtered:
        entry_date = _shift_to_trading_day(date_index_by_symbol[event.symbol], event.disclosed_date, disclosure_delay)
        if entry_date is None:
            continue
        schedule_key = (entry_date, event.symbol)
        if schedule_key in scheduled_symbols:
            continue
        scheduled_symbols.add(schedule_key)
        entry_schedule.setdefault(entry_date, []).append(event)
        event_count += 1

    cash = initial_cash
    total_commissions_paid = 0.0
    trades: list[Trade] = []
    equity_curve: list[tuple[str, float]] = []
    drawdown_curve: list[tuple[str, float]] = []
    daily_returns: list[float] = []
    previous_equity: float | None = None
    running_peak = initial_cash
    last_close_by_symbol: dict[str, float] = {}
    open_positions: list[dict[str, float | str | int | None]] = []

    for current_date in all_dates:
        for symbol in symbols:
            row = row_map_by_symbol[symbol].get(current_date)
            if row is not None:
                last_close_by_symbol[symbol] = float(row["close"])

        exit_queue = [position for position in open_positions if position["planned_exit_date"] == current_date]
        for position in exit_queue:
            close_price = last_close_by_symbol.get(str(position["symbol"]))
            if close_price is None:
                continue
            exit_price = _exit_execution_price(close_price, "long", slippage_bps)
            gross_value = float(position["shares"]) * exit_price
            exit_commission = gross_value * (commission_pct / 100)
            invested_capital = float(position["shares"]) * float(position["entry_price"])
            pnl = (exit_price - float(position["entry_price"])) * float(position["shares"])
            cash += gross_value - exit_commission
            trades.append(
                Trade(
                    symbol=str(position["symbol"]),
                    side="long",
                    entry_date=str(position["entry_date"]),
                    exit_date=current_date,
                    entry_price=float(position["entry_price"]),
                    exit_price=exit_price,
                    shares=float(position["shares"]),
                    pnl=pnl - float(position["entry_commission"]) - exit_commission,
                    return_pct=((pnl - float(position["entry_commission"]) - exit_commission) / invested_capital) * 100 if invested_capital > 0 else 0.0,
                    bars_held=int(position["bars_held"]),
                    exit_reason=str(position["exit_reason"]),
                    commissions_paid=float(position["entry_commission"]) + exit_commission,
                )
            )
            total_commissions_paid += exit_commission
            open_positions.remove(position)

        todays_entries = entry_schedule.get(current_date, [])
        if todays_entries and cash > 0:
            allocation = cash / len(todays_entries)
            for event in todays_entries:
                close_price = last_close_by_symbol.get(event.symbol)
                if close_price is None:
                    continue
                entry_price = _entry_execution_price(close_price, "long", slippage_bps)
                gross_position_value = max(allocation, 0.0)
                entry_commission = gross_position_value * (commission_pct / 100)
                total_required_cash = gross_position_value + entry_commission
                if total_required_cash > cash and total_required_cash > 0:
                    scale = cash / total_required_cash
                    gross_position_value *= scale
                    entry_commission = gross_position_value * (commission_pct / 100)
                shares = gross_position_value / entry_price if entry_price > 0 else 0.0
                if shares <= 0:
                    continue
                cash -= gross_position_value + entry_commission
                total_commissions_paid += entry_commission
                planned_exit_date, exit_reason, bars_held = _planned_exit(
                    date_index_by_symbol[event.symbol],
                    current_date,
                    pending_sell_events.get(event.symbol, []),
                    disclosure_delay,
                    hold_days,
                )
                open_positions.append(
                    {
                        "symbol": event.symbol,
                        "entry_date": current_date,
                        "entry_price": entry_price,
                        "shares": shares,
                        "entry_commission": entry_commission,
                        "planned_exit_date": planned_exit_date,
                        "exit_reason": exit_reason,
                        "bars_held": bars_held,
                    }
                )

        marked_equity = cash
        for position in open_positions:
            symbol = str(position["symbol"])
            marked_price = last_close_by_symbol.get(symbol)
            if marked_price is None:
                continue
            marked_equity += float(position["shares"]) * marked_price

        equity_curve.append((current_date, marked_equity))
        running_peak = max(running_peak, marked_equity)
        drawdown_curve.append((current_date, 0.0 if running_peak == 0 else ((marked_equity / running_peak) - 1) * 100))
        if previous_equity and previous_equity > 0:
            daily_returns.append((marked_equity / previous_equity) - 1)
        previous_equity = marked_equity

    final_equity = equity_curve[-1][1]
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
        cagr_pct=_cagr(initial_cash, final_equity, all_dates[0], all_dates[-1]),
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
        position_sizing_mode="all_in",
        position_sizing_value=None,
        benchmark_equity_curve=benchmark_stats["benchmark_equity_curve"],
        event_count=event_count,
        event_source_label="politician_disclosures",
    )


def _is_buy_action(action: str) -> bool:
    normalized = action.lower()
    return normalized.startswith(("buy", "purchase"))


def _is_sell_action(action: str) -> bool:
    normalized = action.lower()
    return normalized.startswith(("sell", "sale"))


def _sell_events_by_symbol(events: list[PoliticianTradeEvent], actor: str) -> dict[str, list[str]]:
    sells: dict[str, list[str]] = {}
    for event in events:
        if event.politician.strip().lower() != actor:
            continue
        if not _is_sell_action(event.action):
            continue
        sells.setdefault(event.symbol, []).append(event.disclosed_date)
    for symbol in sells:
        sells[symbol] = sorted(sells[symbol])
    return sells


def _shift_to_trading_day(dates: list[str], start_date: str, delay_days: int) -> str | None:
    later_dates = [trade_date for trade_date in dates if trade_date >= start_date]
    if not later_dates:
        return None
    index = min(max(delay_days, 0), len(later_dates) - 1)
    return later_dates[index]


def _planned_exit(
    dates: list[str],
    entry_date: str,
    sell_dates: list[str],
    delay_days: int,
    hold_days: int,
) -> tuple[str, str, int]:
    later_dates = [trade_date for trade_date in dates if trade_date >= entry_date]
    if not later_dates:
        return entry_date, "final_bar", 0
    time_exit_index = min(hold_days, len(later_dates) - 1)
    time_exit_date = later_dates[time_exit_index]
    sell_exit_date = None
    for disclosed_sell_date in sell_dates:
        if disclosed_sell_date <= entry_date:
            continue
        sell_exit_date = _shift_to_trading_day(dates, disclosed_sell_date, delay_days)
        if sell_exit_date is not None:
            break
    if sell_exit_date and sell_exit_date < time_exit_date:
        bars_held = max(later_dates.index(sell_exit_date), 0)
        return sell_exit_date, "rule", bars_held
    return time_exit_date, ("max_holding_period" if time_exit_date != later_dates[-1] else "final_bar"), time_exit_index
