"use client";

import { useState } from "react";
import VoiceOutput from "@/components/karya/voice-output";
import { localizeResult } from "@/lib/result-localization";
import {
  CheckCircle2,
  Circle,
  Clock,
  Download,
  FileText,
  Loader2,
  Play,
  RefreshCw,
  ShieldCheck,
  AlertCircle,
} from "lucide-react";

import { api } from "@/lib/api";
import type {
  WorkflowDetail,
  ApprovalPreview,
} from "@/lib/types";

interface Props {
  workflow: WorkflowDetail;
  onUpdate: (workflow: WorkflowDetail) => void;
}

function formatStatus(status: string) {
  return status.replaceAll("_", " ");
}

export function WorkflowPanel({ workflow, onUpdate }: Props) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [preview, setPreview] = useState<ApprovalPreview | null>(null);

  const actions = workflow.actions ?? [];
  const artifacts = workflow.artifacts ?? [];

  const completed = actions.filter(
    (action) => action.status === "completed"
  ).length;

  const progress = actions.length
    ? Math.round((completed / actions.length) * 100)
    : 0;

  const terminal = [
    "completed",
    "partially_completed",
    "failed",
    "cancelled",
  ].includes(workflow.status);

  const pendingApproval = actions.some(
    (action) => action.status === "awaiting_approval"
  );

  async function refresh() {
    onUpdate(await api.getWorkflow(workflow.id));
  }

  async function perform(operation: () => Promise<void>) {
    if (busy) return;

    setBusy(true);
    setError("");

    try {
      await operation();
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Operation failed."
      );
    } finally {
      setBusy(false);
    }
  }

  function runNext() {
    void perform(async () => {
      await api.runNext(workflow.id);
      await refresh();
    });
  }

  function requestApproval(actionId: string) {
    void perform(async () => {
      const result = await api.previewApproval(
        workflow.id,
        actionId
      );

      setPreview(result);
      await refresh();
    });
  }

  function decide(decision: "approve" | "reject") {
    if (!preview) return;

    void perform(async () => {
      await api.decideApproval(
        workflow.id,
        preview.action_id,
        decision,
        preview.payload_hash
      );

      setPreview(null);
      await refresh();
    });
  }

  return (
    <section className="mt-8 space-y-5 text-left">

      <div className="rounded-2xl border border-slate-200 bg-white p-5">

        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <p className="text-xs font-semibold uppercase tracking-wider text-indigo-600">
              Execution plan
            </p>

            <h2 className="mt-2 text-xl font-bold">
              {workflow.title}
            </h2>
          </div>

          <span className="rounded-full bg-indigo-50 px-3 py-1 text-xs font-semibold capitalize text-indigo-700">
            {formatStatus(workflow.status)}
          </span>
        </div>

        {workflow.summary && (
          <p className="mt-3 whitespace-pre-wrap text-sm leading-6 text-slate-600">
            {workflow.summary}
          </p>
        )}

        <div className="mt-5 flex justify-between text-xs text-slate-500">
          <span>{completed} of {actions.length} actions completed</span>
          <span>{progress}%</span>
        </div>

        <div className="mt-2 h-2 overflow-hidden rounded-full bg-slate-100">
          <div
            className="h-full rounded-full bg-indigo-600 transition-all"
            style={{ width: `${progress}%` }}
          />
        </div>

        <div className="mt-5 flex flex-wrap gap-2">

          {!terminal && !pendingApproval && actions.length > 0 && (
            <button
              disabled={busy || workflow.status === "running"}
              onClick={runNext}
              className="flex items-center gap-2 rounded-lg bg-indigo-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
            >
              {busy ? (
                <Loader2 className="size-4 animate-spin" />
              ) : (
                <Play className="size-4" />
              )}

              {completed === 0 ? "Start workflow" : "Run next action"}
            </button>
          )}

          <button
            disabled={busy}
            onClick={() => void perform(refresh)}
            className="flex items-center gap-2 rounded-lg border border-slate-200 px-4 py-2.5 text-sm font-medium disabled:opacity-50"
          >
            <RefreshCw className="size-4" />
            Refresh
          </button>
        </div>
      </div>

      {error && (
        <div role="alert" className="flex gap-2 rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-700">
          <AlertCircle className="size-5 shrink-0" />
          <div>
            {error}
            <p className="mt-1 text-xs">
              Refresh the workflow before retrying an operation.
            </p>
          </div>
        </div>
      )}

      {(workflow.missing_information ?? []).length > 0 && (
        <div className="rounded-xl border border-amber-200 bg-amber-50 p-4">
          <h3 className="text-sm font-semibold text-amber-800">
            Additional information required
          </h3>

          <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-amber-800">
            {workflow.missing_information.map((item, index) => (
              <li key={index}>{item}</li>
            ))}
          </ul>

          <p className="mt-3 text-xs text-amber-700">
            Include these details in a new task if needed.
          </p>
        </div>
      )}

      <div className="space-y-3">

        {actions.map((action) => (
          <article
            key={action.id}
            className="rounded-xl border border-slate-200 bg-white p-4"
          >
            <div className="flex items-start gap-3">

              <div className="mt-1">
                {action.status === "completed" ? (
                  <CheckCircle2 className="size-5 text-emerald-600" />
                ) : action.status === "failed" ? (
                  <AlertCircle className="size-5 text-red-600" />
                ) : action.status === "awaiting_approval" ? (
                  <ShieldCheck className="size-5 text-amber-600" />
                ) : action.status === "running" ? (
                  <Loader2 className="size-5 animate-spin text-indigo-600" />
                ) : action.status === "blocked" ? (
                  <Clock className="size-5 text-slate-400" />
                ) : (
                  <Circle className="size-5 text-slate-300" />
                )}
              </div>

              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <h3 className="text-sm font-semibold">
                    {action.sequence_number}. {action.title}
                  </h3>

                  {action.is_first_move && (
                    <span className="rounded bg-indigo-50 px-2 py-0.5 text-[10px] font-semibold text-indigo-700">
                      FIRST MOVE
                    </span>
                  )}
                </div>

                <p className="mt-1 text-sm leading-6 text-slate-600">
                  {action.description}
                </p>

                <p className="mt-2 text-xs font-medium capitalize text-slate-500">
                  {formatStatus(action.status)}
                </p>

                <details className="mt-3 text-xs">
                  <summary className="cursor-pointer font-medium text-indigo-600">
                    Action parameters
                  </summary>

                  <pre className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap break-all rounded-lg bg-slate-50 p-3">
                    {JSON.stringify(action.parameters, null, 2)}
                  </pre>
                </details>

                {action.result?.message && (
                  <div className="mt-3 whitespace-pre-wrap rounded-lg bg-slate-50 p-3 text-sm text-slate-700">
                    {action.result.message}
                    {action.status === "completed" && action.result.success && (
                      <VoiceOutput
                        key={`${action.id}:${workflow.language}:${action.result.message}`}
                        text={localizeResult(action, workflow.language)}
                        language={workflow.language}
                      />
                    )}
                  </div>
                )}

                {action.external_reference_id && (
                  <p className="mt-2 break-all text-xs text-slate-500">
                    Provider reference: {action.external_reference_id}
                  </p>
                )}

                {action.error_message && (
                  <p className="mt-2 text-sm text-red-600">
                    {action.error_message}
                  </p>
                )}

                {action.requires_approval &&
                  ["pending", "ready", "blocked", "awaiting_approval"].includes(action.status) &&
                  action.attempt_count === 0 &&
                  !terminal &&
                  action.depends_on.every((id) =>
                    actions.some(
                      (dependency) =>
                        dependency.id === id &&
                        dependency.status === "completed"
                    )
                  ) && (
                   <button
                    disabled={busy}
                    onClick={() => requestApproval(action.id)}
                    className="mt-3 flex items-center gap-2 rounded-lg bg-amber-50 px-3 py-2 text-sm font-semibold text-amber-800 disabled:opacity-50"
                  >
                    <ShieldCheck className="size-4" />
                    Review approval
                  </button>
                )}

              </div>
            </div>
          </article>
        ))}
      </div>

      {preview && (
        <div className="rounded-2xl border border-amber-300 bg-white p-5">

          <div className="flex items-center gap-2 text-amber-700">
            <ShieldCheck className="size-5" />
            <h3 className="font-bold">Your approval is required</h3>
          </div>

          <p className="mt-3 text-sm font-semibold">
            {preview.title}
          </p>

          <p className="mt-2 text-sm text-slate-600">
            Account: {preview.connection_email ?? "Not specified"}
          </p>

          <p className="mt-2 text-sm capitalize text-slate-600">
            Risk: {preview.risk_level}
          </p>

          <pre className="mt-3 max-h-96 overflow-auto whitespace-pre-wrap break-all rounded-lg bg-slate-50 p-4 text-xs">
            {JSON.stringify(preview.parameters, null, 2)}
          </pre>

          {!!preview.attachment_details?.length && (
            <pre className="mt-3 overflow-auto whitespace-pre-wrap break-all rounded-lg bg-slate-50 p-4 text-xs">
              {JSON.stringify(preview.attachment_details, null, 2)}
            </pre>
          )}

          <p className="mt-3 text-xs text-slate-500">
            Approval applies only to these exact action parameters.
            Execution requires a separate step.
          </p>

          <div className="mt-4 flex flex-wrap gap-2">
            <button
              disabled={busy}
              onClick={() => decide("approve")}
              className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50"
            >
              Approve action
            </button>

            <button
              disabled={busy}
              onClick={() => decide("reject")}
              className="rounded-lg border border-red-200 px-4 py-2 text-sm font-semibold text-red-600 disabled:opacity-50"
            >
              Reject
            </button>

            <button
              disabled={busy}
              onClick={() => setPreview(null)}
              className="rounded-lg border border-slate-200 px-4 py-2 text-sm"
            >
              Close
            </button>
          </div>
        </div>
      )}

      {artifacts.length > 0 && (
        <div className="rounded-2xl border border-slate-200 bg-white p-5">

          <h3 className="font-bold">Generated files</h3>

          <p className="mt-1 text-xs text-slate-500">
            Verified artifacts from completed actions.
          </p>

          <div className="mt-4 space-y-3">
            {artifacts.map((artifact) => (
              <div
                key={artifact.id}
                className="flex flex-wrap items-center gap-3 rounded-xl border border-slate-100 p-3"
              >
                <div className="rounded-lg bg-indigo-50 p-2 text-indigo-600">
                  <FileText className="size-5" />
                </div>

                <div className="min-w-0 flex-1">
                  <p className="break-all text-sm font-semibold">
                    {artifact.filename}
                  </p>

                  <p className="text-xs text-slate-500">
                    {(artifact.file_size / 1024).toFixed(1)} KB
                  </p>
                </div>

                <button
                  disabled={busy}
                  onClick={() =>
                    void perform(() =>
                      api.downloadArtifact(
                        artifact.id,
                        artifact.filename
                      )
                    )
                  }
                  className="flex items-center gap-2 rounded-lg border border-indigo-200 px-3 py-2 text-xs font-semibold text-indigo-600 disabled:opacity-50"
                >
                  <Download className="size-4" />
                  Download
                </button>
              </div>
            ))}
          </div>
        </div>
      )}

    </section>
  );
}
