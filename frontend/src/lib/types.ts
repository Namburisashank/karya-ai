export type Language = "en-IN" | "te-IN" | "hi-IN";

export type WorkflowStatus =
  | "pending"
  | "planning"
  | "needs_input"
  | "ready"
  | "running"
  | "awaiting_approval"
  | "completed"
  | "partially_completed"
  | "failed"
  | "cancelled";

export type ActionStatus =
  | "pending"
  | "blocked"
  | "ready"
  | "awaiting_approval"
  | "approved"
  | "rejected"
  | "running"
  | "completed"
  | "failed"
  | "skipped"
  | "cancelled";

export interface Workflow {
  id: string;
  title: string;
  original_request: string;
  normalized_request: string | null;
  input_type: "text" | "voice";
  language: Language;
  status: WorkflowStatus;
  intent: string | null;
  missing_information: string[];
  summary: string | null;
  error_message: string | null;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface ActionResult {
  success: boolean;
  message: string;
  data: Record<string, unknown>;
  artifact_ids: string[];
  external_reference_id: string | null;
  error_code: string | null;
  retryable: boolean;
}

export interface WorkflowAction {
  id: string;
  workflow_id: string;
  sequence_number: number;
  action_type: string;
  title: string;
  description: string;
  status: ActionStatus;
  risk_level: "low" | "medium" | "high";
  parameters: Record<string, unknown>;
  depends_on: string[];
  requires_approval: boolean;
  is_first_move: boolean;
  attempt_count: number;
  result: ActionResult | null;
  external_reference_id: string | null;
  error_message: string | null;
}

export interface Artifact {
  id: string;
  action_id: string;
  artifact_type: string;
  filename: string;
  mime_type: string;
  file_size: number;
  checksum_sha256: string;
  created_at: string;
  updated_at: string;
}

export interface ExecutionLog {
  id: string;
  workflow_id: string;
  action_id: string | null;
  level: string;
  event_type: string;
  message: string;
  details: Record<string, unknown>;
  created_at: string;
}

export interface WorkflowDetail extends Workflow {
  actions: WorkflowAction[];
  artifacts: Artifact[];
  execution_logs: ExecutionLog[];
  completed_actions: number;
  failed_actions: number;
  pending_approvals: number;
  total_actions: number;
}

export interface WorkflowList {
  items: Workflow[];
  total: number;
  limit: number;
  offset: number;
}

export interface ApprovalPreview {
  action_id: string;
  action_type: string;
  title: string;
  description: string;
  risk_level: string;
  parameters: Record<string, unknown>;
  payload_hash: string;
  connection_id: string | null;
  connection_email: string | null;
  attachment_details?: unknown[];
}

export interface ApprovalResponse {
  action_id: string;
  decision: "approve" | "reject";
  status: ActionStatus;
  decided_at: string;
  message: string;
}

export interface Connection {
  id: string;
  provider: string;
  account_email: string;
  status: string;
  scopes: string[];
  token_expires_at: string | null;
  last_used_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface Transcription {
  transcript: string;
  language_code: string;
  model: string;
  latency_ms: number;
}

export interface HealthResponse {
  status: string;
  application: string;
  version: string;
  environment: string;
}
