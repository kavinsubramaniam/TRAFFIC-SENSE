/**
 * MODULE: api.ts
 *
 * Purpose:
 *     Every call the frontend makes to the backend. Pages never call fetch()
 *     directly; they use these functions, so URLs, cookies and error handling
 *     live in one place.
 *
 * Responsibilities:
 *     - Send requests with the auth cookie and turn errors into readable
 *       messages (request).
 *     - Sign in, restore and end the session (citizenLogin, staffLogin,
 *       fetchProfile, logout).
 *     - Read vehicles, challans, violations and jobs (fetch* functions).
 *     - Send the verifier's decision (updateViolationStatus).
 *     - Upload videos straight to the inference service (uploadInferenceVideo).
 *     - Build the URL of an evidence image (buildEvidenceUrl).
 */

import type { AuthUser, Challan, InferenceJob, Violation, Vehicle } from "../types";

// Every request goes through the API gateway, except video uploads, which go
// straight to the inference service so large files never pass through the gateway.
// Both receive the same HTTP-only auth cookie (cookies are per host, not per port).
const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000";
const INFERENCE_URL = import.meta.env.VITE_INFERENCE_URL ?? "http://localhost:8004";

/**
 * Purpose:
 *     Options for request().
 *
 * Attributes:
 *     method:
 *         HTTP method; GET by default.
 *     body:
 *         A JSON-able value or FormData; omitted for no body.
 *     baseUrl:
 *         Server to call; the gateway by default.
 *
 * Main operations:
 *     None: it only holds data.
 *
 * Lifecycle:
 *     Created inline by each API function for one call and discarded after it.
 */
type RequestOptions = {
  method?: string;
  body?: unknown;
  baseUrl?: string;
};

/**
 * Purpose:
 *     Call the backend and return the parsed JSON response.
 *
 * Inputs:
 *     path:
 *         Path including the service name, e.g. "/challan_service/challans".
 *     options:
 *         Method, JSON or FormData body, and base URL (gateway by default).
 *
 * Process:
 *     1. Set Content-Type: application/json for JSON bodies (FormData sets its
 *        own multipart type).
 *     2. Send the request with credentials: "include" so the HTTP-only cookie
 *        goes along.
 *     3. On an error status, read the server's detail (a list of messages for
 *        422) and throw it as an Error.
 *     4. Otherwise parse and return the JSON body.
 *
 * Output:
 *     The response body.
 *
 *     Errors:
 *         throws Error with the server's message when the status is not 2xx.
 */
async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const headers: Record<string, string> = {};

  // FormData sets its own multipart Content-Type (with the boundary), so only
  // JSON bodies get an explicit header.
  if (options.body !== undefined && !(options.body instanceof FormData)) {
    headers["Content-Type"] = "application/json";
  }

  const response = await fetch(`${options.baseUrl ?? API_BASE_URL}${path}`, {
    method: options.method ?? "GET",
    headers,
    credentials: "include", // send the HTTP-only auth cookie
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
      const detail = data.detail ?? data.error;
      // FastAPI validation errors (422) are a list of {msg}; others are a string.
      if (Array.isArray(detail)) {
        message = detail.map((item: { msg?: string }) => item.msg ?? String(item)).join("; ");
      } else if (detail) {
        message = String(detail);
      }
    } catch {
      // The body wasn't JSON: keep the generic status message.
    }
    throw new Error(message);
  }

  return response.json() as Promise<T>;
}

/**
 * Purpose:
 *     The identity the login and profile routes return.
 *
 * Attributes:
 *     user_id:
 *         citizen_id or staff_user_id.
 *     role:
 *         The user's role.
 *
 * Main operations:
 *     None: it only holds data.
 *
 * Lifecycle:
 *     Parsed from a login or profile response and converted to AuthUser at
 *     once.
 */
type IdentityResponse = { user_id: string; role: AuthUser["role"] };

/**
 * Purpose:
 *     Convert the server's snake_case identity to the frontend's AuthUser.
 *
 * Inputs:
 *     identity:
 *         The server's response.
 *
 * Process:
 *     1. Copy user_id to userId and keep the role.
 *
 * Output:
 *     The AuthUser.
 */
function toAuthUser(identity: IdentityResponse): AuthUser {
  return { userId: identity.user_id, role: identity.role };
}

/**
 * Purpose:
 *     Ask who the auth cookie belongs to.
 *
 * Inputs:
 *     None.
 *
 * Process:
 *     1. Send GET /user_service/profile with the auth cookie (request()).
 *
 * Output:
 *     The signed-in user.
 *
 *     Errors:
 *         throws on 401 when there is no valid session.
 *
 * Why:
 *     The cookie is HTTP-only, so JavaScript can't read it; this restores the
 *     session on page load.
 */
export async function fetchProfile(): Promise<AuthUser> {
  return toAuthUser(await request<IdentityResponse>("/user_service/profile"));
}

/**
 * Purpose:
 *     End the session.
 *
 * Inputs:
 *     None.
 *
 * Process:
 *     1. Send POST /user_service/logout; the server deletes the cookie.
 *
 * Output:
 *     Nothing.
 */
export async function logout(): Promise<void> {
  await request("/user_service/logout", { method: "POST" });
}

/**
 * Purpose:
 *     Sign a citizen in; the server sets the auth cookie.
 *
 * Inputs:
 *     drivingLicenseNumber:
 *         The citizen's licence number.
 *
 * Process:
 *     1. Send POST /user_service/login with the licence number.
 *     2. Convert the returned identity to AuthUser.
 *
 * Output:
 *     The signed-in user.
 */
export async function citizenLogin(drivingLicenseNumber: string): Promise<AuthUser> {
  const identity = await request<IdentityResponse>("/user_service/login", {
    method: "POST",
    body: { driving_license_number: drivingLicenseNumber }
  });
  return toAuthUser(identity);
}

/**
 * Purpose:
 *     Sign a staff member in; the server sets the auth cookie.
 *
 * Inputs:
 *     email:
 *         Staff email.
 *     password:
 *         Staff password.
 *
 * Process:
 *     1. Send POST /user_service/staff/login with the email and password.
 *     2. Convert the returned identity to AuthUser.
 *
 * Output:
 *     The signed-in user (admin or validator).
 */
export async function staffLogin(email: string, password: string): Promise<AuthUser> {
  const identity = await request<IdentityResponse>("/user_service/staff/login", {
    method: "POST",
    body: { email, password }
  });
  return toAuthUser(identity);
}

/**
 * Purpose:
 *     Read the vehicles a citizen owns.
 *
 * Inputs:
 *     citizenId:
 *         The signed-in citizen's ID (URL-encoded).
 *
 * Process:
 *     1. Send GET /user_service/vehicles/by_owner/{citizenId} with the auth
 *        cookie (request()).
 *
 * Output:
 *     The citizen's vehicles (the server refuses other citizens' IDs).
 */
export async function fetchCitizenVehicles(citizenId: string): Promise<Vehicle[]> {
  return request(`/user_service/vehicles/by_owner/${encodeURIComponent(citizenId)}`);
}

/**
 * Purpose:
 *     Read every registered vehicle (staff only).
 *
 * Inputs:
 *     None.
 *
 * Process:
 *     1. Send GET /user_service/vehicles with the auth cookie (request()).
 *
 * Output:
 *     All vehicles.
 */
export async function fetchAllVehicles(): Promise<Vehicle[]> {
  return request("/user_service/vehicles");
}

/**
 * Purpose:
 *     Read challans.
 *
 * Inputs:
 *     None.
 *
 * Process:
 *     1. Send GET /challan_service/challans with the auth cookie (request()).
 *
 * Output:
 *     Every challan for staff; the caller's own for a citizen.
 */
export async function fetchChallans(): Promise<Challan[]> {
  return request("/challan_service/challans");
}

/**
 * Purpose:
 *     Read the staff review queue.
 *
 * Inputs:
 *     None.
 *
 * Process:
 *     1. Send GET /challan_service/violations with the auth cookie (request()).
 *
 * Output:
 *     Every violation, newest first.
 */
export async function fetchViolations(): Promise<Violation[]> {
  return request("/challan_service/violations");
}

/**
 * Purpose:
 *     Send the verifier's decision for one violation (human in the loop).
 *
 * Inputs:
 *     violationId:
 *         The violation being reviewed.
 *     newStatus:
 *         "confirmed", "rejected" or "pending".
 *     vehicleNumber:
 *         The plate read from the evidence image; required to confirm (the
 *         server normalizes it and checks it is registered).
 *
 * Process:
 *     1. Send PUT /challan_service/violation_status with the ID, status and
 *        plate (null if empty).
 *
 * Output:
 *     The updated violation.
 */
export async function updateViolationStatus(
  violationId: number,
  newStatus: string,
  vehicleNumber?: string
): Promise<Violation> {
  return request("/challan_service/violation_status", {
    method: "PUT",
    body: {
      violation_id: violationId,
      new_status: newStatus,
      vehicle_number: vehicleNumber || null
    }
  });
}

/**
 * Purpose:
 *     Upload a video for processing, straight to the inference service.
 *
 * Inputs:
 *     file:
 *         The video file.
 *     frameStride:
 *         Run the detector on every Nth frame (1-30).
 *     saveOutput:
 *         Keep the annotated video on the server.
 *
 * Process:
 *     1. Put the file in a FormData body.
 *     2. Put frame_stride and save_output in the query string.
 *     3. POST it to the inference service (not the gateway), with the auth
 *        cookie.
 *
 * Output:
 *     The queued job; poll fetchInferenceJobs() for its progress.
 *
 * Why:
 *     Large files never pass through the gateway.
 */
export async function uploadInferenceVideo(
  file: File,
  frameStride: number,
  saveOutput = false
): Promise<InferenceJob> {
  const formData = new FormData();
  formData.append("file", file);

  const query = new URLSearchParams({
    frame_stride: String(frameStride),
    save_output: String(saveOutput)
  });

  // Direct upload: browser -> inference service (not the gateway).
  return request(`/inference_service/process/video?${query.toString()}`, {
    method: "POST",
    body: formData,
    baseUrl: INFERENCE_URL
  });
}

/**
 * Purpose:
 *     Read the processing jobs.
 *
 * Inputs:
 *     None.
 *
 * Process:
 *     1. Send GET /inference_service/jobs with the auth cookie (request()).
 *
 * Output:
 *     All jobs, newest first.
 */
export async function fetchInferenceJobs(): Promise<InferenceJob[]> {
  return request("/inference_service/jobs");
}

/**
 * Purpose:
 *     Build the URL of an evidence image, served through the gateway with the
 *     auth cookie.
 *
 * Inputs:
 *     evidenceUrl:
 *         The evidence_url stored on the violation.
 *
 * Process:
 *     1. URL-encode the evidence URL into /inference_service/evidence on the
 *        gateway.
 *
 * Output:
 *     A URL usable in <img src> and links.
 *
 * Why:
 *     The MinIO bucket is private, so images are only reachable through the
 *     authenticated route.
 */
export function buildEvidenceUrl(evidenceUrl: string): string {
  return `${API_BASE_URL}/inference_service/evidence?evidence_url=${encodeURIComponent(evidenceUrl)}`;
}
