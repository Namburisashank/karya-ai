import type {
  Language,
  Workflow,
  WorkflowDetail,
  WorkflowList,
  ApprovalPreview,
  ApprovalResponse,
  Connection,
  Transcription,
  HealthResponse,
} from "./types";

const API = "/api/karya";

export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
    public code: string
  ) {
    super(message);
    this.name = "ApiError";
  }
}

async function request(
  path: string,
  options: RequestInit = {}
): Promise<Response> {
  const response = await fetch(`${API}${path}`, {
    ...options,
    cache: "no-store",
    credentials: "same-origin",
  });

  if (!response.ok) {
    const error = await response.json().catch(() => null);
    const detail = error?.detail;

    const message =
      typeof detail === "string"
        ? detail
        : typeof detail?.message === "string"
          ? detail.message
          : `Request failed (${response.status}).`;

    throw new ApiError(
      message,
      response.status,
      detail?.code || "REQUEST_FAILED"
    );
  }

  return response;
}

async function json<T>(
  path: string,
  options: RequestInit = {}
): Promise<T> {
  const response = await request(path, options);
  return response.json() as Promise<T>;
}

function post<T>(path: string, body: unknown): Promise<T> {
  return json<T>(path, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify(body),
  });
}

export const api = {
  health() {
    return json<HealthResponse>("/health");
  },

  createWorkflow(
    text: string,
    language: Language,
    inputType: "text" | "voice" = "text"
  ) {
    return post<Workflow>("/workflows", {
      request: text,
      language,
      input_type: inputType,
    });
  },

  listWorkflows(limit = 20, offset = 0) {
    return json<WorkflowList>(
      `/workflows?limit=${limit}&offset=${offset}`
    );
  },

  getWorkflow(id: string) {
    return json<WorkflowDetail>(
      `/workflows/${encodeURIComponent(id)}`
    );
  },

  runNext(workflowId: string) {
    return post<unknown>(
      `/workflows/${encodeURIComponent(workflowId)}/run-next`,
      {}
    );
  },

  previewApproval(workflowId: string, actionId: string) {
    return post<ApprovalPreview>(
      `/workflows/${encodeURIComponent(workflowId)}/actions/${encodeURIComponent(actionId)}/approval-preview`,
      {}
    );
  },

  decideApproval(
    workflowId: string,
    actionId: string,
    decision: "approve" | "reject",
    payloadHash: string
  ) {
    return post<ApprovalResponse>(
      `/workflows/${encodeURIComponent(workflowId)}/actions/${encodeURIComponent(actionId)}/approval`,
      {
        decision,
        payload_hash: payloadHash,
      }
    );
  },

  listConnections() {
    return json<{ items: Connection[]; total: number }>(
      "/connections"
    );
  },

  authorizeGoogle() {
    return post<{ authorization_url: string }>(
      "/connections/google/authorize",
      {}
    );
  },

  disconnectGoogle(id: string) {
    return json<{
      success: boolean;
      message: string;
      connection: Connection;
    }>(
      `/connections/${encodeURIComponent(id)}`,
      { method: "DELETE" }
    );
  },

  async downloadArtifact(id: string, filename: string) {
    const response = await request(
      `/artifacts/${encodeURIComponent(id)}/download`
    );

    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");

    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();

    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  },

  transcribe(
    audio: Blob,
    language: Language | "unknown" = "unknown"
  ) {
    const form = new FormData();

    const extension = audio.type.includes("webm")
      ? "webm"
      : audio.type.includes("mp4")
        ? "m4a"
        : audio.type.includes("ogg")
          ? "ogg"
          : "wav";

    form.append("audio", audio, `recording.${extension}`);
    form.append("language", language);

    return json<Transcription>("/voice/transcribe", {
      method: "POST",
      body: form,
    });
  },

  async synthesize(text: string, language: Language) {
    const response = await request("/voice/synthesize", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ text, language }),
    });

    return response.blob();
  },
};
