import { useEffect, useState } from "react";
import {
  AlertTriangle,
  ChevronDown,
  ChevronUp,
  ExternalLink,
  FileImage,
  Loader2,
  RefreshCw,
  Send,
  ShieldAlert,
  ShieldCheck,
  ThumbsDown,
  ThumbsUp,
  Upload,
  Wrench,
  X,
  ZoomIn,
} from "lucide-react";
import { api } from "../api";
import type { ConfidenceLevel, Device, DiagnoseResponse, SafetyLevel } from "../types";

interface DiagnoseViewProps {
  devices: Device[];
  selectedDeviceId: string | null;
  onSelectDevice: (id: string) => void;
  onOpenUpload: (device: Device) => void;
  lastUploadedManualTick: number;
}

interface ChatTurn {
  id: string;
  role: "user" | "assistant";
  text?: string;
  response?: DiagnoseResponse;
  feedbackSubmitted?: boolean | null;
}

const CONFIDENCE_BADGE: Record<ConfidenceLevel, { label: string; cls: string }> = {
  exact: {
    label: "From your exact manual",
    cls: "bg-emerald-100 text-emerald-800 border-emerald-200",
  },
  similar: {
    label: "From a similar model's manual",
    cls: "bg-amber-100 text-amber-800 border-amber-200",
  },
  generic: {
    label: "General guidance",
    cls: "bg-sky-100 text-sky-800 border-sky-200",
  },
};

const SAFETY_BADGE: Record<SafetyLevel, { label: string; cls: string }> = {
  safe: { label: "Safe", cls: "bg-emerald-100 text-emerald-800" },
  careful: { label: "Be careful", cls: "bg-amber-100 text-amber-800" },
  technician: { label: "Call technician", cls: "bg-rose-100 text-rose-800" },
};

export function DiagnoseView({
  devices,
  selectedDeviceId,
  onSelectDevice,
  onOpenUpload,
  lastUploadedManualTick,
}: DiagnoseViewProps) {
  const [input, setInput] = useState("");
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [turns, setTurns] = useState<ChatTurn[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [lastQuestion, setLastQuestion] = useState<string | null>(null);
  const [showRerunBanner, setShowRerunBanner] = useState(false);
  const [expandedDebug, setExpandedDebug] = useState<Record<string, boolean>>({});
  const [expandedPage, setExpandedPage] = useState<
    Record<string, { manualId: string; page: number; sourceFile: string } | null>
  >({});
  const [lightboxImage, setLightboxImage] = useState<{ url: string; label: string } | null>(null);
  const [feedbackComments, setFeedbackComments] = useState<Record<string, string>>({});

  const selectedDevice = devices.find((d) => d.id === selectedDeviceId) || devices[0] || null;

  useEffect(() => {
    setTurns([]);
    setConversationId(null);
    setLastQuestion(null);
    setShowRerunBanner(false);
    setError(null);
  }, [selectedDevice?.id]);

  useEffect(() => {
    if (lastUploadedManualTick > 0 && lastQuestion) {
      setShowRerunBanner(true);
    }
  }, [lastUploadedManualTick, lastQuestion]);

  const sendMessage = async (messageText: string, resetConversation = false) => {
    if (!selectedDevice || !messageText.trim()) return;
    setError(null);
    setLoading(true);
    setShowRerunBanner(false);
    setLastQuestion(messageText.trim());

    const activeConvoId = resetConversation ? null : conversationId;
    const userTurn: ChatTurn = {
      id: `user-${Date.now()}`,
      role: "user",
      text: messageText.trim(),
    };
    setTurns((prev) => (resetConversation ? [userTurn] : [...prev, userTurn]));

    try {
      const res = await api.diagnose({
        device_id: selectedDevice.id,
        message: messageText.trim(),
        conversation_id: activeConvoId,
      });
      setConversationId(res.conversation_id);
      if (res.type === "answer") {
        // Reset conversation id after final answer so next symptom starts fresh
        setConversationId(null);
      }
      setTurns((prev) => [
        ...prev,
        {
          id: `asst-${Date.now()}`,
          role: "assistant",
          response: res,
        },
      ]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to run diagnosis");
    } finally {
      setLoading(false);
    }
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const msg = input.trim();
    if (!msg) return;
    setInput("");
    void sendMessage(msg, false);
  };

  const handleFeedback = async (turnId: string, diagnosisId: string, resolved: boolean) => {
    try {
      await api.submitFeedback({
        diagnosis_id: diagnosisId,
        resolved,
        comment: feedbackComments[turnId] || undefined,
      });
      setTurns((prev) =>
        prev.map((t) => (t.id === turnId ? { ...t, feedbackSubmitted: resolved } : t))
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save feedback");
    }
  };

  if (devices.length === 0) {
    return (
      <div className="rounded-2xl border-2 border-dashed border-slate-200 bg-white p-12 text-center">
        <Wrench className="mx-auto mb-3 h-10 w-10 text-indigo-500" />
        <h2 className="text-lg font-semibold text-slate-900">Add an appliance first</h2>
        <p className="mt-1 text-sm text-slate-500">
          Select or create an appliance in My Devices so FixIt can filter retrieval to your exact model.
        </p>
      </div>
    );
  }

  const manualReady = selectedDevice?.manual_status === "ready";

  return (
    <div className="mx-auto max-w-4xl space-y-4">
      {/* Device Selector Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
        <div className="flex items-center gap-3">
          <label className="text-xs font-semibold uppercase tracking-wide text-slate-500">
            Appliance
          </label>
          <select
            value={selectedDevice?.id || ""}
            onChange={(e) => onSelectDevice(e.target.value)}
            className="rounded-lg border border-slate-300 px-3 py-1.5 text-sm font-medium text-slate-900 focus:border-indigo-500 focus:outline-none"
          >
            {devices.map((d) => (
              <option key={d.id} value={d.id}>
                {d.nickname} ({d.brand} {d.model})
              </option>
            ))}
          </select>
        </div>

        <div className="text-xs text-slate-600">
          {manualReady ? (
            <span className="inline-flex items-center gap-1 font-medium text-emerald-700">
              <ShieldCheck className="h-4 w-4" /> Manual ready ({selectedDevice?.manual_filename})
            </span>
          ) : (
            <span className="inline-flex items-center gap-1 font-medium text-amber-700">
              <AlertTriangle className="h-4 w-4" />{" "}
              {selectedDevice?.manual_status
                ? `Manual ${selectedDevice.manual_status} — using fallback`
                : "No manual attached — using fallback"}
            </span>
          )}
        </div>
      </div>

      {/* Upload CTA Banner when no ready manual */}
      {selectedDevice && !manualReady && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-amber-200 bg-amber-50 p-4">
          <div className="text-sm text-amber-900">
            <strong>No exact manual ready yet.</strong> FixIt will give safe general guidance using
            similar manuals or the generic knowledge base.
          </div>
          <button
            onClick={() => onOpenUpload(selectedDevice)}
            className="inline-flex items-center gap-1.5 rounded-xl bg-amber-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-amber-700"
          >
            <Upload className="h-3.5 w-3.5" />
            Upload Manual
          </button>
        </div>
      )}

      {/* Re-run banner after a manual finishes uploading */}
      {showRerunBanner && lastQuestion && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-emerald-200 bg-emerald-50 p-4">
          <span className="text-sm font-medium text-emerald-900">
            Your manual is now ready! Re-run your last question against the exact manual?
          </span>
          <button
            onClick={() => void sendMessage(lastQuestion, true)}
            className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-emerald-700"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Re-run my last question with the new manual
          </button>
        </div>
      )}

      {error && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 p-3 text-sm text-rose-800">
          {error}
        </div>
      )}

      {/* Conversation Thread */}
      <div className="min-h-[340px] space-y-4 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
        {turns.length === 0 && (
          <div className="py-12 text-center">
            <p className="text-sm font-medium text-slate-700">
              Describe what is happening with your {selectedDevice?.nickname} in plain English.
            </p>
            <p className="mt-1 text-xs text-slate-500">
              Example: "AC blowing warm air and showing CH05" or "Washing machine not draining water"
            </p>
          </div>
        )}

        {turns.map((turn) => {
          if (turn.role === "user") {
            return (
              <div key={turn.id} className="flex justify-end">
                <div className="max-w-xl rounded-2xl rounded-br-sm bg-indigo-600 px-4 py-2.5 text-sm text-white">
                  {turn.text}
                </div>
              </div>
            );
          }

          const res = turn.response;
          if (!res) return null;

          if (res.type === "clarification") {
            return (
              <div key={turn.id} className="flex justify-start">
                <div className="max-w-xl rounded-2xl rounded-bl-sm border border-indigo-200 bg-indigo-50 p-4 text-sm text-slate-800">
                  <div className="mb-1 text-xs font-semibold uppercase tracking-wide text-indigo-700">
                    Clarifying Question
                  </div>
                  <p>{res.question}</p>
                </div>
              </div>
            );
          }

          const answer = res.answer;
          const badge = res.confidence_level ? CONFIDENCE_BADGE[res.confidence_level] : null;
          const debugOpen = Boolean(expandedDebug[turn.id]);

          return (
            <div key={turn.id} className="space-y-4 rounded-2xl border border-slate-200 bg-slate-50/70 p-5">
              {/* Header: Confidence + Symptoms */}
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-1.5">
                  {res.symptoms?.symptoms.map((sym) => (
                    <span
                      key={sym}
                      className="rounded-full bg-indigo-100 px-2.5 py-0.5 text-xs font-medium text-indigo-800"
                    >
                      {sym}
                    </span>
                  ))}
                  {res.symptoms?.error_code && (
                    <span className="rounded-full bg-rose-100 px-2.5 py-0.5 text-xs font-semibold text-rose-800">
                      Code: {res.symptoms.error_code}
                    </span>
                  )}
                </div>
                {badge && (
                  <span className={`rounded-full border px-3 py-0.5 text-xs font-semibold ${badge.cls}`}>
                    {badge.label}
                  </span>
                )}
              </div>

              {res.resolution_note && (
                <p className="text-xs text-slate-600">{res.resolution_note}</p>
              )}

              {answer?.warranty_warning && (
                <div className="flex items-start gap-2 rounded-xl border border-amber-300 bg-amber-50 p-3 text-xs font-medium text-amber-900">
                  <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
                  <span>{answer.warranty_warning}</span>
                </div>
              )}

              {answer && (
                <>
                  <p className="text-sm font-medium text-slate-900">{answer.summary}</p>

                  {answer.likely_causes.length > 0 && (
                    <div>
                      <h4 className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500">
                        Likely Causes
                      </h4>
                      <ul className="list-disc space-y-1 pl-5 text-sm text-slate-700">
                        {answer.likely_causes.map((cause, idx) => (
                          <li key={idx}>{cause}</li>
                        ))}
                      </ul>
                    </div>
                  )}

                  {answer.steps.length > 0 && (
                    <div>
                      <h4 className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">
                        Recommended Steps
                      </h4>
                      <ol className="space-y-2">
                        {answer.steps.map((step, idx) => {
                          const sBadge = SAFETY_BADGE[step.safety] || SAFETY_BADGE.safe;
                          return (
                            <li
                              key={idx}
                              className="flex items-start justify-between gap-3 rounded-xl border border-slate-200 bg-white p-3 text-sm"
                            >
                              <div className="flex gap-2.5">
                                <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-slate-100 text-xs font-bold text-slate-700">
                                  {idx + 1}
                                </span>
                                <span className="text-slate-800">{step.text}</span>
                              </div>
                              <span
                                className={`shrink-0 rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${sBadge.cls}`}
                              >
                                {sBadge.label}
                              </span>
                            </li>
                          );
                        })}
                      </ol>
                    </div>
                  )}

                  {/* Citations + Cited Page Diagram Toggle */}
                  {answer.citations.length > 0 && (
                    <div className="space-y-2">
                      <div className="flex flex-wrap items-center gap-2 text-xs text-slate-600">
                        {answer.citations.map((cit, idx) => {
                          const resolvedManualId =
                            cit.manual_id ||
                            res.retrieved_chunks.find((ch) => ch.page_no === cit.page)?.manual_id ||
                            null;
                          const isPdfCitation =
                            Boolean(resolvedManualId) && !cit.source_file.endsWith(".json");
                          const activePreview = expandedPage[turn.id];
                          const isThisOpen =
                            activePreview?.manualId === resolvedManualId &&
                            activePreview?.page === cit.page;

                          return (
                            <span
                              key={idx}
                              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-1"
                            >
                              <span>
                                Source: <strong>{cit.source_file || "Manual"}</strong>, page {cit.page}
                              </span>
                              {isPdfCitation && resolvedManualId && (
                                <button
                                  type="button"
                                  onClick={() =>
                                    setExpandedPage((prev) => ({
                                      ...prev,
                                      [turn.id]: isThisOpen
                                        ? null
                                        : {
                                            manualId: resolvedManualId,
                                            page: cit.page,
                                            sourceFile: cit.source_file,
                                          },
                                    }))
                                  }
                                  className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[11px] font-medium transition ${
                                    isThisOpen
                                      ? "bg-indigo-600 text-white"
                                      : "bg-indigo-50 text-indigo-700 hover:bg-indigo-100"
                                  }`}
                                >
                                  <FileImage className="h-3 w-3" />
                                  {isThisOpen ? "Hide Page" : "View Diagram"}
                                </button>
                              )}
                              {cit.source_url && (
                                <a
                                  href={cit.source_url}
                                  target="_blank"
                                  rel="noreferrer"
                                  className="ml-0.5 text-indigo-600 hover:underline"
                                >
                                  <ExternalLink className="inline h-3 w-3" />
                                </a>
                              )}
                            </span>
                          );
                        })}
                      </div>

                      {expandedPage[turn.id] && (
                        <div className="rounded-xl border border-slate-200 bg-white p-3">
                          <div className="mb-2 flex items-center justify-between text-xs text-slate-600">
                            <span>
                              Manual Diagram Preview —{" "}
                              <strong>
                                {expandedPage[turn.id]!.sourceFile}, Page {expandedPage[turn.id]!.page}
                              </strong>
                            </span>
                            <button
                              type="button"
                              onClick={() => {
                                const info = expandedPage[turn.id]!;
                                setLightboxImage({
                                  url: api.getManualPageImageUrl(info.manualId, info.page),
                                  label: `${info.sourceFile} — Page ${info.page}`,
                                });
                              }}
                              className="inline-flex items-center gap-1 font-medium text-indigo-600 hover:underline"
                            >
                              <ZoomIn className="h-3.5 w-3.5" /> Zoom
                            </button>
                          </div>
                          <img
                            src={api.getManualPageImageUrl(
                              expandedPage[turn.id]!.manualId,
                              expandedPage[turn.id]!.page
                            )}
                            alt={`Manual page ${expandedPage[turn.id]!.page}`}
                            onClick={() => {
                              const info = expandedPage[turn.id]!;
                              setLightboxImage({
                                url: api.getManualPageImageUrl(info.manualId, info.page),
                                label: `${info.sourceFile} — Page ${info.page}`,
                              });
                            }}
                            className="max-h-96 w-auto cursor-zoom-in rounded-lg border border-slate-200 object-contain"
                          />
                        </div>
                      )}
                    </div>
                  )}

                  {res.upload_prompt && selectedDevice && (
                    <div className="flex items-center justify-between rounded-xl border border-indigo-200 bg-indigo-50 p-3 text-xs text-indigo-900">
                      <span>Upload your exact model manual for model-specific steps and page numbers.</span>
                      <button
                        onClick={() => onOpenUpload(selectedDevice)}
                        className="rounded-lg bg-indigo-600 px-3 py-1.5 font-medium text-white hover:bg-indigo-700"
                      >
                        Upload Manual
                      </button>
                    </div>
                  )}

                  <p className="text-[11px] text-slate-500">{answer.disclaimer}</p>
                </>
              )}

              {/* Feedback Bar */}
              {res.diagnosis_id && (
                <div className="border-t border-slate-200 pt-3">
                  {turn.feedbackSubmitted !== undefined && turn.feedbackSubmitted !== null ? (
                    <div className="text-xs font-medium text-emerald-700">
                      Thanks! Feedback recorded ({turn.feedbackSubmitted ? "Fixed" : "Not fixed"}).
                    </div>
                  ) : (
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-xs font-medium text-slate-700">Did this fix it?</span>
                      <input
                        value={feedbackComments[turn.id] || ""}
                        onChange={(e) =>
                          setFeedbackComments((prev) => ({ ...prev, [turn.id]: e.target.value }))
                        }
                        placeholder="Optional comment..."
                        className="rounded-lg border border-slate-300 bg-white px-2.5 py-1 text-xs focus:border-indigo-500 focus:outline-none"
                      />
                      <button
                        onClick={() => void handleFeedback(turn.id, res.diagnosis_id!, true)}
                        className="inline-flex items-center gap-1 rounded-lg border border-emerald-200 bg-emerald-50 px-2.5 py-1 text-xs font-medium text-emerald-800 hover:bg-emerald-100"
                      >
                        <ThumbsUp className="h-3.5 w-3.5" /> Yes
                      </button>
                      <button
                        onClick={() => void handleFeedback(turn.id, res.diagnosis_id!, false)}
                        className="inline-flex items-center gap-1 rounded-lg border border-rose-200 bg-rose-50 px-2.5 py-1 text-xs font-medium text-rose-800 hover:bg-rose-100"
                      >
                        <ThumbsDown className="h-3.5 w-3.5" /> No
                      </button>
                    </div>
                  )}
                </div>
              )}

              {/* Collapsible Retrieval Debug Panel */}
              <div>
                <button
                  type="button"
                  onClick={() =>
                    setExpandedDebug((prev) => ({ ...prev, [turn.id]: !prev[turn.id] }))
                  }
                  className="inline-flex items-center gap-1 text-xs font-medium text-slate-500 hover:text-slate-800"
                >
                  {debugOpen ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
                  Show retrieval details ({res.retrieved_chunks.length} chunks)
                </button>
                {debugOpen && (
                  <div className="mt-2 space-y-2">
                    {res.retrieved_chunks.map((ch) => (
                      <div
                        key={ch.chunk_id}
                        className="rounded-lg border border-slate-200 bg-white p-2.5 text-xs"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2 font-mono text-[11px] text-slate-500">
                          <span>
                            {ch.source_file} p.{ch.page_no} [{ch.section_type}] ({ch.safety_level})
                          </span>
                          <span>
                            BM25={ch.bm25_score.toFixed(2)} | Dense={ch.dense_score.toFixed(3)} |
                            RRF={ch.rrf_score.toFixed(4)} | Rerank={ch.rerank_score.toFixed(3)}
                          </span>
                        </div>
                        <p className="mt-1 line-clamp-3 text-slate-700">{ch.text}</p>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          );
        })}

        {loading && (
          <div className="flex items-center gap-2 text-sm text-slate-500">
            <Loader2 className="h-4 w-4 animate-spin text-indigo-600" />
            Extracting symptoms & searching manual...
          </div>
        )}
      </div>

      {/* Chat Input */}
      <form onSubmit={handleSubmit} className="flex gap-2">
        <input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          disabled={loading}
          placeholder="Describe your appliance problem or error code..."
          className="flex-1 rounded-xl border border-slate-300 bg-white px-4 py-3 text-sm shadow-sm focus:border-indigo-500 focus:outline-none disabled:opacity-60"
        />
        <button
          type="submit"
          disabled={loading || !input.trim()}
          className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-5 py-3 text-sm font-semibold text-white shadow-sm hover:bg-indigo-700 disabled:opacity-50"
        >
          <Send className="h-4 w-4" />
          Diagnose
        </button>
      </form>

      {lightboxImage && (
        <div
          onClick={() => setLightboxImage(null)}
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/75 p-4"
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="max-h-[92vh] max-w-4xl overflow-auto rounded-2xl bg-white p-4 shadow-2xl"
          >
            <div className="mb-3 flex items-center justify-between">
              <span className="text-sm font-semibold text-slate-900">{lightboxImage.label}</span>
              <button
                type="button"
                onClick={() => setLightboxImage(null)}
                className="rounded-lg p-1 text-slate-500 hover:bg-slate-100"
              >
                <X className="h-5 w-5" />
              </button>
            </div>
            <img
              src={lightboxImage.url}
              alt={lightboxImage.label}
              className="w-full rounded-lg border border-slate-200"
            />
          </div>
        </div>
      )}
    </div>
  );
}
