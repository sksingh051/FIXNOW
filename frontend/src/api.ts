import type {
  CatalogModel,
  Device,
  DeviceCreateInput,
  DeviceHistoryItem,
  DeviceType,
  DiagnoseResponse,
  EvalResultsResponse,
  HealthResponse,
  ManualStatusItem,
  ManualUploadResponse,
} from "./types";

const API_BASE =
  (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/+$/, "") ||
  "http://127.0.0.1:8000";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      ...(init?.body instanceof FormData ? {} : { "Content-Type": "application/json" }),
      ...init?.headers,
    },
  });

  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const data = (await res.json()) as { detail?: string };
      if (data.detail) detail = data.detail;
    } catch {
      // ignore non-JSON error
    }
    throw new Error(detail);
  }

  if (res.status === 204) {
    return undefined as T;
  }
  return (await res.json()) as T;
}

export const api = {
  health: () => request<HealthResponse>("/health"),

  listDevices: () => request<Device[]>("/devices"),

  createDevice: (payload: DeviceCreateInput) =>
    request<Device>("/devices", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  deleteDevice: (deviceId: string) =>
    request<void>(`/devices/${deviceId}`, { method: "DELETE" }),

  getDeviceHistory: (deviceId: string) =>
    request<DeviceHistoryItem[]>(`/devices/${deviceId}/history`),

  attachManual: (deviceId: string, manualId: string | null) =>
    request<Device>(`/devices/${deviceId}/attach-manual`, {
      method: "POST",
      body: JSON.stringify({ manual_id: manualId }),
    }),

  listCatalogModels: (deviceType?: DeviceType) =>
    request<CatalogModel[]>(
      deviceType ? `/catalog/models?device_type=${encodeURIComponent(deviceType)}` : "/catalog/models"
    ),

  searchManuals: (params: { deviceType?: DeviceType; q?: string }) => {
    const qs = new URLSearchParams();
    if (params.deviceType) qs.set("device_type", params.deviceType);
    if (params.q) qs.set("q", params.q);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request<ManualStatusItem[]>(`/manuals${suffix}`);
  },

  uploadManualWithProgress: (
    file: File,
    deviceId: string | undefined,
    onProgress: (pct: number) => void
  ) =>
    new Promise<ManualUploadResponse>((resolve, reject) => {
      const formData = new FormData();
      formData.append("file", file);
      if (deviceId) formData.append("device_id", deviceId);

      const xhr = new XMLHttpRequest();
      xhr.open("POST", `${API_BASE}/manuals/upload`);
      xhr.upload.onprogress = (ev) => {
        if (ev.lengthComputable) {
          onProgress(Math.round((ev.loaded / ev.total) * 100));
        }
      };
      xhr.onload = () => {
        try {
          const parsed = JSON.parse(xhr.responseText);
          if (xhr.status >= 200 && xhr.status < 300) {
            resolve(parsed as ManualUploadResponse);
          } else {
            reject(new Error(parsed.detail || `Upload failed (${xhr.status})`));
          }
        } catch {
          reject(new Error(`Upload failed (${xhr.status})`));
        }
      };
      xhr.onerror = () => reject(new Error("Network error while uploading PDF."));
      xhr.send(formData);
    }),

  confirmManual: (
    manualId: string,
    payload: {
      brand: string;
      model: string;
      series: string;
      device_type: DeviceType;
      device_id?: string;
    }
  ) =>
    request<ManualStatusItem>(`/manuals/${manualId}/confirm`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getManualStatus: (manualId: string) =>
    request<ManualStatusItem>(`/manuals/${manualId}/status`),

  getManualPageImageUrl: (manualId: string, page: number) =>
    `${API_BASE}/manuals/${manualId}/pages/${page}/image`,

  deleteManual: (manualId: string) =>
    request<void>(`/manuals/${manualId}`, { method: "DELETE" }),

  diagnose: (payload: { device_id: string; message: string; conversation_id?: string | null }) =>
    request<DiagnoseResponse>("/diagnose", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  submitFeedback: (payload: { diagnosis_id: string; resolved: boolean; comment?: string }) =>
    request<{ id: string }>("/feedback", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getEvalResults: () => request<EvalResultsResponse>("/eval/results"),
};
