from __future__ import annotations

import ast
from typing import Any

from nlpbacktest.models import Condition, IndicatorSpec, StrategySpec


def parse_strategy_python(source: str) -> StrategySpec:
    cleaned = source.strip()
    if not cleaned:
        raise ValueError("Python strategy is empty")
    try:
        tree = ast.parse(cleaned, mode="eval")
    except SyntaxError as exc:
        raise ValueError(f"Invalid Python strategy syntax: {exc.msg}") from exc
    _validate_strategy_ast(tree)
    try:
        result = eval(  # noqa: S307
            compile(tree, "<strategy>", "eval"),
            {"__builtins__": {}},
            {
                "StrategySpec": StrategySpec,
                "Condition": Condition,
                "IndicatorSpec": IndicatorSpec,
            },
        )
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"Python strategy could not be evaluated: {exc}") from exc
    if not isinstance(result, StrategySpec):
        raise ValueError("Python strategy must evaluate to a StrategySpec instance")
    return result


def strategy_to_python(strategy: StrategySpec) -> str:
    parts = [f"raw_text={strategy.raw_text!r}"]
    _append_if(parts, "strategy_type", strategy.strategy_type, "single_asset")
    _append_if(parts, "side", strategy.side, "long")
    if strategy.entry_conditions:
        parts.append(f"entry_conditions={_conditions_to_python(strategy.entry_conditions)}")
    if strategy.exit_conditions:
        parts.append(f"exit_conditions={_conditions_to_python(strategy.exit_conditions)}")
    if strategy.long_entry_conditions:
        parts.append(f"long_entry_conditions={_conditions_to_python(strategy.long_entry_conditions)}")
    if strategy.long_exit_conditions:
        parts.append(f"long_exit_conditions={_conditions_to_python(strategy.long_exit_conditions)}")
    if strategy.short_entry_conditions:
        parts.append(f"short_entry_conditions={_conditions_to_python(strategy.short_entry_conditions)}")
    if strategy.short_exit_conditions:
        parts.append(f"short_exit_conditions={_conditions_to_python(strategy.short_exit_conditions)}")
    _append_if(parts, "stop_loss_pct", strategy.stop_loss_pct, None)
    _append_if(parts, "take_profit_pct", strategy.take_profit_pct, None)
    _append_if(parts, "max_holding_days", strategy.max_holding_days, None)
    _append_if(parts, "hold_symbol", strategy.hold_symbol, None)
    _append_if(parts, "hold_universe", strategy.hold_universe, [])
    _append_if(parts, "pair_base_symbol", strategy.pair_base_symbol, None)
    _append_if(parts, "pair_quote_symbol", strategy.pair_quote_symbol, None)
    _append_if(parts, "pair_signal_kind", strategy.pair_signal_kind, None)
    _append_if(parts, "pair_zscore_period", strategy.pair_zscore_period, None)
    _append_if(parts, "pair_entry_zscore", strategy.pair_entry_zscore, None)
    _append_if(parts, "pair_exit_zscore", strategy.pair_exit_zscore, None)
    _append_if(parts, "pair_bollinger_stddev", strategy.pair_bollinger_stddev, None)
    _append_if(parts, "pair_hedge_ratio_period", strategy.pair_hedge_ratio_period, None)
    _append_if(parts, "rs_trade_symbol", strategy.rs_trade_symbol, None)
    _append_if(parts, "rs_reference_symbol", strategy.rs_reference_symbol, None)
    _append_if(parts, "rs_signal_kind", strategy.rs_signal_kind, None)
    _append_if(parts, "rs_period", strategy.rs_period, None)
    _append_if(parts, "rs_entry_threshold", strategy.rs_entry_threshold, None)
    _append_if(parts, "rs_exit_threshold", strategy.rs_exit_threshold, None)
    _append_if(parts, "ranking_universe", strategy.ranking_universe, [])
    _append_if(parts, "ranking_period", strategy.ranking_period, None)
    _append_if(parts, "ranking_top_n", strategy.ranking_top_n, None)
    _append_if(parts, "ranking_bottom_n", strategy.ranking_bottom_n, None)
    _append_if(parts, "ranking_rebalance_frequency", strategy.ranking_rebalance_frequency, None)
    _append_if(parts, "ranking_cash_buffer_pct", strategy.ranking_cash_buffer_pct, None)
    _append_if(parts, "ranking_max_position_pct", strategy.ranking_max_position_pct, None)
    _append_if(parts, "basket_alias", strategy.basket_alias, None)
    _append_if(parts, "basket_universe", strategy.basket_universe, [])
    _append_if(parts, "basket_signal_kind", strategy.basket_signal_kind, None)
    _append_if(parts, "basket_streak_length", strategy.basket_streak_length, None)
    _append_if(parts, "basket_exit_signal_kind", strategy.basket_exit_signal_kind, None)
    _append_if(parts, "basket_exit_streak_length", strategy.basket_exit_streak_length, None)
    _append_if(parts, "pattern_symbol", strategy.pattern_symbol, None)
    _append_if(parts, "pattern_signal_kind", strategy.pattern_signal_kind, None)
    _append_if(parts, "pattern_streak_length", strategy.pattern_streak_length, None)
    _append_if(parts, "pattern_exit_signal_kind", strategy.pattern_exit_signal_kind, None)
    _append_if(parts, "pattern_exit_streak_length", strategy.pattern_exit_streak_length, None)
    _append_if(parts, "dca_symbol", strategy.dca_symbol, None)
    _append_if(parts, "dca_frequency", strategy.dca_frequency, None)
    _append_if(parts, "dca_amount_mode", strategy.dca_amount_mode, None)
    _append_if(parts, "dca_amount_value", strategy.dca_amount_value, None)
    _append_if(parts, "dca_start_date", strategy.dca_start_date, None)
    _append_if(parts, "politician_name", strategy.politician_name, None)
    _append_if(parts, "politician_trade_action", strategy.politician_trade_action, None)
    _append_if(parts, "disclosure_delay_days", strategy.disclosure_delay_days, None)
    _append_if(parts, "politician_data_path", strategy.politician_data_path, None)
    _append_if(parts, "news_symbol", strategy.news_symbol, None)
    _append_if(parts, "news_keyword", strategy.news_keyword, None)
    _append_if(parts, "news_lookback_days", strategy.news_lookback_days, None)
    _append_if(parts, "news_spike_threshold", strategy.news_spike_threshold, None)
    _append_if(parts, "news_sentiment", strategy.news_sentiment, None)
    _append_if(parts, "news_entry_delay_days", strategy.news_entry_delay_days, None)
    return "StrategySpec(\n    " + ",\n    ".join(parts) + "\n)"


def strategy_from_intent(intent: dict[str, Any], *, raw_text: str = "") -> StrategySpec:
    if not isinstance(intent, dict):
        raise ValueError("Strategy intent must be an object")

    data: dict[str, Any] = {"raw_text": raw_text or str(intent.get("raw_text", "")).strip()}
    simple_fields = {
        "strategy_type",
        "side",
        "stop_loss_pct",
        "take_profit_pct",
        "max_holding_days",
        "hold_symbol",
        "hold_universe",
        "pair_base_symbol",
        "pair_quote_symbol",
        "pair_signal_kind",
        "pair_zscore_period",
        "pair_entry_zscore",
        "pair_exit_zscore",
        "pair_bollinger_stddev",
        "pair_hedge_ratio_period",
        "rs_trade_symbol",
        "rs_reference_symbol",
        "rs_signal_kind",
        "rs_period",
        "rs_entry_threshold",
        "rs_exit_threshold",
        "ranking_universe",
        "ranking_period",
        "ranking_top_n",
        "ranking_bottom_n",
        "ranking_rebalance_frequency",
        "ranking_cash_buffer_pct",
        "ranking_max_position_pct",
        "basket_alias",
        "basket_universe",
        "basket_signal_kind",
        "basket_streak_length",
        "basket_exit_signal_kind",
        "basket_exit_streak_length",
        "pattern_symbol",
        "pattern_signal_kind",
        "pattern_streak_length",
        "pattern_exit_signal_kind",
        "pattern_exit_streak_length",
        "dca_symbol",
        "dca_frequency",
        "dca_amount_mode",
        "dca_amount_value",
        "dca_start_date",
        "politician_name",
        "politician_trade_action",
        "disclosure_delay_days",
        "politician_data_path",
        "news_symbol",
        "news_keyword",
        "news_lookback_days",
        "news_spike_threshold",
        "news_sentiment",
        "news_entry_delay_days",
    }
    for key in simple_fields:
        if key in intent and intent[key] is not None:
            data[key] = intent[key]

    condition_fields = {
        "entry_conditions",
        "exit_conditions",
        "long_entry_conditions",
        "long_exit_conditions",
        "short_entry_conditions",
        "short_exit_conditions",
    }
    for key in condition_fields:
        if key in intent and intent[key] is not None:
            if not isinstance(intent[key], list):
                raise ValueError(f"{key} must be a list")
            data[key] = [_condition_from_intent(item) for item in intent[key]]

    strategy = StrategySpec(**data)
    if not strategy.raw_text:
        strategy.raw_text = raw_text or strategy_to_python(strategy)
    return strategy


def _append_if(parts: list[str], name: str, value: object, default: object) -> None:
    if value == default:
        return
    parts.append(f"{name}={_python_literal(value)}")


def _conditions_to_python(conditions: list[Condition]) -> str:
    return "[" + ", ".join(_condition_to_python(condition) for condition in conditions) + "]"


def _condition_to_python(condition: Condition) -> str:
    right = _indicator_to_python(condition.right) if isinstance(condition.right, IndicatorSpec) else repr(condition.right)
    return (
        "Condition("
        f"left={_indicator_to_python(condition.left)}, "
        f"comparator={condition.comparator!r}, "
        f"right={right}"
        ")"
    )


def _indicator_to_python(indicator: IndicatorSpec) -> str:
    parts = [f"kind={indicator.kind!r}"]
    if indicator.period is not None:
        parts.append(f"period={indicator.period}")
    return "IndicatorSpec(" + ", ".join(parts) + ")"


def _python_literal(value: object) -> str:
    if isinstance(value, list):
        return "[" + ", ".join(_python_literal(item) for item in value) + "]"
    if isinstance(value, tuple):
        inner = ", ".join(_python_literal(item) for item in value)
        return f"({inner}{',' if len(value) == 1 else ''})"
    return repr(value)


def _condition_from_intent(payload: Any) -> Condition:
    if not isinstance(payload, dict):
        raise ValueError("Condition intent must be an object")
    left = _indicator_from_intent(payload.get("left"))
    comparator = payload.get("comparator")
    if not isinstance(comparator, str):
        raise ValueError("Condition comparator must be a string")
    right_payload = payload.get("right")
    if isinstance(right_payload, dict):
        right: IndicatorSpec | float = _indicator_from_intent(right_payload)
    else:
        if not isinstance(right_payload, (int, float)):
            raise ValueError("Condition right side must be a number or indicator object")
        right = float(right_payload)
    return Condition(left=left, comparator=comparator, right=right)


def _indicator_from_intent(payload: Any) -> IndicatorSpec:
    if not isinstance(payload, dict):
        raise ValueError("Indicator intent must be an object")
    kind = payload.get("kind")
    if not isinstance(kind, str):
        raise ValueError("Indicator kind must be a string")
    period = payload.get("period")
    if period is not None and not isinstance(period, int):
        raise ValueError("Indicator period must be an integer")
    return IndicatorSpec(kind=kind, period=period)


def _validate_strategy_ast(tree: ast.AST) -> None:
    allowed = (
        ast.Expression,
        ast.Call,
        ast.Name,
        ast.Load,
        ast.Constant,
        ast.List,
        ast.Tuple,
        ast.Dict,
        ast.keyword,
        ast.UnaryOp,
        ast.USub,
    )
    allowed_names = {"StrategySpec", "Condition", "IndicatorSpec"}
    for node in ast.walk(tree):
        if not isinstance(node, allowed):
            raise ValueError(f"Unsupported Python strategy node: {type(node).__name__}")
        if isinstance(node, ast.Name) and node.id not in allowed_names:
            raise ValueError(f"Unsupported Python strategy name: {node.id}")
