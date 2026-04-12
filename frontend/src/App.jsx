import { useEffect, useRef, useState } from "react";

const EXAMPLE_STRATEGY =
  "Buy when the 10 day SMA crosses above the 20 day SMA and RSI is below 65. Sell when the 10 day SMA crosses below the 20 day SMA or RSI is above 75.";

export function App() {
  const [form, setForm] = useState({
    strategy_name: "Momentum Cross Demo",
    strategy: EXAMPLE_STRATEGY,
    use_llm: true,
    llm_provider: "ollama",
    llm_compiler: "python",
    llm_model: "",
    symbol: "",
    start: "",
    end: "",
    benchmark_symbol: "SPY",
    risk_free_rate_pct: "0",
    commission_pct: "0.05",
    slippage_bps: "5",
    position_sizing_mode: "all_in",
    position_sizing_value: "",
    portfolio_allocation_mode: "equal_weight",
    portfolio_weights: "",
    rebalance_frequency: "none",
    ranking_cash_buffer_pct: "",
    ranking_max_position_pct: "",
    politician_data_path: "",
    cash: "10000",
  });
  const [result, setResult] = useState(null);
  const [history, setHistory] = useState([]);
  const [selectedRunIds, setSelectedRunIds] = useState([]);
  const [comparisonRuns, setComparisonRuns] = useState([]);
  const [politicianDatasets, setPoliticianDatasets] = useState([]);
  const [backendHealth, setBackendHealth] = useState({ status: "unknown", politician_auto_sync_available: false });
  const [importFormat, setImportFormat] = useState("generic");
  const [importDatasetName, setImportDatasetName] = useState("");
  const [importSourceLabel, setImportSourceLabel] = useState("");
  const [importFile, setImportFile] = useState(null);
  const [importPreview, setImportPreview] = useState([]);
  const [importMessage, setImportMessage] = useState("");
  const [isImporting, setIsImporting] = useState(false);
  const [error, setError] = useState("");
  const [isLoading, setIsLoading] = useState(false);
  const [showAdvanced, setShowAdvanced] = useState(false);

  const preferredPoliticianDataset =
    politicianDatasets.find((dataset) => !dataset.is_default) || politicianDatasets[0] || null;
  const activePoliticianDataset =
    politicianDatasets.find((dataset) => dataset.path === form.politician_data_path) ||
    (form.politician_data_path ? null : preferredPoliticianDataset);
  const visiblePoliticianNames = activePoliticianDataset?.politicians?.slice(0, 8) || [];
  const hiddenPoliticianCount = Math.max((activePoliticianDataset?.politicians?.length || 0) - visiblePoliticianNames.length, 0);
  const activeDatasetKind = getPoliticianDatasetKind(activePoliticianDataset?.path, activePoliticianDataset?.is_default);

  useEffect(() => {
    void refreshHistory();
    void refreshPoliticianDatasets();
    void refreshBackendHealth();
  }, []);

  async function handleSubmit(event) {
    event.preventDefault();
    setIsLoading(true);
    setError("");

    try {
      const shouldLetBackendAutoResolvePoliticianDataset =
        backendHealth.politician_auto_sync_available && /copy|track|follow|replicate/i.test(form.strategy);
      const response = await fetch("/api/backtest", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          ...form,
          politician_data_path: shouldLetBackendAutoResolvePoliticianDataset ? "" : form.politician_data_path,
          cash: Number(form.cash),
          risk_free_rate_pct: Number(form.risk_free_rate_pct),
          commission_pct: Number(form.commission_pct),
          slippage_bps: Number(form.slippage_bps),
          position_sizing_value: form.position_sizing_value === "" ? null : Number(form.position_sizing_value),
          ranking_cash_buffer_pct: form.ranking_cash_buffer_pct === "" ? null : Number(form.ranking_cash_buffer_pct),
          ranking_max_position_pct: form.ranking_max_position_pct === "" ? null : Number(form.ranking_max_position_pct),
        }),
      });
      const payload = await response.json();
      if (!response.ok) {
        throw new Error(payload.error || "Backtest failed");
      }
      setResult(payload);
      void refreshHistory();
      if (payload.run_summary?.run_id) {
        void loadComparisonRuns([payload.run_summary.run_id]);
      }
    } catch (requestError) {
      setError(requestError.message);
    } finally {
      setIsLoading(false);
    }
  }

  function updateField(key, value) {
    setForm((current) => ({ ...current, [key]: value }));
  }

  async function refreshHistory() {
    const response = await fetch("/api/history");
    if (!response.ok) return;
    const payload = await response.json();
    setHistory(payload);
  }

  async function refreshBackendHealth() {
    const response = await fetch("/api/health");
    if (!response.ok) return;
    const payload = await response.json();
    setBackendHealth(payload);
  }

  async function refreshPoliticianDatasets() {
    const response = await fetch("/api/politician-datasets");
    if (!response.ok) return;
    const payload = await response.json();
    setPoliticianDatasets(payload);
  }

  async function handlePoliticianImport(event) {
    event.preventDefault();
    if (!importFile) {
      setError("Choose a disclosure CSV to import first");
      return;
    }
    setIsImporting(true);
    setError("");
    setImportMessage("");
    try {
      const body = new FormData();
      body.append("file", importFile);
      body.append("format", importFormat);
      if (importDatasetName.trim()) body.append("dataset_name", importDatasetName.trim());
      if (importSourceLabel.trim()) body.append("source_label", importSourceLabel.trim());
      const response = await fetch("/api/politician-import", {
        method: "POST",
        body,
      });
      const payload = await response.json();
      if (!response.ok) {
        throw new Error(payload.error || "Could not import the disclosure file");
      }
      setImportPreview(payload.preview || []);
      setPoliticianDatasets(payload.datasets || []);
      setImportMessage(`Imported ${payload.dataset.row_count} disclosure rows into ${payload.dataset.name}.`);
      updateField("politician_data_path", payload.dataset.path);
      setImportDatasetName("");
      setImportSourceLabel("");
      setImportFile(null);
    } catch (requestError) {
      setError(requestError.message);
    } finally {
      setIsImporting(false);
    }
  }

  function usePoliticianDataset(path) {
    updateField("politician_data_path", path);
    const matched = politicianDatasets.find((dataset) => dataset.path === path);
    setImportMessage(
      matched
        ? `Using ${matched.name} with ${matched.row_count} rows and ${matched.politicians?.length || 0} politician names.`
        : `Using politician dataset at ${path}`,
    );
  }

  function clearPoliticianDatasetSelection() {
    updateField("politician_data_path", "");
    setImportMessage("Cleared the manual politician dataset selection. The backend can now auto-sync based on the prompt.");
  }

  async function deleteHistoryItem(runId) {
    const confirmed = window.confirm("Delete this saved strategy run?");
    if (!confirmed) return;
    const response = await fetch(`/api/history/${runId}`, { method: "DELETE" });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
      setError(payload.error || "Could not delete the saved run");
      return;
    }
    setError("");
    setHistory((current) => current.filter((item) => item.run_id !== runId));
    const nextSelected = selectedRunIds.filter((item) => item !== runId);
    setSelectedRunIds(nextSelected);
    await loadComparisonRuns(nextSelected);
    if (result?.run_summary?.run_id === runId) {
      setResult(null);
    }
  }

  async function clearSavedHistory() {
    if (!history.length) return;
    const confirmed = window.confirm("Clear all saved strategy runs and comparison snapshots?");
    if (!confirmed) return;
    const response = await fetch("/api/history", { method: "DELETE" });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
      setError(payload.error || "Could not clear saved runs");
      return;
    }
    setError("");
    setHistory([]);
    setSelectedRunIds([]);
    setComparisonRuns([]);
    setResult(null);
  }

  function loadHistoryItem(item) {
    setForm((current) => ({
      ...current,
      strategy: item.strategy_text,
      strategy_name: item.strategy_name || current.strategy_name,
      symbol: item.symbol || current.symbol,
      benchmark_symbol: item.benchmark_symbol || current.benchmark_symbol,
      start: item.date_start,
      end: item.date_end,
      position_sizing_mode: item.position_sizing_mode,
      position_sizing_value: item.position_sizing_value == null ? "" : String(item.position_sizing_value),
      portfolio_allocation_mode: item.portfolio_allocation_mode || "equal_weight",
      portfolio_weights: item.portfolio_weights_text || "",
      rebalance_frequency: item.rebalance_frequency || "none",
      ranking_cash_buffer_pct: item.ranking_cash_buffer_pct == null ? "" : String(item.ranking_cash_buffer_pct),
      ranking_max_position_pct: item.ranking_max_position_pct == null ? "" : String(item.ranking_max_position_pct),
      use_llm: current.use_llm,
      llm_provider: current.llm_provider,
      llm_model: current.llm_model,
    }));
  }

  async function toggleCompareRun(item) {
    const nextIds = selectedRunIds.includes(item.run_id)
      ? selectedRunIds.filter((runId) => runId !== item.run_id)
      : [...selectedRunIds, item.run_id].slice(-3);
    setSelectedRunIds(nextIds);
    await loadComparisonRuns(nextIds);
  }

  async function loadComparisonRuns(runIds) {
    if (!runIds.length) {
      setComparisonRuns([]);
      return;
    }
    const snapshots = await Promise.all(
      runIds.map(async (runId) => {
        const response = await fetch(`/api/history/${runId}`);
        if (!response.ok) return null;
        return response.json();
      }),
    );
    setComparisonRuns(snapshots.filter(Boolean));
  }

  return (
    <div className="app-shell">
      <section className="hero">
        <div className="hero-copy">
          <span className="eyebrow">Natural Language Strategy Lab</span>
          <h1>Describe the idea. Iterate from the response.</h1>
          <p>
            The app now defaults to an LLM-first workflow: type the trading idea in plain English,
            see how it interprets the prompt, and refine from there.
          </p>
        </div>
        <div className="hero-card">
          <div className="hero-stat">
            <span>Input</span>
            <strong>One prompt-first idea box</strong>
          </div>
          <div className="hero-stat">
            <span>Output</span>
            <strong>Interpretation, chart, metrics, trades</strong>
          </div>
        </div>
      </section>

      <main className="content-grid">
        <section className="panel form-panel">
          <h2>Run Backtest</h2>
          <form onSubmit={handleSubmit}>
            <div className="field-row single-row">
              <label>
                Strategy Name
                <input
                  value={form.strategy_name}
                  onChange={(event) => updateField("strategy_name", event.target.value)}
                  placeholder="My regime switch idea"
                />
              </label>
            </div>

            <label>
              Strategy Idea
              <textarea
                value={form.strategy}
                onChange={(event) => updateField("strategy", event.target.value)}
                rows={7}
                placeholder="Describe the trade idea in plain English. Example: Buy MAG 7 every time it opens in the green 2 days in a row."
              />
            </label>

            <div className="prompt-hint">
              <strong>Prompt-first mode is on.</strong> Mention symbols, baskets, dates, or cash in the idea when you can.
              Advanced settings are optional overrides if you want tighter control.
            </div>

            <button
              type="button"
              className="secondary-button"
              onClick={() => setShowAdvanced((current) => !current)}
            >
              {showAdvanced ? "Hide advanced settings" : "Show advanced settings"}
            </button>

            {showAdvanced ? (
              <div className="advanced-panel">
                <div className="field-row">
                  <label>
                    LLM Provider
                    <select
                      value={form.llm_provider}
                      onChange={(event) => updateField("llm_provider", event.target.value)}
                    >
                      <option value="ollama">Ollama</option>
                      <option value="openai">OpenAI</option>
                    </select>
                  </label>

                  <label>
                    LLM Compiler
                    <select
                      value={form.llm_compiler}
                      onChange={(event) => updateField("llm_compiler", event.target.value)}
                    >
                      <option value="dsl">DSL</option>
                      <option value="python">Python (Experimental)</option>
                    </select>
                  </label>

                  <label>
                    LLM Model
                    <input
                      value={form.llm_model}
                      onChange={(event) => updateField("llm_model", event.target.value)}
                      placeholder="Optional, defaults in backend"
                    />
                  </label>

                  <label>
                    Symbol Override
                    <input
                      value={form.symbol}
                      onChange={(event) => updateField("symbol", event.target.value)}
                      placeholder="Optional"
                    />
                  </label>
                </div>

                <div className="field-row">
                  <label>
                    Start
                    <input
                      type="date"
                      value={form.start}
                      onChange={(event) => updateField("start", event.target.value)}
                    />
                  </label>

                  <label>
                    End
                    <input
                      type="date"
                      value={form.end}
                      onChange={(event) => updateField("end", event.target.value)}
                    />
                  </label>

                  <label>
                    Benchmark
                    <input
                      value={form.benchmark_symbol}
                      onChange={(event) => updateField("benchmark_symbol", event.target.value)}
                      placeholder="SPY"
                    />
                  </label>
                </div>

                <div className="field-row">
                  <label>
                    Starting Cash
                    <input
                      type="number"
                      value={form.cash}
                      onChange={(event) => updateField("cash", event.target.value)}
                    />
                  </label>

                  <label>
                    Risk-Free Rate %
                    <input
                      type="number"
                      step="0.01"
                      value={form.risk_free_rate_pct}
                      onChange={(event) => updateField("risk_free_rate_pct", event.target.value)}
                    />
                  </label>

                  <label>
                    Commission %
                    <input
                      type="number"
                      step="0.01"
                      value={form.commission_pct}
                      onChange={(event) => updateField("commission_pct", event.target.value)}
                    />
                  </label>

                  <label>
                    Slippage Bps
                    <input
                      type="number"
                      step="0.1"
                      value={form.slippage_bps}
                      onChange={(event) => updateField("slippage_bps", event.target.value)}
                    />
                  </label>
                </div>

                <div className="field-row">
                  <label>
                    Sizing Mode
                    <select
                      value={form.position_sizing_mode}
                      onChange={(event) => updateField("position_sizing_mode", event.target.value)}
                    >
                      <option value="all_in">All in</option>
                      <option value="fixed_percent">Fixed percent</option>
                      <option value="fixed_dollar">Fixed dollar</option>
                      <option value="risk_per_trade">Risk per trade</option>
                    </select>
                  </label>

                  <label>
                    Sizing Value
                    <input
                      type="number"
                      step="0.01"
                      value={form.position_sizing_value}
                      onChange={(event) => updateField("position_sizing_value", event.target.value)}
                      placeholder="Optional"
                    />
                  </label>

                  <label>
                    Portfolio Allocation
                    <select
                      value={form.portfolio_allocation_mode}
                      onChange={(event) => updateField("portfolio_allocation_mode", event.target.value)}
                    >
                      <option value="equal_weight">Equal weight</option>
                      <option value="custom_weight">Custom weight</option>
                    </select>
                  </label>

                  <label>
                    Portfolio Weights
                    <input
                      value={form.portfolio_weights}
                      onChange={(event) => updateField("portfolio_weights", event.target.value)}
                      placeholder="AAPL:50,MSFT:30,NVDA:20"
                    />
                  </label>
                </div>

                <div className="field-row">
                  <label>
                    Rebalance
                    <select
                      value={form.rebalance_frequency}
                      onChange={(event) => updateField("rebalance_frequency", event.target.value)}
                    >
                      <option value="none">None</option>
                      <option value="weekly">Weekly</option>
                      <option value="monthly">Monthly</option>
                    </select>
                  </label>

                  <label>
                    Ranking Cash Buffer %
                    <input
                      type="number"
                      step="0.1"
                      value={form.ranking_cash_buffer_pct}
                      onChange={(event) => updateField("ranking_cash_buffer_pct", event.target.value)}
                      placeholder="Optional"
                    />
                  </label>

                  <label>
                    Ranking Max / Name %
                    <input
                      type="number"
                      step="0.1"
                      value={form.ranking_max_position_pct}
                      onChange={(event) => updateField("ranking_max_position_pct", event.target.value)}
                      placeholder="Optional"
                    />
                  </label>

                  <label>
                    Politician Data CSV
                    <input
                      value={form.politician_data_path}
                      onChange={(event) => updateField("politician_data_path", event.target.value)}
                      placeholder="Optional, defaults to data/politician_trades.csv"
                    />
                  </label>
                </div>
              </div>
            ) : null}

            <button type="submit" disabled={isLoading}>
              {isLoading ? "Running..." : "Run backtest"}
            </button>
          </form>

          {error ? <div className="error-banner">{error}</div> : null}

          {result ? (
            <div className="inline-results">
              <div className="section-heading compact-heading">
                <div>
                  <span className="eyebrow">Chart</span>
                  <h2>{result.strategy.strategy_name || "Latest run"}</h2>
                </div>
                <span className="chart-note">Appears here first so you can iterate from the prompt.</span>
              </div>
              <EquityChart
                strategyCurve={result.result.equity_curve}
                benchmarkCurve={result.result.benchmark_symbol === "SPY" ? result.result.benchmark_equity_curve : []}
                trades={[]}
                strategyLabel={result.strategy.strategy_name || "Latest strategy"}
                benchmarkLabel="S&P 500"
              />
            </div>
          ) : null}
        </section>

        <section className="panel">
          <span className="eyebrow">Prompt Guide</span>
          <h2>What works well</h2>
          <p>
            The cleanest flow is still: describe the trade idea in plain English,
            review the assumptions, then tighten the wording if the first pass is
            a little off.
          </p>

          <div className="rule-block sidebar-block">
            <span>Good Prompt Shapes</span>
            <ul className="sidebar-list">
              <li>Buy and hold ideas</li>
              <li>Indicator entries and exits</li>
              <li>Green/red streak rules</li>
              <li>Pairs and relative-strength trades</li>
              <li>Ranking and basket rotation</li>
              <li>DCA or recurring buys</li>
              <li>Keyword-driven news event trades</li>
            </ul>
          </div>

          <div className="rule-block sidebar-block">
            <span>Try These</span>
            <div className="sidebar-examples">
              <code>Long MSFT day one and hold.</code>
              <code>Long MSFT and META day one and hold. Split the money evenly.</code>
              <code>Buy SPY when it is in the green 2 days in a row.</code>
              <code>Do pairs trading with coke and pepsi.</code>
              <code>Buy top 2 strongest of AAPL,MSFT,NVDA,AMZN each month based on 90 day momentum.</code>
              <code>Invest 100 dollars into SPY every week starting in 2000 and hold.</code>
              <code>Buy XLE when "war" appears in the news more than usual and hold for 10 days.</code>
            </div>
          </div>

          <div className="rule-block sidebar-block">
            <span>What The App Shows Back</span>
            <p>
              You will see the interpreted strategy, assumptions, and the exact
              generated format used for the run. That makes it easier to spot when
              the app filled in a ticker, defaulted a threshold, or simplified a
              vague idea.
            </p>
          </div>

          <div className="rule-block sidebar-block">
            <span>Compiler Mode</span>
            <p>
              <strong>Python (Experimental)</strong> is the default now because it
              is more flexible with natural prompts. <strong>DSL</strong> is still
              there when you want the more rigid, validator-friendly path.
            </p>
          </div>

          <div className="rule-block sidebar-block">
            <span>Politician Data Import</span>
            <p className={`sync-status ${backendHealth.politician_auto_sync_available ? "sync-status-on" : "sync-status-off"}`}>
              {backendHealth.politician_auto_sync_available
                ? "Politician auto-sync is available in this backend session."
                : "Politician auto-sync is not available in this backend session. Set POLITICIAN_TRACKER_API_KEY and restart the backend to auto-fetch new politician profiles."}
            </p>
            <p>
              Import or select a disclosure dataset first, then prompt with one of the politician names
              shown below. The active dataset controls which names the backtester can actually follow.
            </p>
            <form className="import-form" onSubmit={handlePoliticianImport}>
              <label>
                Format
                <select value={importFormat} onChange={(event) => setImportFormat(event.target.value)}>
                  <option value="generic">Generic</option>
                  <option value="house">House</option>
                  <option value="senate">Senate</option>
                </select>
              </label>
              <label>
                Dataset Name
                <input
                  value={importDatasetName}
                  onChange={(event) => setImportDatasetName(event.target.value)}
                  placeholder="Pelosi House PTRs"
                />
              </label>
              <label>
                Source Label
                <input
                  value={importSourceLabel}
                  onChange={(event) => setImportSourceLabel(event.target.value)}
                  placeholder="Optional source note"
                />
              </label>
              <label>
                CSV File
                <input
                  type="file"
                  accept=".csv,text/csv"
                  onChange={(event) => setImportFile(event.target.files?.[0] || null)}
                />
              </label>
              <button type="submit" className="secondary-button" disabled={isImporting}>
                {isImporting ? "Importing..." : "Import disclosure CSV"}
              </button>
            </form>
            {importMessage ? <p className="import-message">{importMessage}</p> : null}
            {importPreview.length ? (
              <div className="table-wrap" style={{ marginTop: 12 }}>
                <table>
                  <thead>
                    <tr>
                      <th>Politician</th>
                      <th>Symbol</th>
                      <th>Disclosed</th>
                      <th>Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {importPreview.map((row, index) => (
                      <tr key={`${row.politician}-${row.symbol}-${index}`}>
                        <td>{row.politician}</td>
                        <td>{row.symbol}</td>
                        <td>{row.disclosed_date}</td>
                        <td>{row.action}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : null}
            <div className="dataset-card active-dataset-card">
              <span>Active Dataset</span>
              {activePoliticianDataset ? (
                <>
                  <strong>{activePoliticianDataset.name}</strong>
                  <p className={`dataset-badge dataset-badge-${activeDatasetKind}`}>
                    {labelPoliticianDatasetKind(activeDatasetKind)}
                  </p>
                  <p>{activePoliticianDataset.row_count} rows loaded from {activePoliticianDataset.path}</p>
                  <p>
                    Available politician names:{" "}
                    {visiblePoliticianNames.length ? visiblePoliticianNames.join(", ") : "none found"}
                    {hiddenPoliticianCount > 0 ? `, +${hiddenPoliticianCount} more` : ""}
                  </p>
                  <div className="dataset-actions">
                    <button type="button" className="secondary-button" onClick={() => clearPoliticianDatasetSelection()}>
                      Clear manual selection
                    </button>
                  </div>
                </>
              ) : (
                <p>No active politician dataset yet. Import one below or leave the field blank to use the default CSV.</p>
              )}
            </div>
            <div className="dataset-list">
              {politicianDatasets.map((dataset) => (
                <div
                  key={dataset.path}
                  className={`dataset-item ${activePoliticianDataset?.path === dataset.path ? "dataset-item-active" : ""}`}
                >
                  <div>
                    <strong>{dataset.name}</strong>
                    <span>{dataset.row_count} rows</span>
                    <span>{labelPoliticianDatasetKind(getPoliticianDatasetKind(dataset.path, dataset.is_default))}</span>
                    <span>
                      {dataset.politicians?.length
                        ? `${dataset.politicians.slice(0, 6).join(", ")}${dataset.politicians.length > 6 ? ", ..." : ""}`
                        : "No politician names found"}
                    </span>
                  </div>
                  <button type="button" className="secondary-button" onClick={() => usePoliticianDataset(dataset.path)}>
                    {activePoliticianDataset?.path === dataset.path ? "Active" : "Use"}
                  </button>
                </div>
              ))}
              {!politicianDatasets.length ? <p>No imported politician datasets yet.</p> : null}
            </div>
          </div>
        </section>
      </main>

      <section className="panel">
        <div className="section-heading">
          <div>
            <span className="eyebrow">History</span>
            <h2>Recent runs</h2>
          </div>
          <div className="history-toolbar">
            <button type="button" className="secondary-button" onClick={() => void refreshHistory()}>
              Refresh
            </button>
            <button type="button" className="danger-button" onClick={() => void clearSavedHistory()} disabled={!history.length}>
              Clear all
            </button>
          </div>
        </div>
        <div className="history-list">
          {history.length ? history.map((item) => (
            <div key={item.run_id} className="history-item">
              <button type="button" className="history-load" onClick={() => loadHistoryItem(item)}>
                <strong>{item.strategy_name || `${item.symbol || "CSV"} · ${item.side}`}</strong>
                <span>{item.symbol || "CSV"} · {item.side}</span>
                <span>{item.strategy_text}</span>
                <span>{formatPercent(item.total_return_pct)} total return</span>
              </button>
              <div className="history-item-actions">
                <label className="compare-toggle">
                  <input
                    type="checkbox"
                    checked={selectedRunIds.includes(item.run_id)}
                    onChange={() => void toggleCompareRun(item)}
                  />
                  Compare
                </label>
                <button
                  type="button"
                  className="delete-run-button"
                  onClick={() => void deleteHistoryItem(item.run_id)}
                >
                  Delete
                </button>
              </div>
            </div>
          )) : <p className="empty-state">No saved runs yet.</p>}
        </div>
      </section>

      {comparisonRuns.length ? <ComparisonView runs={comparisonRuns} /> : null}

      {result ? <ResultsView payload={result} /> : null}
    </div>
  );
}

function ComparisonView({ runs }) {
  const metrics = [
    ["Total Return", "total_return_pct", "percent"],
    ["CAPM Alpha", "capm_alpha_pct", "percent"],
    ["Final Equity", "final_equity", "currency"],
    ["Max Drawdown", "max_drawdown_pct", "percent"],
    ["Sharpe", "sharpe_ratio", "number"],
  ];

  return (
    <section className="panel">
      <div className="section-heading">
        <div>
          <span className="eyebrow">Compare</span>
          <h2>Saved run comparison</h2>
        </div>
      </div>
      <p className="chart-note">Comparison curves are normalized to 100 at each run's start date.</p>
      <ComparisonChart runs={runs} />
      <div className="table-wrap" style={{ marginTop: 20 }}>
        <table>
          <thead>
            <tr>
              <th>Metric</th>
              {runs.map((run) => (
                <th key={run.run_summary.run_id}>{displayRunName(run)}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {metrics.map(([label, key, kind]) => (
              <tr key={key}>
                <td>{label}</td>
                {runs.map((run) => (
                  <td key={`${run.run_summary.run_id}-${key}`}>{formatByKind(run.result[key], kind)}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function ResultsView({ payload }) {
  const showTradeSymbol = payload.result.trades.some((trade) => trade.symbol);
  const metricItems = [
    ["Final Equity", formatCurrency(payload.result.final_equity)],
    ["Total Return", formatPercent(payload.result.total_return_pct)],
    ["Benchmark Return", maybePercent(payload.result.benchmark_return_pct)],
    ["Excess Return", maybePercent(payload.result.excess_return_pct)],
    ["Beta", maybeNumber(payload.result.beta)],
    ["CAPM Alpha", maybePercent(payload.result.capm_alpha_pct)],
    ["Commissions", formatCurrency(payload.result.total_commissions_paid)],
    ["CAGR", formatPercent(payload.result.cagr_pct)],
    ["Max Drawdown", formatPercent(payload.result.max_drawdown_pct)],
    ["Win Rate", formatPercent(payload.result.win_rate_pct)],
    ["Sharpe", payload.result.sharpe_ratio.toFixed(2)],
  ];
  if (payload.result.turnover_pct != null) metricItems.push(["Turnover", formatPercent(payload.result.turnover_pct)]);
  if (payload.result.avg_gross_exposure_pct != null) metricItems.push(["Avg Gross Exposure", formatPercent(payload.result.avg_gross_exposure_pct)]);
  if (payload.result.avg_net_exposure_pct != null) metricItems.push(["Avg Net Exposure", formatPercent(payload.result.avg_net_exposure_pct)]);
  if (payload.result.signal_mean != null) metricItems.push(["Signal Mean", payload.result.signal_mean.toFixed(2)]);
  if (payload.result.signal_stddev != null) metricItems.push(["Signal StdDev", payload.result.signal_stddev.toFixed(2)]);
  if (payload.result.event_count != null) metricItems.push(["Events Used", String(payload.result.event_count)]);

  return (
    <section className="results-stack">
      <section className="panel">
        <div className="section-heading">
          <div>
            <span className="eyebrow">Results</span>
            <h2>Performance snapshot</h2>
          </div>
          <a className="report-link" href={`/${payload.report_path}`} target="_blank" rel="noreferrer">
            Open HTML report
          </a>
        </div>

        <div className="metric-grid">
          {metricItems.map(([label, value]) => (
            <article key={label} className="metric-card">
              <span>{label}</span>
              <strong>{value}</strong>
            </article>
          ))}
        </div>
      </section>

      <section className="panel">
        <h2>Parsed logic</h2>
        {payload.llm_translation?.enabled ? (
          <div className="rule-block">
            <span>LLM Translation</span>
            <p><strong>Original:</strong> {payload.strategy.original_text}</p>
            <p><strong>Compiler:</strong> {payload.llm_translation.compiler || "dsl"}</p>
            {payload.llm_translation.compiler === "python" ? (
              <>
                <p><strong>Python:</strong></p>
                <pre className="dsl-block">{payload.llm_translation.python_strategy || "No Python returned."}</pre>
              </>
            ) : (
              <>
                <p><strong>DSL:</strong></p>
                <pre className="dsl-block">{payload.llm_translation.dsl_strategy || "No DSL returned."}</pre>
              </>
            )}
            <p><strong>Canonical:</strong> {payload.llm_translation.canonical_strategy}</p>
            <p><strong>What it did:</strong> {payload.llm_translation.explanation || "No explanation provided."}</p>
            <p><strong>Provider:</strong> {payload.llm_translation.provider || "N/A"}</p>
            <p><strong>Model:</strong> {payload.llm_translation.model || "N/A"}</p>
            <div>
              <strong>Assumptions:</strong>
              {payload.llm_translation.assumptions?.length ? (
                <ul className="assumption-list">
                  {payload.llm_translation.assumptions.map((assumption) => (
                    <li key={assumption}>{assumption}</li>
                  ))}
                </ul>
              ) : (
                <p>none</p>
              )}
            </div>
          </div>
        ) : null}
        {buildStrategyBlocks(payload.strategy)}
        <div className="rule-block">
          <span>Risk Controls</span>
          <p>{buildRiskControlText(payload.strategy)}</p>
        </div>
        <div className="dataset-card">
          <strong>{payload.dataset.source}</strong>
          <p>Strategy name: {payload.strategy.strategy_name || "Untitled strategy"}</p>
          <p>
            {payload.dataset.date_range.start} to {payload.dataset.date_range.end}
          </p>
          <p>{payload.dataset.rows} rows</p>
          <p>Symbols: {payload.dataset.symbols?.length ? payload.dataset.symbols.join(", ") : "N/A"}</p>
          <p>{payload.strategy.strategy_type === "ranking" ? "Portfolio: ranking rotation" : payload.strategy.strategy_type === "dca" ? "Portfolio: recurring single-asset investing" : payload.strategy.strategy_type === "basket_pattern" ? "Portfolio: named basket rule" : payload.strategy.strategy_type === "single_asset_pattern" ? "Portfolio: single-asset candle pattern rule" : payload.strategy.strategy_type === "buy_and_hold" ? "Portfolio: buy and hold" : payload.strategy.strategy_type === "politician_copy" ? "Portfolio: event-driven politician copy trading" : payload.strategy.strategy_type === "news_keyword" ? "Portfolio: keyword-driven news event trading" : payload.asset_breakdown?.length ? "Portfolio: multi-asset across shared dates" : "Portfolio: single asset"}</p>
          <p>Benchmark: {payload.result.benchmark_symbol || "N/A"}</p>
          <p>Risk-free rate: {maybePercent(payload.result.risk_free_rate_pct)}</p>
          <p>Commission: {maybePercent(payload.execution.commission_pct)}</p>
          <p>Slippage: {payload.execution.slippage_bps.toFixed(1)} bps</p>
          <p>Net contributions: {payload.result.net_contributions == null ? "N/A" : formatCurrency(payload.result.net_contributions)}</p>
          <p>Side: {payload.result.side}</p>
          <p>Sizing: {payload.execution.position_sizing_mode}{payload.execution.position_sizing_value != null ? ` (${payload.execution.position_sizing_value})` : ""}</p>
          <p>Last signal: {maybeNumber(payload.result.signal_last)}</p>
          {payload.strategy.strategy_type === "politician_copy" ? (
            <>
              <p>Actor: {payload.strategy.politician_name}</p>
              <p>Disclosure delay: {payload.strategy.disclosure_delay_days} trading day(s)</p>
              <p>Events used: {payload.result.event_count ?? "N/A"}</p>
              <p>Politician data: {payload.execution.politician_data_path || "data/politician_trades.csv"}</p>
              <p className={`dataset-badge dataset-badge-${getPoliticianDatasetKind(payload.execution.politician_data_path)}`}>
                {labelPoliticianDatasetKind(getPoliticianDatasetKind(payload.execution.politician_data_path))}
              </p>
              {getPoliticianDatasetKind(payload.execution.politician_data_path) === "auto" ? (
                <p>Auto-synced this politician profile from the API and cached it locally before running the backtest.</p>
              ) : null}
            </>
          ) : null}
          {payload.strategy.strategy_type === "news_keyword" ? (
            <>
              <p>Keyword: {payload.strategy.news_keyword}</p>
              <p>News symbol: {payload.strategy.news_symbol}</p>
              <p>Sentiment: {payload.strategy.news_sentiment || "any"}</p>
              <p>Lookback: {payload.strategy.news_lookback_days} days</p>
              <p>Spike threshold: {payload.strategy.news_spike_threshold}x</p>
              <p>Entry delay: {payload.strategy.news_entry_delay_days || 1} trading day(s)</p>
              <p>Events used: {payload.result.event_count ?? "N/A"}</p>
              <p>News source: {payload.execution.news_source_label || payload.result.event_source_label || "gdelt_news_keyword"}</p>
            </>
          ) : null}
          {payload.strategy.strategy_type === "ranking" ? (
            <>
              <p>Ranking cash buffer: {maybePercent(payload.execution.ranking_cash_buffer_pct)}</p>
              <p>Ranking max per name: {maybePercent(payload.execution.ranking_max_position_pct)}</p>
            </>
          ) : null}
          {payload.strategy.strategy_type !== "pairs" && payload.strategy.strategy_type !== "dca" && payload.strategy.strategy_type !== "basket_pattern" && payload.strategy.strategy_type !== "politician_copy" && payload.strategy.strategy_type !== "news_keyword" ? (
            <>
              <p>Allocation: {payload.execution.portfolio_allocation_mode}</p>
              <p>Rebalance: {payload.execution.rebalance_frequency}</p>
              <p>Weights: {Object.keys(payload.execution.portfolio_weights || {}).length ? Object.entries(payload.execution.portfolio_weights).map(([symbol, weight]) => `${symbol} ${formatPercent(weight * 100)}`).join(", ") : "N/A"}</p>
            </>
          ) : null}
        </div>
      </section>

      <section className="panel">
        <h2>Drawdown</h2>
        <DrawdownChart curve={payload.result.drawdown_curve} />
      </section>

      {payload.result.signal_curve?.length ? (
        <section className="panel">
          <h2>Signal</h2>
          <SignalChart
            curve={payload.result.signal_curve}
            label={payload.result.signal_label}
            entryLevel={payload.result.signal_entry_level}
            exitLevel={payload.result.signal_exit_level}
          />
        </section>
      ) : null}

      {payload.asset_breakdown?.length ? (
        <section className="panel">
          <h2>Asset breakdown</h2>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Symbol</th>
                  <th>Weight</th>
                  <th>Allocated Cash</th>
                  <th>Total Return</th>
                  <th>Final Equity</th>
                  <th>Trades</th>
                </tr>
              </thead>
              <tbody>
                {payload.asset_breakdown.map((asset) => (
                  <tr key={asset.symbol}>
                    <td>{asset.symbol}</td>
                    <td>{formatPercent(asset.weight_pct)}</td>
                    <td>{formatCurrency(asset.allocated_cash)}</td>
                    <td className={asset.total_return_pct >= 0 ? "positive" : "negative"}>{formatPercent(asset.total_return_pct)}</td>
                    <td>{formatCurrency(asset.final_equity)}</td>
                    <td>{asset.trade_count}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      ) : null}

      <section className="panel">
        <h2>Trades</h2>
        {payload.result.trades.length ? (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Entry</th>
                  {showTradeSymbol ? <th>Symbol</th> : null}
                  <th>Side</th>
                  <th>Exit</th>
                  <th>Entry Px</th>
                  <th>Exit Px</th>
                  <th>PnL</th>
                  <th>Return</th>
                  <th>Bars</th>
                  <th>Reason</th>
                </tr>
              </thead>
              <tbody>
                {payload.result.trades.map((trade) => (
                  <tr key={`${trade.entry_date}-${trade.exit_date}-${trade.symbol || "na"}-${trade.side}`}>
                    <td>{trade.entry_date}</td>
                    {showTradeSymbol ? <td>{trade.symbol || "-"}</td> : null}
                    <td>{trade.side}</td>
                    <td>{trade.exit_date}</td>
                    <td>{formatCurrency(trade.entry_price)}</td>
                    <td>{formatCurrency(trade.exit_price)}</td>
                    <td className={trade.pnl >= 0 ? "positive" : "negative"}>
                      {formatCurrency(trade.pnl)}
                    </td>
                    <td className={trade.return_pct >= 0 ? "positive" : "negative"}>
                      {formatPercent(trade.return_pct)}
                    </td>
                    <td>{trade.bars_held}</td>
                    <td>{trade.exit_reason.replaceAll("_", " ")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="empty-state">No trades were triggered for this run.</p>
        )}
      </section>
    </section>
  );
}

function EquityChart({ strategyCurve, benchmarkCurve, trades, strategyLabel = "Strategy", benchmarkLabel = "Benchmark" }) {
  const strategyMap = new Map(strategyCurve);
  const markers = trades.flatMap((trade) => {
    const entryValue = strategyMap.get(trade.entry_date);
    const exitValue = strategyMap.get(trade.exit_date);
    return [
      entryValue == null ? null : { date: trade.entry_date, value: entryValue, color: "#5eead4", label: `Entry ${trade.entry_date}` },
      exitValue == null ? null : { date: trade.exit_date, value: exitValue, color: "#fb7185", label: `Exit ${trade.exit_date}` },
    ].filter(Boolean);
  });

  return (
    <InteractiveTimeSeriesChart
      chartKey={`equity-${strategyCurve.length}-${strategyCurve[0]?.[0] || ""}-${strategyCurve.at(-1)?.[0] || ""}`}
      title="Drag to pan. Scroll to zoom. Hover to inspect."
      valueFormatter={formatCurrency}
      series={[
        { label: strategyLabel, color: "#5eead4", strokeWidth: 4, curve: strategyCurve },
        ...(benchmarkCurve?.length ? [{ label: benchmarkLabel, color: "#f59e0b", strokeWidth: 3, dashArray: "8 8", curve: benchmarkCurve }] : []),
      ]}
      markers={markers}
      height={320}
    />
  );
}

function DrawdownChart({ curve }) {
  return (
    <InteractiveTimeSeriesChart
      chartKey={`drawdown-${curve.length}-${curve[0]?.[0] || ""}-${curve.at(-1)?.[0] || ""}`}
      title="Visible drawdown range updates as you pan."
      valueFormatter={formatPercent}
      series={[
        { label: "Drawdown", color: "#fb7185", strokeWidth: 3, curve },
      ]}
      height={220}
    />
  );
}

function SignalChart({ curve, label, entryLevel, exitLevel }) {
  return (
    <InteractiveTimeSeriesChart
      chartKey={`signal-${curve.length}-${curve[0]?.[0] || ""}-${curve.at(-1)?.[0] || ""}`}
      title="Signal thresholds stay pinned while you scrub through the series."
      valueFormatter={maybeNumber}
      series={[
        { label: label || "Signal", color: "#60a5fa", strokeWidth: 3, curve },
      ]}
      referenceLines={[
        ...(entryLevel == null ? [] : [{ label: "Entry", value: entryLevel, color: "#5eead4", dashArray: "6 6" }]),
        ...(exitLevel == null ? [] : [{ label: "Exit", value: exitLevel, color: "#fb7185", dashArray: "6 6" }]),
      ]}
      height={220}
    />
  );
}

function InteractiveTimeSeriesChart({
  chartKey,
  title,
  series,
  markers = [],
  referenceLines = [],
  valueFormatter = maybeNumber,
  height = 280,
}) {
  const width = 760;
  const padding = { top: 16, right: 18, bottom: 34, left: 52 };
  const svgRef = useRef(null);
  const primaryCurve = series[0]?.curve || [];
  const totalPoints = primaryCurve.length;
  const minWindowSize = Math.min(Math.max(24, Math.floor(totalPoints / 12) || 1), totalPoints || 1);
  const defaultWindowSize = totalPoints > 220 ? 180 : Math.max(totalPoints, 1);
  const [windowSize, setWindowSize] = useState(defaultWindowSize);
  const [windowStart, setWindowStart] = useState(Math.max(0, totalPoints - defaultWindowSize));
  const [hoverIndex, setHoverIndex] = useState(null);
  const [dragState, setDragState] = useState(null);

  useEffect(() => {
    const nextDefault = totalPoints > 220 ? 180 : Math.max(totalPoints, 1);
    setWindowSize(nextDefault);
    setWindowStart(Math.max(0, totalPoints - nextDefault));
    setHoverIndex(null);
    setDragState(null);
  }, [chartKey, totalPoints]);

  if (!totalPoints) {
    return <p className="empty-state">No chart data available.</p>;
  }

  const clampedWindowSize = Math.max(1, Math.min(windowSize, totalPoints));
  const maxWindowStart = Math.max(0, totalPoints - clampedWindowSize);
  const clampedWindowStart = Math.max(0, Math.min(windowStart, maxWindowStart));
  const visibleEnd = clampedWindowStart + clampedWindowSize;
  const visibleSeries = series.map((item) => ({
    ...item,
    curve: item.curve.slice(clampedWindowStart, visibleEnd),
  }));
  const visiblePrimary = visibleSeries[0].curve;
  const allValues = [
    ...visibleSeries.flatMap((item) => item.curve.map(([, value]) => value)),
    ...referenceLines.map((line) => line.value),
  ];
  const min = Math.min(...allValues);
  const max = Math.max(...allValues);
  const yMin = min === max ? min - 1 : min;
  const yMax = min === max ? max + 1 : max;
  const plotWidth = width - padding.left - padding.right;
  const plotHeight = height - padding.top - padding.bottom;

  function xFor(index, length) {
    if (length <= 1) return padding.left + (plotWidth / 2);
    return padding.left + (index / (length - 1)) * plotWidth;
  }

  function yFor(value) {
    return padding.top + (1 - (value - yMin) / (yMax - yMin)) * plotHeight;
  }

  function pathFor(curve) {
    return curve
      .map(([, value], index) => `${index === 0 ? "M" : "L"} ${xFor(index, curve.length).toFixed(2)} ${yFor(value).toFixed(2)}`)
      .join(" ");
  }

  function pointFromClientX(clientX) {
    if (!svgRef.current) return null;
    const bounds = svgRef.current.getBoundingClientRect();
    const relativeX = clientX - bounds.left;
    const plotX = Math.max(0, Math.min(relativeX - ((padding.left / width) * bounds.width), ((plotWidth / width) * bounds.width)));
    const index = clampedWindowStart + Math.round((plotX / ((plotWidth / width) * bounds.width || 1)) * Math.max(clampedWindowSize - 1, 1));
    return Math.max(clampedWindowStart, Math.min(index, visibleEnd - 1));
  }

  function updateHover(clientX) {
    const nextIndex = pointFromClientX(clientX);
    if (nextIndex != null) setHoverIndex(nextIndex);
  }

  function handlePointerDown(event) {
    updateHover(event.clientX);
    setDragState({ clientX: event.clientX, start: clampedWindowStart });
  }

  function handlePointerMove(event) {
    updateHover(event.clientX);
    if (!dragState || !svgRef.current) return;
    const bounds = svgRef.current.getBoundingClientRect();
    const pixelsPerBar = ((plotWidth / width) * bounds.width) / Math.max(clampedWindowSize - 1, 1);
    const barShift = Math.round((event.clientX - dragState.clientX) / Math.max(pixelsPerBar, 1));
    setWindowStart(Math.max(0, Math.min(maxWindowStart, dragState.start - barShift)));
  }

  function handleWheel(event) {
    event.preventDefault();
    const direction = event.deltaY > 0 ? 1 : -1;
    const nextWindowSize = Math.max(
      minWindowSize,
      Math.min(totalPoints, clampedWindowSize + direction * Math.max(8, Math.round(clampedWindowSize * 0.12))),
    );
    if (nextWindowSize === clampedWindowSize) return;
    const anchor = hoverIndex == null ? clampedWindowStart + Math.floor(clampedWindowSize / 2) : hoverIndex;
    const anchorRatio = (anchor - clampedWindowStart) / Math.max(clampedWindowSize - 1, 1);
    const nextStart = Math.round(anchor - anchorRatio * Math.max(nextWindowSize - 1, 1));
    setWindowSize(nextWindowSize);
    setWindowStart(Math.max(0, Math.min(totalPoints - nextWindowSize, nextStart)));
  }

  const hoverPoint = hoverIndex == null
    ? null
    : {
        primary: primaryCurve[hoverIndex],
        values: series.map((item) => ({
          label: item.label,
          color: item.color,
          point: item.curve[Math.min(hoverIndex, item.curve.length - 1)],
        })),
      };
  const hoverVisibleIndex = hoverIndex == null ? null : hoverIndex - clampedWindowStart;

  return (
    <div className="chart-shell">
      <div className="chart-toolbar">
        <p className="chart-title">{title}</p>
        <div className="chart-badges">
          <span className="chart-badge">{visiblePrimary[0]?.[0]} to {visiblePrimary.at(-1)?.[0]}</span>
          <span className="chart-badge">{clampedWindowSize} bars visible</span>
        </div>
      </div>

      <div className={`chart-frame${dragState ? " dragging" : ""}`}>
        <svg
          ref={svgRef}
          viewBox={`0 0 ${width} ${height}`}
          aria-label="Interactive chart"
          onMouseDown={handlePointerDown}
          onMouseMove={handlePointerMove}
          onMouseUp={() => setDragState(null)}
          onMouseLeave={() => {
            setDragState(null);
            setHoverIndex(null);
          }}
          onWheel={handleWheel}
        >
          <rect x="0" y="0" width={width} height={height} rx="18" fill="rgba(6,12,19,0.72)" />
          {referenceLines.map((line) => (
            <line
              key={`${line.label}-${line.value}`}
              x1={padding.left}
              y1={yFor(line.value)}
              x2={width - padding.right}
              y2={yFor(line.value)}
              stroke={line.color}
              strokeWidth="2"
              strokeDasharray={line.dashArray || ""}
            />
          ))}
          {visibleSeries.map((item) => (
            <path
              key={item.label}
              d={pathFor(item.curve)}
              fill="none"
              stroke={item.color}
              strokeWidth={item.strokeWidth || 3}
              strokeDasharray={item.dashArray || ""}
              strokeLinecap="round"
            />
          ))}
          {markers.map((marker) => {
            const index = primaryCurve.findIndex(([date]) => date === marker.date);
            if (index < clampedWindowStart || index >= visibleEnd) return null;
            return (
              <circle
                key={`${marker.label}-${marker.date}`}
                cx={xFor(index - clampedWindowStart, visiblePrimary.length)}
                cy={yFor(marker.value)}
                r="4.5"
                fill={marker.color}
                stroke="white"
                strokeWidth="2"
              />
            );
          })}
          {hoverPoint && hoverVisibleIndex != null ? (
            <>
              <line
                x1={xFor(hoverVisibleIndex, visiblePrimary.length)}
                y1={padding.top}
                x2={xFor(hoverVisibleIndex, visiblePrimary.length)}
                y2={height - padding.bottom}
                stroke="rgba(29, 26, 21, 0.3)"
                strokeDasharray="4 6"
              />
              {hoverPoint.values.map(({ label, color, point }) => (
                point ? (
                  <circle
                    key={`${label}-${point[0]}`}
                    cx={xFor(Math.min(hoverVisibleIndex, visibleSeries.find((item) => item.label === label)?.curve.length - 1 || 0), visiblePrimary.length)}
                    cy={yFor(point[1])}
                    r="4.5"
                    fill={color}
                    stroke="white"
                    strokeWidth="2"
                  />
                ) : null
              ))}
            </>
          ) : null}
        </svg>

        {hoverPoint ? (
          <div className="chart-tooltip">
            <strong>{hoverPoint.primary?.[0]}</strong>
            {hoverPoint.values.map(({ label, color, point }) => (
              point ? (
                <span key={`${label}-${point[0]}`}>
                  <i className="legend-line" style={{ background: color }} />
                  {label}: {valueFormatter(point[1])}
                </span>
              ) : null
            ))}
          </div>
        ) : null}
      </div>

      <div className="chart-legend">
        {series.map((item) => (
          <span key={item.label}><i className="legend-line" style={{ background: item.color }} /> {item.label}</span>
        ))}
        {referenceLines.map((line) => (
          <span key={line.label}><i className="legend-line" style={{ background: line.color }} /> {line.label}</span>
        ))}
      </div>

      <div className="chart-footer">
        <label className="chart-slider">
          Zoom
          <input
            type="range"
            min={minWindowSize}
            max={Math.max(minWindowSize, totalPoints)}
            value={clampedWindowSize}
            onChange={(event) => {
              const nextWindowSize = Number(event.target.value);
              setWindowSize(nextWindowSize);
              setWindowStart((current) => Math.max(0, Math.min(totalPoints - nextWindowSize, current)));
            }}
          />
        </label>
        <label className="chart-slider">
          Pan
          <input
            type="range"
            min="0"
            max={String(maxWindowStart)}
            value={clampedWindowStart}
            onChange={(event) => setWindowStart(Number(event.target.value))}
            disabled={maxWindowStart === 0}
          />
        </label>
      </div>
    </div>
  );
}

function ComparisonChart({ runs }) {
  const width = 760;
  const height = 280;
  const padding = { top: 16, right: 18, bottom: 24, left: 52 };
  const colors = ["#5eead4", "#f59e0b", "#60a5fa"];
  const normalizedRuns = runs.map((run) => ({
    ...run,
    normalizedCurve: normalizeCurve(run.result.equity_curve),
  }));
  const allValues = normalizedRuns.flatMap((run) => run.normalizedCurve.map(([, value]) => value));
  const min = Math.min(...allValues);
  const max = Math.max(...allValues);
  const yMin = min === max ? min - 1 : min;
  const yMax = min === max ? max + 1 : max;

  function pathFor(curve) {
    return curve
      .map(([, value], index) => {
        const x =
          padding.left +
          (curve.length === 1
            ? (width - padding.left - padding.right) / 2
            : (index / (curve.length - 1)) * (width - padding.left - padding.right));
        const y =
          padding.top +
          (1 - (value - yMin) / (yMax - yMin)) * (height - padding.top - padding.bottom);
        return `${index === 0 ? "M" : "L"} ${x.toFixed(2)} ${y.toFixed(2)}`;
      })
      .join(" ");
  }

  return (
    <div className="chart-shell">
      <svg viewBox={`0 0 ${width} ${height}`} aria-label="Comparison chart">
        <rect x="0" y="0" width={width} height={height} rx="18" fill="rgba(6,12,19,0.72)" />
        {normalizedRuns.map((run, index) => (
          <path
            key={run.run_summary.run_id}
            d={pathFor(run.normalizedCurve)}
            fill="none"
            stroke={colors[index % colors.length]}
            strokeWidth="3"
            strokeLinecap="round"
          />
        ))}
      </svg>
      <div className="chart-legend">
        {normalizedRuns.map((run, index) => (
          <span key={run.run_summary.run_id}>
            <i className="legend-line" style={{ background: colors[index % colors.length] }} />
            {displayRunName(run)}
          </span>
        ))}
      </div>
    </div>
  );
}

function displayRunName(run) {
  return run.run_summary?.strategy_name || run.strategy?.strategy_name || run.run_summary?.symbol || run.run_summary?.run_id || "Run";
}

function formatCurrency(value) {
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    maximumFractionDigits: 2,
  }).format(value);
}

function formatPercent(value) {
  return `${value.toFixed(2)}%`;
}

function maybePercent(value) {
  return value == null ? "N/A" : formatPercent(value);
}

function maybeNumber(value) {
  return value == null ? "N/A" : value.toFixed(2);
}

function getPoliticianDatasetKind(path, isDefault = false) {
  if (isDefault) return "fallback";
  if (!path) return "manual";
  const normalized = String(path).toLowerCase();
  if (normalized.includes("/auto_") || normalized.includes("\\auto_")) return "auto";
  if (normalized.includes("politician_datasets")) return "imported";
  if (normalized.endsWith("data/politician_trades.csv")) return "fallback";
  return "manual";
}

function labelPoliticianDatasetKind(kind) {
  if (kind === "auto") return "Auto-synced profile dataset";
  if (kind === "imported") return "Imported dataset";
  if (kind === "fallback") return "Synthetic fallback dataset";
  return "Manual dataset";
}

function formatByKind(value, kind) {
  if (value == null) return "N/A";
  if (kind === "percent") return formatPercent(value);
  if (kind === "currency") return formatCurrency(value);
  return typeof value === "number" ? value.toFixed(2) : String(value);
}

function normalizeCurve(curve) {
  if (!curve.length) return curve;
  const first = curve[0][1];
  if (first === 0) return curve.map(([date]) => [date, 100]);
  return curve.map(([date, value]) => [date, (value / first) * 100]);
}

function buildRiskControlText(strategy) {
  const controls = [];
  if (strategy.strategy_type === "dca") return "hold until the final bar";
  if (strategy.strategy_type === "politician_copy") return `enter ${strategy.disclosure_delay_days || 1} trading day(s) after disclosure, then hold ${strategy.max_holding_days || 30} days or until a later disclosed sell`;
  if (strategy.strategy_type === "news_keyword") return `enter ${strategy.news_entry_delay_days || 1} trading day(s) after a news spike, then hold ${strategy.max_holding_days || 10} trading days`;
  if (strategy.stop_loss_pct != null) controls.push(`stop loss ${strategy.stop_loss_pct.toFixed(2)}%`);
  if (strategy.take_profit_pct != null) controls.push(`take profit ${strategy.take_profit_pct.toFixed(2)}%`);
  if (strategy.max_holding_days != null) controls.push(`max hold ${strategy.max_holding_days} bars`);
  if (strategy.ranking_cash_buffer_pct != null) controls.push(`cash buffer ${strategy.ranking_cash_buffer_pct.toFixed(2)}%`);
  if (strategy.ranking_max_position_pct != null) controls.push(`max per name ${strategy.ranking_max_position_pct.toFixed(2)}%`);
  return controls.length ? controls.join(", ") : "none";
}

function buildStrategyBlocks(strategy) {
  if (strategy.strategy_type === "dca") {
    return (
      <>
        <div className="rule-block">
          <span>Type</span>
          <p>Recurring investing</p>
        </div>
        <div className="rule-block">
          <span>Symbol</span>
          <p>{strategy.dca_symbol}</p>
        </div>
        <div className="rule-block">
          <span>Contribution</span>
          <p>{strategy.dca_amount_mode === "dollars" ? formatCurrency(strategy.dca_amount_value) : `${strategy.dca_amount_value} shares`}</p>
        </div>
        <div className="rule-block">
          <span>Frequency</span>
          <p>{strategy.dca_frequency}</p>
        </div>
        <div className="rule-block">
          <span>Start</span>
          <p>{strategy.dca_start_date || "dataset start"}</p>
        </div>
        <div className="rule-block">
          <span>Exit</span>
          <p>Hold until the final bar</p>
        </div>
      </>
    );
  }

  if (strategy.strategy_type === "politician_copy") {
    return (
      <>
        <div className="rule-block">
          <span>Type</span>
          <p>Politician copy trading</p>
        </div>
        <div className="rule-block">
          <span>Actor</span>
          <p>{strategy.politician_name}</p>
        </div>
        <div className="rule-block">
          <span>Action</span>
          <p>{`Follow disclosed ${strategy.politician_trade_action}s`}</p>
        </div>
        <div className="rule-block">
          <span>Entry</span>
          <p>{`${strategy.disclosure_delay_days || 1} trading day(s) after disclosure`}</p>
        </div>
        <div className="rule-block">
          <span>Exit</span>
          <p>{`${strategy.max_holding_days || 30} days later or sooner if a later disclosed sell appears`}</p>
        </div>
      </>
    );
  }

  if (strategy.strategy_type === "news_keyword") {
    return (
      <>
        <div className="rule-block">
          <span>Type</span>
          <p>Keyword news event</p>
        </div>
        <div className="rule-block">
          <span>Symbol</span>
          <p>{strategy.news_symbol}</p>
        </div>
        <div className="rule-block">
          <span>Keyword</span>
          <p>{strategy.news_keyword}</p>
        </div>
        <div className="rule-block">
          <span>Signal</span>
          <p>{`mentions above ${strategy.news_spike_threshold}x the ${strategy.news_lookback_days} day average`}</p>
        </div>
        <div className="rule-block">
          <span>Sentiment</span>
          <p>{strategy.news_sentiment || "any"}</p>
        </div>
        <div className="rule-block">
          <span>Entry</span>
          <p>{`${strategy.news_entry_delay_days || 1} trading day(s) after the spike`}</p>
        </div>
        <div className="rule-block">
          <span>Exit</span>
          <p>{`${strategy.max_holding_days || 10} trading days later`}</p>
        </div>
      </>
    );
  }

  if (strategy.strategy_type === "basket_pattern") {
    const signalNameMap = {
      open_green_streak: "open green",
      open_red_streak: "open red",
      green_day_streak: "green day",
      red_day_streak: "red day",
    };
    return (
      <>
        <div className="rule-block">
          <span>Type</span>
          <p>Basket pattern</p>
        </div>
        <div className="rule-block">
          <span>Universe</span>
          <p>{strategy.basket_alias}: {strategy.basket_universe.join(", ")}</p>
        </div>
        <div className="rule-block">
          <span>Entry</span>
          <p>{`All names ${signalNameMap[strategy.basket_signal_kind] || strategy.basket_signal_kind} ${strategy.basket_streak_length} days in a row`}</p>
        </div>
        <div className="rule-block">
          <span>Exit</span>
          <p>{strategy.basket_exit_signal_kind && strategy.basket_exit_streak_length
            ? `Any name ${signalNameMap[strategy.basket_exit_signal_kind] || strategy.basket_exit_signal_kind} ${strategy.basket_exit_streak_length} days in a row`
            : "Entry pattern breaks"}</p>
        </div>
      </>
    );
  }

  if (strategy.strategy_type === "single_asset_pattern") {
    const signalNameMap = {
      open_green_streak: "open green",
      open_red_streak: "open red",
      green_day_streak: "green day",
      red_day_streak: "red day",
    };
    return (
      <>
        <div className="rule-block">
          <span>Type</span>
          <p>Single-asset pattern</p>
        </div>
        <div className="rule-block">
          <span>Symbol</span>
          <p>{strategy.pattern_symbol}</p>
        </div>
        <div className="rule-block">
          <span>Entry</span>
          <p>{`${signalNameMap[strategy.pattern_signal_kind] || strategy.pattern_signal_kind} ${strategy.pattern_streak_length} days in a row`}</p>
        </div>
        <div className="rule-block">
          <span>Exit</span>
          <p>{strategy.pattern_exit_signal_kind && strategy.pattern_exit_streak_length
            ? `${signalNameMap[strategy.pattern_exit_signal_kind] || strategy.pattern_exit_signal_kind} ${strategy.pattern_exit_streak_length} days in a row`
            : "Entry pattern breaks"}</p>
        </div>
      </>
    );
  }

  if (strategy.strategy_type === "buy_and_hold") {
    return (
      <>
        <div className="rule-block">
          <span>Type</span>
          <p>Buy and hold</p>
        </div>
        <div className="rule-block">
          <span>{strategy.hold_universe?.length > 1 ? "Universe" : "Symbol"}</span>
          <p>{strategy.hold_universe?.length > 1 ? strategy.hold_universe.join(", ") : strategy.hold_symbol}</p>
        </div>
        <div className="rule-block">
          <span>Entry</span>
          <p>First bar of the dataset</p>
        </div>
        <div className="rule-block">
          <span>Exit</span>
          <p>Final bar of the dataset</p>
        </div>
        {strategy.hold_universe?.length > 1 ? (
          <div className="rule-block">
            <span>Allocation</span>
            <p>Equal split across the named symbols</p>
          </div>
        ) : null}
      </>
    );
  }

  if (strategy.strategy_type === "pairs") {
    const direction = strategy.side === "long"
      ? `Long ${strategy.pair_base_symbol} / Short ${strategy.pair_quote_symbol}`
      : `Short ${strategy.pair_base_symbol} / Long ${strategy.pair_quote_symbol}`;
    const signalNameMap = {
      ratio_zscore: "ratio z-score",
      ratio_momentum: "ratio momentum",
      spread_zscore: "spread z-score",
      spread_momentum: "spread momentum",
      ratio_bollinger: "ratio Bollinger bands",
      spread_bollinger: "spread Bollinger bands",
    };
    const signalName = signalNameMap[strategy.pair_signal_kind] || "pair signal";
    return (
      <>
        <div className="rule-block">
          <span>Type</span>
          <p>Pairs trading</p>
        </div>
        <div className="rule-block">
          <span>Pair</span>
          <p>{direction}</p>
        </div>
        <div className="rule-block">
          <span>Signal</span>
          <p>{`${strategy.pair_zscore_period} day ${signalName} entry ${strategy.pair_entry_zscore} / exit ${strategy.pair_exit_zscore}`}</p>
        </div>
        {strategy.pair_bollinger_stddev != null ? (
          <div className="rule-block">
            <span>Bands</span>
            <p>{`${strategy.pair_bollinger_stddev} standard deviations`}</p>
          </div>
        ) : null}
        {strategy.pair_hedge_ratio_period != null ? (
          <div className="rule-block">
            <span>Hedge Ratio</span>
            <p>{`${strategy.pair_hedge_ratio_period} day rolling hedge ratio`}</p>
          </div>
        ) : null}
      </>
    );
  }

  if (strategy.strategy_type === "relative_strength") {
    return (
      <>
        <div className="rule-block">
          <span>Type</span>
          <p>Relative strength</p>
        </div>
        <div className="rule-block">
          <span>Trade</span>
          <p>{`${strategy.side} ${strategy.rs_trade_symbol} versus ${strategy.rs_reference_symbol}`}</p>
        </div>
        <div className="rule-block">
          <span>Signal</span>
          <p>{`${strategy.rs_period} day relative strength entry ${strategy.rs_entry_threshold}% / exit ${strategy.rs_exit_threshold}%`}</p>
        </div>
      </>
    );
  }

  if (strategy.strategy_type === "leader_laggard") {
    return (
      <>
        <div className="rule-block">
          <span>Type</span>
          <p>Leader laggard</p>
        </div>
        <div className="rule-block">
          <span>Trade</span>
          <p>{`${strategy.side} ${strategy.rs_trade_symbol} when ${strategy.rs_reference_symbol} leads`}</p>
        </div>
        <div className="rule-block">
          <span>Signal</span>
          <p>{`${strategy.rs_period} day leader-laggard gap entry ${strategy.rs_entry_threshold}% / exit ${strategy.rs_exit_threshold}%`}</p>
        </div>
      </>
    );
  }

  if (strategy.strategy_type === "ranking") {
    return (
      <>
        <div className="rule-block">
          <span>Type</span>
          <p>Ranking rotation</p>
        </div>
        <div className="rule-block">
          <span>Universe</span>
          <p>{strategy.ranking_universe.join(", ")}</p>
        </div>
        <div className="rule-block">
          <span>Selection</span>
          <p>{strategy.ranking_bottom_n ? `Top ${strategy.ranking_top_n} and short bottom ${strategy.ranking_bottom_n} by ${strategy.ranking_period} day momentum` : `Top ${strategy.ranking_top_n} strongest by ${strategy.ranking_period} day momentum`}</p>
        </div>
        <div className="rule-block">
          <span>Rebalance</span>
          <p>{strategy.ranking_rebalance_frequency}</p>
        </div>
        {strategy.ranking_cash_buffer_pct != null ? (
          <div className="rule-block">
            <span>Cash Buffer</span>
            <p>{formatPercent(strategy.ranking_cash_buffer_pct)}</p>
          </div>
        ) : null}
        {strategy.ranking_max_position_pct != null ? (
          <div className="rule-block">
            <span>Max Per Name</span>
            <p>{formatPercent(strategy.ranking_max_position_pct)}</p>
          </div>
        ) : null}
      </>
    );
  }

  if (strategy.side === "both") {
    return (
      <>
        <div className="rule-block">
          <span>Long Entry</span>
          <p>{strategy.long_entry.join(" AND ")}</p>
        </div>
        <div className="rule-block">
          <span>Long Exit</span>
          <p>{strategy.long_exit.join(" OR ")}</p>
        </div>
        <div className="rule-block">
          <span>Short Entry</span>
          <p>{strategy.short_entry.join(" AND ")}</p>
        </div>
        <div className="rule-block">
          <span>Short Exit</span>
          <p>{strategy.short_exit.join(" OR ")}</p>
        </div>
      </>
    );
  }

  return (
    <>
      <div className="rule-block">
        <span>Entry</span>
        <p>{strategy.entry.join(" AND ")}</p>
      </div>
      <div className="rule-block">
        <span>Exit</span>
        <p>{strategy.exit.join(" OR ")}</p>
      </div>
    </>
  );
}
