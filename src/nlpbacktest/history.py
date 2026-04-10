from __future__ import annotations

import json
from dataclasses import asdict
from datetime import datetime, UTC
from pathlib import Path
from uuid import uuid4

from nlpbacktest.models import (
    BacktestResult,
    BacktestRunSummary,
    PortfolioAllocationMode,
    RebalanceFrequency,
    StrategySpec,
)

HISTORY_PATH = Path("data") / "backtest_history.json"
RUNS_DIR = Path("data") / "backtest_runs"


def save_run_summary(
    *,
    strategy: StrategySpec,
    result: BacktestResult,
    strategy_name: str | None = None,
    strategy_text: str | None = None,
    symbol: str | None,
    benchmark_symbol: str | None,
    date_start: str,
    date_end: str,
    portfolio_allocation_mode: PortfolioAllocationMode = "equal_weight",
    portfolio_weights_text: str | None = None,
    rebalance_frequency: RebalanceFrequency = "none",
) -> BacktestRunSummary:
    summary = BacktestRunSummary(
        run_id=uuid4().hex[:12],
        created_at=datetime.now(UTC).isoformat(),
        strategy_name=strategy_name,
        strategy_text=strategy_text or strategy.raw_text,
        symbol=symbol,
        benchmark_symbol=benchmark_symbol,
        side=strategy.side,
        position_sizing_mode=result.position_sizing_mode,
        position_sizing_value=result.position_sizing_value,
        total_return_pct=result.total_return_pct,
        capm_alpha_pct=result.capm_alpha_pct,
        final_equity=result.final_equity,
        date_start=date_start,
        date_end=date_end,
        portfolio_allocation_mode=portfolio_allocation_mode,
        portfolio_weights_text=portfolio_weights_text,
        rebalance_frequency=rebalance_frequency,
        ranking_cash_buffer_pct=strategy.ranking_cash_buffer_pct,
        ranking_max_position_pct=strategy.ranking_max_position_pct,
    )
    history = load_history()
    history.insert(0, summary)
    HISTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
    HISTORY_PATH.write_text(json.dumps([asdict(item) for item in history[:50]], indent=2), encoding="utf-8")
    return summary


def save_run_snapshot(run_id: str, payload: dict) -> Path:
    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    path = RUNS_DIR / f"{run_id}.json"
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return path


def load_history() -> list[BacktestRunSummary]:
    if not HISTORY_PATH.exists():
        return []
    items = json.loads(HISTORY_PATH.read_text(encoding="utf-8"))
    summaries: list[BacktestRunSummary] = []
    for item in items:
        normalized = {
            "strategy_name": None,
            "portfolio_allocation_mode": "equal_weight",
            "portfolio_weights_text": None,
            "rebalance_frequency": "none",
            "ranking_cash_buffer_pct": None,
            "ranking_max_position_pct": None,
            **item,
        }
        summaries.append(BacktestRunSummary(**normalized))
    return summaries


def load_run_snapshot(run_id: str) -> dict | None:
    path = RUNS_DIR / f"{run_id}.json"
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def delete_run(run_id: str) -> bool:
    history = load_history()
    remaining = [item for item in history if item.run_id != run_id]
    if len(remaining) == len(history):
        return False
    HISTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
    HISTORY_PATH.write_text(json.dumps([asdict(item) for item in remaining], indent=2), encoding="utf-8")
    snapshot_path = RUNS_DIR / f"{run_id}.json"
    if snapshot_path.exists():
        snapshot_path.unlink()
    return True


def clear_history() -> int:
    deleted_count = len(load_history())
    HISTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
    HISTORY_PATH.write_text("[]", encoding="utf-8")
    if RUNS_DIR.exists():
        for snapshot_path in RUNS_DIR.glob("*.json"):
            snapshot_path.unlink()
    return deleted_count
