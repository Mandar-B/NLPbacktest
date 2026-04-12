from __future__ import annotations

import re
from typing import Iterable

from nlpbacktest.models import Condition, IndicatorSpec, StrategySpec
from nlpbacktest.universes import resolve_universe_alias


def parse_strategy_dsl(text: str) -> StrategySpec:
    fields = _parse_fields(text)
    strategy_type = _required(fields, "TYPE").lower()

    if strategy_type == "single_asset":
        return _build_single_asset_strategy(fields, raw_text=text)
    if strategy_type == "buy_and_hold":
        return _build_buy_and_hold_strategy(fields, raw_text=text)
    if strategy_type == "pairs":
        return _build_pairs_strategy(fields, raw_text=text)
    if strategy_type == "relative_strength":
        return _build_relative_strength_strategy(fields, raw_text=text)
    if strategy_type == "leader_laggard":
        return _build_leader_laggard_strategy(fields, raw_text=text)
    if strategy_type == "ranking":
        return _build_ranking_strategy(fields, raw_text=text)
    if strategy_type == "dca":
        return _build_dca_strategy(fields, raw_text=text)
    if strategy_type == "basket_pattern":
        return _build_basket_strategy(fields, raw_text=text)
    if strategy_type == "single_asset_pattern":
        return _build_single_asset_pattern_strategy(fields, raw_text=text)
    if strategy_type == "politician_copy":
        return _build_politician_copy_strategy(fields, raw_text=text)
    if strategy_type == "news_keyword":
        return _build_news_keyword_strategy(fields, raw_text=text)
    raise ValueError(f"Unsupported DSL TYPE: {strategy_type}")


def strategy_to_dsl(strategy: StrategySpec) -> str:
    lines = [f"TYPE: {strategy.strategy_type}"]

    if strategy.strategy_type == "single_asset":
        lines.append(f"SIDE: {strategy.side}")
        if strategy.side == "both":
            lines.append(f"LONG_ENTRY: {_conditions_to_dsl(strategy.long_entry_conditions, 'AND')}")
            lines.append(f"LONG_EXIT: {_conditions_to_dsl(strategy.long_exit_conditions, 'OR')}")
            lines.append(f"SHORT_ENTRY: {_conditions_to_dsl(strategy.short_entry_conditions, 'AND')}")
            lines.append(f"SHORT_EXIT: {_conditions_to_dsl(strategy.short_exit_conditions, 'OR')}")
        else:
            lines.append(f"ENTRY: {_conditions_to_dsl(strategy.entry_conditions, 'AND')}")
            lines.append(f"EXIT: {_conditions_to_dsl(strategy.exit_conditions, 'OR')}")
    elif strategy.strategy_type == "buy_and_hold":
        lines.extend(
            [
                f"SIDE: {strategy.side}",
                *( [f"SYMBOL: {strategy.hold_symbol}"] if strategy.hold_symbol else [] ),
                *( [f"UNIVERSE: {','.join(strategy.hold_universe)}"] if strategy.hold_universe and len(strategy.hold_universe) > 1 else [] ),
            ]
        )
    elif strategy.strategy_type == "pairs":
        lines.extend(
            [
                f"SIDE: {strategy.side}",
                f"BASE: {strategy.pair_base_symbol}",
                f"QUOTE: {strategy.pair_quote_symbol}",
                f"SIGNAL: {strategy.pair_signal_kind}",
                f"PERIOD: {strategy.pair_zscore_period}",
                f"ENTRY_THRESHOLD: {strategy.pair_entry_zscore}",
                f"EXIT_THRESHOLD: {strategy.pair_exit_zscore}",
            ]
        )
        if strategy.pair_bollinger_stddev is not None:
            lines.append(f"BOLLINGER_STDDEV: {strategy.pair_bollinger_stddev}")
        if strategy.pair_hedge_ratio_period is not None:
            lines.append(f"HEDGE_RATIO_PERIOD: {strategy.pair_hedge_ratio_period}")
    elif strategy.strategy_type == "relative_strength":
        lines.extend(
            [
                f"SIDE: {strategy.side}",
                f"TRADE_SYMBOL: {strategy.rs_trade_symbol}",
                f"REFERENCE_SYMBOL: {strategy.rs_reference_symbol}",
                f"PERIOD: {strategy.rs_period}",
                f"ENTRY_THRESHOLD: {strategy.rs_entry_threshold}",
                f"EXIT_THRESHOLD: {strategy.rs_exit_threshold}",
            ]
        )
    elif strategy.strategy_type == "leader_laggard":
        lines.extend(
            [
                f"SIDE: {strategy.side}",
                f"TRADE_SYMBOL: {strategy.rs_trade_symbol}",
                f"REFERENCE_SYMBOL: {strategy.rs_reference_symbol}",
                f"PERIOD: {strategy.rs_period}",
                f"ENTRY_THRESHOLD: {strategy.rs_entry_threshold}",
                f"EXIT_THRESHOLD: {strategy.rs_exit_threshold}",
            ]
        )
    elif strategy.strategy_type == "ranking":
        lines.extend(
            [
                f"UNIVERSE: {','.join(strategy.ranking_universe)}",
                f"PERIOD: {strategy.ranking_period}",
                f"TOP_N: {strategy.ranking_top_n}",
                f"REBALANCE: {strategy.ranking_rebalance_frequency}",
            ]
        )
        if strategy.ranking_bottom_n:
            lines.append(f"BOTTOM_N: {strategy.ranking_bottom_n}")
        if strategy.ranking_cash_buffer_pct is not None:
            lines.append(f"CASH_BUFFER_PCT: {strategy.ranking_cash_buffer_pct}")
        if strategy.ranking_max_position_pct is not None:
            lines.append(f"MAX_POSITION_PCT: {strategy.ranking_max_position_pct}")
    elif strategy.strategy_type == "dca":
        lines.extend(
            [
                f"SYMBOL: {strategy.dca_symbol}",
                f"FREQUENCY: {strategy.dca_frequency}",
                f"AMOUNT_MODE: {strategy.dca_amount_mode}",
                f"AMOUNT: {strategy.dca_amount_value}",
            ]
        )
        if strategy.dca_start_date:
            lines.append(f"START_DATE: {strategy.dca_start_date}")
    elif strategy.strategy_type == "basket_pattern":
        lines.extend(
            [
                f"ALIAS: {strategy.basket_alias}",
                f"SIGNAL: {strategy.basket_signal_kind}",
                f"STREAK: {strategy.basket_streak_length}",
            ]
        )
        if strategy.basket_exit_signal_kind is not None:
            lines.append(f"EXIT_SIGNAL: {strategy.basket_exit_signal_kind}")
        if strategy.basket_exit_streak_length is not None:
            lines.append(f"EXIT_STREAK: {strategy.basket_exit_streak_length}")
    elif strategy.strategy_type == "single_asset_pattern":
        lines.extend(
            [
                f"SYMBOL: {strategy.pattern_symbol}",
                f"SIGNAL: {strategy.pattern_signal_kind}",
                f"STREAK: {strategy.pattern_streak_length}",
            ]
        )
        if strategy.pattern_exit_signal_kind is not None:
            lines.append(f"EXIT_SIGNAL: {strategy.pattern_exit_signal_kind}")
        if strategy.pattern_exit_streak_length is not None:
            lines.append(f"EXIT_STREAK: {strategy.pattern_exit_streak_length}")
    elif strategy.strategy_type == "politician_copy":
        lines.extend(
            [
                f"POLITICIAN: {strategy.politician_name}",
                f"ACTION: {strategy.politician_trade_action or 'buy'}",
                f"DISCLOSURE_DELAY_DAYS: {strategy.disclosure_delay_days or 1}",
                f"HOLD_DAYS: {strategy.max_holding_days or 30}",
            ]
        )
    elif strategy.strategy_type == "news_keyword":
        lines.extend(
            [
                f"SYMBOL: {strategy.news_symbol}",
                f"KEYWORD: {strategy.news_keyword}",
                f"LOOKBACK_DAYS: {strategy.news_lookback_days or 30}",
                f"SPIKE_THRESHOLD: {strategy.news_spike_threshold or 2}",
                f"SENTIMENT: {strategy.news_sentiment or 'any'}",
                f"ENTRY_DELAY_DAYS: {strategy.news_entry_delay_days or 1}",
                f"HOLD_DAYS: {strategy.max_holding_days or 10}",
            ]
        )

    if strategy.stop_loss_pct is not None:
        lines.append(f"STOP_LOSS_PCT: {strategy.stop_loss_pct}")
    if strategy.take_profit_pct is not None:
        lines.append(f"TAKE_PROFIT_PCT: {strategy.take_profit_pct}")
    if strategy.max_holding_days is not None and strategy.strategy_type not in {"politician_copy", "news_keyword"}:
        lines.append(f"MAX_HOLDING_DAYS: {strategy.max_holding_days}")
    return "\n".join(lines)


def strategy_to_canonical(strategy: StrategySpec) -> str:
    if strategy.strategy_type == "single_asset":
        if strategy.side == "both":
            text = (
                f"Buy when {_conditions_to_text(strategy.long_entry_conditions, 'and')}. "
                f"Sell when {_conditions_to_text(strategy.long_exit_conditions, 'or')}. "
                f"Short when {_conditions_to_text(strategy.short_entry_conditions, 'and')}. "
                f"Cover when {_conditions_to_text(strategy.short_exit_conditions, 'or')}."
            )
        elif strategy.side == "short":
            text = (
                f"Short when {_conditions_to_text(strategy.entry_conditions, 'and')}. "
                f"Cover when {_conditions_to_text(strategy.exit_conditions, 'or')}."
            )
        else:
            text = (
                f"Buy when {_conditions_to_text(strategy.entry_conditions, 'and')}. "
                f"Sell when {_conditions_to_text(strategy.exit_conditions, 'or')}."
            )
        return _append_directives(text, strategy)

    if strategy.strategy_type == "buy_and_hold":
        action = "Buy" if strategy.side == "long" else "Short"
        target = ", ".join(strategy.hold_universe) if strategy.hold_universe and len(strategy.hold_universe) > 1 else strategy.hold_symbol
        return f"{action} {target} and hold."

    if strategy.strategy_type == "pairs":
        side_text = (
            f"Long {strategy.pair_base_symbol} and short {strategy.pair_quote_symbol}"
            if strategy.side == "long"
            else f"Short {strategy.pair_base_symbol} and long {strategy.pair_quote_symbol}"
        )
        if strategy.pair_signal_kind == "ratio_bollinger":
            entry_band = "lower" if strategy.side == "long" else "upper"
            exit_move = "above" if strategy.side == "long" else "below"
            text = (
                f"{side_text} when the {strategy.pair_zscore_period} day ratio of {strategy.pair_base_symbol} and {strategy.pair_quote_symbol} "
                f"is {('below' if strategy.side == 'long' else 'above')} the {entry_band} Bollinger band. "
                f"Exit when it crosses {exit_move} the middle band."
            )
        elif strategy.pair_signal_kind == "spread_bollinger":
            entry_band = "lower" if strategy.side == "long" else "upper"
            exit_move = "above" if strategy.side == "long" else "below"
            text = (
                f"{side_text} when the {strategy.pair_zscore_period} day spread of {strategy.pair_base_symbol} and {strategy.pair_quote_symbol} "
                f"is {('below' if strategy.side == 'long' else 'above')} the {entry_band} Bollinger band. "
                f"Exit when it crosses {exit_move} the middle band."
            )
        else:
            signal_name = strategy.pair_signal_kind.replace("_", " ")
            comparison = "below" if strategy.side == "long" else "above"
            exit_comparison = "above" if strategy.side == "long" else "below"
            threshold_suffix = "%" if "momentum" in strategy.pair_signal_kind else ""
            text = (
                f"{side_text} when the {strategy.pair_zscore_period} day {signal_name} of {strategy.pair_base_symbol} and {strategy.pair_quote_symbol} "
                f"is {comparison} {strategy.pair_entry_zscore}{threshold_suffix}. "
                f"Exit when it is {exit_comparison} {strategy.pair_exit_zscore}{threshold_suffix}."
            )
        return _append_directives(text, strategy)

    if strategy.strategy_type == "relative_strength":
        action = "Buy" if strategy.side == "long" else "Short"
        exit_action = "Sell" if strategy.side == "long" else "Cover"
        entry_comp = "above" if strategy.side == "long" else "below"
        exit_comp = "below" if strategy.side == "long" else "above"
        text = (
            f"{action} {strategy.rs_trade_symbol} when the {strategy.rs_period} day relative strength of "
            f"{strategy.rs_trade_symbol} versus {strategy.rs_reference_symbol} is {entry_comp} {strategy.rs_entry_threshold}%. "
            f"{exit_action} when it is {exit_comp} {strategy.rs_exit_threshold}%."
        )
        return _append_directives(text, strategy)

    if strategy.strategy_type == "leader_laggard":
        action = "Buy" if strategy.side == "long" else "Short"
        exit_action = "Sell" if strategy.side == "long" else "Cover"
        comparator = "by" if strategy.side == "long" else "by less than"
        exit_phrase = "falls below" if strategy.side == "long" else "rises above"
        text = (
            f"{action} {strategy.rs_trade_symbol} when {strategy.rs_reference_symbol} leads {strategy.rs_trade_symbol} "
            f"over {strategy.rs_period} days {comparator} {strategy.rs_entry_threshold}%. "
            f"{exit_action} when it {exit_phrase} {strategy.rs_exit_threshold}%."
        )
        return _append_directives(text, strategy)

    if strategy.strategy_type == "ranking":
        if strategy.ranking_bottom_n:
            text = (
                f"Buy top {strategy.ranking_top_n} and short bottom {strategy.ranking_bottom_n} of "
                f"{','.join(strategy.ranking_universe)} each {_ranking_freq_to_text(strategy.ranking_rebalance_frequency)} "
                f"based on {strategy.ranking_period} day momentum."
            )
        else:
            text = (
                f"Buy top {strategy.ranking_top_n} strongest of {','.join(strategy.ranking_universe)} each "
                f"{_ranking_freq_to_text(strategy.ranking_rebalance_frequency)} based on {strategy.ranking_period} day momentum."
            )
        return _append_directives(text, strategy)

    if strategy.strategy_type == "dca":
        amount_text = (
            f"Buy {strategy.dca_amount_value:g} share{'s' if strategy.dca_amount_value != 1 else ''} of {strategy.dca_symbol}"
            if strategy.dca_amount_mode == "shares"
            else f"Invest ${strategy.dca_amount_value:g} into {strategy.dca_symbol}"
        )
        text = f"{amount_text} every {_dca_freq_to_text(strategy.dca_frequency)}"
        if strategy.dca_start_date:
            text += f" starting in {strategy.dca_start_date}"
        return f"{text} and hold."

    if strategy.strategy_type == "basket_pattern":
        signal_name = _pattern_signal_to_text(strategy.basket_signal_kind)
        text = f"Buy {strategy.basket_alias} every time it {signal_name} {strategy.basket_streak_length} days in a row."
        if strategy.basket_exit_signal_kind and strategy.basket_exit_streak_length:
            exit_name = _pattern_signal_to_text(strategy.basket_exit_signal_kind)
            text += f" Sell when any asset {exit_name} {strategy.basket_exit_streak_length} days in a row."
        return _append_directives(text, strategy)

    if strategy.strategy_type == "single_asset_pattern":
        signal_name = _pattern_signal_to_text(strategy.pattern_signal_kind)
        text = f"Buy {strategy.pattern_symbol} when it {signal_name} {strategy.pattern_streak_length} days in a row."
        if strategy.pattern_exit_signal_kind and strategy.pattern_exit_streak_length:
            exit_name = _pattern_signal_to_text(strategy.pattern_exit_signal_kind)
            text += f" Sell when it {exit_name} {strategy.pattern_exit_streak_length} days in a row."
        return _append_directives(text, strategy)

    if strategy.strategy_type == "politician_copy":
        return (
            f"Copy {strategy.politician_name} {strategy.politician_trade_action or 'buy'}s "
            f"{strategy.disclosure_delay_days or 1} trading day{'s' if (strategy.disclosure_delay_days or 1) != 1 else ''} "
            f"after disclosure and hold for {strategy.max_holding_days or 30} days."
        )

    if strategy.strategy_type == "news_keyword":
        sentiment_prefix = "" if (strategy.news_sentiment or "any") == "any" else f"{strategy.news_sentiment} "
        return (
            f"Buy {strategy.news_symbol} when {sentiment_prefix}news mentions of {strategy.news_keyword} are above "
            f"{strategy.news_spike_threshold or 2}x their {strategy.news_lookback_days or 30} day average. "
            f"Sell after {strategy.max_holding_days or 10} days."
        )

    raise ValueError(f"Unsupported strategy type for canonical output: {strategy.strategy_type}")


def _parse_fields(text: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    for raw_line in text.strip().splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if ":" not in line:
            raise ValueError(f"Invalid DSL line: {line}")
        key, value = line.split(":", 1)
        normalized_key = key.strip().upper().replace(" ", "_")
        fields[normalized_key] = value.strip()
    if not fields:
        raise ValueError("DSL strategy is empty")
    return fields


def _build_single_asset_strategy(fields: dict[str, str], *, raw_text: str) -> StrategySpec:
    side = fields.get("SIDE", "long").lower()
    stop_loss_pct = _optional_float(fields, "STOP_LOSS_PCT")
    take_profit_pct = _optional_float(fields, "TAKE_PROFIT_PCT")
    max_holding_days = _optional_int(fields, "MAX_HOLDING_DAYS")
    if side == "both":
        long_entry = _parse_condition_list(_required(fields, "LONG_ENTRY"), "AND")
        long_exit = _parse_condition_list(_required(fields, "LONG_EXIT"), "OR")
        short_entry = _parse_condition_list(_required(fields, "SHORT_ENTRY"), "AND")
        short_exit = _parse_condition_list(_required(fields, "SHORT_EXIT"), "OR")
        return StrategySpec(
            raw_text=raw_text,
            strategy_type="single_asset",
            side="both",
            long_entry_conditions=long_entry,
            long_exit_conditions=long_exit,
            short_entry_conditions=short_entry,
            short_exit_conditions=short_exit,
            stop_loss_pct=stop_loss_pct,
            take_profit_pct=take_profit_pct,
            max_holding_days=max_holding_days,
        )
    entry = _parse_condition_list(_required(fields, "ENTRY"), "AND")
    exit_conditions = _parse_condition_list(_required(fields, "EXIT"), "OR")
    return StrategySpec(
        raw_text=raw_text,
        strategy_type="single_asset",
        side="short" if side == "short" else "long",
        entry_conditions=entry,
        exit_conditions=exit_conditions,
        stop_loss_pct=stop_loss_pct,
        take_profit_pct=take_profit_pct,
        max_holding_days=max_holding_days,
    )


def _build_pairs_strategy(fields: dict[str, str], *, raw_text: str) -> StrategySpec:
    return StrategySpec(
        raw_text=raw_text,
        strategy_type="pairs",
        side="short" if fields.get("SIDE", "long").lower() == "short" else "long",
        pair_base_symbol=_required(fields, "BASE").upper(),
        pair_quote_symbol=_required(fields, "QUOTE").upper(),
        pair_signal_kind=_required(fields, "SIGNAL").lower(),  # type: ignore[arg-type]
        pair_zscore_period=_required_int(fields, "PERIOD"),
        pair_entry_zscore=_required_float(fields, "ENTRY_THRESHOLD"),
        pair_exit_zscore=_required_float(fields, "EXIT_THRESHOLD"),
        pair_bollinger_stddev=_optional_float(fields, "BOLLINGER_STDDEV"),
        pair_hedge_ratio_period=_optional_int(fields, "HEDGE_RATIO_PERIOD"),
        stop_loss_pct=_optional_float(fields, "STOP_LOSS_PCT"),
        take_profit_pct=_optional_float(fields, "TAKE_PROFIT_PCT"),
        max_holding_days=_optional_int(fields, "MAX_HOLDING_DAYS"),
    )


def _build_buy_and_hold_strategy(fields: dict[str, str], *, raw_text: str) -> StrategySpec:
    universe_text = fields.get("UNIVERSE")
    hold_universe = [item.strip().upper() for item in universe_text.split(",") if item.strip()] if universe_text else []
    hold_symbol = fields.get("SYMBOL")
    if hold_symbol and not hold_universe:
        hold_universe = [hold_symbol.upper()]
    if not hold_universe:
        raise ValueError("DSL is missing required field: SYMBOL or UNIVERSE")
    return StrategySpec(
        raw_text=raw_text,
        strategy_type="buy_and_hold",
        side="short" if fields.get("SIDE", "long").lower() == "short" else "long",
        hold_symbol=hold_universe[0] if len(hold_universe) == 1 else None,
        hold_universe=hold_universe,
    )


def _build_relative_strength_strategy(fields: dict[str, str], *, raw_text: str) -> StrategySpec:
    return StrategySpec(
        raw_text=raw_text,
        strategy_type="relative_strength",
        side="short" if fields.get("SIDE", "long").lower() == "short" else "long",
        rs_trade_symbol=_required(fields, "TRADE_SYMBOL").upper(),
        rs_reference_symbol=_required(fields, "REFERENCE_SYMBOL").upper(),
        rs_signal_kind="relative_strength",
        rs_period=_required_int(fields, "PERIOD"),
        rs_entry_threshold=_required_float(fields, "ENTRY_THRESHOLD"),
        rs_exit_threshold=_required_float(fields, "EXIT_THRESHOLD"),
        stop_loss_pct=_optional_float(fields, "STOP_LOSS_PCT"),
        take_profit_pct=_optional_float(fields, "TAKE_PROFIT_PCT"),
        max_holding_days=_optional_int(fields, "MAX_HOLDING_DAYS"),
    )


def _build_leader_laggard_strategy(fields: dict[str, str], *, raw_text: str) -> StrategySpec:
    return StrategySpec(
        raw_text=raw_text,
        strategy_type="leader_laggard",
        side="short" if fields.get("SIDE", "long").lower() == "short" else "long",
        rs_trade_symbol=_required(fields, "TRADE_SYMBOL").upper(),
        rs_reference_symbol=_required(fields, "REFERENCE_SYMBOL").upper(),
        rs_signal_kind="relative_strength",
        rs_period=_required_int(fields, "PERIOD"),
        rs_entry_threshold=_required_float(fields, "ENTRY_THRESHOLD"),
        rs_exit_threshold=_required_float(fields, "EXIT_THRESHOLD"),
        stop_loss_pct=_optional_float(fields, "STOP_LOSS_PCT"),
        take_profit_pct=_optional_float(fields, "TAKE_PROFIT_PCT"),
        max_holding_days=_optional_int(fields, "MAX_HOLDING_DAYS"),
    )


def _build_ranking_strategy(fields: dict[str, str], *, raw_text: str) -> StrategySpec:
    universe = [item.strip().upper() for item in _required(fields, "UNIVERSE").split(",") if item.strip()]
    return StrategySpec(
        raw_text=raw_text,
        strategy_type="ranking",
        side="both" if "BOTTOM_N" in fields else "long",
        ranking_universe=universe,
        ranking_period=_required_int(fields, "PERIOD"),
        ranking_top_n=_required_int(fields, "TOP_N"),
        ranking_bottom_n=_optional_int(fields, "BOTTOM_N") or 0,
        ranking_rebalance_frequency=_required(fields, "REBALANCE").lower(),  # type: ignore[arg-type]
        ranking_cash_buffer_pct=_optional_float(fields, "CASH_BUFFER_PCT"),
        ranking_max_position_pct=_optional_float(fields, "MAX_POSITION_PCT"),
    )


def _build_dca_strategy(fields: dict[str, str], *, raw_text: str) -> StrategySpec:
    return StrategySpec(
        raw_text=raw_text,
        strategy_type="dca",
        dca_symbol=_required(fields, "SYMBOL").upper(),
        dca_frequency=_required(fields, "FREQUENCY").lower(),  # type: ignore[arg-type]
        dca_amount_mode=_required(fields, "AMOUNT_MODE").lower(),  # type: ignore[arg-type]
        dca_amount_value=_required_float(fields, "AMOUNT"),
        dca_start_date=fields.get("START_DATE"),
    )


def _build_basket_strategy(fields: dict[str, str], *, raw_text: str) -> StrategySpec:
    alias, universe, _ = resolve_universe_alias(_required(fields, "ALIAS"))
    return StrategySpec(
        raw_text=raw_text,
        strategy_type="basket_pattern",
        basket_alias=alias,
        basket_universe=universe,
        basket_signal_kind=_required(fields, "SIGNAL").lower(),  # type: ignore[arg-type]
        basket_streak_length=_required_int(fields, "STREAK"),
        basket_exit_signal_kind=fields.get("EXIT_SIGNAL", "").lower() or None,  # type: ignore[arg-type]
        basket_exit_streak_length=_optional_int(fields, "EXIT_STREAK"),
    )


def _build_single_asset_pattern_strategy(fields: dict[str, str], *, raw_text: str) -> StrategySpec:
    return StrategySpec(
        raw_text=raw_text,
        strategy_type="single_asset_pattern",
        pattern_symbol=_required(fields, "SYMBOL").upper(),
        pattern_signal_kind=_required(fields, "SIGNAL").lower(),  # type: ignore[arg-type]
        pattern_streak_length=_required_int(fields, "STREAK"),
        pattern_exit_signal_kind=fields.get("EXIT_SIGNAL", "").lower() or None,  # type: ignore[arg-type]
        pattern_exit_streak_length=_optional_int(fields, "EXIT_STREAK"),
        stop_loss_pct=_optional_float(fields, "STOP_LOSS_PCT"),
        take_profit_pct=_optional_float(fields, "TAKE_PROFIT_PCT"),
        max_holding_days=_optional_int(fields, "MAX_HOLDING_DAYS"),
    )


def _build_politician_copy_strategy(fields: dict[str, str], *, raw_text: str) -> StrategySpec:
    return StrategySpec(
        raw_text=raw_text,
        strategy_type="politician_copy",
        side="long",
        politician_name=_required(fields, "POLITICIAN"),
        politician_trade_action=_required(fields, "ACTION").lower(),
        disclosure_delay_days=_required_int(fields, "DISCLOSURE_DELAY_DAYS"),
        max_holding_days=_required_int(fields, "HOLD_DAYS"),
    )


def _build_news_keyword_strategy(fields: dict[str, str], *, raw_text: str) -> StrategySpec:
    return StrategySpec(
        raw_text=raw_text,
        strategy_type="news_keyword",
        side="long",
        news_symbol=_required(fields, "SYMBOL").upper(),
        news_keyword=_required(fields, "KEYWORD"),
        news_lookback_days=_required_int(fields, "LOOKBACK_DAYS"),
        news_spike_threshold=_required_float(fields, "SPIKE_THRESHOLD"),
        news_sentiment=fields.get("SENTIMENT", "any").lower(),  # type: ignore[arg-type]
        news_entry_delay_days=_required_int(fields, "ENTRY_DELAY_DAYS"),
        max_holding_days=_required_int(fields, "HOLD_DAYS"),
    )


def _parse_condition_list(text: str, separator: str) -> list[Condition]:
    fragments = [item.strip() for item in re.split(rf"\s+{separator}\s+", text, flags=re.IGNORECASE) if item.strip()]
    return [_parse_condition(item) for item in fragments]


def _parse_condition(text: str) -> Condition:
    for comparator in ("crosses_above", "crosses_below", "above", "below"):
        needle = f" {comparator} "
        if needle in text:
            left_text, right_text = text.split(needle, 1)
            return Condition(
                left=_parse_operand(left_text.strip()),
                comparator=comparator,  # type: ignore[arg-type]
                right=_parse_operand_or_number(right_text.strip()),
            )
    raise ValueError(f"Unsupported DSL condition: {text}")


def _parse_operand_or_number(text: str) -> IndicatorSpec | float:
    try:
        return float(text)
    except ValueError:
        return _parse_operand(text)


def _parse_operand(text: str) -> IndicatorSpec:
    upper = text.strip().upper()
    if upper == "CLOSE":
        return IndicatorSpec(kind="close")
    if upper == "RSI":
        return IndicatorSpec(kind="rsi", period=14)
    if upper.startswith("SMA(") and upper.endswith(")"):
        return IndicatorSpec(kind="sma", period=int(upper[4:-1]))
    if upper.startswith("EMA(") and upper.endswith(")"):
        return IndicatorSpec(kind="ema", period=int(upper[4:-1]))
    if upper.startswith("RSI(") and upper.endswith(")"):
        return IndicatorSpec(kind="rsi", period=int(upper[4:-1]))
    raise ValueError(f"Unsupported DSL operand: {text}")


def _conditions_to_dsl(conditions: Iterable[Condition], separator: str) -> str:
    return f" {separator} ".join(_condition_to_dsl(item) for item in conditions)


def _condition_to_dsl(condition: Condition) -> str:
    right_text = _operand_to_dsl(condition.right) if isinstance(condition.right, IndicatorSpec) else _format_number(condition.right)
    return f"{_operand_to_dsl(condition.left)} {condition.comparator} {right_text}"


def _conditions_to_text(conditions: Iterable[Condition], separator: str) -> str:
    return f" {separator} ".join(_condition_to_text(item) for item in conditions)


def _condition_to_text(condition: Condition) -> str:
    comparator_map = {
        "crosses_above": "crosses above",
        "crosses_below": "crosses below",
        "above": "is above",
        "below": "is below",
    }
    right_text = _operand_to_text(condition.right) if isinstance(condition.right, IndicatorSpec) else _format_number(condition.right)
    return f"{_operand_to_text(condition.left)} {comparator_map[condition.comparator]} {right_text}"


def _operand_to_dsl(operand: IndicatorSpec) -> str:
    if operand.kind == "close":
        return "CLOSE"
    if operand.kind == "rsi" and operand.period == 14:
        return "RSI(14)"
    return f"{operand.kind.upper()}({operand.period})"


def _operand_to_text(operand: IndicatorSpec) -> str:
    if operand.kind == "close":
        return "close"
    if operand.kind == "rsi" and operand.period == 14:
        return "RSI"
    return f"{operand.period} day {operand.kind.upper()}"


def _append_directives(text: str, strategy: StrategySpec) -> str:
    directives: list[str] = []
    if strategy.stop_loss_pct is not None:
        directives.append(f"stop loss at {_format_number(strategy.stop_loss_pct)}%")
    if strategy.take_profit_pct is not None:
        directives.append(f"take profit at {_format_number(strategy.take_profit_pct)}%")
    if strategy.max_holding_days is not None:
        directives.append(f"hold for {strategy.max_holding_days} days")
    if not directives:
        return text
    return text.rstrip(".") + " and " + " and ".join(directives) + "."


def _pattern_signal_to_text(signal_kind: str | None) -> str:
    mapping = {
        "green_day_streak": "is in the green",
        "red_day_streak": "is in the red",
        "open_green_streak": "opens in the green",
        "open_red_streak": "opens in the red",
    }
    return mapping.get(signal_kind or "", signal_kind or "matches pattern")


def _ranking_freq_to_text(frequency: str | None) -> str:
    return "month" if frequency == "monthly" else "week"


def _dca_freq_to_text(frequency: str | None) -> str:
    if frequency == "daily":
        return "day"
    if frequency == "weekly":
        return "week"
    return "month"


def _required(fields: dict[str, str], key: str) -> str:
    value = fields.get(key)
    if not value:
        raise ValueError(f"DSL is missing required field: {key}")
    return value


def _required_int(fields: dict[str, str], key: str) -> int:
    return int(_required(fields, key))


def _required_float(fields: dict[str, str], key: str) -> float:
    return float(_required(fields, key))


def _optional_int(fields: dict[str, str], key: str) -> int | None:
    value = fields.get(key)
    return int(value) if value not in {None, ""} else None


def _optional_float(fields: dict[str, str], key: str) -> float | None:
    value = fields.get(key)
    return float(value) if value not in {None, ""} else None


def _format_number(value: float) -> str:
    if float(value).is_integer():
        return str(int(value))
    return f"{value:g}"
