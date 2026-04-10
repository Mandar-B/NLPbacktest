from __future__ import annotations

from dataclasses import asdict
from pathlib import Path

from flask import Flask, jsonify, request, send_from_directory

from nlpbacktest.basket import run_basket_backtest
from nlpbacktest.data import resolve_price_data
from nlpbacktest.engine import run_backtest, run_dca_backtest
from nlpbacktest.history import (
    clear_history,
    delete_run,
    load_history,
    load_run_snapshot,
    save_run_snapshot,
    save_run_summary,
)
from nlpbacktest.llm import translate_strategy
from nlpbacktest.pairs import align_pair_rows, run_pairs_backtest
from nlpbacktest.parser import parse_strategy
from nlpbacktest.portfolio import build_target_weights, portfolio_dataset_rows, run_portfolio_backtest
from nlpbacktest.ranking import ranking_dataset_rows, run_ranking_backtest
from nlpbacktest.relative_strength import run_relative_strength_backtest
from nlpbacktest.report import write_html_report


def create_app() -> Flask:
    app = Flask(__name__, static_folder=str(_frontend_dist()), static_url_path="/")

    @app.get("/api/health")
    def health() -> tuple[dict[str, str], int]:
        return {"status": "ok"}, 200

    @app.post("/api/backtest")
    def backtest():
        payload = request.get_json(silent=True) or {}
        try:
            strategy_text = str(payload.get("strategy", "")).strip()
            if not strategy_text:
                raise ValueError("Strategy is required")
            strategy_name = _empty_to_none(payload.get("strategy_name"))
            use_llm = bool(payload.get("use_llm"))
            llm_provider = _empty_to_none(payload.get("llm_provider"))
            llm_model = _empty_to_none(payload.get("llm_model"))

            cash = float(payload.get("cash", 10_000.0))
            data_path = _empty_to_none(payload.get("data"))
            symbol = _empty_to_none(payload.get("symbol"))
            symbols = _parse_symbols(symbol)
            start = _empty_to_none(payload.get("start"))
            end = _empty_to_none(payload.get("end"))
            benchmark_symbol = _empty_to_none(payload.get("benchmark_symbol")) or "SPY"
            risk_free_rate_pct = float(payload.get("risk_free_rate_pct", 0.0))
            commission_pct = float(payload.get("commission_pct", 0.0))
            slippage_bps = float(payload.get("slippage_bps", 0.0))
            position_sizing_mode = str(payload.get("position_sizing_mode", "all_in"))
            position_sizing_value = payload.get("position_sizing_value")
            position_sizing_value = float(position_sizing_value) if position_sizing_value not in {None, ""} else None
            portfolio_allocation_mode = str(payload.get("portfolio_allocation_mode", "equal_weight"))
            portfolio_weights_text = _empty_to_none(payload.get("portfolio_weights"))
            rebalance_frequency = str(payload.get("rebalance_frequency", "none"))
            ranking_cash_buffer_pct = payload.get("ranking_cash_buffer_pct")
            ranking_cash_buffer_pct = float(ranking_cash_buffer_pct) if ranking_cash_buffer_pct not in {None, ""} else None
            ranking_max_position_pct = payload.get("ranking_max_position_pct")
            ranking_max_position_pct = float(ranking_max_position_pct) if ranking_max_position_pct not in {None, ""} else None
            custom_weights = _parse_portfolio_weights(portfolio_weights_text)

            llm_translation = None
            parse_target = strategy_text
            if use_llm:
                llm_translation = translate_strategy(
                    strategy_text,
                    provider=llm_provider,
                    model=llm_model,
                    symbols=symbols,
                )
                parse_target = llm_translation.canonical_strategy

            strategy = parse_strategy(parse_target)
            if strategy.strategy_type == "ranking":
                if ranking_cash_buffer_pct is not None:
                    strategy.ranking_cash_buffer_pct = ranking_cash_buffer_pct
                if ranking_max_position_pct is not None:
                    strategy.ranking_max_position_pct = ranking_max_position_pct
            effective_start = start
            if effective_start is None and strategy.strategy_type == "dca":
                effective_start = strategy.dca_start_date
            benchmark_rows = None
            if benchmark_symbol:
                benchmark_rows, _ = resolve_price_data(None, symbol=benchmark_symbol, start=effective_start, end=end)

            asset_breakdown = []
            if strategy.strategy_type == "pairs":
                base_rows, _ = resolve_price_data(None, symbol=strategy.pair_base_symbol, start=effective_start, end=end)
                quote_rows, _ = resolve_price_data(None, symbol=strategy.pair_quote_symbol, start=effective_start, end=end)
                result = run_pairs_backtest(
                    base_rows,
                    quote_rows,
                    strategy,
                    initial_cash=cash,
                    benchmark_rows=benchmark_rows,
                    benchmark_symbol=benchmark_symbol if benchmark_rows else None,
                    risk_free_rate_pct=risk_free_rate_pct,
                    commission_pct=commission_pct,
                    slippage_bps=slippage_bps,
                    position_sizing_mode=position_sizing_mode,
                    position_sizing_value=position_sizing_value,
                )
                rows = [{"date": row["date"]} for row in align_pair_rows(base_rows, quote_rows)]
                data_source = f"pair:{strategy.pair_base_symbol},{strategy.pair_quote_symbol}"
                symbols = [strategy.pair_base_symbol, strategy.pair_quote_symbol]
            elif strategy.strategy_type in {"relative_strength", "leader_laggard"}:
                trade_rows, _ = resolve_price_data(None, symbol=strategy.rs_trade_symbol, start=effective_start, end=end)
                reference_rows, _ = resolve_price_data(None, symbol=strategy.rs_reference_symbol, start=effective_start, end=end)
                result = run_relative_strength_backtest(
                    trade_rows,
                    reference_rows,
                    strategy,
                    initial_cash=cash,
                    benchmark_rows=benchmark_rows,
                    benchmark_symbol=benchmark_symbol if benchmark_rows else None,
                    risk_free_rate_pct=risk_free_rate_pct,
                    commission_pct=commission_pct,
                    slippage_bps=slippage_bps,
                    position_sizing_mode=position_sizing_mode,
                    position_sizing_value=position_sizing_value,
                )
                rows = [{"date": row["date"]} for row in align_pair_rows(trade_rows, reference_rows)]
                data_source = f"relative_strength:{strategy.rs_trade_symbol},{strategy.rs_reference_symbol}"
                symbols = [strategy.rs_trade_symbol, strategy.rs_reference_symbol]
            elif strategy.strategy_type == "ranking":
                symbol_rows = {
                    item_symbol: resolve_price_data(None, symbol=item_symbol, start=effective_start, end=end)[0]
                    for item_symbol in strategy.ranking_universe
                }
                result = run_ranking_backtest(
                    symbol_rows,
                    strategy,
                    initial_cash=cash,
                    benchmark_rows=benchmark_rows,
                    benchmark_symbol=benchmark_symbol if benchmark_rows else None,
                    risk_free_rate_pct=risk_free_rate_pct,
                    commission_pct=commission_pct,
                    slippage_bps=slippage_bps,
                )
                rows = ranking_dataset_rows(result)
                data_source = f"ranking:{','.join(strategy.ranking_universe)}"
                symbols = strategy.ranking_universe
            elif strategy.strategy_type == "basket_pattern":
                symbol_rows = {
                    item_symbol: resolve_price_data(None, symbol=item_symbol, start=effective_start, end=end)[0]
                    for item_symbol in strategy.basket_universe
                }
                result = run_basket_backtest(
                    symbol_rows,
                    strategy,
                    initial_cash=cash,
                    benchmark_rows=benchmark_rows,
                    benchmark_symbol=benchmark_symbol if benchmark_rows else None,
                    risk_free_rate_pct=risk_free_rate_pct,
                    commission_pct=commission_pct,
                    slippage_bps=slippage_bps,
                )
                rows = [{"date": trade_date} for trade_date, _ in result.equity_curve]
                data_source = f"basket:{','.join(strategy.basket_universe)}"
                symbols = strategy.basket_universe
            elif strategy.strategy_type == "dca":
                dca_symbol = strategy.dca_symbol
                rows, data_source = resolve_price_data(None, symbol=dca_symbol, start=effective_start, end=end)
                result = run_dca_backtest(
                    rows,
                    strategy,
                    initial_cash=cash,
                    asset_symbol=dca_symbol,
                    benchmark_rows=benchmark_rows,
                    benchmark_symbol=benchmark_symbol if benchmark_rows else None,
                    risk_free_rate_pct=risk_free_rate_pct,
                    commission_pct=commission_pct,
                    slippage_bps=slippage_bps,
                )
                symbols = [dca_symbol] if dca_symbol else []
            elif data_path or len(symbols) <= 1:
                rows, data_source = resolve_price_data(data_path, symbol=symbols[0] if symbols else symbol, start=effective_start, end=end)
                result = run_backtest(
                    rows,
                    strategy,
                    initial_cash=cash,
                    asset_symbol=symbols[0] if symbols else symbol,
                    benchmark_rows=benchmark_rows,
                    benchmark_symbol=benchmark_symbol if benchmark_rows else None,
                    risk_free_rate_pct=risk_free_rate_pct,
                    commission_pct=commission_pct,
                    slippage_bps=slippage_bps,
                    position_sizing_mode=position_sizing_mode,
                    position_sizing_value=position_sizing_value,
                )
            else:
                symbol_rows = {
                    item_symbol: resolve_price_data(None, symbol=item_symbol, start=effective_start, end=end)[0]
                    for item_symbol in symbols
                }
                result, asset_breakdown = run_portfolio_backtest(
                    symbol_rows,
                    strategy,
                    initial_cash=cash,
                    benchmark_rows=benchmark_rows,
                    benchmark_symbol=benchmark_symbol if benchmark_rows else None,
                    risk_free_rate_pct=risk_free_rate_pct,
                    commission_pct=commission_pct,
                    slippage_bps=slippage_bps,
                    position_sizing_mode=position_sizing_mode,
                    position_sizing_value=position_sizing_value,
                    allocation_mode=portfolio_allocation_mode,
                    custom_weights=custom_weights,
                    rebalance_frequency=rebalance_frequency,
                )
                rows = portfolio_dataset_rows(result)
                data_source = f"portfolio:{','.join(symbols)}"

            report_path = write_html_report(
                result,
                strategy,
                rows,
                data_source=data_source,
                asset_breakdown=asset_breakdown,
            )
            run_summary = save_run_summary(
                strategy=strategy,
                result=result,
                strategy_name=strategy_name,
                strategy_text=strategy_text,
                symbol=",".join(symbols) if symbols else symbol,
                benchmark_symbol=benchmark_symbol if benchmark_rows else None,
                date_start=str(rows[0]["date"]),
                date_end=str(rows[-1]["date"]),
                portfolio_allocation_mode=portfolio_allocation_mode,
                portfolio_weights_text=portfolio_weights_text,
                rebalance_frequency=rebalance_frequency,
            )
            response_payload = {
                "dataset": {
                    "source": data_source,
                    "symbols": symbols,
                    "rows": len(rows),
                    "date_range": {
                        "start": rows[0]["date"],
                        "end": rows[-1]["date"],
                    },
                },
                "strategy": {
                    "raw_text": strategy.raw_text,
                    "strategy_name": strategy_name,
                    "original_text": strategy_text,
                    "strategy_type": strategy.strategy_type,
                    "side": strategy.side,
                    "entry": [condition.label for condition in strategy.entry_conditions],
                    "exit": [condition.label for condition in strategy.exit_conditions],
                    "long_entry": [condition.label for condition in strategy.long_entry_conditions],
                    "long_exit": [condition.label for condition in strategy.long_exit_conditions],
                    "short_entry": [condition.label for condition in strategy.short_entry_conditions],
                    "short_exit": [condition.label for condition in strategy.short_exit_conditions],
                    "stop_loss_pct": strategy.stop_loss_pct,
                    "take_profit_pct": strategy.take_profit_pct,
                    "max_holding_days": strategy.max_holding_days,
                    "pair_base_symbol": strategy.pair_base_symbol,
                    "pair_quote_symbol": strategy.pair_quote_symbol,
                    "pair_signal_kind": strategy.pair_signal_kind,
                    "pair_zscore_period": strategy.pair_zscore_period,
                    "pair_entry_zscore": strategy.pair_entry_zscore,
                    "pair_exit_zscore": strategy.pair_exit_zscore,
                    "pair_bollinger_stddev": strategy.pair_bollinger_stddev,
                    "pair_hedge_ratio_period": strategy.pair_hedge_ratio_period,
                    "rs_trade_symbol": strategy.rs_trade_symbol,
                    "rs_reference_symbol": strategy.rs_reference_symbol,
                    "rs_signal_kind": strategy.rs_signal_kind,
                    "rs_period": strategy.rs_period,
                    "rs_entry_threshold": strategy.rs_entry_threshold,
                    "rs_exit_threshold": strategy.rs_exit_threshold,
                    "ranking_universe": strategy.ranking_universe,
                    "ranking_period": strategy.ranking_period,
                    "ranking_top_n": strategy.ranking_top_n,
                    "ranking_bottom_n": strategy.ranking_bottom_n,
                    "ranking_rebalance_frequency": strategy.ranking_rebalance_frequency,
                    "ranking_cash_buffer_pct": strategy.ranking_cash_buffer_pct,
                    "ranking_max_position_pct": strategy.ranking_max_position_pct,
                    "basket_alias": strategy.basket_alias,
                    "basket_universe": strategy.basket_universe,
                    "basket_signal_kind": strategy.basket_signal_kind,
                    "basket_streak_length": strategy.basket_streak_length,
                    "basket_exit_signal_kind": strategy.basket_exit_signal_kind,
                    "basket_exit_streak_length": strategy.basket_exit_streak_length,
                    "dca_symbol": strategy.dca_symbol,
                    "dca_frequency": strategy.dca_frequency,
                    "dca_amount_mode": strategy.dca_amount_mode,
                    "dca_amount_value": strategy.dca_amount_value,
                    "dca_start_date": strategy.dca_start_date,
                },
                "llm_translation": {
                    "enabled": use_llm,
                    "provider": llm_translation.provider if llm_translation else None,
                    "model": llm_translation.model if llm_translation else None,
                    "canonical_strategy": llm_translation.canonical_strategy if llm_translation else None,
                    "explanation": llm_translation.explanation if llm_translation else None,
                    "notes": llm_translation.notes if llm_translation else [],
                    "assumptions": llm_translation.assumptions if llm_translation else [],
                },
                "execution": {
                    "commission_pct": commission_pct,
                    "slippage_bps": slippage_bps,
                    "position_sizing_mode": position_sizing_mode,
                    "position_sizing_value": position_sizing_value,
                    "portfolio_allocation_mode": portfolio_allocation_mode if strategy.strategy_type not in {"pairs", "dca"} else None,
                    "portfolio_weights": build_target_weights(symbols, allocation_mode=portfolio_allocation_mode, custom_weights=custom_weights) if strategy.strategy_type not in {"pairs", "dca"} and len(symbols) > 1 else {},
                    "portfolio_weights_text": portfolio_weights_text if strategy.strategy_type not in {"pairs", "dca"} else None,
                    "rebalance_frequency": rebalance_frequency if strategy.strategy_type not in {"pairs", "dca"} else None,
                    "ranking_cash_buffer_pct": strategy.ranking_cash_buffer_pct if strategy.strategy_type == "ranking" else None,
                    "ranking_max_position_pct": strategy.ranking_max_position_pct if strategy.strategy_type == "ranking" else None,
                },
                "result": asdict(result),
                "asset_breakdown": [asdict(item) for item in asset_breakdown],
                "run_summary": asdict(run_summary),
                "report_path": str(report_path),
            }
            save_run_snapshot(run_summary.run_id, response_payload)
            return (
                jsonify(response_payload),
                200,
            )
        except (ValueError, RuntimeError) as exc:
            return jsonify({"error": str(exc)}), 400

    @app.get("/api/history")
    def history():
        return jsonify([asdict(item) for item in load_history()]), 200

    @app.delete("/api/history")
    def clear_history_endpoint():
        deleted_count = clear_history()
        return jsonify({"cleared": True, "deleted_count": deleted_count}), 200

    @app.get("/api/history/<run_id>")
    def history_detail(run_id: str):
        snapshot = load_run_snapshot(run_id)
        if snapshot is None:
            return jsonify({"error": "Run snapshot not found"}), 404
        return jsonify(snapshot), 200

    @app.delete("/api/history/<run_id>")
    def delete_history_run(run_id: str):
        deleted = delete_run(run_id)
        if not deleted:
            return jsonify({"error": "Run not found"}), 404
        return jsonify({"deleted": True, "run_id": run_id}), 200

    @app.get("/")
    def index():
        dist_dir = _frontend_dist()
        index_path = dist_dir / "index.html"
        if index_path.exists():
            return send_from_directory(dist_dir, "index.html")
        return _development_placeholder(), 200, {"Content-Type": "text/html; charset=utf-8"}

    @app.get("/reports/<path:report_name>")
    def reports(report_name: str):
        reports_dir = Path(__file__).resolve().parents[2] / "reports"
        return send_from_directory(reports_dir, report_name)

    @app.get("/<path:path>")
    def assets(path: str):
        dist_dir = _frontend_dist()
        target = dist_dir / path
        if target.exists():
            return send_from_directory(dist_dir, path)
        index_path = dist_dir / "index.html"
        if index_path.exists():
            return send_from_directory(dist_dir, "index.html")
        return _development_placeholder(), 200, {"Content-Type": "text/html; charset=utf-8"}

    return app


def _frontend_dist() -> Path:
    return Path(__file__).resolve().parents[2] / "frontend" / "dist"


def _development_placeholder() -> str:
    return """<!DOCTYPE html>
<html lang="en">
  <head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>NLP Backtest</title>
    <style>
      body { font-family: Georgia, serif; background: #f5efe6; color: #1f1b16; padding: 40px; }
      .card { max-width: 720px; margin: 0 auto; background: #fffaf2; border: 1px solid #d7c8b5; border-radius: 24px; padding: 24px; }
      code { background: #f0e5d6; padding: 2px 6px; border-radius: 6px; }
    </style>
  </head>
  <body>
    <div class="card">
      <h1>Frontend not built yet</h1>
      <p>The API is running. Build the React frontend by running <code>npm install</code> and <code>npm run build</code> inside <code>frontend/</code>, or use <code>npm run dev</code> for local development.</p>
    </div>
  </body>
</html>"""


def _empty_to_none(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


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
