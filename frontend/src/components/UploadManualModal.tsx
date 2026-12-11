import { useEffect, useState } from "react";
import {
  AlertTriangle,
  BookOpen,
  CheckCircle2,
  FileUp,
  Loader2,
  Search,
  X,
  XCircle,
} from "lucide-react";
import { api } from "../api";
import type { Device, DeviceType, ManualStatusItem, ManualUploadResponse } from "../types";

interface UploadManualModalProps {
  isOpen: boolean;
  device: Device | null;
  onClose: () => void;
  onAttached: (manualId: string) => void;
}

const PROCESSING_STEPS = [
  { key: "parsing", label: "Parsing PDF pages" },
  { key: "chunking", label: "Chunking sections & tables" },
  { key: "generating_questions", label: "Generating troubleshooting questions" },
  { key: "indexing", label: "Building Qdrant & BM25 indexes" },
  { key: "ready", label: "Ready for diagnosis" },
];

export function UploadManualModal({ isOpen, device, onClose, onAttached }: UploadManualModalProps) {
  const [tab, setTab] = useState<"upload" | "library">("upload");

  // Upload state
  const [dragOver, setDragOver] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [uploadPct, setUploadPct] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [uploadResult, setUploadResult] = useState<ManualUploadResponse | null>(null);

  // Confirmation form state
  const [brand, setBrand] = useState("");
  const [model, setModel] = useState("");
  const [series, setSeries] = useState("");
  const [deviceType, setDeviceType] = useState<DeviceType>(device?.device_type || "split_ac");
  const [confirming, setConfirming] = useState(false);

  // Status polling state
  const [pollingStatus, setPollingStatus] = useState<ManualStatusItem | null>(null);

  // Library search state
  const [libQuery, setLibQuery] = useState("");
  const [libManuals, setLibManuals] = useState<ManualStatusItem[]>([]);
  const [libLoading, setLibLoading] = useState(false);

  useEffect(() => {
    if (!isOpen) return;
    setError(null);
    setUploadResult(null);
    setPollingStatus(null);
    setUploadPct(0);
    setDeviceType(device?.device_type || "split_ac");
    setBrand(device?.brand || "");
    setModel(device?.model || "");
    setSeries(device?.series || "");
  }, [isOpen, device]);

  useEffect(() => {
    if (!isOpen || tab !== "library") return;
    let cancelled = false;
    setLibLoading(true);
    api
      .searchManuals({ deviceType: device?.device_type, q: libQuery })
      .then((rows) => {
        if (!cancelled) setLibManuals(rows);
      })
      .catch((err) => {
        if (!cancelled) setError(err instanceof Error ? err.message : "Failed to search library");
      })
      .finally(() => {
        if (!cancelled) setLibLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [isOpen, tab, libQuery, device?.device_type]);

  useEffect(() => {
    if (!pollingStatus) return;
    if (pollingStatus.status === "ready" || pollingStatus.status === "failed") return;

    const timer = window.setInterval(async () => {
      try {
        const latest = await api.getManualStatus(pollingStatus.manual_id);
        setPollingStatus(latest);
        if (latest.status === "ready") {
          onAttached(latest.manual_id);
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed polling manual status");
      }
    }, 1200);

    return () => window.clearInterval(timer);
  }, [pollingStatus, onAttached]);

  if (!isOpen) return null;

  const handleFile = async (file: File) => {
    setError(null);
    setUploading(true);
    setUploadPct(0);
    try {
      const res = await api.uploadManualWithProgress(file, device?.id, setUploadPct);
      setUploadResult(res);
      if (res.duplicate) {
        onAttached(res.manual_id);
      } else {
        setBrand(res.detected_metadata.brand || device?.brand || "");
        setModel(res.detected_metadata.model || device?.model || "");
        setSeries(res.detected_metadata.series || device?.series || "");
        setDeviceType(res.detected_metadata.device_type || device?.device_type || "split_ac");
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed");
    } finally {
      setUploading(false);
    }
  };

  const handleConfirm = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!uploadResult) return;
    setError(null);
    setConfirming(true);
    try {
      const status = await api.confirmManual(uploadResult.manual_id, {
        brand: brand.trim(),
        model: model.trim(),
        series: series.trim(),
        device_type: deviceType,
        device_id: device?.id,
      });
      setPollingStatus(status);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to start ingestion");
    } finally {
      setConfirming(false);
    }
  };

  const handleUseExisting = async (manualId: string) => {
    if (!device) return;
    setError(null);
    try {
      await api.attachManual(device.id, manualId);
      onAttached(manualId);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to attach manual");
    }
  };

  const currentStepIdx = pollingStatus
    ? PROCESSING_STEPS.findIndex((s) => s.key === pollingStatus.status)
    : -1;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4">
      <div className="max-h-[90vh] w-full max-w-2xl overflow-y-auto rounded-2xl bg-white shadow-2xl">
        <div className="flex items-center justify-between border-b border-slate-200 px-6 py-4">
          <div>
            <h2 className="text-lg font-semibold text-slate-900">
              {device ? `Manual for ${device.nickname}` : "Upload Appliance Manual"}
            </h2>
            <p className="text-xs text-slate-500">
              Upload a PDF manual or pick one already in the shared library
            </p>
          </div>
          <button
            onClick={onClose}
            className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-600"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="flex border-b border-slate-200 px-6">
          <button
            onClick={() => setTab("upload")}
            className={`mr-6 border-b-2 py-3 text-sm font-medium ${
              tab === "upload"
                ? "border-indigo-600 text-indigo-600"
                : "border-transparent text-slate-500 hover:text-slate-700"
            }`}
          >
            Upload PDF
          </button>
          <button
            onClick={() => setTab("library")}
            className={`border-b-2 py-3 text-sm font-medium ${
              tab === "library"
                ? "border-indigo-600 text-indigo-600"
                : "border-transparent text-slate-500 hover:text-slate-700"
            }`}
          >
            Browse Library
          </button>
        </div>

        <div className="p-6">
          {error && (
            <div className="mb-4 flex items-start gap-2 rounded-lg border border-rose-200 bg-rose-50 p-3 text-sm text-rose-800">
              <XCircle className="mt-0.5 h-4 w-4 shrink-0" />
              <span>{error}</span>
            </div>
          )}

          {tab === "upload" && (
            <>
              {!uploadResult && !pollingStatus && (
                <label
                  onDragOver={(e) => {
                    e.preventDefault();
                    setDragOver(true);
                  }}
                  onDragLeave={() => setDragOver(false)}
                  onDrop={(e) => {
                    e.preventDefault();
                    setDragOver(false);
                    const file = e.dataTransfer.files?.[0];
                    if (file) void handleFile(file);
                  }}
                  className={`flex cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed p-10 text-center transition ${
                    dragOver
                      ? "border-indigo-500 bg-indigo-50"
                      : "border-slate-300 hover:border-indigo-400 hover:bg-slate-50"
                  }`}
                >
                  <FileUp className="mb-3 h-10 w-10 text-indigo-500" />
                  <p className="text-sm font-medium text-slate-800">
                    Drag & drop your PDF manual here, or click to browse
                  </p>
                  <p className="mt-1 text-xs text-slate-500">
                    PDF only • max 30 MB • max 300 pages
                  </p>
                  <input
                    type="file"
                    accept="application/pdf,.pdf"
                    className="hidden"
                    onChange={(e) => {
                      const file = e.target.files?.[0];
                      if (file) void handleFile(file);
                    }}
                  />
                  {uploading && (
                    <div className="mt-5 w-full max-w-xs">
                      <div className="mb-1 flex justify-between text-xs text-slate-600">
                        <span>Uploading...</span>
                        <span>{uploadPct}%</span>
                      </div>
                      <div className="h-2 w-full overflow-hidden rounded-full bg-slate-200">
                        <div
                          className="h-full bg-indigo-600 transition-all"
                          style={{ width: `${uploadPct}%` }}
                        />
                      </div>
                    </div>
                  )}
                </label>
              )}

              {uploadResult?.duplicate && (
                <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-5">
                  <div className="flex items-center gap-2 font-medium text-emerald-900">
                    <CheckCircle2 className="h-5 w-5 text-emerald-600" />
                    <span>{uploadResult.message || "This manual is already in our library."}</span>
                  </div>
                  <p className="mt-2 text-sm text-emerald-800">
                    {uploadResult.detected_metadata.brand} {uploadResult.detected_metadata.model} (
                    {uploadResult.page_count} pages) is ready and linked to your device.
                  </p>
                  <button
                    onClick={onClose}
                    className="mt-4 rounded-lg bg-emerald-600 px-4 py-2 text-sm font-medium text-white hover:bg-emerald-700"
                  >
                    Done
                  </button>
                </div>
              )}

              {uploadResult && !uploadResult.duplicate && !pollingStatus && (
                <form onSubmit={handleConfirm} className="space-y-4">
                  <div className="rounded-lg bg-slate-50 p-3 text-xs text-slate-600">
                    Uploaded <span className="font-medium text-slate-900">{uploadResult.original_filename}</span>{" "}
                    ({uploadResult.page_count} pages). Confirm or edit the detected details:
                  </div>

                  {uploadResult.device_type_mismatch_warning && (
                    <div className="flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-800">
                      <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
                      <span>{uploadResult.device_type_mismatch_warning}</span>
                    </div>
                  )}

                  {uploadResult.existing_model_manual_id && (
                    <div className="flex items-center justify-between rounded-lg border border-indigo-200 bg-indigo-50 p-3 text-xs text-indigo-900">
                      <span>A manual for this brand & model already exists in the library.</span>
                      <button
                        type="button"
                        onClick={() => void handleUseExisting(uploadResult.existing_model_manual_id!)}
                        className="rounded-md bg-indigo-600 px-3 py-1.5 font-medium text-white hover:bg-indigo-700"
                      >
                        Use Existing Instead
                      </button>
                    </div>
                  )}

                  <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                    <div>
                      <label className="mb-1 block text-xs font-medium text-slate-700">Brand *</label>
                      <input
                        required
                        value={brand}
                        onChange={(e) => setBrand(e.target.value)}
                        placeholder="e.g. LG"
                        className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none"
                      />
                    </div>
                    <div>
                      <label className="mb-1 block text-xs font-medium text-slate-700">Model *</label>
                      <input
                        required
                        value={model}
                        onChange={(e) => setModel(e.target.value)}
                        placeholder="e.g. LS-Q18YNZA"
                        className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none"
                      />
                    </div>
                    <div>
                      <label className="mb-1 block text-xs font-medium text-slate-700">Series</label>
                      <input
                        value={series}
                        onChange={(e) => setSeries(e.target.value)}
                        placeholder="e.g. DualCool"
                        className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none"
                      />
                    </div>
                    <div>
                      <label className="mb-1 block text-xs font-medium text-slate-700">Device Type *</label>
                      <select
                        value={deviceType}
                        onChange={(e) => setDeviceType(e.target.value as DeviceType)}
                        className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none"
                      >
                        <option value="split_ac">Split AC</option>
                        <option value="washing_machine">Washing Machine</option>
                      </select>
                    </div>
                  </div>

                  <div className="flex justify-end gap-2 pt-2">
                    <button
                      type="button"
                      onClick={() => setUploadResult(null)}
                      className="rounded-lg border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
                    >
                      Back
                    </button>
                    <button
                      type="submit"
                      disabled={confirming}
                      className="inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
                    >
                      {confirming && <Loader2 className="h-4 w-4 animate-spin" />}
                      Start Indexing
                    </button>
                  </div>
                </form>
              )}

              {pollingStatus && (
                <div className="space-y-4">
                  <div className="rounded-xl border border-slate-200 p-4">
                    <div className="mb-3 flex items-center justify-between">
                      <span className="text-sm font-semibold text-slate-900">
                        Processing {pollingStatus.brand} {pollingStatus.model}
                      </span>
                      <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-medium uppercase text-slate-700">
                        {pollingStatus.status}
                      </span>
                    </div>

                    <div className="space-y-2.5">
                      {PROCESSING_STEPS.map((step, idx) => {
                        const isDone =
                          pollingStatus.status === "ready" ||
                          (currentStepIdx > idx && pollingStatus.status !== "failed");
                        const isCurrent =
                          pollingStatus.status === step.key && pollingStatus.status !== "ready";
                        return (
                          <div key={step.key} className="flex items-center gap-2.5 text-sm">
                            {isDone ? (
                              <CheckCircle2 className="h-4 w-4 text-emerald-600" />
                            ) : isCurrent ? (
                              <Loader2 className="h-4 w-4 animate-spin text-indigo-600" />
                            ) : (
                              <div className="h-4 w-4 rounded-full border border-slate-300" />
                            )}
                            <span className={isDone || isCurrent ? "text-slate-900" : "text-slate-400"}>
                              {step.label}
                            </span>
                          </div>
                        );
                      })}
                    </div>

                    {pollingStatus.ocr_used && (
                      <div className="mt-4 flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-800">
                        <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
                        <span>This manual was scanned; accuracy may be lower.</span>
                      </div>
                    )}

                    {pollingStatus.status === "failed" && (
                      <div className="mt-4 rounded-lg border border-rose-200 bg-rose-50 p-3 text-xs text-rose-800">
                        {pollingStatus.error_message || "Manual processing failed."}
                      </div>
                    )}
                  </div>

                  {pollingStatus.status === "ready" && (
                    <div className="flex items-center justify-between rounded-xl border border-emerald-200 bg-emerald-50 p-4">
                      <div className="text-sm text-emerald-900">
                        Indexed <strong>{pollingStatus.chunk_count}</strong> chunks across{" "}
                        <strong>{pollingStatus.page_count}</strong> pages.
                      </div>
                      <button
                        onClick={onClose}
                        className="rounded-lg bg-emerald-600 px-4 py-2 text-sm font-medium text-white hover:bg-emerald-700"
                      >
                        Continue
                      </button>
                    </div>
                  )}
                </div>
              )}
            </>
          )}

          {tab === "library" && (
            <div className="space-y-4">
              <div className="relative">
                <Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
                <input
                  value={libQuery}
                  onChange={(e) => setLibQuery(e.target.value)}
                  placeholder="Search by brand, model, or filename..."
                  className="w-full rounded-lg border border-slate-300 py-2 pl-9 pr-3 text-sm focus:border-indigo-500 focus:outline-none"
                />
              </div>

              {libLoading ? (
                <div className="flex items-center justify-center py-8 text-sm text-slate-500">
                  <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                  Loading manuals...
                </div>
              ) : libManuals.length === 0 ? (
                <div className="rounded-xl border border-dashed border-slate-200 p-8 text-center text-sm text-slate-500">
                  No processed manuals found in the library yet. Upload a PDF in the Upload tab.
                </div>
              ) : (
                <div className="space-y-2">
                  {libManuals.map((m) => (
                    <div
                      key={m.manual_id}
                      className="flex items-center justify-between rounded-xl border border-slate-200 p-3 hover:bg-slate-50"
                    >
                      <div className="flex items-start gap-3">
                        <BookOpen className="mt-0.5 h-5 w-5 text-indigo-500" />
                        <div>
                          <div className="text-sm font-medium text-slate-900">
                            {m.brand} {m.model} {m.series ? `(${m.series})` : ""}
                          </div>
                          <div className="text-xs text-slate-500">
                            {m.original_filename} • {m.page_count} pages • {m.source}
                          </div>
                        </div>
                      </div>
                      {device && (
                        <button
                          onClick={() => void handleUseExisting(m.manual_id)}
                          className="rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-indigo-700"
                        >
                          Attach
                        </button>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
