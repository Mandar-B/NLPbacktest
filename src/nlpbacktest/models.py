from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

Comparator = Literal["above", "below", "crosses_above", "crosses_below"]
IndicatorKind = Literal["close", "sma", "ema", "rsi"]
ExitReason = Literal["rule", "stop_loss", "take_profit", "max_holding_period", "final_bar"]
PositionSide = Literal["long", "short"]
StrategySide = Literal["long", "short", "both"]
PositionSizingMode = Literal["all_in", "fixed_percent", "fixed_dollar", "risk_per_trade"]
PortfolioAllocationMode = Literal["equal_weight", "custom_weight"]
RebalanceFrequency = Literal["none", "weekly", "monthly"]
ContributionFrequency = Literal["daily", "weekly", "monthly"]
DCAAmountMode = Literal["shares", "dollars"]
StrategyType = Literal["single_asset", "buy_and_hold", "single_asset_pattern", "pairs", "relative_strength", "leader_laggard", "ranking", "dca", "basket_pattern", "politician_copy", "news_keyword"]
PairSignalKind = Literal["ratio_zscore", "ratio_momentum", "spread_zscore", "spread_momentum", "ratio_bollinger", "spread_bollinger"]
RelativeStrengthSignalKind = Literal["relative_strength"]
BasketSignalKind = Literal["green_day_streak", "red_day_streak", "open_green_streak", "open_red_streak"]
NewsSentiment = Literal["any", "positive", "negative"]


@dataclass(slots=True)
class IndicatorSpec:
    kind: IndicatorKind
    period: int | None = None

    @property
    def column_name(self) -> str:
        if self.kind == "close":
            return "close"
        if self.period is None:
            raise ValueError(f"Indicator {self.kind} requires a period")
        return f"{self.kind}_{self.period}"

    @property
    def label(self) -> str:
        if self.kind == "close":
            return "close"
        return f"{self.kind.upper()}({self.period})"


@dataclass(slots=True)
class Condition:
    left: IndicatorSpec
    comparator: Comparator
    right: IndicatorSpec | float

    @property
    def label(self) -> str:
        right_label = self.right.label if isinstance(self.right, IndicatorSpec) else str(self.right)
        pretty = {
            "above": "above",
            "below": "below",
            "crosses_above": "crosses above",
            "crosses_below": "crosses below",
        }
        return f"{self.left.label} {pretty[self.comparator]} {right_label}"


@dataclass(slots=True)
class StrategySpec:
    raw_text: str
    strategy_type: StrategyType = "single_asset"
    entry_conditions: list[Condition] = field(default_factory=list)
    exit_conditions: list[Condition] = field(default_factory=list)
    side: StrategySide = "long"
    long_entry_conditions: list[Condition] = field(default_factory=list)
    long_exit_conditions: list[Condition] = field(default_factory=list)
    short_entry_conditions: list[Condition] = field(default_factory=list)
    short_exit_conditions: list[Condition] = field(default_factory=list)
    stop_loss_pct: float | None = None
    take_profit_pct: float | None = None
    max_holding_days: int | None = None
    hold_symbol: str | None = None
    hold_universe: list[str] = field(default_factory=list)
    pair_base_symbol: str | None = None
    pair_quote_symbol: str | None = None
    pair_signal_kind: PairSignalKind | None = None
    pair_zscore_period: int | None = None
    pair_entry_zscore: float | None = None
    pair_exit_zscore: float | None = None
    pair_bollinger_stddev: float | None = None
    pair_hedge_ratio_period: int | None = None
    rs_trade_symbol: str | None = None
    rs_reference_symbol: str | None = None
    rs_signal_kind: RelativeStrengthSignalKind | None = None
    rs_period: int | None = None
    rs_entry_threshold: float | None = None
    rs_exit_threshold: float | None = None
    ranking_universe: list[str] = field(default_factory=list)
    ranking_period: int | None = None
    ranking_top_n: int | None = None
    ranking_bottom_n: int | None = None
    ranking_rebalance_frequency: RebalanceFrequency | None = None
    ranking_cash_buffer_pct: float | None = None
    ranking_max_position_pct: float | None = None
    basket_alias: str | None = None
    basket_universe: list[str] = field(default_factory=list)
    basket_signal_kind: BasketSignalKind | None = None
    basket_streak_length: int | None = None
    basket_exit_signal_kind: BasketSignalKind | None = None
    basket_exit_streak_length: int | None = None
    pattern_symbol: str | None = None
    pattern_signal_kind: BasketSignalKind | None = None
    pattern_streak_length: int | None = None
    pattern_exit_signal_kind: BasketSignalKind | None = None
    pattern_exit_streak_length: int | None = None
    dca_symbol: str | None = None
    dca_frequency: ContributionFrequency | None = None
    dca_amount_mode: DCAAmountMode | None = None
    dca_amount_value: float | None = None
    dca_start_date: str | None = None
    politician_name: str | None = None
    politician_trade_action: str | None = None
    disclosure_delay_days: int | None = None
    politician_data_path: str | None = None
    news_symbol: str | None = None
    news_keyword: str | None = None
    news_lookback_days: int | None = None
    news_spike_threshold: float | None = None
    news_sentiment: NewsSentiment | None = None
    news_entry_delay_days: int | None = None

    def required_indicators(self) -> list[IndicatorSpec]:
        seen: dict[tuple[str, int | None], IndicatorSpec] = {}
        all_conditions = [
            *self.entry_conditions,
            *self.exit_conditions,
            *self.long_entry_conditions,
            *self.long_exit_conditions,
            *self.short_entry_conditions,
            *self.short_exit_conditions,
        ]
        for condition in all_conditions:
            seen[(condition.left.kind, condition.left.period)] = condition.left
            if isinstance(condition.right, IndicatorSpec):
                seen[(condition.right.kind, condition.right.period)] = condition.right
        return list(seen.values())


@dataclass(slots=True)
class Trade:
    side: PositionSide
    entry_date: str
    exit_date: str
    entry_price: float
    exit_price: float
    shares: float
    pnl: float
    return_pct: float
    bars_held: int
    exit_reason: ExitReason
    commissions_paid: float
    symbol: str | None = None


@dataclass(slots=True)
class BacktestResult:
    initial_cash: float
    final_equity: float
    total_return_pct: float
    cagr_pct: float
    max_drawdown_pct: float
    win_rate_pct: float
    sharpe_ratio: float
    total_commissions_paid: float
    trades: list[Trade]
    equity_curve: list[tuple[str, float]]
    drawdown_curve: list[tuple[str, float]]
    net_contributions: float | None = None
    benchmark_symbol: str | None = None
    risk_free_rate_pct: float | None = None
    benchmark_return_pct: float | None = None
    excess_return_pct: float | None = None
    beta: float | None = None
    capm_alpha_pct: float | None = None
    alpha_pct: float | None = None
    side: StrategySide = "long"
    position_sizing_mode: PositionSizingMode = "all_in"
    position_sizing_value: float | None = None
    benchmark_equity_curve: list[tuple[str, float]] = field(default_factory=list)
    signal_curve: list[tuple[str, float]] = field(default_factory=list)
    signal_label: str | None = None
    signal_entry_level: float | None = None
    signal_exit_level: float | None = None
    turnover_pct: float | None = None
    avg_gross_exposure_pct: float | None = None
    avg_net_exposure_pct: float | None = None
    signal_mean: float | None = None
    signal_stddev: float | None = None
    signal_last: float | None = None
    event_count: int | None = None
    event_source_label: str | None = None


@dataclass(slots=True)
class BacktestRunSummary:
    run_id: str
    created_at: str
    strategy_name: str | None
    strategy_text: str
    symbol: str | None
    benchmark_symbol: str | None
    side: StrategySide
    position_sizing_mode: PositionSizingMode
    position_sizing_value: float | None
    total_return_pct: float
    capm_alpha_pct: float | None
    final_equity: float
    date_start: str
    date_end: str
    portfolio_allocation_mode: PortfolioAllocationMode = "equal_weight"
    portfolio_weights_text: str | None = None
    rebalance_frequency: RebalanceFrequency = "none"
    ranking_cash_buffer_pct: float | None = None
    ranking_max_position_pct: float | None = None


@dataclass(slots=True)
class AssetBacktestSummary:
    symbol: str
    allocated_cash: float
    weight_pct: float
    total_return_pct: float
    final_equity: float
    trade_count: int
