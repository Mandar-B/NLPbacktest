from __future__ import annotations

from nlpbacktest.engine import _benchmark_comparison, _cagr, _max_drawdown, _series_returns
from nlpbacktest.indicators import annualized_sharpe
from nlpbacktest.models import BacktestResult, StrategySpec, Trade
from nlpbacktest.pairs import align_pair_rows, ratio_momentum


def run_relative_strength_backtest(
    trade_rows: list[dict[str, float | str]],
    reference_rows: list[dict[str, float | str]],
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
) -> BacktestResult:
    if strategy.strategy_type not in {"relative_strength", "leader_laggard"}:
        raise ValueError("Relative-strength backtest requires a relative-strength or leader-laggard strategy")
    if strategy.rs_period is None or strategy.rs_entry_threshold is None or strategy.rs_exit_threshold is None:
        raise ValueError("Relative-strength strategy is missing its signal settings")

    aligned_rows = align_pair_rows(trade_rows, reference_rows)
    if len(aligned_rows) < max(strategy.rs_period + 1, 3):
        raise ValueError("Not enough overlapping data for the requested relative-strength window")

    signal_values, signal_label = _build_signal(aligned_rows, strategy)

    cash = initial_cash
    shares = 0.0
    entry_price = 0.0
    entry_index = -1
    entry_date = ""
    current_side: str | None = None
    trades: list[Trade] = []
    equity_curve: list[tuple[str, float]] = []
    drawdown_curve: list[tuple[str, float]] = []
    daily_returns: list[float] = []
    total_commissions_paid = 0.0
    traded_notional = 0.0
    previous_equity: float | None = None
    running_peak = initial_cash
    gross_exposure_samples: list[float] = []
    net_exposure_samples: list[float] = []

    for index, row in enumerate(aligned_rows):
        close_price = row["base_close"]
        signal_value = signal_values[index]

        if shares == 0 and signal_value is not None:
            entry_signal = _entry_signal(signal_value, strategy)
            if entry_signal is not None:
                entry_execution_price = _entry_execution_price(close_price, entry_signal, slippage_bps)
                notional = _position_notional(cash, position_sizing_mode, position_sizing_value)
                entry_commission = notional * (commission_pct / 100)
                total_required = notional + entry_commission
                if total_required > cash and total_required > 0:
                    scale = cash / total_required
                    notional *= scale
                    entry_commission = notional * (commission_pct / 100)
                shares = notional / entry_execution_price if entry_execution_price > 0 else 0.0
                cash -= notional + entry_commission
                total_commissions_paid += entry_commission
                traded_notional += notional
                entry_price = entry_execution_price
                entry_index = index
                entry_date = row["date"]
                current_side = entry_signal
        elif shares > 0 and current_side is not None:
            exit_reason = _exit_reason(signal_value, strategy, index, entry_index)
            if exit_reason is not None:
                exit_execution_price = _exit_execution_price(close_price, current_side, slippage_bps)
                side_multiplier = 1 if current_side == "long" else -1
                invested_capital = shares * entry_price
                realized_pnl = side_multiplier * (exit_execution_price - entry_price) * shares
                gross_value = shares * exit_execution_price
                exit_commission = gross_value * (commission_pct / 100)
                cash += invested_capital + realized_pnl - exit_commission
                total_commissions_paid += exit_commission
                pnl = realized_pnl - ((invested_capital * (commission_pct / 100)) + exit_commission)
                trades.append(
                    Trade(
                        side=current_side,
                        entry_date=entry_date,
                        exit_date=row["date"],
                        entry_price=entry_price,
                        exit_price=exit_execution_price,
                        shares=shares,
                        pnl=pnl,
                        return_pct=(pnl / invested_capital) * 100 if invested_capital > 0 else 0.0,
                        bars_held=index - entry_index,
                        exit_reason=exit_reason,
                        commissions_paid=(invested_capital * (commission_pct / 100)) + exit_commission,
                        symbol=strategy.rs_trade_symbol,
                    )
                )
                shares = 0.0
                entry_price = 0.0
                entry_index = -1
                entry_date = ""
                current_side = None

        side_multiplier = 1 if current_side == "long" else -1 if current_side == "short" else 0
        equity = cash if shares == 0 else cash + (shares * entry_price) + (side_multiplier * (close_price - entry_price) * shares)
        gross_exposure = 0.0 if equity <= 0 or shares == 0 else ((shares * close_price) / equity) * 100
        net_exposure = gross_exposure * side_multiplier
        gross_exposure_samples.append(gross_exposure)
        net_exposure_samples.append(net_exposure)
        equity_curve.append((row["date"], equity))
        running_peak = max(running_peak, equity)
        drawdown_curve.append((row["date"], 0.0 if running_peak == 0 else ((equity / running_peak) - 1) * 100))
        if previous_equity and previous_equity > 0:
            daily_returns.append((equity / previous_equity) - 1)
        previous_equity = equity

    if shares > 0:
        final_row = aligned_rows[-1]
        closing_side = current_side or strategy.side
        exit_execution_price = _exit_execution_price(final_row["base_close"], closing_side, slippage_bps)
        side_multiplier = 1 if closing_side == "long" else -1
        invested_capital = shares * entry_price
        realized_pnl = side_multiplier * (exit_execution_price - entry_price) * shares
        gross_value = shares * exit_execution_price
        exit_commission = gross_value * (commission_pct / 100)
        cash += invested_capital + realized_pnl - exit_commission
        total_commissions_paid += exit_commission
        pnl = realized_pnl - ((invested_capital * (commission_pct / 100)) + exit_commission)
        trades.append(
            Trade(
                side=closing_side,
                entry_date=entry_date,
                exit_date=final_row["date"],
                entry_price=entry_price,
                exit_price=exit_execution_price,
                shares=shares,
                pnl=pnl,
                return_pct=(pnl / invested_capital) * 100 if invested_capital > 0 else 0.0,
                bars_held=len(aligned_rows) - 1 - entry_index,
                exit_reason="final_bar",
                commissions_paid=(invested_capital * (commission_pct / 100)) + exit_commission,
                symbol=strategy.rs_trade_symbol,
            )
        )
        equity_curve[-1] = (final_row["date"], cash)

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
        cagr_pct=_cagr(initial_cash, final_equity, aligned_rows[0]["date"], aligned_rows[-1]["date"]),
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
        side=strategy.side,
        position_sizing_mode=position_sizing_mode,
        position_sizing_value=position_sizing_value,
        benchmark_equity_curve=benchmark_stats["benchmark_equity_curve"],
        signal_curve=[
            (row["date"], value)
            for row, value in zip(aligned_rows, signal_values, strict=True)
            if value is not None
        ],
        signal_label=signal_label,
        signal_entry_level=strategy.rs_entry_threshold,
        signal_exit_level=strategy.rs_exit_threshold,
        turnover_pct=(traded_notional / initial_cash) * 100 if initial_cash > 0 else None,
        avg_gross_exposure_pct=_average(gross_exposure_samples),
        avg_net_exposure_pct=_average(net_exposure_samples),
        signal_mean=_average([value for value in signal_values if value is not None]),
        signal_stddev=_sample_stddev([value for value in signal_values if value is not None]),
        signal_last=next((value for value in reversed(signal_values) if value is not None), None),
    )


def _entry_signal(signal_value: float, strategy: StrategySpec) -> str | None:
    if strategy.side == "long" and signal_value >= strategy.rs_entry_threshold:
        return "long"
    if strategy.side == "short" and signal_value <= strategy.rs_entry_threshold:
        return "short"
    return None


def _exit_reason(signal_value: float | None, strategy: StrategySpec, index: int, entry_index: int) -> str | None:
    if signal_value is not None:
        if strategy.side == "long" and signal_value <= strategy.rs_exit_threshold:
            return "rule"
        if strategy.side == "short" and signal_value >= strategy.rs_exit_threshold:
            return "rule"
    if strategy.max_holding_days is not None and entry_index >= 0 and (index - entry_index) >= strategy.max_holding_days:
        return "max_holding_period"
    return None


def _position_notional(available_cash: float, sizing_mode: str, sizing_value: float | None) -> float:
    if sizing_mode == "fixed_percent":
        allocation_pct = 100.0 if sizing_value is None else max(min(sizing_value, 100.0), 0.0)
        return available_cash * (allocation_pct / 100)
    if sizing_mode == "fixed_dollar":
        if sizing_value is None:
            raise ValueError("Position sizing value is required for fixed_dollar mode")
        return min(max(sizing_value, 0.0), available_cash)
    if sizing_mode == "risk_per_trade":
        raise ValueError("risk_per_trade sizing is not supported for relative-strength strategies yet")
    return available_cash


def _entry_execution_price(close_price: float, side: str, slippage_bps: float) -> float:
    if side == "long":
        return close_price * (1 + (slippage_bps / 10_000))
    return close_price * (1 - (slippage_bps / 10_000))


def _exit_execution_price(close_price: float, side: str, slippage_bps: float) -> float:
    if side == "long":
        return close_price * (1 - (slippage_bps / 10_000))
    return close_price * (1 + (slippage_bps / 10_000))


def _build_signal(
    aligned_rows: list[dict[str, float | str]],
    strategy: StrategySpec,
) -> tuple[list[float | None], str]:
    if strategy.strategy_type == "leader_laggard":
        signal = leader_laggard_signal(
            [row["quote_close"] for row in aligned_rows],
            [row["base_close"] for row in aligned_rows],
            strategy.rs_period,
        )
        return signal, f"{strategy.rs_period} day leader-laggard gap %"
    ratio_values = [row["base_close"] / row["quote_close"] for row in aligned_rows]
    return ratio_momentum(ratio_values, strategy.rs_period), f"{strategy.rs_period} day relative strength %"


def leader_laggard_signal(
    leader_values: list[float],
    laggard_values: list[float],
    period: int,
) -> list[float | None]:
    leader_momentum = ratio_momentum(leader_values, period)
    laggard_momentum = ratio_momentum(laggard_values, period)
    signal: list[float | None] = []
    for leader_value, laggard_value in zip(leader_momentum, laggard_momentum, strict=True):
        if leader_value is None or laggard_value is None:
            signal.append(None)
            continue
        signal.append(leader_value - laggard_value)
    return signal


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
