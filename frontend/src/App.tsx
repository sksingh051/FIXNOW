import { useCallback, useEffect, useState } from "react";
import { BarChart3, Cpu, MessageSquareHeart, Wrench } from "lucide-react";
import { api } from "./api";
import { DevicesView } from "./components/DevicesView";
import { DiagnoseView } from "./components/DiagnoseView";
import { InsightsView } from "./components/InsightsView";
import { UploadManualModal } from "./components/UploadManualModal";
import type { Device, HealthResponse } from "./types";

type Tab = "devices" | "diagnose" | "insights";

export function App() {
  const [tab, setTab] = useState<Tab>("devices");
  const [devices, setDevices] = useState<Device[]>([]);
  const [selectedDeviceId, setSelectedDeviceId] = useState<string | null>(null);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [loadingDevices, setLoadingDevices] = useState(true);
  const [backendError, setBackendError] = useState<string | null>(null);

  const [uploadDevice, setUploadDevice] = useState<Device | null>(null);
  const [uploadOpen, setUploadOpen] = useState(false);
  const [lastUploadedManualTick, setLastUploadedManualTick] = useState(0);

  const refreshDevices = useCallback(async () => {
    try {
      const list = await api.listDevices();
      setDevices(list);
      setSelectedDeviceId((prev) =>
        prev && list.some((d) => d.id === prev) ? prev : list[0]?.id || null
      );
      setBackendError(null);
    } catch (err) {
      setBackendError(
        err instanceof Error ? err.message : "Could not connect to FixIt backend API"
      );
    } finally {
      setLoadingDevices(false);
    }
  }, []);

  useEffect(() => {
    void refreshDevices();
    api
      .health()
      .then(setHealth)
      .catch(() => setHealth(null));
  }, [refreshDevices]);

  const handleOpenUpload = (device: Device) => {
    setUploadDevice(device);
    setUploadOpen(true);
  };

  const handleManualAttached = async () => {
    await refreshDevices();
    setLastUploadedManualTick((n) => n + 1);
  };

  return (
    <div className="min-h-screen bg-slate-50">
      {/* Top Navbar */}
      <header className="sticky top-0 z-30 border-b border-slate-200 bg-white/95 backdrop-blur">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3 px-4 py-3">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-indigo-600 text-white shadow-sm">
              <Wrench className="h-5 w-5" />
            </div>
            <div>
              <span className="text-lg font-bold tracking-tight text-slate-900">FixIt</span>
              <span className="ml-2 hidden rounded-md bg-indigo-50 px-2 py-0.5 text-[11px] font-medium text-indigo-700 sm:inline">
                Symptom-First Repair MVP
              </span>
            </div>
          </div>

          <nav className="flex items-center gap-1 rounded-xl bg-slate-100 p-1">
            <button
              onClick={() => setTab("devices")}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3.5 py-1.5 text-sm font-medium transition ${
                tab === "devices"
                  ? "bg-white text-slate-900 shadow-sm"
                  : "text-slate-600 hover:text-slate-900"
              }`}
            >
              <Cpu className="h-4 w-4" />
              My Devices
            </button>
            <button
              onClick={() => setTab("diagnose")}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3.5 py-1.5 text-sm font-medium transition ${
                tab === "diagnose"
                  ? "bg-white text-slate-900 shadow-sm"
                  : "text-slate-600 hover:text-slate-900"
              }`}
            >
              <MessageSquareHeart className="h-4 w-4" />
              Diagnose
            </button>
            <button
              onClick={() => setTab("insights")}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3.5 py-1.5 text-sm font-medium transition ${
                tab === "insights"
                  ? "bg-white text-slate-900 shadow-sm"
                  : "text-slate-600 hover:text-slate-900"
              }`}
            >
              <BarChart3 className="h-4 w-4" />
              Insights
            </button>
          </nav>

          <div className="hidden items-center gap-2 text-xs text-slate-500 md:flex">
            <span
              className={`h-2 w-2 rounded-full ${
                health?.status === "ok" ? "bg-emerald-500" : "bg-rose-400"
              }`}
            />
            {health ? `LLM: ${health.llm_provider} • ${health.library_mode}` : "API offline"}
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-6xl px-4 py-6">
        {backendError && (
          <div className="mb-4 rounded-xl border border-rose-200 bg-rose-50 p-3 text-sm text-rose-800">
            {backendError}. Make sure FastAPI is running on{" "}
            <code className="font-mono text-xs">http://127.0.0.1:8000</code>.
          </div>
        )}

        {loadingDevices ? (
          <div className="py-16 text-center text-sm text-slate-500">Loading FixIt workspace...</div>
        ) : (
          <>
            {tab === "devices" && (
              <DevicesView
                devices={devices}
                selectedDeviceId={selectedDeviceId}
                onSelectDevice={setSelectedDeviceId}
                onRefresh={refreshDevices}
                onOpenUpload={handleOpenUpload}
                onGoDiagnose={(device) => {
                  setSelectedDeviceId(device.id);
                  setTab("diagnose");
                }}
              />
            )}
            {tab === "diagnose" && (
              <DiagnoseView
                devices={devices}
                selectedDeviceId={selectedDeviceId}
                onSelectDevice={setSelectedDeviceId}
                onOpenUpload={handleOpenUpload}
                lastUploadedManualTick={lastUploadedManualTick}
              />
            )}
            {tab === "insights" && <InsightsView />}
          </>
        )}
      </main>

      <UploadManualModal
        isOpen={uploadOpen}
        device={uploadDevice}
        onClose={() => setUploadOpen(false)}
        onAttached={() => {
          void handleManualAttached();
        }}
      />
    </div>
  );
}

export default App;
