import { SceneModel, createDefaultScene, normalizeScene } from "./model";

export interface DeviceSummary {
  id: string;
  name: string;
  ip_address: string;
  is_online: boolean;
}

export interface DeviceState {
  on: boolean;
  brightness: number;
  color: [number, number, number] | null;
  effect: string | null;
}

export interface DeviceStatePatch {
  on?: boolean;
  brightness?: number;
  color?: [number, number, number];
}

interface SceneResponse {
  id: string;
  name: string;
  data: unknown;
}

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...init,
  });
  if (!response.ok) {
    let detail = `${response.status} ${response.statusText}`;
    try {
      const body = await response.json();
      if (body?.detail) detail = String(body.detail);
    } catch {

    }
    throw new Error(`API-Fehler: ${detail}`);
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}


export async function loadScene(): Promise<SceneModel> {
  const scene = await request<SceneResponse>("/api/v1/scenes/default");
  if (!scene || !scene.data || typeof scene.data !== "object") {
    return createDefaultScene();
  }
  return normalizeScene(scene.data);
}


export async function saveScene(model: SceneModel): Promise<void> {
  await request<SceneResponse>("/api/v1/scenes/default", {
    method: "PUT",
    body: JSON.stringify({ data: model }),
  });
}


export async function listDevices(): Promise<DeviceSummary[]> {
  const result = await request<{ items: DeviceSummary[] }>("/api/v1/devices/?limit=100");
  return result.items ?? [];
}


export async function getDeviceState(deviceId: string): Promise<DeviceState | null> {
  try {
    const state = await request<DeviceState>(`/api/v1/devices/${deviceId}/state`);
    return state ?? null;
  } catch {
    return null;
  }
}


export async function setDeviceState(
  deviceId: string,
  patch: DeviceStatePatch,
): Promise<void> {
  await request(`/api/v1/devices/${deviceId}/state`, {
    method: "POST",
    body: JSON.stringify(patch),
  });
}
