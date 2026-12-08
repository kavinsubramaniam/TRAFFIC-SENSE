export type UserRole = "citizen" | "admin" | "validator";

export type AuthUser = {
  userId: string;
  loginId: string;
  role: UserRole;
  token: string;
};

export type Vehicle = {
  vehicle_id: number;
  vehicle_number: string;
  owner_dl: string;
  created_at: string;
};

export type Challan = {
  challan_id: number;
  violation_id: number;
  vehicle_number: string;
  fine_amount: number;
  issued_at: string;
};

export type Violation = {
  violation_id: number;
  violation_type: string;
  vehicle_number: string;
  source: string;
  status: string;
  confidence_score: number;
  evidence_url: string;
  timestamp: string;
};

export type InferenceJob = {
  job_id: number;
  status: string;
  source_filename: string;
  frame_stride: number;
  max_frames: number | null;
  save_output: boolean;
  result: {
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
