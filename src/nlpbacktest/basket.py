from __future__ import annotations

from datetime import date

from nlpbacktest.engine import _benchmark_comparison, _cagr, _max_drawdown, _series_returns
from nlpbacktest.indicators import annualized_sharpe
from nlpbacktest.models import BacktestResult, StrategySpec, Trade


def run_basket_backtest(
    symbol_rows: dict[str, list[dict[str, float | str]]],
    strategy: StrategySpec,
    *,
    initial_cash: float,
    benchmark_rows: list[dict[str, float | str]] | None,
    benchmark_symbol: str | None,
    risk_free_rate_pct: float,
    commission_pct: float,
    slippage_bps: float,
) -> BacktestResult:
    if strategy.strategy_type != "basket_pattern":
        raise ValueError("Basket backtest requires a basket-pattern strategy")
    if not strategy.basket_universe or strategy.basket_signal_kind is None or strategy.basket_streak_length is None:
        raise ValueError("Basket strategy is missing required configuration")

    aligned_dates = _shared_dates(symbol_rows)
    if len(aligned_dates) < max(strategy.basket_streak_length + 1, 3):
        raise ValueError("Not enough overlapping data for the requested basket streak")

    row_maps = {
        symbol: {str(row["date"]): row for row in rows}
        for symbol, rows in symbol_rows.items()
    }
    aligned_symbol_rows = {
        symbol: [row_maps[symbol][trade_date] for trade_date in aligned_dates]
        for symbol in strategy.basket_universe
    }

    cash = initial_cash
    active_positions: dict[str, dict[str, float | str]] = {}
    trades: list[Trade] = []
    equity_curve: list[tuple[str, float]] = []
    drawdown_curve: list[tuple[str, float]] = []
    signal_curve: list[tuple[str, float]] = []
    total_commissions_paid = 0.0
    previous_equity: float | None = None
    daily_returns: list[float] = []
    running_peak = initial_cash

    for index, trade_date in enumerate(aligned_dates):
        match_count = sum(
            1
            for symbol in strategy.basket_universe
            if _matches_streak(aligned_symbol_rows[symbol], index, strategy.basket_signal_kind, strategy.basket_streak_length)
        )
        signal_pct = (match_count / len(strategy.basket_universe)) * 100 if strategy.basket_universe else 0.0
        signal_curve.append((trade_date, signal_pct))
        signal_active = match_count == len(strategy.basket_universe)
        exit_active = _exit_signal_active(aligned_symbol_rows, strategy, index)

        if not active_positions and signal_active:
            active_positions, cash, total_commissions_paid = _open_basket_positions(
                strategy.basket_universe,
                trade_date,
                row_maps,
                cash,
                commission_pct,
                slippage_bps,
                total_commissions_paid,
            )
        elif active_positions and exit_active:
            cash, total_commissions_paid = _close_basket_positions(
                active_positions,
                trade_date,
                row_maps,
                cash,
                commission_pct,
                slippage_bps,
                trades,
                total_commissions_paid,
            )

        equity = cash + sum(
            float(position["shares"]) * float(row_maps[symbol][trade_date]["close"])
            for symbol, position in active_positions.items()
        )
        equity_curve.append((trade_date, equity))
        running_peak = max(running_peak, equity)
        drawdown_curve.append((trade_date, 0.0 if running_peak == 0 else ((equity / running_peak) - 1) * 100))
        if previous_equity and previous_equity > 0:
            daily_returns.append((equity / previous_equity) - 1)
        previous_equity = equity

    if active_positions:
        cash, total_commissions_paid = _close_basket_positions(
            active_positions,
            aligned_dates[-1],
            row_maps,
            cash,
            commission_pct,
            slippage_bps,
            trades,
            total_commissions_paid,
            exit_reason="final_bar",
        )
        equity_curve[-1] = (aligned_dates[-1], cash)
        running_peak = max(running_peak, cash)
        drawdown_curve[-1] = (aligned_dates[-1], 0.0 if running_peak == 0 else ((cash / running_peak) - 1) * 100)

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
        cagr_pct=_cagr(initial_cash, final_equity, aligned_dates[0], aligned_dates[-1]),
        max_drawdown_pct=_max_drawdown([equity for _, equity in equity_curve]),
        win_rate_pct=(sum(1 for trade in trades if trade.pnl > 0) / len(trades) * 100) if trades else 0.0,
        sharpe_ratio=annualized_sharpe(_series_returns([equity for _, equity in equity_curve])),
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
        position_sizing_value=float(len(strategy.basket_universe)),
        benchmark_equity_curve=benchmark_stats["benchmark_equity_curve"],
        signal_curve=signal_curve,
        signal_label=f"{strategy.basket_alias or 'Basket'} names matching entry streak %",
        signal_entry_level=100.0,
        signal_exit_level=100.0 if strategy.basket_exit_signal_kind else 99.99,
    )


def _shared_dates(symbol_rows: dict[str, list[dict[str, float | str]]]) -> list[str]:
    date_sets = [{str(row["date"]) for row in rows} for rows in symbol_rows.values()]
    return sorted(set.intersection(*date_sets))


def _matches_streak(
    rows: list[dict[str, float | str]],
    index: int,
    signal_kind: str,
    streak_length: int,
) -> bool:
    if streak_length <= 0 or index < streak_length - 1:
        return False
    for lookback in range(streak_length):
        current_index = index - lookback
        row = rows[current_index]
        if signal_kind == "green_day_streak":
            if float(row["close"]) <= float(row["open"]):
                return False
        elif signal_kind == "red_day_streak":
            if float(row["close"]) >= float(row["open"]):
                return False
        elif signal_kind == "open_green_streak":
            if current_index == 0 or float(row["open"]) <= float(rows[current_index - 1]["close"]):
                return False
        elif signal_kind == "open_red_streak":
            if current_index == 0 or float(row["open"]) >= float(rows[current_index - 1]["close"]):
                return False
        else:
            raise ValueError(f"Unsupported basket signal kind {signal_kind}")
    return True


def _exit_signal_active(symbol_rows: dict[str, list[dict[str, float | str]]], strategy: StrategySpec, index: int) -> bool:
    if strategy.basket_exit_signal_kind is not None and strategy.basket_exit_streak_length is not None:
        return any(
            _matches_streak(symbol_rows[symbol], index, strategy.basket_exit_signal_kind, strategy.basket_exit_streak_length)
            for symbol in strategy.basket_universe
        )
    match_count = sum(
        1
        for symbol in strategy.basket_universe
        if _matches_streak(symbol_rows[symbol], index, strategy.basket_signal_kind, strategy.basket_streak_length)
    )
    return match_count != len(strategy.basket_universe)


def _open_basket_positions(
    symbols: list[str],
    trade_date: str,
    row_maps: dict[str, dict[str, dict[str, float | str]]],
    cash: float,
    commission_pct: float,
    slippage_bps: float,
    total_commissions_paid: float,
) -> tuple[dict[str, dict[str, float | str]], float, float]:
    if not symbols:
        return {}, cash, total_commissions_paid
    allocation = cash / len(symbols)
    positions: dict[str, dict[str, float | str]] = {}
    for symbol in symbols:
        close_price = float(row_maps[symbol][trade_date]["close"])
        entry_price = close_price * (1 + (slippage_bps / 10_000))
        gross_value = allocation
        entry_commission = gross_value * (commission_pct / 100)
        if gross_value + entry_commission > cash:
            gross_value = cash / (1 + (commission_pct / 100))
            entry_commission = gross_value * (commission_pct / 100)
        shares = gross_value / entry_price if entry_price > 0 else 0.0
        cash -= gross_value + entry_commission
        total_commissions_paid += entry_commission
        positions[symbol] = {
            "entry_date": trade_date,
            "entry_price": entry_price,
            "shares": shares,
            "notional": gross_value,
            "entry_commission": entry_commission,
        }
    return positions, cash, total_commissions_paid


def _close_basket_positions(
    active_positions: dict[str, dict[str, float | str]],
    trade_date: str,
    row_maps: dict[str, dict[str, dict[str, float | str]]],
    cash: float,
    commission_pct: float,
    slippage_bps: float,
    trades: list[Trade],
    total_commissions_paid: float,
    *,
    exit_reason: str = "rule",
) -> tuple[float, float]:
    for symbol, position in list(active_positions.items()):
        close_price = float(row_maps[symbol][trade_date]["close"])
        exit_price = close_price * (1 - (slippage_bps / 10_000))
        shares = float(position["shares"])
        gross_value = shares * exit_price
        exit_commission = gross_value * (commission_pct / 100)
        cash += gross_value - exit_commission
        total_commissions_paid += exit_commission
        entry_price = float(position["entry_price"])
        entry_notional = float(position["notional"])
        entry_commission = float(position["entry_commission"])
        pnl = (gross_value - entry_notional) - entry_commission - exit_commission
        entry_day = date.fromisoformat(str(position["entry_date"]))
        trades.append(
            Trade(
                symbol=symbol,
                side="long",
                entry_date=str(position["entry_date"]),
                exit_date=trade_date,
                entry_price=entry_price,
                exit_price=exit_price,
                shares=shares,
                pnl=pnl,
                return_pct=(pnl / entry_notional) * 100 if entry_notional > 0 else 0.0,
                bars_held=max((date.fromisoformat(trade_date) - entry_day).days, 0),
                exit_reason=exit_reason,
                commissions_paid=entry_commission + exit_commission,
            )
        )
        del active_positions[symbol]
    return cash, total_commissions_paid
