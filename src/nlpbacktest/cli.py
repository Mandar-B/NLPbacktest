from __future__ import annotations

import argparse
import sys

from nlpbacktest.basket import run_basket_backtest
from nlpbacktest.data import resolve_price_data
from nlpbacktest.dsl import parse_strategy_dsl
from nlpbacktest.engine import run_backtest, run_dca_backtest
from nlpbacktest.llm import translate_strategy
from nlpbacktest.news import fetch_keyword_news_series, preferred_news_provider, run_news_backtest
from nlpbacktest.pairs import align_pair_rows, run_pairs_backtest
from nlpbacktest.parser import parse_strategy
from nlpbacktest.politician import load_politician_events, resolve_politician_data_path, run_politician_backtest
from nlpbacktest.portfolio import build_target_weights, portfolio_dataset_rows, run_portfolio_backtest
from nlpbacktest.pystrategy import parse_strategy_python
from nlpbacktest.ranking import ranking_dataset_rows, run_ranking_backtest
from nlpbacktest.relative_strength import run_relative_strength_backtest
from nlpbacktest.report import write_html_report


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Backtest a natural-language trading strategy")
    parser.add_argument("--data", help="Path to OHLCV CSV data")
    parser.add_argument("--symbol", help="Ticker symbol to fetch automatically, for example AAPL")
    parser.add_argument("--start", help="Start date in YYYY-MM-DD format")
    parser.add_argument("--end", help="End date in YYYY-MM-DD format")
    parser.add_argument(
        "--no-cache",
        action="store_true",
        help="Disable cached market data and force a fresh download",
    )
    parser.add_argument("--strategy", help="Natural-language strategy text")
    parser.add_argument(
        "--use-llm",
        action="store_true",
        help="Use an LLM provider to translate broader natural language into the engine's canonical rule language",
    )
    parser.add_argument(
        "--llm-provider",
        choices=["ollama", "openai"],
        default="ollama",
        help="LLM provider for strategy translation",
    )
    parser.add_argument(
        "--llm-model",
        help="Optional model override for strategy translation",
    )
    parser.add_argument(
        "--llm-compiler",
        choices=["dsl", "python"],
        default="python",
        help="Experimental intermediate compiler target for the LLM",
    )
    parser.add_argument("--cash", type=float, default=10_000.0, help="Initial cash balance")
    parser.add_argument("--benchmark-symbol", help="Benchmark symbol for relative performance and CAPM alpha")
    parser.add_argument(
        "--risk-free-rate",
        type=float,
        default=0.0,
        help="Annual risk-free rate in percent used for CAPM alpha",
    )
    parser.add_argument("--commission-pct", type=float, default=0.0, help="Commission percent charged on entry and exit")
    parser.add_argument("--slippage-bps", type=float, default=0.0, help="Slippage in basis points applied on entry and exit")
    parser.add_argument(
        "--position-sizing-mode",
        choices=["all_in", "fixed_percent", "fixed_dollar", "risk_per_trade"],
        default="all_in",
        help="How much capital to allocate per trade",
    )
    parser.add_argument(
        "--position-sizing-value",
        type=float,
        help="Sizing value for fixed_percent, fixed_dollar, or risk_per_trade modes",
    )
    parser.add_argument(
        "--report",
        help="Optional HTML report output path. Defaults to reports/backtest_<source>_<timestamp>.html",
    )
    parser.add_argument(
        "--portfolio-allocation-mode",
        choices=["equal_weight", "custom_weight"],
        default="equal_weight",
        help="How to allocate capital across multiple symbols",
    )
    parser.add_argument(
        "--portfolio-weights",
        help="Custom weights for multi-asset runs, for example AAPL:50,MSFT:30,NVDA:20",
    )
    parser.add_argument(
        "--rebalance-frequency",
        choices=["none", "weekly", "monthly"],
        default="none",
        help="How often to rebalance a multi-asset portfolio back to target weights",
    )
    parser.add_argument(
        "--ranking-cash-buffer-pct",
        type=float,
        help="Optional idle cash percentage for ranking rotation runs",
    )
    parser.add_argument(
        "--ranking-max-position-pct",
        type=float,
        help="Optional max gross position size per name for ranking rotation runs",
    )
    parser.add_argument("--politician-data", help="Optional CSV path for politician disclosure data")
    return parser


def main() -> None:
    args = build_parser().parse_args()
    try:
        strategy_text = args.strategy or input("Enter your strategy: ").strip()
        llm_translation = None
        parse_target = strategy_text
        if args.use_llm:
            llm_translation = translate_strategy(
                strategy_text,
                provider=args.llm_provider,
                model=args.llm_model,
                symbols=_parse_symbols(args.symbol),
                compiler=args.llm_compiler,
            )
            parse_target = llm_translation.canonical_strategy
        strategy = (
            parse_strategy_python(llm_translation.python_strategy or "")
            if llm_translation and args.llm_compiler == "python"
            else parse_strategy_dsl(llm_translation.dsl_strategy)
            if llm_translation
            else parse_strategy(parse_target)
        )
        embedded_symbol = (
            strategy.pattern_symbol
            if strategy.strategy_type == "single_asset_pattern"
            else strategy.hold_symbol if strategy.strategy_type == "buy_and_hold"
            else None
        )
        if strategy.strategy_type == "buy_and_hold" and strategy.hold_universe:
            symbol = ",".join(strategy.hold_universe)
        if strategy.strategy_type == "ranking":
            if args.ranking_cash_buffer_pct is not None:
                strategy.ranking_cash_buffer_pct = args.ranking_cash_buffer_pct
            if args.ranking_max_position_pct is not None:
                strategy.ranking_max_position_pct = args.ranking_max_position_pct
        if strategy.strategy_type == "politician_copy":
            strategy.politician_data_path = args.politician_data
        effective_start = args.start or (strategy.dca_start_date if strategy.strategy_type == "dca" else None)
        symbol = args.symbol
        if strategy.strategy_type not in {"pairs", "relative_strength", "leader_laggard", "ranking", "dca", "basket_pattern", "single_asset_pattern", "buy_and_hold", "politician_copy", "news_keyword"} and not args.data and not symbol:
            symbol = input("Enter a symbol (for example AAPL): ").strip()
        benchmark_rows = None
        benchmark_symbol = args.benchmark_symbol
        if benchmark_symbol:
            benchmark_rows, _ = resolve_price_data(
                None,
                symbol=benchmark_symbol,
                start=effective_start,
                end=args.end,
                use_cache=not args.no_cache,
            )
        symbols = _parse_symbols(symbol)
        custom_weights = _parse_portfolio_weights(args.portfolio_weights)
        asset_breakdown = []
        if strategy.strategy_type == "pairs":
            base_rows, _ = resolve_price_data(
                None,
                symbol=strategy.pair_base_symbol,
                start=effective_start,
                end=args.end,
                use_cache=not args.no_cache,
            )
            quote_rows, _ = resolve_price_data(
                None,
                symbol=strategy.pair_quote_symbol,
                start=effective_start,
                end=args.end,
                use_cache=not args.no_cache,
            )
            result = run_pairs_backtest(
                base_rows,
                quote_rows,
                strategy,
                initial_cash=args.cash,
                benchmark_rows=benchmark_rows,
                benchmark_symbol=benchmark_symbol if benchmark_rows else None,
                risk_free_rate_pct=args.risk_free_rate,
                commission_pct=args.commission_pct,
                slippage_bps=args.slippage_bps,
                position_sizing_mode=args.position_sizing_mode,
                position_sizing_value=args.position_sizing_value,
            )
            rows = [{"date": row["date"]} for row in align_pair_rows(base_rows, quote_rows)]
            data_source = f"pair:{strategy.pair_base_symbol},{strategy.pair_quote_symbol}"
        elif strategy.strategy_type in {"relative_strength", "leader_laggard"}:
            trade_rows, _ = resolve_price_data(
                None,
                symbol=strategy.rs_trade_symbol,
                start=effective_start,
                end=args.end,
                use_cache=not args.no_cache,
            )
            reference_rows, _ = resolve_price_data(
                None,
                symbol=strategy.rs_reference_symbol,
                start=effective_start,
                end=args.end,
                use_cache=not args.no_cache,
            )
            result = run_relative_strength_backtest(
                trade_rows,
                reference_rows,
                strategy,
                initial_cash=args.cash,
                benchmark_rows=benchmark_rows,
                benchmark_symbol=benchmark_symbol if benchmark_rows else None,
                risk_free_rate_pct=args.risk_free_rate,
                commission_pct=args.commission_pct,
                slippage_bps=args.slippage_bps,
                position_sizing_mode=args.position_sizing_mode,
                position_sizing_value=args.position_sizing_value,
            )
            rows = [{"date": row["date"]} for row in align_pair_rows(trade_rows, reference_rows)]
            data_source = f"relative_strength:{strategy.rs_trade_symbol},{strategy.rs_reference_symbol}"
        elif strategy.strategy_type == "ranking":
            symbol_rows = {
                item_symbol: resolve_price_data(
                    None,
                    symbol=item_symbol,
                    start=effective_start,
                    end=args.end,
                    use_cache=not args.no_cache,
                )[0]
                for item_symbol in strategy.ranking_universe
            }
            result = run_ranking_backtest(
                symbol_rows,
                strategy,
                initial_cash=args.cash,
                benchmark_rows=benchmark_rows,
                benchmark_symbol=benchmark_symbol if benchmark_rows else None,
                risk_free_rate_pct=args.risk_free_rate,
                commission_pct=args.commission_pct,
                slippage_bps=args.slippage_bps,
            )
            rows = ranking_dataset_rows(result)
            data_source = f"ranking:{','.join(strategy.ranking_universe)}"
        elif strategy.strategy_type == "basket_pattern":
            symbol_rows = {
                item_symbol: resolve_price_data(
                    None,
                    symbol=item_symbol,
                    start=effective_start,
                    end=args.end,
                    use_cache=not args.no_cache,
                )[0]
                for item_symbol in strategy.basket_universe
            }
            result = run_basket_backtest(
                symbol_rows,
                strategy,
                initial_cash=args.cash,
                benchmark_rows=benchmark_rows,
                benchmark_symbol=benchmark_symbol if benchmark_rows else None,
                risk_free_rate_pct=args.risk_free_rate,
                commission_pct=args.commission_pct,
                slippage_bps=args.slippage_bps,
            )
            rows = [{"date": trade_date} for trade_date, _ in result.equity_curve]
            data_source = f"basket:{','.join(strategy.basket_universe)}"
            symbols = strategy.basket_universe
        elif strategy.strategy_type == "dca":
            dca_symbol = strategy.dca_symbol
            rows, data_source = resolve_price_data(
                None,
                symbol=dca_symbol,
                start=effective_start,
                end=args.end,
                use_cache=not args.no_cache,
            )
            result = run_dca_backtest(
                rows,
                strategy,
                initial_cash=args.cash,
                asset_symbol=dca_symbol,
                benchmark_rows=benchmark_rows,
                benchmark_symbol=benchmark_symbol if benchmark_rows else None,
                risk_free_rate_pct=args.risk_free_rate,
                commission_pct=args.commission_pct,
                slippage_bps=args.slippage_bps,
            )
            symbols = [dca_symbol] if dca_symbol else []
        elif strategy.strategy_type == "politician_copy":
            resolved_politician_data_path = resolve_politician_data_path(strategy)
            strategy.politician_data_path = str(resolved_politician_data_path)
            events = load_politician_events(resolved_politician_data_path)
            actor = (strategy.politician_name or "").strip().lower()
            event_symbols = sorted(
                {
                    event.symbol
                    for event in events
                    if event.politician.strip().lower() == actor and event.action.lower().startswith(("buy", "purchase", "sell", "sale"))
                }
            )
            if not event_symbols:
                raise ValueError(f"No symbols found for {strategy.politician_name} in the politician trade data")
            symbol_rows: dict[str, list[dict[str, float | str]]] = {}
            skipped_symbols: list[str] = []
            for item_symbol in event_symbols:
                try:
                    symbol_rows[item_symbol] = resolve_price_data(
                        None,
                        symbol=item_symbol,
                        start=effective_start,
                        end=args.end,
                        use_cache=not args.no_cache,
                    )[0]
                except Exception:  # noqa: BLE001
                    skipped_symbols.append(item_symbol)
            if not symbol_rows:
                raise ValueError(
                    f"No tradable market-data symbols were usable for {strategy.politician_name}. "
                    f"Skipped: {', '.join(skipped_symbols[:10]) or 'none'}"
                )
            result = run_politician_backtest(
                symbol_rows,
                events,
                strategy,
                initial_cash=args.cash,
                benchmark_rows=benchmark_rows,
                benchmark_symbol=benchmark_symbol if benchmark_rows else None,
                risk_free_rate_pct=args.risk_free_rate,
                commission_pct=args.commission_pct,
                slippage_bps=args.slippage_bps,
            )
            rows = [{"date": row_date} for row_date, _ in result.equity_curve]
            data_source = f"politician:{strategy.politician_name}"
            symbols = sorted(symbol_rows)
        elif strategy.strategy_type == "news_keyword":
            rows, _ = resolve_price_data(
                None,
                symbol=strategy.news_symbol,
                start=effective_start,
                end=args.end,
                use_cache=not args.no_cache,
            )
            mention_series = fetch_keyword_news_series(
                strategy.news_keyword or "",
                start=str(rows[0]["date"]),
                end=str(rows[-1]["date"]),
                sentiment=strategy.news_sentiment or "any",
            )
            result = run_news_backtest(
                rows,
                mention_series,
                strategy,
                initial_cash=args.cash,
                benchmark_rows=benchmark_rows,
                benchmark_symbol=benchmark_symbol if benchmark_rows else None,
                risk_free_rate_pct=args.risk_free_rate,
                commission_pct=args.commission_pct,
                slippage_bps=args.slippage_bps,
                position_sizing_mode=args.position_sizing_mode,
                position_sizing_value=args.position_sizing_value,
                source_label=f"{preferred_news_provider(sentiment=strategy.news_sentiment or 'any')}_news_keyword",
            )
            data_source = f"news:{strategy.news_keyword}"
            symbols = [strategy.news_symbol] if strategy.news_symbol else []
        elif args.data or len(symbols) <= 1:
            resolved_symbol = symbols[0] if symbols else embedded_symbol or symbol
            rows, data_source = resolve_price_data(
                args.data,
                symbol=resolved_symbol,
                start=effective_start,
                end=args.end,
                use_cache=not args.no_cache,
            )
            result = run_backtest(
                rows,
                strategy,
                initial_cash=args.cash,
                asset_symbol=resolved_symbol,
                benchmark_rows=benchmark_rows,
                benchmark_symbol=benchmark_symbol if benchmark_rows else None,
                risk_free_rate_pct=args.risk_free_rate,
                commission_pct=args.commission_pct,
                slippage_bps=args.slippage_bps,
                position_sizing_mode=args.position_sizing_mode,
                position_sizing_value=args.position_sizing_value,
            )
            symbols = [resolved_symbol] if resolved_symbol else []
        else:
            symbol_rows = {
                item_symbol: resolve_price_data(
                    None,
                    symbol=item_symbol,
                    start=effective_start,
                    end=args.end,
                    use_cache=not args.no_cache,
                )[0]
                for item_symbol in symbols
            }
            result, asset_breakdown = run_portfolio_backtest(
                symbol_rows,
                strategy,
                initial_cash=args.cash,
                benchmark_rows=benchmark_rows,
                benchmark_symbol=benchmark_symbol if benchmark_rows else None,
                risk_free_rate_pct=args.risk_free_rate,
                commission_pct=args.commission_pct,
                slippage_bps=args.slippage_bps,
                position_sizing_mode=args.position_sizing_mode,
                position_sizing_value=args.position_sizing_value,
                allocation_mode=args.portfolio_allocation_mode,
                custom_weights=custom_weights,
                rebalance_frequency=args.rebalance_frequency,
            )
            rows = portfolio_dataset_rows(result)
            data_source = f"portfolio:{','.join(symbols)}"
        report_path = write_html_report(
            result,
            strategy,
            rows,
            data_source=data_source,
            output_path=args.report,
            asset_breakdown=asset_breakdown,
        )
    except (ValueError, RuntimeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc

    print("\nDataset")
    print(f"Source:          {data_source}")
    print(f"Rows:            {len(rows)}")
    print(f"Date range:      {rows[0]['date']} -> {rows[-1]['date']}")
    if strategy.strategy_type == "pairs":
        print(f"Pair:            {strategy.pair_base_symbol}/{strategy.pair_quote_symbol}")
    if strategy.strategy_type in {"relative_strength", "leader_laggard"}:
        print(f"Relative:        {strategy.rs_trade_symbol} vs {strategy.rs_reference_symbol}")
    if strategy.strategy_type == "ranking":
        print(f"Universe:        {', '.join(strategy.ranking_universe)}")
        print(f"Cash buffer:     {strategy.ranking_cash_buffer_pct:.2f}%" if strategy.ranking_cash_buffer_pct is not None else "Cash buffer:     none")
        print(f"Max per name:    {strategy.ranking_max_position_pct:.2f}%" if strategy.ranking_max_position_pct is not None else "Max per name:    none")
    if strategy.strategy_type == "basket_pattern":
        print(f"Basket alias:    {strategy.basket_alias}")
        print(f"Universe:        {', '.join(strategy.basket_universe)}")
    if strategy.strategy_type == "single_asset_pattern":
        print(f"Pattern symbol:  {strategy.pattern_symbol}")
    if strategy.strategy_type == "buy_and_hold":
        print(f"Hold symbol:     {strategy.hold_symbol}" if strategy.hold_symbol else f"Hold universe:   {', '.join(strategy.hold_universe)}")
    if strategy.strategy_type == "dca":
        print(f"DCA symbol:      {strategy.dca_symbol}")
        print(f"Frequency:       {strategy.dca_frequency}")
        print(f"Contribution:    {strategy.dca_amount_value} {strategy.dca_amount_mode}")
        print(f"Start trigger:   {strategy.dca_start_date or 'dataset start'}")
    if strategy.strategy_type == "politician_copy":
        print(f"Politician:      {strategy.politician_name}")
        print(f"Action:          copy {strategy.politician_trade_action}s")
        print(f"Disclosure lag:  {strategy.disclosure_delay_days} trading day(s)")
        print(f"Data file:       {strategy.politician_data_path or 'data/politician_trades.csv'}")
    if strategy.strategy_type == "news_keyword":
        print(f"Keyword:         {strategy.news_keyword}")
        print(f"News symbol:     {strategy.news_symbol}")
        print(f"Sentiment:       {strategy.news_sentiment}")
    if asset_breakdown:
        print(f"Assets:          {', '.join(item.symbol for item in asset_breakdown)}")
        weight_map = build_target_weights(
            symbols,
            allocation_mode=args.portfolio_allocation_mode,
            custom_weights=custom_weights,
        )
        print(
            "Allocation:      "
            + ", ".join(f"{symbol} {weight * 100:.2f}%" for symbol, weight in weight_map.items())
        )
        print(f"Rebalance:       {args.rebalance_frequency}")

    print("\nParsed strategy")
    if llm_translation is not None:
        print(f"Original: {strategy_text}")
        print(f"LLM provider: {llm_translation.provider}")
        print(f"LLM model: {llm_translation.model}")
        print(f"LLM compiler: {args.llm_compiler}")
        if args.llm_compiler == "python":
            print("Python:")
            for line in (llm_translation.python_strategy or "").splitlines():
                print(f"  {line}")
        else:
            print("DSL:")
            for line in llm_translation.dsl_strategy.splitlines():
                print(f"  {line}")
        print(f"Canonical: {llm_translation.canonical_strategy}")
        print(f"Explanation: {llm_translation.explanation}")
        if llm_translation.assumptions:
            print(f"Assumptions: {' | '.join(llm_translation.assumptions)}")
    if strategy.strategy_type == "pairs":
        signal_name_map = {
            "ratio_zscore": "ratio z-score",
            "ratio_momentum": "ratio momentum",
            "spread_zscore": "spread z-score",
            "spread_momentum": "spread momentum",
            "ratio_bollinger": "ratio Bollinger bands",
            "spread_bollinger": "spread Bollinger bands",
        }
        signal_name = signal_name_map[strategy.pair_signal_kind]
        direction = (
            f"Long {strategy.pair_base_symbol} / Short {strategy.pair_quote_symbol}"
            if strategy.side == "long"
            else f"Short {strategy.pair_base_symbol} / Long {strategy.pair_quote_symbol}"
        )
        print(f"Type:  pairs")
        print(f"Pair:  {direction}")
        print(f"Entry: {strategy.pair_zscore_period} day {signal_name} entry at {strategy.pair_entry_zscore:.2f}")
        print(f"Exit:  {signal_name} exit at {strategy.pair_exit_zscore:.2f}")
    elif strategy.strategy_type == "relative_strength":
        print("Type:  relative_strength")
        print(f"Signal:{strategy.rs_period} day relative strength of {strategy.rs_trade_symbol} versus {strategy.rs_reference_symbol}")
        print(f"Entry: relative strength entry at {strategy.rs_entry_threshold:.2f}%")
        print(f"Exit:  relative strength exit at {strategy.rs_exit_threshold:.2f}%")
    elif strategy.strategy_type == "leader_laggard":
        print("Type:  leader_laggard")
        print(f"Signal:{strategy.rs_reference_symbol} leads {strategy.rs_trade_symbol} over {strategy.rs_period} days")
        print(f"Entry: leader-laggard gap entry at {strategy.rs_entry_threshold:.2f}%")
        print(f"Exit:  leader-laggard gap exit at {strategy.rs_exit_threshold:.2f}%")
    elif strategy.strategy_type == "ranking":
        print("Type:  ranking")
        print(f"Universe: {', '.join(strategy.ranking_universe)}")
        if strategy.ranking_bottom_n:
            print(f"Entry: top {strategy.ranking_top_n} and short bottom {strategy.ranking_bottom_n} by {strategy.ranking_period} day momentum")
        else:
            print(f"Entry: top {strategy.ranking_top_n} strongest by {strategy.ranking_period} day momentum")
        print(f"Rebalance: {strategy.ranking_rebalance_frequency}")
        print(f"Cash buffer: {strategy.ranking_cash_buffer_pct:.2f}%" if strategy.ranking_cash_buffer_pct is not None else "Cash buffer: none")
        print(f"Max per name: {strategy.ranking_max_position_pct:.2f}%" if strategy.ranking_max_position_pct is not None else "Max per name: none")
    elif strategy.strategy_type == "basket_pattern":
        signal_label = {
            "open_green_streak": "opens green",
            "open_red_streak": "opens red",
            "green_day_streak": "green days",
            "red_day_streak": "red days",
        }.get(strategy.basket_signal_kind, str(strategy.basket_signal_kind))
        print("Type:  basket_pattern")
        print(f"Alias: {strategy.basket_alias}")
        print(f"Universe: {', '.join(strategy.basket_universe)}")
        print(f"Entry: all names {signal_label} {strategy.basket_streak_length} days in a row")
        if strategy.basket_exit_signal_kind and strategy.basket_exit_streak_length:
            exit_label = {
                "open_green_streak": "opens green",
                "open_red_streak": "opens red",
                "green_day_streak": "green days",
                "red_day_streak": "red days",
            }.get(strategy.basket_exit_signal_kind, str(strategy.basket_exit_signal_kind))
            print(f"Exit: any name {exit_label} {strategy.basket_exit_streak_length} days in a row")
        else:
            print("Exit: entry pattern breaks")
    elif strategy.strategy_type == "single_asset_pattern":
        signal_label = {
            "open_green_streak": "opens green",
            "open_red_streak": "opens red",
            "green_day_streak": "green days",
            "red_day_streak": "red days",
        }.get(strategy.pattern_signal_kind, str(strategy.pattern_signal_kind))
        print("Type:  single_asset_pattern")
        print(f"Symbol: {strategy.pattern_symbol}")
        print(f"Entry: {signal_label} {strategy.pattern_streak_length} days in a row")
        if strategy.pattern_exit_signal_kind and strategy.pattern_exit_streak_length:
            exit_label = {
                "open_green_streak": "opens green",
                "open_red_streak": "opens red",
                "green_day_streak": "green days",
                "red_day_streak": "red days",
            }.get(strategy.pattern_exit_signal_kind, str(strategy.pattern_exit_signal_kind))
            print(f"Exit: {exit_label} {strategy.pattern_exit_streak_length} days in a row")
        else:
            print("Exit: entry pattern breaks")
    elif strategy.strategy_type == "buy_and_hold":
        print("Type:  buy_and_hold")
        print(f"Symbol: {strategy.hold_symbol}" if strategy.hold_symbol else f"Universe: {', '.join(strategy.hold_universe)}")
        print("Entry: first bar of the dataset")
        print("Exit: final bar of the dataset")
    elif strategy.strategy_type == "dca":
        print("Type:  dca")
        print(f"Symbol: {strategy.dca_symbol}")
        print(f"Plan: buy {strategy.dca_amount_value} {strategy.dca_amount_mode} every {strategy.dca_frequency}")
        print(f"Start: {strategy.dca_start_date or 'dataset start'}")
    elif strategy.strategy_type == "politician_copy":
        print("Type:  politician_copy")
        print(f"Actor: {strategy.politician_name}")
        print(f"Action: copy {strategy.politician_trade_action}s")
        print(f"Delay: {strategy.disclosure_delay_days} trading day(s) after disclosure")
        print(f"Hold:  {strategy.max_holding_days} days unless a later disclosed sell appears first")
    elif strategy.strategy_type == "news_keyword":
        print("Type:  news_keyword")
        print(f"Symbol:{strategy.news_symbol}")
        print(f"Signal:{strategy.news_sentiment or 'any'} news mentions of {strategy.news_keyword}")
        print(f"Entry: above {strategy.news_spike_threshold:.2f}x the {strategy.news_lookback_days} day average")
        print(f"Delay: {strategy.news_entry_delay_days} trading day(s)")
        print(f"Exit:  {strategy.max_holding_days} days after entry")
    else:
        print(f"Type:  single_asset")
    print(f"Side:  {strategy.side}")
    if strategy.strategy_type in {"pairs", "relative_strength", "leader_laggard", "ranking", "dca", "basket_pattern", "single_asset_pattern", "buy_and_hold", "politician_copy", "news_keyword"}:
        pass
    elif strategy.side == "both":
        print(f"Long entry:  {' AND '.join(condition.label for condition in strategy.long_entry_conditions)}")
        print(f"Long exit:   {' OR '.join(condition.label for condition in strategy.long_exit_conditions)}")
        print(f"Short entry: {' AND '.join(condition.label for condition in strategy.short_entry_conditions)}")
        print(f"Short exit:  {' OR '.join(condition.label for condition in strategy.short_exit_conditions)}")
    else:
        print(f"Entry: {' AND '.join(condition.label for condition in strategy.entry_conditions)}")
        print(f"Exit:  {' OR '.join(condition.label for condition in strategy.exit_conditions)}")

    print("\nPerformance")
    print(f"Initial cash:    ${result.initial_cash:,.2f}")
    if result.net_contributions is not None:
        print(f"Net contribs:    ${result.net_contributions:,.2f}")
    print(f"Final equity:    ${result.final_equity:,.2f}")
    print(f"Total return:    {result.total_return_pct:.2f}%")
    print(f"CAGR:            {result.cagr_pct:.2f}%")
    print(f"Max drawdown:    {result.max_drawdown_pct:.2f}%")
    print(f"Win rate:        {result.win_rate_pct:.2f}%")
    print(f"Sharpe ratio:    {result.sharpe_ratio:.2f}")
    print(f"Commissions:     ${result.total_commissions_paid:,.2f}")
    print(f"Sizing mode:     {result.position_sizing_mode}")
    if result.position_sizing_value is not None:
        print(f"Sizing value:    {result.position_sizing_value}")
    print(f"Trades:          {len(result.trades)}")
    if result.event_count is not None:
        print(f"Events used:     {result.event_count}")
    if strategy.stop_loss_pct is not None:
        print(f"Stop loss:       {strategy.stop_loss_pct:.2f}%")
    if strategy.take_profit_pct is not None:
        print(f"Take profit:     {strategy.take_profit_pct:.2f}%")
    if strategy.max_holding_days is not None:
        print(f"Max hold:        {strategy.max_holding_days} bars")
    if result.benchmark_symbol:
        print(f"Benchmark:       {result.benchmark_symbol}")
        print(f"Benchmark return:{result.benchmark_return_pct:.2f}%")
        print(f"Excess return:   {result.excess_return_pct:.2f}%")
        print(f"Beta:            {result.beta:.2f}" if result.beta is not None else "Beta:            N/A")
        print(
            f"CAPM alpha:      {result.capm_alpha_pct:.2f}%"
            if result.capm_alpha_pct is not None
            else "CAPM alpha:      N/A"
        )
    if asset_breakdown:
        print("\nAsset Breakdown")
        for item in asset_breakdown:
            print(
                f"{item.symbol} | weight {item.weight_pct:.2f}% | cash ${item.allocated_cash:,.2f} | final equity ${item.final_equity:,.2f} | "
                f"return {item.total_return_pct:.2f}% | trades {item.trade_count}"
            )

    if result.trades:
        print("\nTrades")
        trades_to_show = result.trades
        if len(result.trades) > 60:
            trades_to_show = [*result.trades[:30], *result.trades[-30:]]
        for trade in trades_to_show:
            print(
                f"{trade.entry_date} -> {trade.exit_date} | "
                f"{trade.symbol or 'N/A'} | {trade.side} | entry {trade.entry_price:.2f} | exit {trade.exit_price:.2f} | "
                f"PnL {trade.pnl:.2f} | return {trade.return_pct:.2f}% | "
                f"bars {trade.bars_held} | reason {trade.exit_reason}"
            )
        if len(result.trades) > len(trades_to_show):
            omitted = len(result.trades) - len(trades_to_show)
            print(f"... omitted {omitted} additional trades ...")

    print("\nReport")
    print(f"Saved HTML:      {report_path}")

def _parse_symbols(symbol: str | None) -> list[str]:
    if symbol is None:
        return []
    return [item.strip().upper() for item in symbol.split(",") if item.strip()]


def _parse_portfolio_weights(weights_text: str | None) -> dict[str, float] | None:
    if weights_text is None:
        return None
    parsed: dict[str, float] = {}
    for chunk in weights_text.split(","):
        item = chunk.strip()
        if not item:
            continue
        if ":" not in item:
            raise ValueError("Portfolio weights must look like AAPL:50,MSFT:30,NVDA:20")
        symbol, raw_weight = item.split(":", 1)
        normalized_symbol = symbol.strip().upper()
        if not normalized_symbol:
            raise ValueError("Portfolio weight symbol cannot be empty")
        try:
            weight_value = float(raw_weight.strip())
        except ValueError as exc:
            raise ValueError(f"Invalid portfolio weight for {normalized_symbol}") from exc
        if weight_value < 0:
            raise ValueError("Portfolio weights cannot be negative")
        parsed[normalized_symbol] = weight_value
    return parsed or None


if __name__ == "__main__":
    main()
