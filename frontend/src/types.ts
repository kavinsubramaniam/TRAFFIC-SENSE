/**
 * MODULE: types.ts
 *
 * Purpose:
 *     Shapes of the data the backend returns, matching the services' Pydantic
 *     schemas field for field (snake_case, as sent over the wire).
 *
 * Responsibilities:
 *     - Define the roles (UserRole) and the signed-in user (AuthUser).
 *     - Define the records pages show: Vehicle, Challan, Violation and
 *       InferenceJob.
 */

/**
 * Purpose:
 *     The roles issued by the user service, as they appear in the JWT.
 *
 * Attributes:
 *     "citizen" | "admin" | "validator":
 *         The allowed values.
 *
 * Main operations:
 *     None: it is a type only.
 *
 * Lifecycle:
 *     Exists only at compile time; TypeScript removes it from the build.
 */
export type UserRole = "citizen" | "admin" | "validator";

/**
 * Purpose:
 *     The signed-in user, as returned by login and /profile.
 *
 * Attributes:
 *     userId:
 *         citizen_id or staff_user_id; role says which.
 *     role:
 *         The user's role.
 *
 * Main operations:
 *     None: it only holds data.
 *
 * Lifecycle:
 *     Created by lib/api.ts after login or the session check, held in
 *     AuthContext, and cleared on sign out.
 */
export type AuthUser = {
  userId: string; // citizen_id or staff_user_id; role says which
  role: UserRole;
};

/**
 * Purpose:
 *     A registered vehicle (vehicle service).
 *
 * Attributes:
 *     vehicle_id:
 *         Primary key.
 *     vehicle_number:
 *         The plate, normalized.
 *     owner_citizen_id:
 *         The owner's citizen ID.
 *     created_at:
 *         When it was registered (ISO time).
 *
 * Main operations:
 *     None: it only holds data.
 *
 * Lifecycle:
 *     Built from a JSON response in lib/api.ts, held in a page's React state,
 *     and dropped when the page reloads its data or closes.
 */
export type Vehicle = {
  vehicle_id: number;
  vehicle_number: string;
  owner_citizen_id: number;
  created_at: string;
};

/**
 * Purpose:
 *     An issued fine (challan service).
 *
 * Attributes:
 *     challan_id:
 *         Primary key.
 *     violation_id:
 *         The confirmed violation it was issued for.
 *     vehicle_number:
 *         The plate it was issued to.
 *     fine_amount:
 *         The fine in rupees.
 *     issued_at:
 *         When it was issued (ISO time).
 *
 * Main operations:
 *     None: it only holds data.
 *
 * Lifecycle:
 *     Built from a JSON response in lib/api.ts, held in a page's React state,
 *     and dropped when the page reloads its data or closes.
 */
export type Challan = {
  challan_id: number;
  violation_id: number;
  vehicle_number: string;
  fine_amount: number;
  issued_at: string;
};

/**
 * Purpose:
 *     A detected violation awaiting or after review (challan service).
 *
 * Attributes:
 *     violation_id:
 *         Primary key.
 *     violation_type:
 *         For example no_helmet.
 *     vehicle_number:
 *         Entered by the verifier when confirming; null before that.
 *     source:
 *         The video it came from.
 *     status:
 *         pending, confirmed or rejected.
 *     confidence_score:
 *         The model's confidence.
 *     evidence_url:
 *         MinIO location of the image; open it with buildEvidenceUrl().
 *     timestamp:
 *         When it was detected (ISO time).
 *
 * Main operations:
 *     None: it only holds data.
 *
 * Lifecycle:
 *     Built from a JSON response in lib/api.ts, held in a page's React state,
 *     and dropped when the page reloads its data or closes.
 */
export type Violation = {
  violation_id: number;
  violation_type: string;
  vehicle_number: string | null; // entered by the verifier when confirming
  source: string;
  status: string; // pending | confirmed | rejected
  confidence_score: number;
  evidence_url: string; // MinIO object name; open it with buildEvidenceUrl()
  timestamp: string;
};

/**
 * Purpose:
 *     A video processing job (inference service).
 *
 * Attributes:
 *     job_id:
 *         Primary key.
 *     status:
 *         queued, running, completed or failed.
 *     source_filename:
 *         The uploaded file's name.
 *     frame_stride:
 *         Detector ran on every Nth frame.
 *     save_output:
 *         Whether the annotated video is kept.
 *     result:
 *         Frames, detections and violations; set when the job completed.
 *     error_message:
 *         Why it failed, or null.
 *     created_at / started_at / completed_at:
 *         Timestamps of each stage (ISO time).
 *
 * Main operations:
 *     None: it only holds data.
 *
 * Lifecycle:
 *     Built from a JSON response, held in VideoUploadPage's state, and replaced
 *     on every poll (every 4 seconds).
 */
export type InferenceJob = {
  job_id: number;
  status: string; // queued | running | completed | failed
  source_filename: string;
  frame_stride: number;
  save_output: boolean;
  result: { // set when the job completed
    source: string;
    processed_frames: number;
    total_detections: number;
    violations: Violation[];
    output_video_path: string | null;
  } | null;
  error_message: string | null;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
};
