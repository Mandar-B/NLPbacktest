from __future__ import annotations

from datetime import date

from nlpbacktest.indicators import annualized_sharpe, ema, rsi, sma
from nlpbacktest.models import BacktestResult, Condition, IndicatorSpec, PositionSizingMode, StrategySpec, Trade


def run_backtest(
    rows: list[dict[str, float | str]],
    strategy: StrategySpec,
    initial_cash: float = 10_000.0,
    asset_symbol: str | None = None,
    benchmark_rows: list[dict[str, float | str]] | None = None,
    benchmark_symbol: str | None = None,
    risk_free_rate_pct: float = 0.0,
    commission_pct: float = 0.0,
    slippage_bps: float = 0.0,
    position_sizing_mode: PositionSizingMode = "all_in",
    position_sizing_value: float | None = None,
) -> BacktestResult:
    enriched = _with_indicators(rows, strategy.required_indicators())
    cash = initial_cash
    shares = 0.0
    entry_price = 0.0
    entry_date = ""
    entry_index = -1
    current_side: str | None = None
    trades: list[Trade] = []
    equity_curve: list[tuple[str, float]] = []
    drawdown_curve: list[tuple[str, float]] = []
    daily_returns: list[float] = []
    previous_equity: float | None = None
    total_commissions_paid = 0.0
    running_peak = initial_cash

    for index, row in enumerate(enriched):
        close_price = float(row["close"])
        marked_price = close_price

        if shares == 0:
            candidate_side = _entry_side(enriched, index, strategy)
            if candidate_side is not None:
                entry_execution_price = _entry_execution_price(close_price, candidate_side, slippage_bps)
                gross_position_value = _position_notional(
                    cash,
                    entry_execution_price,
                    position_sizing_mode,
                    position_sizing_value,
                    strategy.stop_loss_pct,
                )
                entry_commission = gross_position_value * (commission_pct / 100)
                gross_position_value = max(gross_position_value, 0.0)
                total_required_cash = gross_position_value + entry_commission
                if total_required_cash > cash and total_required_cash > 0:
                    scale = cash / total_required_cash
                    gross_position_value *= scale
                    entry_commission = gross_position_value * (commission_pct / 100)
                shares = gross_position_value / entry_execution_price if entry_execution_price > 0 else 0.0
                cash -= gross_position_value + entry_commission
                entry_price = entry_execution_price
                entry_date = str(row["date"])
                entry_index = index
                current_side = candidate_side
                total_commissions_paid += entry_commission

        elif shares > 0 and current_side is not None:
            exit_reason = _exit_reason(
                enriched,
                index,
                strategy,
                current_side,
                entry_price,
                marked_price,
                entry_index,
            )
            if exit_reason is not None:
                side_multiplier = 1 if current_side == "long" else -1
                exit_execution_price = _exit_execution_price(close_price, current_side, slippage_bps)
                gross_value = shares * exit_execution_price
                sell_commission = gross_value * (commission_pct / 100)
                invested_capital = shares * entry_price
                realized_pnl = side_multiplier * (exit_execution_price - entry_price) * shares
                cash += invested_capital + realized_pnl - sell_commission
                pnl = realized_pnl - ((invested_capital * (commission_pct / 100)) + sell_commission)
                trades.append(
                    Trade(
                        symbol=asset_symbol,
                        side=current_side,
                        entry_date=entry_date,
                        exit_date=str(row["date"]),
                        entry_price=entry_price,
                        exit_price=exit_execution_price,
                        shares=shares,
                        pnl=pnl,
                        return_pct=(pnl / invested_capital) * 100 if invested_capital > 0 else 0.0,
                        bars_held=index - entry_index,
                        exit_reason=exit_reason,
                        commissions_paid=(shares * entry_price * (commission_pct / 100)) + sell_commission,
                    )
                )
                total_commissions_paid += sell_commission
                shares = 0.0
                entry_price = 0.0
                entry_date = ""
                entry_index = -1
                current_side = None

        side_multiplier = 1 if current_side == "long" else -1 if current_side == "short" else 0
        equity = cash if shares == 0 else cash + (shares * entry_price) + (side_multiplier * (marked_price - entry_price) * shares)
        equity_curve.append((str(row["date"]), equity))
        running_peak = max(running_peak, equity)
        drawdown = 0.0 if running_peak == 0 else ((equity / running_peak) - 1) * 100
        drawdown_curve.append((str(row["date"]), drawdown))
        if previous_equity and previous_equity > 0:
            daily_returns.append((equity / previous_equity) - 1)
        previous_equity = equity

    if shares > 0:
        final_row = enriched[-1]
        final_close = float(final_row["close"])
        closing_side = current_side or strategy.side
        side_multiplier = 1 if closing_side == "long" else -1
        exit_execution_price = _exit_execution_price(final_close, closing_side, slippage_bps)
        gross_value = shares * exit_execution_price
        sell_commission = gross_value * (commission_pct / 100)
        invested_capital = shares * entry_price
        realized_pnl = side_multiplier * (exit_execution_price - entry_price) * shares
        cash += invested_capital + realized_pnl - sell_commission
        pnl = realized_pnl - ((invested_capital * (commission_pct / 100)) + sell_commission)
        trades.append(
            Trade(
                symbol=asset_symbol,
                side=closing_side,
                entry_date=entry_date,
                exit_date=str(final_row["date"]),
                entry_price=entry_price,
                exit_price=exit_execution_price,
                shares=shares,
                pnl=pnl,
                return_pct=(pnl / invested_capital) * 100 if invested_capital > 0 else 0.0,
                bars_held=len(enriched) - 1 - entry_index,
                exit_reason="final_bar",
                commissions_paid=(shares * entry_price * (commission_pct / 100)) + sell_commission,
            )
        )
        total_commissions_paid += sell_commission
        equity_curve[-1] = (str(final_row["date"]), cash)
        running_peak = max(running_peak, cash)
        drawdown_curve[-1] = (
            str(final_row["date"]),
            0.0 if running_peak == 0 else ((cash / running_peak) - 1) * 100,
        )

    final_equity = cash
    total_return_pct = ((final_equity / initial_cash) - 1) * 100
    cagr_pct = _cagr(initial_cash, final_equity, str(rows[0]["date"]), str(rows[-1]["date"]))
    max_drawdown_pct = _max_drawdown([equity for _, equity in equity_curve])
    win_rate_pct = (sum(1 for trade in trades if trade.pnl > 0) / len(trades) * 100) if trades else 0.0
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
        cagr_pct=cagr_pct,
        max_drawdown_pct=max_drawdown_pct,
        win_rate_pct=win_rate_pct,
        sharpe_ratio=annualized_sharpe(daily_returns),
        total_commissions_paid=total_commissions_paid,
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
        trades=trades,
        equity_curve=equity_curve,
        drawdown_curve=drawdown_curve,
        benchmark_equity_curve=benchmark_stats["benchmark_equity_curve"],
    )


def run_dca_backtest(
    rows: list[dict[str, float | str]],
    strategy: StrategySpec,
    initial_cash: float = 10_000.0,
    asset_symbol: str | None = None,
    benchmark_rows: list[dict[str, float | str]] | None = None,
    benchmark_symbol: str | None = None,
    risk_free_rate_pct: float = 0.0,
    commission_pct: float = 0.0,
    slippage_bps: float = 0.0,
) -> BacktestResult:
    if strategy.strategy_type != "dca":
        raise ValueError("DCA backtest requires a DCA strategy")
    if strategy.dca_frequency is None or strategy.dca_amount_mode is None or strategy.dca_amount_value is None:
        raise ValueError("DCA strategy is missing required recurring investment settings")

    cash = initial_cash
    shares = 0.0
    trades: list[Trade] = []
    open_lots: list[tuple[str, float, float, float]] = []
    equity_curve: list[tuple[str, float]] = []
    drawdown_curve: list[tuple[str, float]] = []
    daily_returns: list[float] = []
    previous_equity: float | None = None
    total_commissions_paid = 0.0
    total_contributions = initial_cash
    running_peak = initial_cash
    start_date = date.fromisoformat(strategy.dca_start_date) if strategy.dca_start_date else None
    prior_date: date | None = None
    contribution_schedule: list[tuple[str, float, float]] = []

    for row in rows:
        row_date = date.fromisoformat(str(row["date"]))
        close_price = float(row["close"])

        if (start_date is None or row_date >= start_date) and _should_execute_dca(strategy.dca_frequency, prior_date, row_date):
            entry_execution_price = _entry_execution_price(close_price, "long", slippage_bps)
            shares_to_buy, invested_capital = _dca_purchase(
                entry_execution_price,
                strategy.dca_amount_mode,
                strategy.dca_amount_value,
            )
            if shares_to_buy > 0 and invested_capital > 0:
                entry_commission = invested_capital * (commission_pct / 100)
                required_cash = invested_capital + entry_commission
                if cash < required_cash:
                    contribution = required_cash - cash
                    cash += contribution
                    total_contributions += contribution
                else:
                    contribution = 0.0
                cash -= required_cash
                shares += shares_to_buy
                open_lots.append((str(row["date"]), entry_execution_price, shares_to_buy, entry_commission))
                contribution_schedule.append((str(row["date"]), invested_capital, contribution))
                total_commissions_paid += entry_commission

        equity = cash + (shares * close_price)
        equity_curve.append((str(row["date"]), equity))
        running_peak = max(running_peak, equity)
        drawdown = 0.0 if running_peak == 0 else ((equity / running_peak) - 1) * 100
        drawdown_curve.append((str(row["date"]), drawdown))
        if previous_equity and previous_equity > 0:
            daily_returns.append((equity / previous_equity) - 1)
        previous_equity = equity
        prior_date = row_date

    if shares > 0:
        final_row = rows[-1]
        final_close = float(final_row["close"])
        exit_execution_price = _exit_execution_price(final_close, "long", slippage_bps)
        gross_value = shares * exit_execution_price
        sell_commission = gross_value * (commission_pct / 100)
        cash += gross_value - sell_commission
        total_commissions_paid += sell_commission
        total_shares = shares
        final_date = date.fromisoformat(str(final_row["date"]))
        for entry_date, entry_price, lot_shares, entry_commission in open_lots:
            exit_commission = sell_commission * (lot_shares / total_shares) if total_shares > 0 else 0.0
            invested_capital = lot_shares * entry_price
            realized_pnl = (exit_execution_price - entry_price) * lot_shares
            pnl = realized_pnl - entry_commission - exit_commission
            entry_day = date.fromisoformat(entry_date)
            trades.append(
                Trade(
                    symbol=asset_symbol or strategy.dca_symbol,
                    side="long",
                    entry_date=entry_date,
                    exit_date=str(final_row["date"]),
                    entry_price=entry_price,
                    exit_price=exit_execution_price,
                    shares=lot_shares,
                    pnl=pnl,
                    return_pct=(pnl / invested_capital) * 100 if invested_capital > 0 else 0.0,
                    bars_held=max((final_date - entry_day).days, 0),
                    exit_reason="final_bar",
                    commissions_paid=entry_commission + exit_commission,
                )
            )
        shares = 0.0
        equity_curve[-1] = (str(final_row["date"]), cash)
        running_peak = max(running_peak, cash)
        drawdown_curve[-1] = (
            str(final_row["date"]),
            0.0 if running_peak == 0 else ((cash / running_peak) - 1) * 100,
        )

    final_equity = cash
    total_return_pct = ((final_equity / total_contributions) - 1) * 100 if total_contributions > 0 else 0.0
    cagr_pct = _cagr(total_contributions, final_equity, str(rows[0]["date"]), str(rows[-1]["date"]))
    max_drawdown_pct = _max_drawdown([equity for _, equity in equity_curve])
    win_rate_pct = (sum(1 for trade in trades if trade.pnl > 0) / len(trades) * 100) if trades else 0.0
    benchmark_stats = _dca_benchmark_comparison(
        initial_cash,
        total_contributions,
        total_return_pct,
        equity_curve,
        benchmark_rows,
        contribution_schedule,
        risk_free_rate_pct,
        commission_pct,
        slippage_bps,
    )

    return BacktestResult(
        initial_cash=initial_cash,
        final_equity=final_equity,
        total_return_pct=total_return_pct,
        cagr_pct=cagr_pct,
        max_drawdown_pct=max_drawdown_pct,
        win_rate_pct=win_rate_pct,
        sharpe_ratio=annualized_sharpe(daily_returns),
        total_commissions_paid=total_commissions_paid,
        net_contributions=total_contributions,
        benchmark_symbol=benchmark_symbol,
        risk_free_rate_pct=risk_free_rate_pct,
        benchmark_return_pct=benchmark_stats["benchmark_return_pct"],
        excess_return_pct=benchmark_stats["excess_return_pct"],
        beta=benchmark_stats["beta"],
        capm_alpha_pct=benchmark_stats["capm_alpha_pct"],
        alpha_pct=benchmark_stats["capm_alpha_pct"],
        side="long",
        position_sizing_mode="fixed_dollar" if strategy.dca_amount_mode == "dollars" else "all_in",
        position_sizing_value=strategy.dca_amount_value,
        trades=trades,
        equity_curve=equity_curve,
        drawdown_curve=drawdown_curve,
        benchmark_equity_curve=benchmark_stats["benchmark_equity_curve"],
    )


def _with_indicators(
    rows: list[dict[str, float | str]],
    indicators: list[IndicatorSpec],
) -> list[dict[str, float | str | None]]:
    enriched = [dict(row) for row in rows]
    closes = [float(row["close"]) for row in rows]

    for indicator in indicators:
        if indicator.kind == "close":
            continue
        if indicator.period is None:
            raise ValueError(f"Missing period for indicator {indicator.kind}")
        if indicator.kind == "sma":
            values = sma(closes, indicator.period)
        elif indicator.kind == "ema":
            values = ema(closes, indicator.period)
        elif indicator.kind == "rsi":
            values = rsi(closes, indicator.period)
        else:
            raise ValueError(f"Unsupported indicator {indicator.kind}")

        for row, value in zip(enriched, values, strict=True):
            row[indicator.column_name] = value

    return enriched


def _all_conditions_match(
    rows: list[dict[str, float | str | None]],
    index: int,
    conditions: list[Condition],
) -> bool:
    return all(_condition_matches(rows, index, condition) for condition in conditions)


def _any_condition_matches(
    rows: list[dict[str, float | str | None]],
    index: int,
    conditions: list[Condition],
) -> bool:
    return any(_condition_matches(rows, index, condition) for condition in conditions)


def _condition_matches(
    rows: list[dict[str, float | str | None]],
    index: int,
    condition: Condition,
) -> bool:
    current_left = _resolve_value(rows[index], condition.left)
    current_right = _resolve_condition_right(rows[index], condition.right)
    if current_left is None or current_right is None:
        return False

    if condition.comparator == "above":
        return current_left > current_right
    if condition.comparator == "below":
        return current_left < current_right

    if index == 0:
        return False

    previous_left = _resolve_value(rows[index - 1], condition.left)
    previous_right = _resolve_condition_right(rows[index - 1], condition.right)
    if previous_left is None or previous_right is None:
        return False

    if condition.comparator == "crosses_above":
        return previous_left <= previous_right and current_left > current_right
    if condition.comparator == "crosses_below":
        return previous_left >= previous_right and current_left < current_right
    raise ValueError(f"Unsupported comparator {condition.comparator}")


def _resolve_condition_right(
    row: dict[str, float | str | None],
    operand: IndicatorSpec | float,
) -> float | None:
    if isinstance(operand, IndicatorSpec):
        return _resolve_value(row, operand)
    return operand


def _resolve_value(row: dict[str, float | str | None], indicator: IndicatorSpec) -> float | None:
    value = row[indicator.column_name]
    if value is None:
        return None
    return float(value)


def _cagr(initial_cash: float, final_equity: float, start_date: str, end_date: str) -> float:
    start = date.fromisoformat(start_date)
    end = date.fromisoformat(end_date)
    day_span = max((end - start).days, 1)
    years = day_span / 365.25
    if years <= 0:
        return 0.0
    return (((final_equity / initial_cash) ** (1 / years)) - 1) * 100


def _max_drawdown(equity_values: list[float]) -> float:
    peak = 0.0
    max_drawdown = 0.0
    for value in equity_values:
        peak = max(peak, value)
        if peak == 0:
            continue
        drawdown = ((value / peak) - 1) * 100
        max_drawdown = min(max_drawdown, drawdown)
    return abs(max_drawdown)


def _exit_reason(
    rows: list[dict[str, float | str | None]],
    index: int,
    strategy: StrategySpec,
    side: str,
    entry_price: float,
    current_price: float,
    entry_index: int,
) -> str | None:
    if strategy.strategy_type == "buy_and_hold":
        return None
    if strategy.strategy_type == "single_asset_pattern":
        if strategy.pattern_exit_signal_kind is not None and strategy.pattern_exit_streak_length is not None:
            if _single_asset_pattern_matches(rows, index, strategy.pattern_exit_signal_kind, strategy.pattern_exit_streak_length):
                return "rule"
        elif not _single_asset_pattern_matches(rows, index, strategy.pattern_signal_kind, strategy.pattern_streak_length):
            return "rule"

    exit_conditions = _exit_conditions_for_side(strategy, side)
    if _any_condition_matches(rows, index, exit_conditions):
        return "rule"
    if side == "long":
        if strategy.stop_loss_pct is not None and current_price <= entry_price * (1 - (strategy.stop_loss_pct / 100)):
            return "stop_loss"
        if strategy.take_profit_pct is not None and current_price >= entry_price * (1 + (strategy.take_profit_pct / 100)):
            return "take_profit"
    else:
        if strategy.stop_loss_pct is not None and current_price >= entry_price * (1 + (strategy.stop_loss_pct / 100)):
            return "stop_loss"
        if strategy.take_profit_pct is not None and current_price <= entry_price * (1 - (strategy.take_profit_pct / 100)):
            return "take_profit"
    if strategy.max_holding_days is not None and entry_index >= 0 and (index - entry_index) >= strategy.max_holding_days:
        return "max_holding_period"
    return None


def _entry_execution_price(close_price: float, side: str, slippage_bps: float) -> float:
    if side == "long":
        return close_price * (1 + (slippage_bps / 10_000))
    return close_price * (1 - (slippage_bps / 10_000))


def _exit_execution_price(close_price: float, side: str, slippage_bps: float) -> float:
    if side == "long":
        return close_price * (1 - (slippage_bps / 10_000))
    return close_price * (1 + (slippage_bps / 10_000))


def _position_notional(
    available_cash: float,
    entry_price: float,
    sizing_mode: PositionSizingMode,
    sizing_value: float | None,
    stop_loss_pct: float | None,
) -> float:
    if sizing_mode == "fixed_percent":
        allocation_pct = 100.0 if sizing_value is None else max(min(sizing_value, 100.0), 0.0)
        return available_cash * (allocation_pct / 100)
    if sizing_mode == "fixed_dollar":
        if sizing_value is None:
            raise ValueError("Position sizing value is required for fixed_dollar mode")
        return min(max(sizing_value, 0.0), available_cash)
    if sizing_mode == "risk_per_trade":
        if sizing_value is None:
            raise ValueError("Position sizing value is required for risk_per_trade mode")
        if stop_loss_pct is None or stop_loss_pct <= 0:
            raise ValueError("risk_per_trade sizing requires a stop loss percentage")
        risk_dollars = available_cash * (sizing_value / 100)
        per_share_risk = entry_price * (stop_loss_pct / 100)
        if per_share_risk <= 0:
            raise ValueError("Could not calculate per-share risk from the stop loss")
        return min((risk_dollars / per_share_risk) * entry_price, available_cash)
    return available_cash


def _dca_purchase(
    entry_price: float,
    amount_mode: str,
    amount_value: float,
) -> tuple[float, float]:
    if entry_price <= 0 or amount_value <= 0:
        return 0.0, 0.0
    if amount_mode == "shares":
        return amount_value, amount_value * entry_price
    return amount_value / entry_price, amount_value


def _should_execute_dca(frequency: str, prior_date: date | None, current_date: date) -> bool:
    if frequency == "daily" or prior_date is None:
        return True
    if frequency == "weekly":
        return prior_date.isocalendar()[:2] != current_date.isocalendar()[:2]
    return (prior_date.year, prior_date.month) != (current_date.year, current_date.month)


def _entry_side(
    rows: list[dict[str, float | str | None]],
    index: int,
    strategy: StrategySpec,
) -> str | None:
    if strategy.strategy_type == "buy_and_hold":
        return strategy.side if index == 0 else None
    if strategy.strategy_type == "single_asset_pattern":
        return "long" if _single_asset_pattern_matches(rows, index, strategy.pattern_signal_kind, strategy.pattern_streak_length) else None
    long_conditions = _entry_conditions_for_side(strategy, "long")
    short_conditions = _entry_conditions_for_side(strategy, "short")
    if long_conditions and _all_conditions_match(rows, index, long_conditions):
        return "long"
    if short_conditions and _all_conditions_match(rows, index, short_conditions):
        return "short"
    return None


def _entry_conditions_for_side(strategy: StrategySpec, side: str) -> list[Condition]:
    if side == "long":
        if strategy.long_entry_conditions:
            return strategy.long_entry_conditions
        if strategy.side == "long":
            return strategy.entry_conditions
    if side == "short":
        if strategy.short_entry_conditions:
            return strategy.short_entry_conditions
        if strategy.side == "short":
            return strategy.entry_conditions
    return []


def _exit_conditions_for_side(strategy: StrategySpec, side: str) -> list[Condition]:
    if side == "long":
        if strategy.long_exit_conditions:
            return strategy.long_exit_conditions
        if strategy.side == "long":
            return strategy.exit_conditions
    if side == "short":
        if strategy.short_exit_conditions:
            return strategy.short_exit_conditions
        if strategy.side == "short":
            return strategy.exit_conditions
    return []


def _single_asset_pattern_matches(
    rows: list[dict[str, float | str | None]],
    index: int,
    signal_kind: str | None,
    streak_length: int | None,
) -> bool:
    if signal_kind is None or streak_length is None or streak_length <= 0:
        return False
    minimum_index = streak_length if signal_kind in {"open_green_streak", "open_red_streak"} else streak_length - 1
    if index < minimum_index:
        return False
    for offset in range(streak_length):
        row_index = index - offset
        if row_index < 0 or not _single_asset_signal_on_row(rows, row_index, signal_kind):
            return False
    return True


def _single_asset_signal_on_row(
    rows: list[dict[str, float | str | None]],
    index: int,
    signal_kind: str,
) -> bool:
    row = rows[index]
    open_price = float(row["open"])
    close_price = float(row["close"])
    if signal_kind == "green_day_streak":
        return close_price > open_price
    if signal_kind == "red_day_streak":
        return close_price < open_price
    if index == 0:
        return False
    prior_close = float(rows[index - 1]["close"])
    if signal_kind == "open_green_streak":
        return open_price > prior_close
    if signal_kind == "open_red_streak":
        return open_price < prior_close
    return False


def _benchmark_comparison(
    initial_cash: float,
    strategy_total_return_pct: float,
    strategy_equity_curve: list[tuple[str, float]],
    benchmark_rows: list[dict[str, float | str]] | None,
    risk_free_rate_pct: float,
) -> dict[str, float | list[tuple[str, float]] | None]:
    if not benchmark_rows:
        return {
            "benchmark_return_pct": None,
            "excess_return_pct": None,
            "beta": None,
            "capm_alpha_pct": None,
            "benchmark_equity_curve": [],
        }

    benchmark_by_date = {str(row["date"]): float(row["close"]) for row in benchmark_rows}
    strategy_equity_by_date = {trade_date: equity for trade_date, equity in strategy_equity_curve}
    overlapping_dates = [trade_date for trade_date, _ in strategy_equity_curve if trade_date in benchmark_by_date]
    if len(overlapping_dates) < 2:
        return {
            "benchmark_return_pct": None,
            "excess_return_pct": None,
            "beta": None,
            "capm_alpha_pct": None,
            "benchmark_equity_curve": [],
        }

    first_close = benchmark_by_date[overlapping_dates[0]]
    if first_close <= 0:
        return {
            "benchmark_return_pct": None,
            "excess_return_pct": None,
            "beta": None,
            "capm_alpha_pct": None,
            "benchmark_equity_curve": [],
        }

    benchmark_equity_curve = [
        (trade_date, initial_cash * (benchmark_by_date[trade_date] / first_close))
        for trade_date in overlapping_dates
    ]
    benchmark_final_equity = benchmark_equity_curve[-1][1]
    benchmark_return_pct = ((benchmark_final_equity / initial_cash) - 1) * 100
    excess_return_pct = strategy_total_return_pct - benchmark_return_pct

    aligned_strategy_equity = [strategy_equity_by_date[trade_date] for trade_date in overlapping_dates]
    aligned_benchmark_equity = [equity for _, equity in benchmark_equity_curve]
    strategy_daily_returns = _series_returns(aligned_strategy_equity)
    benchmark_daily_returns = _series_returns(aligned_benchmark_equity)
    beta, capm_alpha_pct = _capm_metrics(
        strategy_daily_returns,
        benchmark_daily_returns,
        risk_free_rate_pct,
    )

    return {
        "benchmark_return_pct": benchmark_return_pct,
        "excess_return_pct": excess_return_pct,
        "beta": beta,
        "capm_alpha_pct": capm_alpha_pct,
        "benchmark_equity_curve": benchmark_equity_curve,
    }


def _dca_benchmark_comparison(
    initial_cash: float,
    total_contributions: float,
    strategy_total_return_pct: float,
    strategy_equity_curve: list[tuple[str, float]],
    benchmark_rows: list[dict[str, float | str]] | None,
    contribution_schedule: list[tuple[str, float, float]],
    risk_free_rate_pct: float,
    commission_pct: float,
    slippage_bps: float,
) -> dict[str, float | list[tuple[str, float]] | None]:
    if not benchmark_rows or not contribution_schedule:
        return {
            "benchmark_return_pct": None,
            "excess_return_pct": None,
            "beta": None,
            "capm_alpha_pct": None,
            "benchmark_equity_curve": [],
        }

    benchmark_map = {str(row["date"]): float(row["close"]) for row in benchmark_rows}
    strategy_equity_by_date = {trade_date: equity for trade_date, equity in strategy_equity_curve}
    pending = list(contribution_schedule)
    cash = initial_cash
    shares = 0.0
    benchmark_equity_curve: list[tuple[str, float]] = []

    for trade_date, close_price in ((str(row["date"]), float(row["close"])) for row in benchmark_rows):
        while pending and pending[0][0] == trade_date:
            _, contribution_amount, external_top_up = pending.pop(0)
            entry_execution_price = _entry_execution_price(close_price, "long", slippage_bps)
            if entry_execution_price > 0 and contribution_amount > 0:
                entry_commission = contribution_amount * (commission_pct / 100)
                cash += external_top_up
                cash -= contribution_amount + entry_commission
                shares += contribution_amount / entry_execution_price
        benchmark_equity_curve.append((trade_date, cash + (shares * close_price)))

    overlapping_dates = [trade_date for trade_date, _ in strategy_equity_curve if trade_date in benchmark_map]
    if len(overlapping_dates) < 2 or total_contributions <= 0:
        return {
            "benchmark_return_pct": None,
            "excess_return_pct": None,
            "beta": None,
            "capm_alpha_pct": None,
            "benchmark_equity_curve": benchmark_equity_curve,
        }

    benchmark_equity_by_date = {trade_date: equity for trade_date, equity in benchmark_equity_curve}
    aligned_benchmark_equity = [benchmark_equity_by_date[trade_date] for trade_date in overlapping_dates]
    benchmark_final_equity = aligned_benchmark_equity[-1]
    benchmark_return_pct = ((benchmark_final_equity / total_contributions) - 1) * 100
    excess_return_pct = strategy_total_return_pct - benchmark_return_pct
    aligned_strategy_equity = [strategy_equity_by_date[trade_date] for trade_date in overlapping_dates]
    beta, capm_alpha_pct = _capm_metrics(
        _series_returns(aligned_strategy_equity),
        _series_returns(aligned_benchmark_equity),
        risk_free_rate_pct,
    )
    return {
        "benchmark_return_pct": benchmark_return_pct,
        "excess_return_pct": excess_return_pct,
        "beta": beta,
        "capm_alpha_pct": capm_alpha_pct,
        "benchmark_equity_curve": benchmark_equity_curve,
    }


def _series_returns(values: list[float]) -> list[float]:
    returns: list[float] = []
    for previous, current in zip(values, values[1:]):
        if previous <= 0:
            continue
        returns.append((current / previous) - 1)
    return returns


def _capm_metrics(
    strategy_daily_returns: list[float],
    benchmark_daily_returns: list[float],
    risk_free_rate_pct: float,
    periods_per_year: int = 252,
) -> tuple[float | None, float | None]:
    sample_size = min(len(strategy_daily_returns), len(benchmark_daily_returns))
    if sample_size < 2:
        return None, None

    strategy_slice = strategy_daily_returns[:sample_size]
    benchmark_slice = benchmark_daily_returns[:sample_size]
    daily_risk_free_rate = (risk_free_rate_pct / 100) / periods_per_year

    strategy_excess = [value - daily_risk_free_rate for value in strategy_slice]
    benchmark_excess = [value - daily_risk_free_rate for value in benchmark_slice]

    benchmark_mean = sum(benchmark_excess) / sample_size
    strategy_mean = sum(strategy_excess) / sample_size
    benchmark_variance = sum((value - benchmark_mean) ** 2 for value in benchmark_excess) / (sample_size - 1)
    if benchmark_variance <= 0:
        return None, None

    covariance = sum(
        (strategy_value - strategy_mean) * (benchmark_value - benchmark_mean)
        for strategy_value, benchmark_value in zip(strategy_excess, benchmark_excess, strict=True)
    ) / (sample_size - 1)
    beta = covariance / benchmark_variance
    daily_alpha = strategy_mean - (beta * benchmark_mean)
    capm_alpha_pct = daily_alpha * periods_per_year * 100
    return beta, capm_alpha_pct
