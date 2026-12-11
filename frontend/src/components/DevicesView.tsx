import { useEffect, useState } from "react";
import {
  AlertTriangle,
  CalendarClock,
  CheckCircle2,
  FileText,
  History,
  MessageSquareHeart,
  Plus,
  ShieldAlert,
  Trash2,
  Upload,
  WashingMachine,
  Wind,
} from "lucide-react";
import { api } from "../api";
import type { CatalogModel, Device, DeviceHistoryItem, DeviceType } from "../types";

interface DevicesViewProps {
  devices: Device[];
  selectedDeviceId: string | null;
  onSelectDevice: (id: string) => void;
  onRefresh: () => Promise<void>;
  onOpenUpload: (device: Device) => void;
  onGoDiagnose: (device: Device) => void;
}

const WARRANTY_STYLES: Record<string, { label: string; cls: string }> = {
  active: { label: "Warranty Active", cls: "bg-emerald-100 text-emerald-800 border-emerald-200" },
  expiring_soon: { label: "Expiring <30d", cls: "bg-amber-100 text-amber-800 border-amber-200" },
  expired: { label: "Warranty Expired", cls: "bg-rose-100 text-rose-800 border-rose-200" },
  unknown: { label: "No Warranty Info", cls: "bg-slate-100 text-slate-600 border-slate-200" },
};

export function DevicesView({
  devices,
  selectedDeviceId,
  onSelectDevice,
  onRefresh,
  onOpenUpload,
  onGoDiagnose,
}: DevicesViewProps) {
  const [showAdd, setShowAdd] = useState(false);
  const [catalog, setCatalog] = useState<CatalogModel[]>([]);
  const [history, setHistory] = useState<DeviceHistoryItem[]>([]);
  const [error, setError] = useState<string | null>(null);

  // Add device form state
  const [nickname, setNickname] = useState("");
  const [deviceType, setDeviceType] = useState<DeviceType>("split_ac");
  const [modelSearch, setModelSearch] = useState("");
  const [selectedCatalogId, setSelectedCatalogId] = useState<string>("other");
  const [brand, setBrand] = useState("");
  const [model, setModel] = useState("");
  const [series, setSeries] = useState("");
  const [purchaseDate, setPurchaseDate] = useState("");
  const [warrantyMonths, setWarrantyMonths] = useState("12");
  const [notes, setNotes] = useState("");
  const [saving, setSaving] = useState(false);

  const selectedDevice = devices.find((d) => d.id === selectedDeviceId) || devices[0] || null;

  useEffect(() => {
    api
      .listCatalogModels(deviceType)
      .then((rows) => {
        setCatalog(rows);
        if (rows.length > 0 && selectedCatalogId === "other" && !brand && !model) {
          setSelectedCatalogId(rows[0].manual_id);
          setBrand(rows[0].brand);
          setModel(rows[0].model);
          setSeries(rows[0].series);
        }
      })
      .catch(() => setCatalog([]));
  }, [deviceType]);

  useEffect(() => {
    if (!selectedDevice) {
      setHistory([]);
      return;
    }
    api
      .getDeviceHistory(selectedDevice.id)
      .then(setHistory)
      .catch(() => setHistory([]));
  }, [selectedDevice?.id]);

  const handleSelectCatalog = (value: string) => {
    setSelectedCatalogId(value);
    if (value === "other") {
      setBrand("");
      setModel("");
      setSeries("");
      return;
    }
    const found = catalog.find((c) => c.manual_id === value);
    if (found) {
      setBrand(found.brand);
      setModel(found.model);
      setSeries(found.series);
    }
  };

  const handleCreateDevice = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSaving(true);
    try {
      const created = await api.createDevice({
        nickname: nickname.trim(),
        device_type: deviceType,
        brand: brand.trim(),
        model: model.trim(),
        series: series.trim(),
        manual_id: selectedCatalogId !== "other" ? selectedCatalogId : null,
        purchase_date: purchaseDate || null,
        warranty_months: warrantyMonths ? Number(warrantyMonths) : null,
        notes: notes.trim() || null,
      });
      setShowAdd(false);
      setNickname("");
      setBrand("");
      setModel("");
      setSeries("");
      setNotes("");
      await onRefresh();
      onSelectDevice(created.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create device");
    } finally {
      setSaving(false);
    }
  };

  const handleDetachManual = async (device: Device) => {
    await api.attachManual(device.id, null);
    await onRefresh();
  };

  const handleDeleteDevice = async (device: Device) => {
    await api.deleteDevice(device.id);
    await onRefresh();
  };

  const filteredCatalog = catalog.filter((c) => {
    const q = modelSearch.trim().toLowerCase();
    if (!q) return true;
    return `${c.brand} ${c.model} ${c.series}`.toLowerCase().includes(q);
  });

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Appliance Passport</h1>
          <p className="text-sm text-slate-500">
            Track your appliances, manuals, warranty status, maintenance reminders, and repair history.
          </p>
        </div>
        <button
          onClick={() => setShowAdd((v) => !v)}
          className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-4 py-2.5 text-sm font-medium text-white shadow-sm hover:bg-indigo-700"
        >
          <Plus className="h-4 w-4" />
          Add Device
        </button>
      </div>

      {error && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 p-3 text-sm text-rose-800">
          {error}
        </div>
      )}

      {showAdd && (
        <form
          onSubmit={handleCreateDevice}
          className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm space-y-4"
        >
          <h2 className="text-base font-semibold text-slate-900">Add New Appliance</h2>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Nickname *</label>
              <input
                required
                value={nickname}
                onChange={(e) => setNickname(e.target.value)}
                placeholder="e.g. Bedroom Split AC"
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Appliance Type *</label>
              <select
                value={deviceType}
                onChange={(e) => {
                  setDeviceType(e.target.value as DeviceType);
                  setSelectedCatalogId("other");
                }}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none"
              >
                <option value="split_ac">Split AC</option>
                <option value="washing_machine">Washing Machine</option>
              </select>
            </div>

            <div className="sm:col-span-2">
              <label className="mb-1 block text-xs font-medium text-slate-700">
                Select Model from Library (or choose "Other model" to use fallback/upload)
              </label>
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                <input
                  value={modelSearch}
                  onChange={(e) => setModelSearch(e.target.value)}
                  placeholder="Filter library models..."
                  className="rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none"
                />
                <select
                  value={selectedCatalogId}
                  onChange={(e) => handleSelectCatalog(e.target.value)}
                  className="rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none"
                >
                  {filteredCatalog.map((item) => (
                    <option key={item.manual_id} value={item.manual_id}>
                      {item.brand} {item.model} {item.series ? `(${item.series})` : ""}
                    </option>
                  ))}
                  <option value="other">Other model (not in library)</option>
                </select>
              </div>
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Brand *</label>
              <input
                required
                value={brand}
                onChange={(e) => setBrand(e.target.value)}
                placeholder="e.g. LG, Samsung, Daikin"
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
                placeholder="Optional series (used for similar-manual fallback)"
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none"
              />
            </div>
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700">Purchase Date</label>
                <input
                  type="date"
                  value={purchaseDate}
                  onChange={(e) => setPurchaseDate(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700">Warranty (mo)</label>
                <input
                  type="number"
                  min={0}
                  max={240}
                  value={warrantyMonths}
                  onChange={(e) => setWarrantyMonths(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none"
                />
              </div>
            </div>
          </div>
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setShowAdd(false)}
              className="rounded-lg border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={saving}
              className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
            >
              {saving ? "Saving..." : "Save Appliance"}
            </button>
          </div>
        </form>
      )}

      {devices.length === 0 ? (
        <div className="rounded-2xl border-2 border-dashed border-slate-200 bg-white p-12 text-center">
          <Wind className="mx-auto mb-3 h-10 w-10 text-indigo-500" />
          <h3 className="text-lg font-semibold text-slate-900">No appliances added yet</h3>
          <p className="mx-auto mt-1 max-w-md text-sm text-slate-500">
            Add your Split AC or Washing Machine to attach its manual, track warranty & filter cleaning,
            and start symptom-first troubleshooting.
          </p>
          <button
            onClick={() => setShowAdd(true)}
            className="mt-5 inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-4 py-2.5 text-sm font-medium text-white hover:bg-indigo-700"
          >
            <Plus className="h-4 w-4" />
            Add Your First Appliance
          </button>
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
          {/* Device Cards List */}
          <div className="space-y-3">
            {devices.map((d) => {
              const warranty = WARRANTY_STYLES[d.warranty_status] || WARRANTY_STYLES.unknown;
              const isSelected = selectedDevice?.id === d.id;
              return (
                <div
                  key={d.id}
                  onClick={() => onSelectDevice(d.id)}
                  className={`cursor-pointer rounded-2xl border p-4 transition ${
                    isSelected
                      ? "border-indigo-500 bg-indigo-50/40 ring-2 ring-indigo-500/20"
                      : "border-slate-200 bg-white hover:border-slate-300"
                  }`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="flex items-center gap-2.5">
                      <div className="rounded-xl bg-indigo-100 p-2 text-indigo-600">
                        {d.device_type === "split_ac" ? (
                          <Wind className="h-5 w-5" />
                        ) : (
                          <WashingMachine className="h-5 w-5" />
                        )}
                      </div>
                      <div>
                        <h3 className="font-semibold text-slate-900">{d.nickname}</h3>
                        <p className="text-xs text-slate-500">
                          {d.brand} {d.model}
                        </p>
                      </div>
                    </div>
                    <span className={`rounded-full border px-2 py-0.5 text-[11px] font-medium ${warranty.cls}`}>
                      {warranty.label}
                    </span>
                  </div>

                  <div className="mt-3 flex items-center justify-between text-xs text-slate-600">
                    <span>
                      Manual:{" "}
                      {d.manual_status === "ready" ? (
                        <strong className="text-emerald-700">Ready</strong>
                      ) : d.manual_status ? (
                        <strong className="text-amber-700">{d.manual_status}</strong>
                      ) : (
                        <strong className="text-slate-500">None</strong>
                      )}
                    </span>
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        onSelectDevice(d.id);
                        onGoDiagnose(d);
                      }}
                      className="font-medium text-indigo-600 hover:underline"
                    >
                      Diagnose →
                    </button>
                  </div>
                </div>
              );
            })}
          </div>

          {/* Selected Device Passport Detail */}
          {selectedDevice && (
            <div className="space-y-5 lg:col-span-2">
              <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
                <div className="flex flex-wrap items-start justify-between gap-4">
                  <div>
                    <div className="flex items-center gap-2">
                      <h2 className="text-xl font-bold text-slate-900">{selectedDevice.nickname}</h2>
                      <span
                        className={`rounded-full border px-2.5 py-0.5 text-xs font-medium ${
                          (WARRANTY_STYLES[selectedDevice.warranty_status] || WARRANTY_STYLES.unknown).cls
                        }`}
                      >
                        {(WARRANTY_STYLES[selectedDevice.warranty_status] || WARRANTY_STYLES.unknown).label}
                      </span>
                    </div>
                    <p className="mt-1 text-sm text-slate-600">
                      {selectedDevice.brand} • Model <strong>{selectedDevice.model}</strong>
                      {selectedDevice.series ? ` • Series ${selectedDevice.series}` : ""}
                      {selectedDevice.warranty_expiry ? ` • Expires ${selectedDevice.warranty_expiry}` : ""}
                    </p>
                  </div>

                  <div className="flex items-center gap-2">
                    <button
                      onClick={() => onGoDiagnose(selectedDevice)}
                      className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 px-3.5 py-2 text-sm font-medium text-white hover:bg-indigo-700"
                    >
                      <MessageSquareHeart className="h-4 w-4" />
                      Troubleshoot
                    </button>
                    <button
                      onClick={() => void handleDeleteDevice(selectedDevice)}
                      title="Delete device"
                      className="rounded-xl border border-slate-200 p-2 text-slate-400 hover:bg-rose-50 hover:text-rose-600"
                    >
                      <Trash2 className="h-4 w-4" />
                    </button>
                  </div>
                </div>

                {/* Manual Panel */}
                <div className="mt-5 rounded-xl border border-slate-200 bg-slate-50 p-4">
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div className="flex items-start gap-3">
                      <FileText className="mt-0.5 h-5 w-5 text-indigo-600" />
                      <div>
                        <div className="text-sm font-semibold text-slate-900">
                          Manual Status:{" "}
                          <span className="capitalize">
                            {selectedDevice.manual_status || "None attached"}
                          </span>
                        </div>
                        {selectedDevice.manual_filename ? (
                          <div className="text-xs text-slate-600">
                            {selectedDevice.manual_filename} • {selectedDevice.manual_page_count ?? 0} pages
                          </div>
                        ) : (
                          <div className="text-xs text-slate-500">
                            Upload a PDF manual or pick one from the library for exact model citations.
                          </div>
                        )}
                      </div>
                    </div>

                    <div className="flex items-center gap-2">
                      <button
                        onClick={() => onOpenUpload(selectedDevice)}
                        className="inline-flex items-center gap-1.5 rounded-lg border border-indigo-200 bg-white px-3 py-1.5 text-xs font-medium text-indigo-700 hover:bg-indigo-50"
                      >
                        <Upload className="h-3.5 w-3.5" />
                        {selectedDevice.manual_id ? "Replace / Library" : "Upload Manual"}
                      </button>
                      {selectedDevice.manual_id && (
                        <button
                          onClick={() => void handleDetachManual(selectedDevice)}
                          className="rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-100"
                        >
                          Remove
                        </button>
                      )}
                    </div>
                  </div>

                  {selectedDevice.manual_ocr_used && (
                    <div className="mt-3 flex items-center gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800">
                      <AlertTriangle className="h-4 w-4 shrink-0" />
                      This manual was scanned; accuracy may be lower.
                    </div>
                  )}
                  {selectedDevice.manual_error_message && (
                    <div className="mt-3 flex items-center gap-2 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-800">
                      <ShieldAlert className="h-4 w-4 shrink-0" />
                      {selectedDevice.manual_error_message}
                    </div>
                  )}
                </div>

                {/* Maintenance Reminders */}
                <div className="mt-5">
                  <h3 className="mb-2.5 flex items-center gap-1.5 text-sm font-semibold text-slate-800">
                    <CalendarClock className="h-4 w-4 text-indigo-600" />
                    Maintenance Reminders
                  </h3>
                  <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                    {selectedDevice.maintenance_reminders.map((rem) => (
                      <div
                        key={rem.title}
                        className="flex items-center justify-between rounded-xl border border-slate-200 px-3 py-2.5 text-xs"
                      >
                        <div>
                          <div className="font-medium text-slate-800">{rem.title}</div>
                          <div className="text-slate-500">Every {rem.interval_days} days</div>
                        </div>
                        <span
                          className={`rounded-md px-2 py-0.5 font-medium ${
                            rem.due_soon
                              ? "bg-amber-100 text-amber-800"
                              : "bg-slate-100 text-slate-700"
                          }`}
                        >
                          Due {rem.next_due_date}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              </div>

              {/* Service History */}
              <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
                <h3 className="mb-3 flex items-center gap-2 text-sm font-semibold text-slate-900">
                  <History className="h-4 w-4 text-indigo-600" />
                  Service & Diagnosis History
                </h3>
                {history.length === 0 ? (
                  <p className="text-sm text-slate-500">No diagnoses logged for this appliance yet.</p>
                ) : (
                  <div className="space-y-2.5">
                    {history.map((item) => (
                      <div
                        key={item.diagnosis_id}
                        className="rounded-xl border border-slate-200 p-3 text-sm"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="font-medium text-slate-900">{item.user_text}</span>
                          <div className="flex items-center gap-2 text-xs">
                            <span className="rounded-full bg-slate-100 px-2 py-0.5 text-slate-700">
                              {item.confidence_level}
                            </span>
                            {item.resolved === true && (
                              <span className="inline-flex items-center gap-1 rounded-full bg-emerald-100 px-2 py-0.5 text-emerald-800">
                                <CheckCircle2 className="h-3 w-3" /> Resolved
                              </span>
                            )}
                            {item.resolved === false && (
                              <span className="rounded-full bg-rose-100 px-2 py-0.5 text-rose-800">
                                Unresolved
                              </span>
                            )}
                          </div>
                        </div>
                        <p className="mt-1 text-xs text-slate-600">{item.answer?.summary}</p>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
