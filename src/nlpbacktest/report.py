from __future__ import annotations

import html
from datetime import datetime
from pathlib import Path

from nlpbacktest.models import AssetBacktestSummary, BacktestResult, StrategySpec


def write_html_report(
    result: BacktestResult,
    strategy: StrategySpec,
    rows: list[dict[str, float | str]],
    *,
    data_source: str,
    output_path: str | Path | None = None,
    asset_breakdown: list[AssetBacktestSummary] | None = None,
) -> Path:
    report_path = Path(output_path) if output_path else _default_report_path(data_source)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        _render_html(result, strategy, rows, data_source=data_source, asset_breakdown=asset_breakdown or []),
        encoding="utf-8",
    )
    return report_path


def _default_report_path(data_source: str) -> Path:
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_source = "".join(char if char.isalnum() else "_" for char in data_source).strip("_").lower()
    return Path("reports") / f"backtest_{safe_source}_{timestamp}.html"


def _render_html(
    result: BacktestResult,
    strategy: StrategySpec,
    rows: list[dict[str, float | str]],
    *,
    data_source: str,
    asset_breakdown: list[AssetBacktestSummary],
) -> str:
    chart_svg = _build_equity_chart(result.equity_curve, result.benchmark_equity_curve, result.trades)
    drawdown_svg = _build_drawdown_chart(result.drawdown_curve)
    signal_svg = _build_signal_chart(
        result.signal_curve,
        result.signal_label,
        result.signal_entry_level,
        result.signal_exit_level,
    )
    metric_cards = [
        ("Initial Cash", _format_currency(result.initial_cash)),
        ("Net Contributions", _format_currency(result.net_contributions) if result.net_contributions is not None else "N/A"),
        ("Final Equity", _format_currency(result.final_equity)),
        ("Total Return", _format_percent(result.total_return_pct)),
        ("Commissions", _format_currency(result.total_commissions_paid)),
        ("Side", result.side),
        ("Sizing", _format_sizing(result.position_sizing_mode, result.position_sizing_value)),
        (
            f"Benchmark Return ({result.benchmark_symbol})" if result.benchmark_symbol else "Benchmark Return",
            _format_optional_percent(result.benchmark_return_pct),
        ),
        ("Excess Return", _format_optional_percent(result.excess_return_pct)),
        ("Beta", _format_optional_number(result.beta)),
        ("CAPM Alpha", _format_optional_percent(result.capm_alpha_pct)),
        ("CAGR", _format_percent(result.cagr_pct)),
        ("Max Drawdown", _format_percent(result.max_drawdown_pct)),
        ("Win Rate", _format_percent(result.win_rate_pct)),
        ("Sharpe Ratio", f"{result.sharpe_ratio:.2f}"),
        ("Trades", str(len(result.trades))),
    ]
    if result.turnover_pct is not None:
        metric_cards.append(("Turnover", _format_percent(result.turnover_pct)))
    if result.avg_gross_exposure_pct is not None:
        metric_cards.append(("Avg Gross Exposure", _format_percent(result.avg_gross_exposure_pct)))
    if result.avg_net_exposure_pct is not None:
        metric_cards.append(("Avg Net Exposure", _format_percent(result.avg_net_exposure_pct)))
    if result.signal_mean is not None:
        metric_cards.append(("Signal Mean", _format_optional_number(result.signal_mean)))
    if result.signal_stddev is not None:
        metric_cards.append(("Signal StdDev", _format_optional_number(result.signal_stddev)))
    if result.event_count is not None:
        metric_cards.append(("Events Used", str(result.event_count)))
    metric_html = "".join(
        f"<div class='metric-card'><span class='metric-label'>{html.escape(label)}</span>"
        f"<strong class='metric-value'>{html.escape(value)}</strong></div>"
        for label, value in metric_cards
    )
    trades_html = _build_trades_table(result)
    asset_breakdown_html = _build_asset_breakdown_table(asset_breakdown)
    risk_controls = _build_risk_controls(strategy)
    strategy_logic_html = _build_strategy_logic(strategy)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>NLP Backtest Report</title>
  <style>
    :root {{
      --bg: #f4efe7;
      --panel: rgba(255, 252, 246, 0.88);
      --panel-strong: #fffaf2;
      --text: #1f1b16;
      --muted: #6f6559;
      --line: #d7c8b5;
      --accent: #0d7a5f;
      --accent-soft: rgba(13, 122, 95, 0.14);
      --danger: #b24a3f;
      --shadow: 0 20px 40px rgba(72, 52, 32, 0.08);
      --radius: 24px;
    }}

    * {{
      box-sizing: border-box;
    }}

    body {{
      margin: 0;
      font-family: Georgia, "Times New Roman", serif;
      color: var(--text);
      background:
        radial-gradient(circle at top left, rgba(13, 122, 95, 0.12), transparent 28%),
        radial-gradient(circle at bottom right, rgba(178, 74, 63, 0.10), transparent 24%),
        linear-gradient(180deg, #f7f2ea 0%, #efe6d8 100%);
    }}

    .page {{
      max-width: 1200px;
      margin: 0 auto;
      padding: 40px 20px 64px;
    }}

    .hero {{
      background: linear-gradient(135deg, rgba(255, 250, 242, 0.95), rgba(248, 240, 228, 0.92));
      border: 1px solid rgba(215, 200, 181, 0.9);
      border-radius: 32px;
      padding: 32px;
      box-shadow: var(--shadow);
      margin-bottom: 24px;
    }}

    .eyebrow {{
      display: inline-block;
      letter-spacing: 0.16em;
      text-transform: uppercase;
      font-size: 12px;
      color: var(--muted);
      margin-bottom: 12px;
    }}

    h1, h2, h3 {{
      margin: 0;
      font-weight: 600;
    }}

    h1 {{
      font-size: clamp(34px, 5vw, 56px);
      line-height: 0.98;
      max-width: 11ch;
      margin-bottom: 16px;
    }}

    p {{
      margin: 0;
      color: var(--muted);
      line-height: 1.6;
    }}

    .hero-grid {{
      display: grid;
      grid-template-columns: 1.4fr 1fr;
      gap: 24px;
      align-items: end;
    }}

    .meta {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
      gap: 14px;
      margin-top: 24px;
    }}

    .meta-item {{
      background: rgba(255, 255, 255, 0.55);
      border: 1px solid rgba(215, 200, 181, 0.75);
      border-radius: 18px;
      padding: 14px 16px;
    }}

    .meta-label {{
      display: block;
      font-size: 11px;
      text-transform: uppercase;
      letter-spacing: 0.12em;
      color: var(--muted);
      margin-bottom: 8px;
    }}

    .meta-value {{
      color: var(--text);
      font-size: 16px;
    }}

    .layout {{
      display: grid;
      grid-template-columns: 1.2fr 0.8fr;
      gap: 24px;
      margin-top: 24px;
    }}

    .panel {{
      background: var(--panel);
      border: 1px solid rgba(215, 200, 181, 0.9);
      border-radius: var(--radius);
      box-shadow: var(--shadow);
      padding: 24px;
      backdrop-filter: blur(10px);
    }}

    .panel h2 {{
      font-size: 24px;
      margin-bottom: 16px;
    }}

    .metrics {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
      gap: 14px;
    }}

    .metric-card {{
      background: var(--panel-strong);
      border: 1px solid rgba(215, 200, 181, 0.95);
      border-radius: 18px;
      padding: 16px;
    }}

    .metric-label {{
      display: block;
      font-size: 12px;
      color: var(--muted);
      letter-spacing: 0.08em;
      text-transform: uppercase;
      margin-bottom: 10px;
    }}

    .metric-value {{
      font-size: 28px;
      line-height: 1;
    }}

    .strategy-block {{
      background: var(--panel-strong);
      border: 1px solid rgba(215, 200, 181, 0.95);
      border-radius: 18px;
      padding: 18px;
      margin-bottom: 14px;
    }}

    .strategy-label {{
      display: block;
      font-size: 12px;
      color: var(--muted);
      text-transform: uppercase;
      letter-spacing: 0.1em;
      margin-bottom: 8px;
    }}

    .chart-frame {{
      background: linear-gradient(180deg, rgba(255,255,255,0.72), rgba(248, 240, 228, 0.84));
      border: 1px solid rgba(215, 200, 181, 0.95);
      border-radius: 20px;
      padding: 16px;
    }}

    svg {{
      width: 100%;
      height: auto;
      display: block;
    }}

    .trades-table {{
      width: 100%;
      border-collapse: collapse;
      overflow: hidden;
      border-radius: 18px;
      background: var(--panel-strong);
    }}

    .trades-table th,
    .trades-table td {{
      padding: 14px 12px;
      text-align: left;
      border-bottom: 1px solid rgba(215, 200, 181, 0.9);
      font-size: 14px;
    }}

    .trades-table th {{
      font-size: 12px;
      text-transform: uppercase;
      letter-spacing: 0.08em;
      color: var(--muted);
    }}

    .positive {{
      color: var(--accent);
      font-weight: 600;
    }}

    .negative {{
      color: var(--danger);
      font-weight: 600;
    }}

    .empty {{
      padding: 20px;
      border: 1px dashed var(--line);
      border-radius: 18px;
      color: var(--muted);
      background: rgba(255,255,255,0.45);
    }}

    @media (max-width: 900px) {{
      .hero-grid,
      .layout {{
        grid-template-columns: 1fr;
      }}

      .page {{
        padding: 20px 14px 40px;
      }}

      .hero,
      .panel {{
        padding: 20px;
      }}
    }}
  </style>
</head>
<body>
  <div class="page">
    <section class="hero">
      <div class="hero-grid">
        <div>
          <span class="eyebrow">Natural Language Backtest</span>
          <h1>Strategy Report</h1>
          <p>{html.escape(strategy.raw_text)}</p>
        </div>
        <div class="chart-frame">
          {chart_svg}
        </div>
      </div>
      <div class="meta">
        <div class="meta-item"><span class="meta-label">Data Source</span><span class="meta-value">{html.escape(data_source)}</span></div>
        <div class="meta-item"><span class="meta-label">Date Range</span><span class="meta-value">{html.escape(str(rows[0]["date"]))} to {html.escape(str(rows[-1]["date"]))}</span></div>
        <div class="meta-item"><span class="meta-label">Rows</span><span class="meta-value">{len(rows)}</span></div>
          <div class="meta-item"><span class="meta-label">Generated</span><span class="meta-value">{datetime.now().strftime("%Y-%m-%d %H:%M:%S")}</span></div>
          <div class="meta-item"><span class="meta-label">Risk-Free Rate</span><span class="meta-value">{_format_optional_percent(result.risk_free_rate_pct)}</span></div>
      </div>
    </section>

    <section class="panel">
      <h2>Performance Snapshot</h2>
      <div class="metrics">
        {metric_html}
      </div>
    </section>

    <section class="layout">
      <div class="panel">
        <h2>Strategy Logic</h2>
        {strategy_logic_html}
        <div class="strategy-block">
          <span class="strategy-label">Risk Controls</span>
          <div>{html.escape(risk_controls)}</div>
        </div>
      </div>

      <div class="panel">
        <h2>Equity Curve</h2>
        <p>The chart tracks account equity over the full backtest window with entry and exit markers.</p>
        <div class="chart-frame" style="margin-top:16px;">
          {chart_svg}
        </div>
      </div>
    </section>

    <section class="panel">
      <h2>Drawdown</h2>
      <div class="chart-frame">
        {drawdown_svg}
      </div>
    </section>

    {'<section class="panel"><h2>Signal</h2><div class="chart-frame">' + signal_svg + '</div></section>' if result.signal_curve else ''}

    {'<section class="panel"><h2>Asset Breakdown</h2>' + asset_breakdown_html + '</section>' if asset_breakdown else ''}

    <section class="panel">
      <h2>Trades</h2>
      {trades_html}
    </section>
  </div>
</body>
</html>
"""


def _build_trades_table(result: BacktestResult) -> str:
    if not result.trades:
        return "<div class='empty'>No trades were taken for this strategy and dataset.</div>"

    rows_html = []
    show_symbol = any(trade.symbol for trade in result.trades)
    for trade in result.trades:
        pnl_class = "positive" if trade.pnl > 0 else "negative" if trade.pnl < 0 else ""
        return_class = "positive" if trade.return_pct > 0 else "negative" if trade.return_pct < 0 else ""
        symbol_cell = f"<td>{html.escape(trade.symbol or '-')}</td>" if show_symbol else ""
        rows_html.append(
            "<tr>"
            f"<td>{html.escape(trade.entry_date)}</td>"
            f"{symbol_cell}"
            f"<td>{html.escape(trade.side)}</td>"
            f"<td>{html.escape(trade.exit_date)}</td>"
            f"<td>{_format_currency(trade.entry_price)}</td>"
            f"<td>{_format_currency(trade.exit_price)}</td>"
            f"<td class='{pnl_class}'>{_format_currency(trade.pnl)}</td>"
            f"<td class='{return_class}'>{_format_percent(trade.return_pct)}</td>"
            f"<td>{trade.bars_held}</td>"
            f"<td>{html.escape(trade.exit_reason.replace('_', ' '))}</td>"
            "</tr>"
        )

    return (
        "<table class='trades-table'>"
        "<thead><tr>"
        "<th>Entry Date</th>"
        + ("<th>Symbol</th>" if show_symbol else "")
        + "<th>Side</th><th>Exit Date</th><th>Entry</th><th>Exit</th><th>PnL</th><th>Return</th><th>Bars Held</th><th>Exit Reason</th>"
        "</tr></thead>"
        f"<tbody>{''.join(rows_html)}</tbody></table>"
    )


def _build_asset_breakdown_table(asset_breakdown: list[AssetBacktestSummary]) -> str:
    rows_html = []
    for asset in asset_breakdown:
        return_class = "positive" if asset.total_return_pct > 0 else "negative" if asset.total_return_pct < 0 else ""
        rows_html.append(
            "<tr>"
            f"<td>{html.escape(asset.symbol)}</td>"
            f"<td>{asset.weight_pct:.2f}%</td>"
            f"<td>{_format_currency(asset.allocated_cash)}</td>"
            f"<td class='{return_class}'>{_format_percent(asset.total_return_pct)}</td>"
            f"<td>{_format_currency(asset.final_equity)}</td>"
            f"<td>{asset.trade_count}</td>"
            "</tr>"
        )
    return (
        "<table class='trades-table'>"
        "<thead><tr><th>Symbol</th><th>Weight</th><th>Allocated Cash</th><th>Total Return</th><th>Final Equity</th><th>Trades</th></tr></thead>"
        f"<tbody>{''.join(rows_html)}</tbody></table>"
    )


def _build_equity_chart(
    equity_curve: list[tuple[str, float]],
    benchmark_equity_curve: list[tuple[str, float]],
    trades,
) -> str:
    width = 760
    height = 320
    padding_top = 18
    padding_right = 22
    padding_bottom = 34
    padding_left = 58
    plot_width = width - padding_left - padding_right
    plot_height = height - padding_top - padding_bottom

    if not equity_curve:
        return f"<svg viewBox='0 0 {width} {height}'><text x='50%' y='50%' text-anchor='middle'>No equity data</text></svg>"

    values = [equity for _, equity in equity_curve] + [equity for _, equity in benchmark_equity_curve]
    min_value = min(values)
    max_value = max(values)
    if min_value == max_value:
        min_value -= 1
        max_value += 1

    def x_pos(index: int) -> float:
        if len(equity_curve) == 1:
            return padding_left + (plot_width / 2)
        return padding_left + (index / (len(equity_curve) - 1)) * plot_width

    def y_pos(value: float) -> float:
        normalized = (value - min_value) / (max_value - min_value)
        return padding_top + (1 - normalized) * plot_height

    line_points = " ".join(f"{x_pos(index):.2f},{y_pos(value):.2f}" for index, (_, value) in enumerate(equity_curve))
    area_points = (
        f"{padding_left:.2f},{padding_top + plot_height:.2f} "
        + line_points
        + f" {padding_left + plot_width:.2f},{padding_top + plot_height:.2f}"
    )
    benchmark_points = " ".join(
        f"{x_pos(index):.2f},{y_pos(value):.2f}" for index, (_, value) in enumerate(benchmark_equity_curve)
    )
    equity_by_date = {trade_date: equity for trade_date, equity in equity_curve}
    entry_markers = []
    exit_markers = []
    date_to_index = {trade_date: idx for idx, (trade_date, _) in enumerate(equity_curve)}
    for trade in trades:
        if trade.entry_date in date_to_index and trade.entry_date in equity_by_date:
            entry_markers.append(
                f"<circle cx='{x_pos(date_to_index[trade.entry_date]):.2f}' cy='{y_pos(equity_by_date[trade.entry_date]):.2f}' r='5' fill='#0d7a5f' stroke='white' stroke-width='2' />"
            )
        if trade.exit_date in date_to_index and trade.exit_date in equity_by_date:
            exit_markers.append(
                f"<circle cx='{x_pos(date_to_index[trade.exit_date]):.2f}' cy='{y_pos(equity_by_date[trade.exit_date]):.2f}' r='5' fill='#b24a3f' stroke='white' stroke-width='2' />"
            )

    first_date = html.escape(equity_curve[0][0])
    last_date = html.escape(equity_curve[-1][0])
    min_label = _format_currency(min_value)
    max_label = _format_currency(max_value)

    return f"""
<svg viewBox="0 0 {width} {height}" role="img" aria-label="Equity curve">
  <defs>
    <linearGradient id="areaFill" x1="0" x2="0" y1="0" y2="1">
      <stop offset="0%" stop-color="rgba(13,122,95,0.38)" />
      <stop offset="100%" stop-color="rgba(13,122,95,0.02)" />
    </linearGradient>
  </defs>
  <rect x="0" y="0" width="{width}" height="{height}" rx="18" fill="rgba(255,255,255,0.28)" />
  <line x1="{padding_left}" y1="{padding_top + plot_height}" x2="{padding_left + plot_width}" y2="{padding_top + plot_height}" stroke="#c7b49c" stroke-width="1.2" />
  <line x1="{padding_left}" y1="{padding_top}" x2="{padding_left}" y2="{padding_top + plot_height}" stroke="#c7b49c" stroke-width="1.2" />
  <text x="{padding_left}" y="{height - 10}" font-size="12" fill="#6f6559">{first_date}</text>
  <text x="{padding_left + plot_width}" y="{height - 10}" text-anchor="end" font-size="12" fill="#6f6559">{last_date}</text>
  <text x="8" y="{padding_top + 10}" font-size="12" fill="#6f6559">{html.escape(max_label)}</text>
  <text x="8" y="{padding_top + plot_height}" font-size="12" fill="#6f6559">{html.escape(min_label)}</text>
  <polygon points="{area_points}" fill="url(#areaFill)" />
  {'<polyline points="' + benchmark_points + '" fill="none" stroke="#c88631" stroke-width="3" stroke-dasharray="8 8" stroke-linecap="round" stroke-linejoin="round" />' if benchmark_points else ''}
  <polyline points="{line_points}" fill="none" stroke="#0d7a5f" stroke-width="4" stroke-linecap="round" stroke-linejoin="round" />
  {''.join(entry_markers)}
  {''.join(exit_markers)}
</svg>
"""


def _build_drawdown_chart(drawdown_curve: list[tuple[str, float]]) -> str:
    width = 760
    height = 240
    padding_top = 18
    padding_right = 22
    padding_bottom = 34
    padding_left = 58
    plot_width = width - padding_left - padding_right
    plot_height = height - padding_top - padding_bottom
    if not drawdown_curve:
        return f"<svg viewBox='0 0 {width} {height}'></svg>"

    values = [value for _, value in drawdown_curve]
    min_value = min(values)
    max_value = max(values)
    if min_value == max_value:
        min_value -= 1
        max_value += 1

    def x_pos(index: int) -> float:
        if len(drawdown_curve) == 1:
            return padding_left + (plot_width / 2)
        return padding_left + (index / (len(drawdown_curve) - 1)) * plot_width

    def y_pos(value: float) -> float:
        normalized = (value - min_value) / (max_value - min_value)
        return padding_top + (1 - normalized) * plot_height

    line_points = " ".join(f"{x_pos(index):.2f},{y_pos(value):.2f}" for index, (_, value) in enumerate(drawdown_curve))
    area_points = (
        f"{padding_left:.2f},{padding_top + plot_height:.2f} "
        + line_points
        + f" {padding_left + plot_width:.2f},{padding_top + plot_height:.2f}"
    )
    return f"""
<svg viewBox="0 0 {width} {height}" role="img" aria-label="Drawdown curve">
  <line x1="{padding_left}" y1="{padding_top + plot_height}" x2="{padding_left + plot_width}" y2="{padding_top + plot_height}" stroke="#c7b49c" stroke-width="1.2" />
  <polygon points="{area_points}" fill="rgba(178,74,63,0.18)" />
  <polyline points="{line_points}" fill="none" stroke="#b24a3f" stroke-width="3" stroke-linecap="round" stroke-linejoin="round" />
</svg>
"""


def _format_currency(value: float) -> str:
    return f"${value:,.2f}"


def _format_percent(value: float) -> str:
    return f"{value:.2f}%"


def _format_optional_percent(value: float | None) -> str:
    return "N/A" if value is None else _format_percent(value)


def _format_optional_number(value: float | None) -> str:
    return "N/A" if value is None else f"{value:.2f}"


def _build_risk_controls(strategy: StrategySpec) -> str:
    controls: list[str] = []
    if strategy.strategy_type == "politician_copy":
        return f"enter {strategy.disclosure_delay_days or 1} trading day(s) after disclosure, then hold {strategy.max_holding_days or 30} days or until a later disclosed sell"
    if strategy.strategy_type == "news_keyword":
        return (
            f"enter {strategy.news_entry_delay_days or 1} trading day(s) after a news spike, "
            f"then hold {strategy.max_holding_days or 10} trading days"
        )
    if strategy.stop_loss_pct is not None:
        controls.append(f"stop loss {strategy.stop_loss_pct:.2f}%")
    if strategy.take_profit_pct is not None:
        controls.append(f"take profit {strategy.take_profit_pct:.2f}%")
    if strategy.max_holding_days is not None:
        controls.append(f"max hold {strategy.max_holding_days} bars")
    if strategy.strategy_type == "ranking":
        if strategy.ranking_cash_buffer_pct is not None:
            controls.append(f"cash buffer {strategy.ranking_cash_buffer_pct:.2f}%")
        if strategy.ranking_max_position_pct is not None:
            controls.append(f"max per name {strategy.ranking_max_position_pct:.2f}%")
    return ", ".join(controls) if controls else "none"


def _format_sizing(mode: str, value: float | None) -> str:
    return mode if value is None else f"{mode} ({value})"


def _build_strategy_logic(strategy: StrategySpec) -> str:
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
        pair_direction = (
            f"Long {strategy.pair_base_symbol} / Short {strategy.pair_quote_symbol}"
            if strategy.side == "long"
            else f"Short {strategy.pair_base_symbol} / Long {strategy.pair_quote_symbol}"
        )
        blocks = [
            ("Type", "Pairs trading"),
            ("Pair", pair_direction),
            (
                "Signal",
                f"{strategy.pair_zscore_period} day {signal_name} entry {strategy.pair_entry_zscore} / exit {strategy.pair_exit_zscore}",
            ),
        ]
        if strategy.pair_bollinger_stddev is not None:
            blocks.append(("Bands", f"{strategy.pair_bollinger_stddev:.2f} standard deviations"))
        if strategy.pair_hedge_ratio_period is not None:
            blocks.append(("Hedge Ratio", f"{strategy.pair_hedge_ratio_period} day rolling hedge ratio"))
    elif strategy.strategy_type == "relative_strength":
        blocks = [
            ("Type", "Relative strength"),
            ("Trade", f"{strategy.side} {strategy.rs_trade_symbol} versus {strategy.rs_reference_symbol}"),
            (
                "Signal",
                f"{strategy.rs_period} day relative strength entry {strategy.rs_entry_threshold}% / exit {strategy.rs_exit_threshold}%",
            ),
        ]
    elif strategy.strategy_type == "leader_laggard":
        blocks = [
            ("Type", "Leader laggard"),
            ("Trade", f"{strategy.side} {strategy.rs_trade_symbol} when {strategy.rs_reference_symbol} leads"),
            (
                "Signal",
                f"{strategy.rs_period} day leader-laggard gap entry {strategy.rs_entry_threshold}% / exit {strategy.rs_exit_threshold}%",
            ),
        ]
    elif strategy.strategy_type == "ranking":
        blocks = [
            ("Type", "Ranking rotation"),
            ("Universe", ", ".join(strategy.ranking_universe)),
            (
                "Selection",
                f"Top {strategy.ranking_top_n} strongest by {strategy.ranking_period} day momentum"
                if not strategy.ranking_bottom_n
                else f"Top {strategy.ranking_top_n} and short bottom {strategy.ranking_bottom_n} by {strategy.ranking_period} day momentum"
            ),
            ("Rebalance", str(strategy.ranking_rebalance_frequency)),
        ]
        if strategy.ranking_cash_buffer_pct is not None:
            blocks.append(("Cash Buffer", f"{strategy.ranking_cash_buffer_pct:.2f}%"))
        if strategy.ranking_max_position_pct is not None:
            blocks.append(("Max Per Name", f"{strategy.ranking_max_position_pct:.2f}%"))
    elif strategy.strategy_type == "basket_pattern":
        signal_name_map = {
            "open_green_streak": "open green",
            "open_red_streak": "open red",
            "green_day_streak": "green day",
            "red_day_streak": "red day",
        }
        blocks = [
            ("Type", "Basket pattern"),
            ("Alias", str(strategy.basket_alias)),
            ("Universe", ", ".join(strategy.basket_universe)),
            (
                "Entry",
                f"All names {signal_name_map.get(strategy.basket_signal_kind, str(strategy.basket_signal_kind))} {strategy.basket_streak_length} days in a row",
            ),
            (
                "Exit",
                (
                    f"Any name {signal_name_map.get(strategy.basket_exit_signal_kind, str(strategy.basket_exit_signal_kind))} {strategy.basket_exit_streak_length} days in a row"
                    if strategy.basket_exit_signal_kind is not None and strategy.basket_exit_streak_length is not None
                    else "Entry pattern breaks"
                ),
            ),
        ]
    elif strategy.strategy_type == "single_asset_pattern":
        signal_name_map = {
            "open_green_streak": "open green",
            "open_red_streak": "open red",
            "green_day_streak": "green day",
            "red_day_streak": "red day",
        }
        blocks = [
            ("Type", "Single-asset pattern"),
            ("Symbol", str(strategy.pattern_symbol)),
            (
                "Entry",
                f"{signal_name_map.get(strategy.pattern_signal_kind, str(strategy.pattern_signal_kind))} {strategy.pattern_streak_length} days in a row",
            ),
            (
                "Exit",
                (
                    f"{signal_name_map.get(strategy.pattern_exit_signal_kind, str(strategy.pattern_exit_signal_kind))} {strategy.pattern_exit_streak_length} days in a row"
                    if strategy.pattern_exit_signal_kind is not None and strategy.pattern_exit_streak_length is not None
                    else "Entry pattern breaks"
                ),
            ),
        ]
    elif strategy.strategy_type == "buy_and_hold":
        blocks = [
            ("Type", "Buy and hold"),
            ("Universe" if strategy.hold_universe and len(strategy.hold_universe) > 1 else "Symbol", ", ".join(strategy.hold_universe) if strategy.hold_universe and len(strategy.hold_universe) > 1 else str(strategy.hold_symbol)),
            ("Entry", "First bar of the dataset"),
            ("Exit", "Final bar of the dataset"),
        ]
        if strategy.hold_universe and len(strategy.hold_universe) > 1:
            blocks.append(("Allocation", "Equal split across the named symbols"))
    elif strategy.strategy_type == "dca":
        contribution_value = (
            f"${strategy.dca_amount_value:.2f}"
            if strategy.dca_amount_mode == "dollars"
            else f"{strategy.dca_amount_value:.4f} shares"
        )
        blocks = [
            ("Type", "Recurring investing"),
            ("Symbol", str(strategy.dca_symbol)),
            ("Contribution", contribution_value),
            ("Frequency", str(strategy.dca_frequency)),
            ("Start", strategy.dca_start_date or "dataset start"),
            ("Exit", "Hold until final bar"),
        ]
    elif strategy.strategy_type == "politician_copy":
        blocks = [
            ("Type", "Politician copy trading"),
            ("Actor", str(strategy.politician_name)),
            ("Action", f"Follow disclosed {strategy.politician_trade_action}s"),
            ("Delay", f"{strategy.disclosure_delay_days or 1} trading day(s) after disclosure"),
            ("Hold", f"{strategy.max_holding_days or 30} days or until a later disclosed sell"),
            ("Data", strategy.politician_data_path or "data/politician_trades.csv"),
        ]
    elif strategy.strategy_type == "news_keyword":
        sentiment_text = "any tone" if (strategy.news_sentiment or "any") == "any" else f"{strategy.news_sentiment} tone only"
        blocks = [
            ("Type", "Keyword news event"),
            ("Trade", f"Long {strategy.news_symbol}"),
            ("Keyword", str(strategy.news_keyword)),
            ("Signal", f"News mentions above {strategy.news_spike_threshold}x the {strategy.news_lookback_days} day average"),
            ("Sentiment", sentiment_text),
            ("Delay", f"{strategy.news_entry_delay_days or 1} trading day(s) after the spike"),
            ("Hold", f"{strategy.max_holding_days or 10} trading days"),
        ]
    elif strategy.side == "both":
        blocks = [
            ("Long Entry", " AND ".join(condition.label for condition in strategy.long_entry_conditions)),
            ("Long Exit", " OR ".join(condition.label for condition in strategy.long_exit_conditions)),
            ("Short Entry", " AND ".join(condition.label for condition in strategy.short_entry_conditions)),
            ("Short Exit", " OR ".join(condition.label for condition in strategy.short_exit_conditions)),
        ]
    else:
        blocks = [
            ("Entry", " AND ".join(condition.label for condition in strategy.entry_conditions)),
            ("Exit", " OR ".join(condition.label for condition in strategy.exit_conditions)),
        ]
    return "".join(
        f"<div class='strategy-block'><span class='strategy-label'>{html.escape(label)}</span><div>{html.escape(text)}</div></div>"
        for label, text in blocks
    )


def _build_signal_chart(
    signal_curve: list[tuple[str, float]],
    signal_label: str | None,
    entry_level: float | None,
    exit_level: float | None,
) -> str:
    width = 760
    height = 240
    padding_top = 18
    padding_right = 22
    padding_bottom = 34
    padding_left = 58
    plot_width = width - padding_left - padding_right
    plot_height = height - padding_top - padding_bottom
    if not signal_curve:
        return f"<svg viewBox='0 0 {width} {height}'></svg>"

    values = [value for _, value in signal_curve]
    if entry_level is not None:
        values.append(entry_level)
    if exit_level is not None:
        values.append(exit_level)
    min_value = min(values)
    max_value = max(values)
    if min_value == max_value:
        min_value -= 1
        max_value += 1

    def x_pos(index: int) -> float:
        if len(signal_curve) == 1:
            return padding_left + (plot_width / 2)
        return padding_left + (index / (len(signal_curve) - 1)) * plot_width

    def y_pos(value: float) -> float:
        normalized = (value - min_value) / (max_value - min_value)
        return padding_top + (1 - normalized) * plot_height

    line_points = " ".join(f"{x_pos(index):.2f},{y_pos(value):.2f}" for index, (_, value) in enumerate(signal_curve))
    entry_line = (
        f"<line x1='{padding_left}' y1='{y_pos(entry_level):.2f}' x2='{padding_left + plot_width}' y2='{y_pos(entry_level):.2f}' stroke='#0d7a5f' stroke-width='2' stroke-dasharray='6 6' />"
        if entry_level is not None
        else ""
    )
    exit_line = (
        f"<line x1='{padding_left}' y1='{y_pos(exit_level):.2f}' x2='{padding_left + plot_width}' y2='{y_pos(exit_level):.2f}' stroke='#b24a3f' stroke-width='2' stroke-dasharray='6 6' />"
        if exit_level is not None
        else ""
    )
    label = html.escape(signal_label or "Signal")
    return f"""
<svg viewBox="0 0 {width} {height}" role="img" aria-label="{label}">
  <line x1="{padding_left}" y1="{padding_top + plot_height}" x2="{padding_left + plot_width}" y2="{padding_top + plot_height}" stroke="#c7b49c" stroke-width="1.2" />
  <line x1="{padding_left}" y1="{padding_top}" x2="{padding_left}" y2="{padding_top + plot_height}" stroke="#c7b49c" stroke-width="1.2" />
  {entry_line}
  {exit_line}
  <polyline points="{line_points}" fill="none" stroke="#325c9a" stroke-width="3" stroke-linecap="round" stroke-linejoin="round" />
  <text x="{padding_left}" y="14" font-size="12" fill="#6f6559">{label}</text>
</svg>
"""
