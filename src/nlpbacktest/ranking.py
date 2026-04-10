from __future__ import annotations

from datetime import date

from nlpbacktest.engine import _benchmark_comparison, _cagr, _max_drawdown, _series_returns
from nlpbacktest.indicators import annualized_sharpe
from nlpbacktest.models import BacktestResult, StrategySpec, Trade


def run_ranking_backtest(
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
    if strategy.strategy_type != "ranking":
        raise ValueError("Ranking backtest requires a ranking strategy")
    if strategy.ranking_period is None or strategy.ranking_top_n is None or strategy.ranking_rebalance_frequency is None:
        raise ValueError("Ranking strategy is missing its configuration")

    aligned_dates = _shared_dates(symbol_rows)
    if len(aligned_dates) < max(strategy.ranking_period + 2, 3):
        raise ValueError("Not enough overlapping data for the requested ranking window")

    close_maps = {
        symbol: {str(row["date"]): float(row["close"]) for row in rows}
        for symbol, rows in symbol_rows.items()
    }

    active_positions: dict[str, dict[str, float | str]] = {}
    cash = initial_cash
    trades: list[Trade] = []
    equity_curve: list[tuple[str, float]] = []
    drawdown_curve: list[tuple[str, float]] = []
    signal_curve: list[tuple[str, float]] = []
    total_commissions_paid = 0.0
    traded_notional = 0.0
    previous_equity: float | None = None
    daily_returns: list[float] = []
    running_peak = initial_cash
    selected_symbols: list[str] = []
    gross_exposure_samples: list[float] = []
    net_exposure_samples: list[float] = []

    for index, trade_date in enumerate(aligned_dates):
        if index >= strategy.ranking_period and _should_rebalance(
            aligned_dates[index - 1] if index > 0 else None,
            trade_date,
            strategy.ranking_rebalance_frequency,
        ):
            cash, total_commissions_paid = _close_positions(
                active_positions,
                trade_date,
                close_maps,
                cash,
                commission_pct,
                slippage_bps,
                trades,
                total_commissions_paid,
            )
            selected_symbols, short_symbols, top_signal = _select_ranked_symbols(
                aligned_dates,
                close_maps,
                index,
                strategy.ranking_period,
                strategy.ranking_top_n,
                strategy.ranking_bottom_n or 0,
            )
            signal_curve.append((trade_date, top_signal))
            active_positions, cash, total_commissions_paid, opened_notional = _open_positions(
                selected_symbols,
                short_symbols,
                trade_date,
                index,
                close_maps,
                cash,
                initial_cash=equity_curve[-1][1] if equity_curve else initial_cash,
                cash_buffer_pct=strategy.ranking_cash_buffer_pct,
                max_position_pct=strategy.ranking_max_position_pct,
                commission_pct=commission_pct,
                slippage_bps=slippage_bps,
                total_commissions_paid=total_commissions_paid,
            )
            traded_notional += opened_notional
        elif index >= strategy.ranking_period and not signal_curve:
            selected_symbols, short_symbols, top_signal = _select_ranked_symbols(
                aligned_dates,
                close_maps,
                index,
                strategy.ranking_period,
                strategy.ranking_top_n,
                strategy.ranking_bottom_n or 0,
            )
            signal_curve.append((trade_date, top_signal))
            active_positions, cash, total_commissions_paid, opened_notional = _open_positions(
                selected_symbols,
                short_symbols,
                trade_date,
                index,
                close_maps,
                cash,
                initial_cash=equity_curve[-1][1] if equity_curve else initial_cash,
                cash_buffer_pct=strategy.ranking_cash_buffer_pct,
                max_position_pct=strategy.ranking_max_position_pct,
                commission_pct=commission_pct,
                slippage_bps=slippage_bps,
                total_commissions_paid=total_commissions_paid,
            )
            traded_notional += opened_notional

        equity = cash + sum(
            (position["shares"] * close_maps[symbol][trade_date] * (1 if position["side"] == "long" else -1))
            + float(position["notional"])
            for symbol, position in active_positions.items()
        )
        gross_exposure = 0.0 if equity <= 0 else (
            sum(position["shares"] * close_maps[symbol][trade_date] for symbol, position in active_positions.items()) / equity
        ) * 100
        net_exposure = 0.0 if equity <= 0 else (
            sum(
                (position["shares"] * close_maps[symbol][trade_date]) * (1 if position["side"] == "long" else -1)
                for symbol, position in active_positions.items()
            ) / equity
        ) * 100
        gross_exposure_samples.append(abs(gross_exposure))
        net_exposure_samples.append(net_exposure)
        equity_curve.append((trade_date, equity))
        running_peak = max(running_peak, equity)
        drawdown_curve.append((trade_date, 0.0 if running_peak == 0 else ((equity / running_peak) - 1) * 100))
        if previous_equity and previous_equity > 0:
            daily_returns.append((equity / previous_equity) - 1)
        previous_equity = equity

    if active_positions:
        cash, total_commissions_paid = _close_positions(
            active_positions,
            aligned_dates[-1],
            close_maps,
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
        side="both" if (strategy.ranking_bottom_n or 0) > 0 else "long",
        position_sizing_mode="all_in",
        position_sizing_value=float(strategy.ranking_top_n),
        benchmark_equity_curve=benchmark_stats["benchmark_equity_curve"],
        signal_curve=signal_curve,
        signal_label=f"Top-{strategy.ranking_top_n} average {strategy.ranking_period} day momentum %",
        turnover_pct=(traded_notional / initial_cash) * 100 if initial_cash > 0 else None,
        avg_gross_exposure_pct=_average(gross_exposure_samples),
        avg_net_exposure_pct=_average(net_exposure_samples),
        signal_mean=_average([value for _, value in signal_curve]),
        signal_stddev=_sample_stddev([value for _, value in signal_curve]),
        signal_last=signal_curve[-1][1] if signal_curve else None,
    )


def ranking_dataset_rows(result: BacktestResult) -> list[dict[str, str]]:
    return [{"date": trade_date} for trade_date, _ in result.equity_curve]


def _shared_dates(symbol_rows: dict[str, list[dict[str, float | str]]]) -> list[str]:
    date_sets = [{str(row["date"]) for row in rows} for rows in symbol_rows.values()]
    return sorted(set.intersection(*date_sets))


def _should_rebalance(previous_date: str | None, current_date: str, frequency: str) -> bool:
    if previous_date is None:
        return True
    if frequency == "weekly":
        previous = date.fromisoformat(previous_date)
        current = date.fromisoformat(current_date)
        return current.isocalendar()[:2] != previous.isocalendar()[:2]
    if frequency == "monthly":
        previous = date.fromisoformat(previous_date)
        current = date.fromisoformat(current_date)
        return (current.year, current.month) != (previous.year, previous.month)
    return False


def _select_ranked_symbols(
    aligned_dates: list[str],
    close_maps: dict[str, dict[str, float]],
    index: int,
    period: int,
    top_n: int,
    bottom_n: int,
) -> tuple[list[str], list[str], float]:
    scored = []
    current_date = aligned_dates[index]
    previous_date = aligned_dates[index - period]
    for symbol, closes in close_maps.items():
        previous_close = closes[previous_date]
        current_close = closes[current_date]
        momentum = 0.0 if previous_close == 0 else ((current_close / previous_close) - 1) * 100
        scored.append((symbol, momentum))
    scored.sort(key=lambda item: item[1], reverse=True)
    selected = [symbol for symbol, _ in scored[:top_n]]
    shorts = [symbol for symbol, _ in scored[-bottom_n:]] if bottom_n else []
    average_signal = sum(score for _, score in scored[:top_n]) / max(top_n, 1)
    return selected, shorts, average_signal


def _open_positions(
    long_symbols: list[str],
    short_symbols: list[str],
    trade_date: str,
    trade_index: int,
    close_maps: dict[str, dict[str, float]],
    cash: float,
    initial_cash: float,
    cash_buffer_pct: float | None,
    max_position_pct: float | None,
    commission_pct: float,
    slippage_bps: float,
    total_commissions_paid: float,
) -> tuple[dict[str, dict[str, float | str]], float, float]:
    total_positions = len(long_symbols) + len(short_symbols)
    if total_positions == 0:
        return {}, cash, total_commissions_paid, 0.0
    available_gross_capital = initial_cash * max(0.0, 1 - ((cash_buffer_pct or 0.0) / 100))
    per_position_cash = available_gross_capital / total_positions if total_positions else 0.0
    if max_position_pct is not None:
        max_position_cash = initial_cash * max(0.0, max_position_pct / 100)
        per_position_cash = min(per_position_cash, max_position_cash)
    positions: dict[str, dict[str, float | str]] = {}
    remaining_cash = cash
    total_notional = 0.0
    for symbol in long_symbols:
        entry_price = close_maps[symbol][trade_date] * (1 + (slippage_bps / 10_000))
        entry_commission = per_position_cash * (commission_pct / 100)
        notional = max(per_position_cash - entry_commission, 0.0)
        notional = min(notional, max(remaining_cash - entry_commission, 0.0))
        shares = notional / entry_price if entry_price > 0 else 0.0
        remaining_cash -= notional + entry_commission
        total_commissions_paid += entry_commission
        total_notional += notional
        positions[symbol] = {
            "side": "long",
            "entry_date": trade_date,
            "entry_index": trade_index,
            "entry_price": entry_price,
            "shares": shares,
            "notional": notional,
        }
    for symbol in short_symbols:
        entry_price = close_maps[symbol][trade_date] * (1 - (slippage_bps / 10_000))
        entry_commission = per_position_cash * (commission_pct / 100)
        notional = max(per_position_cash - entry_commission, 0.0)
        shares = notional / entry_price if entry_price > 0 else 0.0
        remaining_cash -= entry_commission
        total_commissions_paid += entry_commission
        total_notional += notional
        positions[symbol] = {
            "side": "short",
            "entry_date": trade_date,
            "entry_index": trade_index,
            "entry_price": entry_price,
            "shares": shares,
            "notional": notional,
        }
    return positions, remaining_cash, total_commissions_paid, total_notional


def _close_positions(
    active_positions: dict[str, dict[str, float | str]],
    trade_date: str,
    close_maps: dict[str, dict[str, float]],
    cash: float,
    commission_pct: float,
    slippage_bps: float,
    trades: list[Trade],
    total_commissions_paid: float,
    exit_reason: str = "rule",
) -> tuple[float, float]:
    updated_cash = cash
    for symbol, position in list(active_positions.items()):
        exit_price = close_maps[symbol][trade_date] * (1 - (slippage_bps / 10_000))
        shares = float(position["shares"])
        entry_price = float(position["entry_price"])
        invested_capital = float(position["notional"])
        side = str(position["side"])
        gross_value = shares * exit_price
        exit_commission = gross_value * (commission_pct / 100)
        if side == "long":
            pnl = gross_value - invested_capital - exit_commission
            updated_cash += gross_value - exit_commission
        else:
            pnl = invested_capital - gross_value - exit_commission
            updated_cash += pnl
        total_commissions_paid += exit_commission
        entry_date = str(position["entry_date"])
        entry_index = int(position["entry_index"])
        trades.append(
            Trade(
                side=side,
                entry_date=entry_date,
                exit_date=trade_date,
                entry_price=entry_price,
                exit_price=exit_price,
                shares=shares,
                pnl=pnl,
                return_pct=(pnl / invested_capital) * 100 if invested_capital > 0 else 0.0,
                bars_held=max(0, _trading_bars_between(entry_index, trade_date, close_maps[symbol])),
                exit_reason=exit_reason,
                commissions_paid=(invested_capital * (commission_pct / 100)) + exit_commission,
                symbol=symbol,
            )
        )
        del active_positions[symbol]
    return updated_cash, total_commissions_paid


def _trading_bars_between(entry_index: int, exit_date: str, close_map: dict[str, float]) -> int:
    ordered_dates = list(close_map.keys())
    try:
        exit_index = ordered_dates.index(exit_date)
    except ValueError:
        return 0
    return max(exit_index - entry_index, 0)


def _average(values: list[float]) -> float | None:
    if not values:
        return None
    return sum(values) / len(values)


def _sample_stddev(values: list[float]) -> float | None:
    if len(values) < 2:
        return None
    mean = sum(values) / len(values)
    variance = sum((value - mean) ** 2 for value in values) / (len(values) - 1)
    return variance ** 0.5
