import { useEffect, useState } from "react";
import { BarChart3, CheckCircle2, Loader2, RefreshCw, Sparkles } from "lucide-react";
import { api } from "../api";
import type { EvalResultsResponse } from "../types";

const MODE_LABELS: Record<string, string> = {
  bm25_only: "BM25 Only",
  dense_only: "Dense (BGE)",
  hybrid: "Hybrid (RRF k=60)",
  hybrid_rerank: "Hybrid + CrossEncoder Rerank",
};

export function InsightsView() {
  const [data, setData] = useState<EvalResultsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      setData(await api.getEvalResults());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load insights");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, []);

  if (loading) {
    return (
      <div className="flex items-center justify-center py-16 text-sm text-slate-500">
        <Loader2 className="mr-2 h-4 w-4 animate-spin" /> Loading insights...
      </div>
    );
  }

  if (error || !data) {
    return (
      <div className="rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-800">
        {error || "Unable to load insights."}
      </div>
    );
  }

  const { feedback_stats, eval: evalData } = data;
  const modeEntries = Object.entries(evalData.modes || {});

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Retrieval & Fix Insights</h1>
          <p className="text-sm text-slate-500">
            Compare BM25, Dense, Hybrid (RRF), and Rerank accuracy alongside real user resolution rate.
          </p>
        </div>
        <button
          onClick={() => void load()}
          className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 bg-white px-3.5 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50"
        >
          <RefreshCw className="h-3.5 w-3.5" /> Refresh
        </button>
      </div>

      {/* Feedback KPIs */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-4">
        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="text-xs font-medium text-slate-500">Total Diagnoses</div>
          <div className="mt-1 text-2xl font-bold text-slate-900">
            {feedback_stats.total_diagnoses}
          </div>
        </div>
        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="text-xs font-medium text-slate-500">Feedback Logged</div>
          <div className="mt-1 text-2xl font-bold text-slate-900">
            {feedback_stats.total_feedback}
          </div>
        </div>
        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="text-xs font-medium text-slate-500">Confirmed Fixes</div>
          <div className="mt-1 flex items-center gap-2 text-2xl font-bold text-emerald-700">
            {feedback_stats.resolved_count}
            <CheckCircle2 className="h-5 w-5" />
          </div>
        </div>
        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="text-xs font-medium text-slate-500">Fix Success Rate</div>
          <div className="mt-1 flex items-center gap-2 text-2xl font-bold text-indigo-700">
            {feedback_stats.fix_success_rate !== null
              ? `${Math.round(feedback_stats.fix_success_rate * 100)}%`
              : "—"}
            <Sparkles className="h-5 w-5" />
          </div>
        </div>
      </div>

      {/* Retrieval Evaluation Table + Bar Chart */}
      <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
        <div className="mb-4 flex items-center justify-between">
          <h2 className="flex items-center gap-2 text-base font-semibold text-slate-900">
            <BarChart3 className="h-5 w-5 text-indigo-600" />
            Retrieval Benchmark (Recall@5 & MRR)
          </h2>
          {evalData.generated_at && (
            <span className="text-xs text-slate-500">
              Evaluated {evalData.total_queries} queries
            </span>
          )}
        </div>

        {modeEntries.length === 0 ? (
          <div className="rounded-xl border border-dashed border-slate-200 p-8 text-center text-sm text-slate-500">
            No evaluation run saved yet. After ingesting seed manuals, run{" "}
            <code className="rounded bg-slate-100 px-1.5 py-0.5 text-xs">
              python scripts/draft_eval_queries.py
            </code>{" "}
            and{" "}
            <code className="rounded bg-slate-100 px-1.5 py-0.5 text-xs">
              python scripts/run_eval.py
            </code>{" "}
            in <code className="rounded bg-slate-100 px-1.5 py-0.5 text-xs">backend/</code>.
          </div>
        ) : (
          <div className="space-y-6">
            {/* Bar Chart */}
            <div className="space-y-3">
              {modeEntries.map(([mode, m]) => (
                <div key={mode} className="space-y-1">
                  <div className="flex justify-between text-xs font-medium text-slate-700">
                    <span>{MODE_LABELS[mode] || mode}</span>
                    <span>
                      R@5: {(m.recall_at_5 * 100).toFixed(1)}% • MRR: {m.mrr.toFixed(3)}
                    </span>
                  </div>
                  <div className="grid grid-cols-2 gap-2">
                    <div className="h-3 overflow-hidden rounded-full bg-slate-100" title="Recall@5">
                      <div
                        className="h-full rounded-full bg-indigo-600 transition-all"
                        style={{ width: `${Math.min(100, m.recall_at_5 * 100)}%` }}
                      />
                    </div>
                    <div className="h-3 overflow-hidden rounded-full bg-slate-100" title="MRR">
                      <div
                        className="h-full rounded-full bg-emerald-500 transition-all"
                        style={{ width: `${Math.min(100, m.mrr * 100)}%` }}
                      />
                    </div>
                  </div>
                </div>
              ))}
              <div className="flex gap-4 pt-1 text-[11px] text-slate-500">
                <span className="inline-flex items-center gap-1.5">
                  <span className="h-2.5 w-2.5 rounded-full bg-indigo-600" /> Recall@5
                </span>
                <span className="inline-flex items-center gap-1.5">
                  <span className="h-2.5 w-2.5 rounded-full bg-emerald-500" /> MRR
                </span>
              </div>
            </div>

            {/* Table */}
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead>
                  <tr className="border-b border-slate-200 text-xs uppercase text-slate-500">
                    <th className="py-2 pr-4">Stage</th>
                    <th className="py-2 px-3">Recall@1</th>
                    <th className="py-2 px-3">Recall@3</th>
                    <th className="py-2 px-3">Recall@5</th>
                    <th className="py-2 pl-3">MRR</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {modeEntries.map(([mode, m]) => (
                    <tr key={mode}>
                      <td className="py-2.5 pr-4 font-medium text-slate-900">
                        {MODE_LABELS[mode] || mode}
                      </td>
                      <td className="py-2.5 px-3 font-mono text-xs">{m.recall_at_1.toFixed(4)}</td>
                      <td className="py-2.5 px-3 font-mono text-xs">{m.recall_at_3.toFixed(4)}</td>
                      <td className="py-2.5 px-3 font-mono text-xs font-semibold text-indigo-700">
                        {m.recall_at_5.toFixed(4)}
                      </td>
                      <td className="py-2.5 pl-3 font-mono text-xs font-semibold text-emerald-700">
                        {m.mrr.toFixed(4)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
