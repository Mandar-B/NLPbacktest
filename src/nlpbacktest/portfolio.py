from __future__ import annotations

from collections.abc import Iterable
from datetime import date

from nlpbacktest.engine import _benchmark_comparison, _cagr, _max_drawdown, _series_returns, run_backtest
from nlpbacktest.indicators import annualized_sharpe
from nlpbacktest.models import (
    AssetBacktestSummary,
    BacktestResult,
    PortfolioAllocationMode,
    RebalanceFrequency,
    StrategySpec,
)


def run_portfolio_backtest(
    symbol_rows: dict[str, list[dict[str, float | str]]],
    strategy: StrategySpec,
    *,
    initial_cash: float,
    benchmark_rows: list[dict[str, float | str]] | None,
    benchmark_symbol: str | None,
    risk_free_rate_pct: float,
    commission_pct: float,
    slippage_bps: float,
    position_sizing_mode: str,
    position_sizing_value: float | None,
    allocation_mode: PortfolioAllocationMode = "equal_weight",
    custom_weights: dict[str, float] | None = None,
    rebalance_frequency: RebalanceFrequency = "none",
) -> tuple[BacktestResult, list[AssetBacktestSummary]]:
    if not symbol_rows:
        raise ValueError("No symbols provided for portfolio backtest")

    target_weights = build_target_weights(symbol_rows.keys(), allocation_mode=allocation_mode, custom_weights=custom_weights)
    asset_results: dict[str, BacktestResult] = {}
    asset_summaries: list[AssetBacktestSummary] = []

    for symbol, rows in symbol_rows.items():
        allocated_cash = initial_cash * target_weights[symbol]
        result = run_backtest(
            rows,
            strategy,
            initial_cash=allocated_cash,
            asset_symbol=symbol,
            benchmark_rows=benchmark_rows,
            benchmark_symbol=benchmark_symbol,
            risk_free_rate_pct=risk_free_rate_pct,
            commission_pct=commission_pct,
            slippage_bps=slippage_bps,
            position_sizing_mode=position_sizing_mode,
            position_sizing_value=position_sizing_value,
        )
        asset_results[symbol] = result
        asset_summaries.append(
            AssetBacktestSummary(
                symbol=symbol,
                allocated_cash=allocated_cash,
                weight_pct=target_weights[symbol] * 100,
                total_return_pct=result.total_return_pct,
                final_equity=result.final_equity,
                trade_count=len(result.trades),
            )
        )

    aligned_dates = _shared_dates(asset_results)
    if not aligned_dates:
        raise ValueError("The selected symbols do not share an overlapping date range")

    aggregate_equity = _aggregate_portfolio_equity(
        asset_results,
        aligned_dates,
        initial_cash=initial_cash,
        target_weights=target_weights,
        rebalance_frequency=rebalance_frequency,
    )
    aggregate_drawdown = _drawdown_curve(aggregate_equity)
    trades = sorted(
        [trade for result in asset_results.values() for trade in result.trades],
        key=lambda trade: (trade.entry_date, trade.exit_date, trade.symbol or "", trade.side),
    )

    final_equity = aggregate_equity[-1][1]
    total_return_pct = ((final_equity / initial_cash) - 1) * 100
    benchmark_stats = _benchmark_comparison(
        initial_cash,
        total_return_pct,
        aggregate_equity,
        benchmark_rows,
        risk_free_rate_pct,
    )

    return (
        BacktestResult(
            initial_cash=initial_cash,
            final_equity=final_equity,
            total_return_pct=total_return_pct,
            cagr_pct=_cagr(initial_cash, final_equity, aggregate_equity[0][0], aggregate_equity[-1][0]),
            max_drawdown_pct=_max_drawdown([equity for _, equity in aggregate_equity]),
            win_rate_pct=(sum(1 for trade in trades if trade.pnl > 0) / len(trades) * 100) if trades else 0.0,
            sharpe_ratio=annualized_sharpe(_series_returns([equity for _, equity in aggregate_equity])),
            total_commissions_paid=sum(result.total_commissions_paid for result in asset_results.values()),
            trades=trades,
            equity_curve=aggregate_equity,
            drawdown_curve=aggregate_drawdown,
            benchmark_symbol=benchmark_symbol,
            risk_free_rate_pct=risk_free_rate_pct,
            benchmark_return_pct=benchmark_stats["benchmark_return_pct"],
            excess_return_pct=benchmark_stats["excess_return_pct"],
            beta=benchmark_stats["beta"],
            capm_alpha_pct=benchmark_stats["capm_alpha_pct"],
            alpha_pct=benchmark_stats["capm_alpha_pct"],
            side=strategy.side,
            position_sizing_mode=position_sizing_mode,
            position_sizing_value=position_sizing_value,
            benchmark_equity_curve=benchmark_stats["benchmark_equity_curve"],
        ),
        asset_summaries,
    )


def portfolio_dataset_rows(result: BacktestResult) -> list[dict[str, str]]:
    return [{"date": trade_date} for trade_date, _ in result.equity_curve]


def build_target_weights(
    symbols: Iterable[str],
    *,
    allocation_mode: PortfolioAllocationMode,
    custom_weights: dict[str, float] | None,
) -> dict[str, float]:
    symbol_list = list(symbols)
    if not symbol_list:
        raise ValueError("No symbols provided for portfolio allocation")
    if allocation_mode == "equal_weight":
        equal_weight = 1 / len(symbol_list)
        return {symbol: equal_weight for symbol in symbol_list}
    if not custom_weights:
        raise ValueError("Custom weights are required for custom_weight allocation mode")

    normalized_weights = {symbol.upper(): value for symbol, value in custom_weights.items()}
    missing = [symbol for symbol in symbol_list if symbol not in normalized_weights]
    extra = [symbol for symbol in normalized_weights if symbol not in symbol_list]
    if missing:
        raise ValueError(f"Missing portfolio weights for: {', '.join(missing)}")
    if extra:
        raise ValueError(f"Portfolio weights include unknown symbols: {', '.join(extra)}")
    total_weight = sum(normalized_weights.values())
    if total_weight <= 0:
        raise ValueError("Portfolio weights must add up to a positive value")
    return {symbol: normalized_weights[symbol] / total_weight for symbol in symbol_list}


def _shared_dates(asset_results: dict[str, BacktestResult]) -> list[str]:
    date_sets = [{trade_date for trade_date, _ in result.equity_curve} for result in asset_results.values()]
    return sorted(set.intersection(*date_sets))


def _value_on_date(series: list[tuple[str, float]], trade_date: str) -> float:
    for item_date, value in series:
        if item_date == trade_date:
            return value
    raise KeyError(trade_date)


def _drawdown_curve(equity_curve: list[tuple[str, float]]) -> list[tuple[str, float]]:
    running_peak = 0.0
    curve: list[tuple[str, float]] = []
    for trade_date, equity in equity_curve:
        running_peak = max(running_peak, equity)
        drawdown = 0.0 if running_peak == 0 else ((equity / running_peak) - 1) * 100
        curve.append((trade_date, drawdown))
    return curve


def _aggregate_portfolio_equity(
    asset_results: dict[str, BacktestResult],
    aligned_dates: list[str],
    *,
    initial_cash: float,
    target_weights: dict[str, float],
    rebalance_frequency: RebalanceFrequency,
) -> list[tuple[str, float]]:
    normalized_curves = {
        symbol: _normalized_equity_map(result.equity_curve, result.initial_cash)
        for symbol, result in asset_results.items()
    }
    portfolio_value = initial_cash
    current_weights = target_weights.copy()
    aggregate_equity: list[tuple[str, float]] = []
    previous_date: date | None = None
    previous_values = {
        symbol: normalized_curves[symbol][aligned_dates[0]]
        for symbol in asset_results
    }

    for index, trade_date in enumerate(aligned_dates):
        current_date = date.fromisoformat(trade_date)
        if index > 0:
            if _should_rebalance(previous_date, current_date, rebalance_frequency):
                current_weights = target_weights.copy()

            portfolio_return = 0.0
            for symbol, current_weight in current_weights.items():
                current_value = normalized_curves[symbol][trade_date]
                previous_value = previous_values[symbol]
                asset_return = 0.0 if previous_value <= 0 else (current_value / previous_value) - 1
                portfolio_return += current_weight * asset_return
            portfolio_value *= 1 + portfolio_return

            relative_allocations = {}
            total_relative_value = 0.0
            for symbol, current_weight in current_weights.items():
                current_value = normalized_curves[symbol][trade_date]
                previous_value = previous_values[symbol]
                sleeve_growth = current_value / previous_value if previous_value > 0 else 1.0
                relative_value = current_weight * sleeve_growth
                relative_allocations[symbol] = relative_value
                total_relative_value += relative_value
            if total_relative_value > 0:
                current_weights = {
                    symbol: value / total_relative_value
                    for symbol, value in relative_allocations.items()
                }
            previous_values = {
                symbol: normalized_curves[symbol][trade_date]
                for symbol in asset_results
            }

        aggregate_equity.append((trade_date, portfolio_value))
        previous_date = current_date

    return aggregate_equity


def _normalized_equity_map(equity_curve: list[tuple[str, float]], initial_cash: float) -> dict[str, float]:
    if initial_cash <= 0:
        raise ValueError("Initial cash must be positive")
    return {trade_date: equity / initial_cash for trade_date, equity in equity_curve}


def _should_rebalance(previous_date: date | None, current_date: date, frequency: RebalanceFrequency) -> bool:
    if previous_date is None or frequency == "none":
        return False
    if frequency == "weekly":
        return current_date.isocalendar()[:2] != previous_date.isocalendar()[:2]
    if frequency == "monthly":
        return (current_date.year, current_date.month) != (previous_date.year, previous_date.month)
    return False
