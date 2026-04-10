from __future__ import annotations

from nlpbacktest.engine import _benchmark_comparison, _cagr, _max_drawdown, _series_returns
from nlpbacktest.indicators import annualized_sharpe
from nlpbacktest.models import BacktestResult, StrategySpec, Trade


def run_pairs_backtest(
    base_rows: list[dict[str, float | str]],
    quote_rows: list[dict[str, float | str]],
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
    if strategy.strategy_type != "pairs":
        raise ValueError("Pairs backtest requires a pairs strategy")
    if not strategy.pair_base_symbol or not strategy.pair_quote_symbol:
        raise ValueError("Pairs strategy is missing its symbols")
    if strategy.pair_zscore_period is None or strategy.pair_entry_zscore is None or strategy.pair_exit_zscore is None:
        raise ValueError("Pairs strategy is missing signal settings")
    if strategy.pair_signal_kind is None:
        raise ValueError("Pairs strategy is missing its signal kind")

    aligned_rows = align_pair_rows(base_rows, quote_rows)
    if len(aligned_rows) < max(strategy.pair_zscore_period + 1, 3):
        raise ValueError("Not enough overlapping data for the requested pairs z-score window")

    hedge_ratios = _pair_hedge_ratios(aligned_rows, strategy)
    signal_source = _pair_signal_source(aligned_rows, strategy.pair_signal_kind, hedge_ratios)
    signal_values = _pair_signal_values(signal_source, strategy)
    signal_label = _pair_signal_label(strategy.pair_signal_kind, strategy.pair_zscore_period)

    cash = initial_cash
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

    pair_notional = 0.0
    current_side: str | None = None
    entry_index = -1
    entry_date = ""
    entry_base_price = 0.0
    entry_quote_price = 0.0
    base_shares = 0.0
    quote_shares = 0.0
    entry_hedge_ratio = 1.0

    for index, row in enumerate(aligned_rows):
        signal_value = signal_values[index]
        marked_pnl = 0.0
        if current_side is not None:
            marked_pnl = _pair_pnl(
                current_side,
                base_shares,
                quote_shares,
                entry_base_price,
                entry_quote_price,
                row["base_close"],
                row["quote_close"],
            )

        if current_side is None and signal_value is not None:
            entry_signal = _pair_entry_signal(signal_value, strategy)
            if entry_signal is not None:
                pair_notional = _pair_position_notional(cash, position_sizing_mode, position_sizing_value)
                if pair_notional > 0:
                    current_side = entry_signal
                    entry_index = index
                    entry_date = row["date"]
                    entry_hedge_ratio = abs(hedge_ratios[index]) if hedge_ratios[index] is not None else 1.0
                    entry_hedge_ratio = max(entry_hedge_ratio, 0.01)
                    entry_base_price = _entry_execution_price(row["base_close"], current_side == "long", slippage_bps)
                    entry_quote_price = _entry_execution_price(row["quote_close"], current_side == "short", slippage_bps)
                    base_weight = 1 / (1 + entry_hedge_ratio)
                    quote_weight = entry_hedge_ratio / (1 + entry_hedge_ratio)
                    base_leg_notional = pair_notional * base_weight
                    quote_leg_notional = pair_notional * quote_weight
                    base_shares = base_leg_notional / entry_base_price if entry_base_price > 0 else 0.0
                    quote_shares = quote_leg_notional / entry_quote_price if entry_quote_price > 0 else 0.0
                    entry_commission = pair_notional * (commission_pct / 100)
                    cash -= entry_commission
                    total_commissions_paid += entry_commission
                    traded_notional += pair_notional
                    marked_pnl = _pair_pnl(
                        current_side,
                        base_shares,
                        quote_shares,
                        entry_base_price,
                        entry_quote_price,
                        row["base_close"],
                        row["quote_close"],
                    )

        elif current_side is not None:
            exit_reason = _pair_exit_reason(signal_value, strategy, index, entry_index)
            if exit_reason is not None:
                exit_base_price = _exit_execution_price(row["base_close"], current_side == "long", slippage_bps)
                exit_quote_price = _exit_execution_price(row["quote_close"], current_side == "short", slippage_bps)
                realized_pnl = _pair_pnl(
                    current_side,
                    base_shares,
                    quote_shares,
                    entry_base_price,
                    entry_quote_price,
                    exit_base_price,
                    exit_quote_price,
                )
                exit_commission = pair_notional * (commission_pct / 100)
                cash += realized_pnl - exit_commission
                total_commissions_paid += exit_commission
                trades.append(
                    Trade(
                        side=current_side,
                        entry_date=entry_date,
                        exit_date=row["date"],
                        entry_price=entry_base_price / entry_quote_price if entry_quote_price > 0 else 0.0,
                        exit_price=exit_base_price / exit_quote_price if exit_quote_price > 0 else 0.0,
                        shares=pair_notional,
                        pnl=realized_pnl - ((pair_notional * (commission_pct / 100)) * 2),
                        return_pct=((realized_pnl - ((pair_notional * (commission_pct / 100)) * 2)) / pair_notional) * 100 if pair_notional > 0 else 0.0,
                        bars_held=index - entry_index,
                        exit_reason=exit_reason,
                        commissions_paid=(pair_notional * (commission_pct / 100)) * 2,
                        symbol=f"{strategy.pair_base_symbol}/{strategy.pair_quote_symbol}",
                    )
                )
                current_side = None
                entry_index = -1
                entry_date = ""
                entry_base_price = 0.0
                entry_quote_price = 0.0
                base_shares = 0.0
                quote_shares = 0.0
                pair_notional = 0.0
                entry_hedge_ratio = 1.0
                marked_pnl = 0.0

        equity = cash + marked_pnl
        gross_exposure = 0.0 if equity <= 0 or current_side is None else (pair_notional / equity) * 100
        net_exposure = 0.0
        gross_exposure_samples.append(gross_exposure)
        net_exposure_samples.append(net_exposure)
        equity_curve.append((row["date"], equity))
        running_peak = max(running_peak, equity)
        drawdown_curve.append((row["date"], 0.0 if running_peak == 0 else ((equity / running_peak) - 1) * 100))
        if previous_equity and previous_equity > 0:
            daily_returns.append((equity / previous_equity) - 1)
        previous_equity = equity

    if current_side is not None:
        final_row = aligned_rows[-1]
        exit_base_price = _exit_execution_price(final_row["base_close"], current_side == "long", slippage_bps)
        exit_quote_price = _exit_execution_price(final_row["quote_close"], current_side == "short", slippage_bps)
        realized_pnl = _pair_pnl(
            current_side,
            base_shares,
            quote_shares,
            entry_base_price,
            entry_quote_price,
            exit_base_price,
            exit_quote_price,
        )
        exit_commission = pair_notional * (commission_pct / 100)
        cash += realized_pnl - exit_commission
        total_commissions_paid += exit_commission
        trades.append(
            Trade(
                side=current_side,
                entry_date=entry_date,
                exit_date=final_row["date"],
                entry_price=entry_base_price / entry_quote_price if entry_quote_price > 0 else 0.0,
                exit_price=exit_base_price / exit_quote_price if exit_quote_price > 0 else 0.0,
                shares=pair_notional,
                pnl=realized_pnl - ((pair_notional * (commission_pct / 100)) * 2),
                return_pct=((realized_pnl - ((pair_notional * (commission_pct / 100)) * 2)) / pair_notional) * 100 if pair_notional > 0 else 0.0,
                bars_held=len(aligned_rows) - 1 - entry_index,
                exit_reason="final_bar",
                commissions_paid=(pair_notional * (commission_pct / 100)) * 2,
                symbol=f"{strategy.pair_base_symbol}/{strategy.pair_quote_symbol}",
            )
        )
        equity_curve[-1] = (final_row["date"], cash)
        running_peak = max(running_peak, cash)
        drawdown_curve[-1] = (final_row["date"], 0.0 if running_peak == 0 else ((cash / running_peak) - 1) * 100)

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
        signal_entry_level=_signal_entry_level(strategy),
        signal_exit_level=_signal_exit_level(strategy),
        turnover_pct=(traded_notional / initial_cash) * 100 if initial_cash > 0 else None,
        avg_gross_exposure_pct=_average(gross_exposure_samples),
        avg_net_exposure_pct=_average(net_exposure_samples),
        signal_mean=_average([value for value in signal_values if value is not None]),
        signal_stddev=_sample_stddev([value for value in signal_values if value is not None]),
        signal_last=next((value for value in reversed(signal_values) if value is not None), None),
    )


def align_pair_rows(
    base_rows: list[dict[str, float | str]],
    quote_rows: list[dict[str, float | str]],
) -> list[dict[str, float | str]]:
    quote_by_date = {str(row["date"]): row for row in quote_rows}
    aligned: list[dict[str, float | str]] = []
    for base_row in base_rows:
        trade_date = str(base_row["date"])
        quote_row = quote_by_date.get(trade_date)
        if quote_row is None:
            continue
        aligned.append(
            {
                "date": trade_date,
                "base_close": float(base_row["close"]),
                "quote_close": float(quote_row["close"]),
            }
        )
    return aligned


def rolling_zscore(values: list[float], period: int) -> list[float | None]:
    zscores: list[float | None] = []
    for index in range(len(values)):
        if index + 1 < period:
            zscores.append(None)
            continue
        window = values[index + 1 - period : index + 1]
        mean = sum(window) / period
        variance = sum((value - mean) ** 2 for value in window) / period
        std_dev = variance ** 0.5
        if std_dev == 0:
            zscores.append(0.0)
            continue
        zscores.append((values[index] - mean) / std_dev)
    return zscores


def ratio_momentum(values: list[float], period: int) -> list[float | None]:
    momentum: list[float | None] = []
    for index, value in enumerate(values):
        if index < period:
            momentum.append(None)
            continue
        previous_value = values[index - period]
        if previous_value == 0:
            momentum.append(0.0)
            continue
        momentum.append(((value / previous_value) - 1) * 100)
    return momentum


def _pair_signal_source(
    aligned_rows: list[dict[str, float | str]],
    signal_kind: str,
    hedge_ratios: list[float | None],
) -> list[float]:
    if signal_kind.startswith("ratio"):
        return [row["base_close"] / row["quote_close"] for row in aligned_rows]
    source: list[float] = []
    for row, hedge_ratio in zip(aligned_rows, hedge_ratios, strict=True):
        ratio = hedge_ratio if hedge_ratio is not None else 1.0
        source.append(row["base_close"] - (ratio * row["quote_close"]))
    return source


def _pair_signal_values(
    source_values: list[float],
    strategy: StrategySpec,
) -> list[float | None]:
    signal_kind = strategy.pair_signal_kind
    period = strategy.pair_zscore_period
    if signal_kind is None or period is None:
        raise ValueError("Pairs strategy is missing signal configuration")
    if signal_kind.endswith("zscore"):
        return rolling_zscore(source_values, period)
    if signal_kind.endswith("bollinger"):
        return rolling_zscore(source_values, period)
    return ratio_momentum(source_values, period)


def _pair_signal_label(signal_kind: str, period: int) -> str:
    labels = {
        "ratio_zscore": f"{period} day ratio z-score",
        "ratio_momentum": f"{period} day ratio momentum %",
        "spread_zscore": f"{period} day spread z-score",
        "spread_momentum": f"{period} day spread momentum %",
        "ratio_bollinger": f"{period} day ratio Bollinger z-score",
        "spread_bollinger": f"{period} day spread Bollinger z-score",
    }
    return labels[signal_kind]


def _pair_entry_signal(signal_value: float, strategy: StrategySpec) -> str | None:
    if strategy.pair_signal_kind in {"ratio_zscore", "spread_zscore", "ratio_bollinger", "spread_bollinger"}:
        if strategy.side == "long" and signal_value <= strategy.pair_entry_zscore:
            return "long"
        if strategy.side == "short" and signal_value >= strategy.pair_entry_zscore:
            return "short"
        return None
    if strategy.side == "long" and signal_value >= strategy.pair_entry_zscore:
        return "long"
    if strategy.side == "short" and signal_value <= strategy.pair_entry_zscore:
        return "short"
    return None


def _pair_exit_reason(
    signal_value: float | None,
    strategy: StrategySpec,
    index: int,
    entry_index: int,
) -> str | None:
    if signal_value is not None:
        if strategy.pair_signal_kind in {"ratio_zscore", "spread_zscore", "ratio_bollinger", "spread_bollinger"}:
            if strategy.side == "long" and signal_value >= strategy.pair_exit_zscore:
                return "rule"
            if strategy.side == "short" and signal_value <= strategy.pair_exit_zscore:
                return "rule"
        else:
            if strategy.side == "long" and signal_value <= strategy.pair_exit_zscore:
                return "rule"
            if strategy.side == "short" and signal_value >= strategy.pair_exit_zscore:
                return "rule"
    if strategy.max_holding_days is not None and entry_index >= 0 and (index - entry_index) >= strategy.max_holding_days:
        return "max_holding_period"
    return None


def _pair_pnl(
    side: str,
    base_shares: float,
    quote_shares: float,
    entry_base_price: float,
    entry_quote_price: float,
    current_base_price: float,
    current_quote_price: float,
) -> float:
    if side == "long":
        return ((current_base_price - entry_base_price) * base_shares) + ((entry_quote_price - current_quote_price) * quote_shares)
    return ((entry_base_price - current_base_price) * base_shares) + ((current_quote_price - entry_quote_price) * quote_shares)


def _pair_position_notional(
    available_cash: float,
    sizing_mode: str,
    sizing_value: float | None,
) -> float:
    if sizing_mode == "fixed_percent":
        allocation_pct = 100.0 if sizing_value is None else max(min(sizing_value, 100.0), 0.0)
        return available_cash * (allocation_pct / 100)
    if sizing_mode == "fixed_dollar":
        if sizing_value is None:
            raise ValueError("Position sizing value is required for fixed_dollar mode")
        return min(max(sizing_value, 0.0), available_cash)
    if sizing_mode == "risk_per_trade":
        raise ValueError("risk_per_trade sizing is not supported for pairs strategies yet")
    return available_cash


def _entry_execution_price(close_price: float, is_buy: bool, slippage_bps: float) -> float:
    if is_buy:
        return close_price * (1 + (slippage_bps / 10_000))
    return close_price * (1 - (slippage_bps / 10_000))


def _exit_execution_price(close_price: float, is_sell: bool, slippage_bps: float) -> float:
    if is_sell:
        return close_price * (1 - (slippage_bps / 10_000))
    return close_price * (1 + (slippage_bps / 10_000))


def _pair_hedge_ratios(
    aligned_rows: list[dict[str, float | str]],
    strategy: StrategySpec,
) -> list[float | None]:
    period = strategy.pair_hedge_ratio_period
    if period is None:
        return [1.0 for _ in aligned_rows]
    base_values = [row["base_close"] for row in aligned_rows]
    quote_values = [row["quote_close"] for row in aligned_rows]
    ratios: list[float | None] = []
    for index in range(len(aligned_rows)):
        if index + 1 < period:
            ratios.append(None)
            continue
        base_window = base_values[index + 1 - period : index + 1]
        quote_window = quote_values[index + 1 - period : index + 1]
        ratios.append(_rolling_beta(base_window, quote_window))
    return ratios


def _rolling_beta(y_values: list[float], x_values: list[float]) -> float:
    sample_size = min(len(y_values), len(x_values))
    if sample_size < 2:
        return 1.0
    x_mean = sum(x_values) / sample_size
    y_mean = sum(y_values) / sample_size
    variance = sum((value - x_mean) ** 2 for value in x_values) / (sample_size - 1)
    if variance <= 0:
        return 1.0
    covariance = sum(
        (y_value - y_mean) * (x_value - x_mean)
        for y_value, x_value in zip(y_values, x_values, strict=True)
    ) / (sample_size - 1)
    beta = covariance / variance
    return beta if beta != 0 else 1.0


def _signal_entry_level(strategy: StrategySpec) -> float | None:
    if strategy.pair_signal_kind in {"ratio_bollinger", "spread_bollinger"}:
        if strategy.side == "long":
            return -(strategy.pair_bollinger_stddev or 2.0)
        return strategy.pair_bollinger_stddev or 2.0
    return strategy.pair_entry_zscore


def _signal_exit_level(strategy: StrategySpec) -> float | None:
    if strategy.pair_signal_kind in {"ratio_bollinger", "spread_bollinger"}:
        return 0.0
    return strategy.pair_exit_zscore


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
