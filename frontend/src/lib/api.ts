import type { Challan, InferenceJob, Violation, Vehicle } from "../types";

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000";

type RequestOptions = {
  method?: string;
  token?: string | null;
  body?: unknown;
};

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const headers: Record<string, string> = {};

  if (options.token) {
    headers.Authorization = `Bearer ${options.token}`;
  }

  if (options.body !== undefined && !(options.body instanceof FormData)) {
    headers["Content-Type"] = "application/json";
  }

  const response = await fetch(`${API_BASE_URL}${path}`, {
    method: options.method ?? "GET",
    headers,
    body:
      options.body === undefined
        ? undefined
        : options.body instanceof FormData
          ? options.body
          : JSON.stringify(options.body)
  });

  if (!response.ok) {
    let message = `Request failed with status ${response.status}`;
    try {
      const data = await response.json();
      message = data.detail ?? data.error ?? message;
    } catch {
      // ignore
    }
    throw new Error(message);
  }

  return response.json() as Promise<T>;
}

export async function citizenLogin(drivingLicenseNumber: string): Promise<{ access_token: string }> {
  return request("/user_service/login", {
    method: "POST",
    body: { driving_license_number: drivingLicenseNumber }
  });
}

export async function staffLogin(email: string, password: string): Promise<{ access_token: string }> {
  return request("/user_service/staff/login", {
    method: "POST",
    body: { email, password }
  });
}

export async function fetchCitizenVehicles(token: string, loginId: string): Promise<Vehicle[]> {
  return request(`/vehicle_service/vehicles/by_owner/${encodeURIComponent(loginId)}`, { token });
}

export async function fetchAllVehicles(token: string): Promise<Vehicle[]> {
  return request("/vehicle_service/vehicles", { token });
}

export async function fetchChallans(token: string): Promise<Challan[]> {
  return request("/challan_service/challans", { token });
}

export async function fetchViolations(token: string): Promise<Violation[]> {
  return request("/challan_service/violations", { token });
}

export async function updateViolationStatus(
  token: string,
  violationId: number,
  newStatus: string
): Promise<Violation> {
  return request("/challan_service/violation_status", {
    method: "PUT",
    token,
    body: {
      violation_id: violationId,
      new_status: newStatus
    }
  });
}

export async function uploadInferenceVideo(
  token: string,
  file: File,
  frameStride: number,
  maxFrames?: number | null,
  saveOutput = false
): Promise<InferenceJob> {
  const formData = new FormData();
  formData.append("file", file);

  const query = new URLSearchParams({
    frame_stride: String(frameStride),
    save_output: String(saveOutput)
  });

  if (maxFrames !== undefined && maxFrames !== null && !Number.isNaN(maxFrames)) {
    query.set("max_frames", String(maxFrames));
  }

  return request(`/inference_service/process/video?${query.toString()}`, {
    method: "POST",
    token,
    body: formData
  });
}

export async function fetchInferenceJobs(token: string): Promise<InferenceJob[]> {
  return request("/inference_service/jobs", { token });
}

export function buildEvidenceUrl(evidenceUrl: string): string {
  return `${API_BASE_URL}/inference_service/evidence?evidence_url=${encodeURIComponent(evidenceUrl)}`;
}
