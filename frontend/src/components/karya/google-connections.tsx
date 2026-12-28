"use client";

import { useCallback, useEffect, useState } from "react";
import {
  CalendarDays,
  CheckCircle2,
  ExternalLink,
  Link2,
  Loader2,
  Mail,
  RefreshCw,
  ShieldCheck,
  Unplug,
} from "lucide-react";

import { api } from "@/lib/api";
import type { Connection } from "@/lib/types";

export default function GoogleConnections() {
  const [connections, setConnections] = useState<Connection[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [confirmId, setConfirmId] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    setLoading(true);
    setError("");

    try {
      const result = await api.listConnections();
      setConnections(
        result.items.filter((item) => item.provider === "google")
      );
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Could not load connections."
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void refresh();
    }, 0);

    const onFocus = () => {
      void refresh();
    };

    window.addEventListener("focus", onFocus);

    return () => {
      window.clearTimeout(timer);
      window.removeEventListener("focus", onFocus);
    };
  }, [refresh]);

  async function connect() {
    if (window.location.hostname !== "localhost") {
      setError("Open http://localhost:3000 before connecting Google.");
      return;
    }

    setBusy(true);
    setError("");
    setNotice("");

    // Open synchronously to avoid browser popup blocking.
    const popup = window.open("about:blank", "_blank");

    if (!popup) {
      setError("Allow popups for localhost and try again.");
      setBusy(false);
      return;
    }

    popup.opener = null;

    try {
      const result = await api.authorizeGoogle();
      const url = new URL(result.authorization_url);

      if (
        url.origin !== "https://accounts.google.com" ||
        url.username ||
        url.password
      ) {
        throw new Error("Unexpected Google authorization URL.");
      }

      popup.location.replace(url.href);

      setNotice(
        "Complete Google authorization in the new tab, then return here and refresh."
      );
    } catch (err) {
      popup.close();

      setError(
        err instanceof Error ? err.message : "Google authorization failed."
      );
    } finally {
      setBusy(false);
    }
  }

  async function disconnect(id: string) {
    setBusy(true);
    setError("");
    setNotice("");

    try {
      const result = await api.disconnectGoogle(id);
      setNotice(result.message);
      setConfirmId(null);
      await refresh();
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Disconnect failed."
      );
    } finally {
      setBusy(false);
    }
  }

  const connected = connections.find(
    (item) => item.status === "connected"
  );

  return (
    <div className="mx-auto max-w-4xl space-y-6 px-4 py-8 sm:px-8">
      <div className="flex items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">
            Connections
          </h1>
          <p className="mt-2 text-sm text-slate-500">
            Connect your accounts to turn requests into real actions.
          </p>
        </div>

        <button
          type="button"
          onClick={() => void refresh()}
          disabled={loading || busy}
          className="flex items-center gap-2 rounded-xl border bg-white px-4 py-2 text-sm disabled:opacity-50"
        >
          <RefreshCw
            className={`h-4 w-4 ${loading ? "animate-spin" : ""}`}
          />
          Refresh
        </button>
      </div>

      {error && (
        <div role="alert" className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-700">
          {error}
        </div>
      )}

      {notice && (
        <div role="status" className="rounded-xl bg-indigo-50 p-4 text-sm text-indigo-700">
          {notice}
        </div>
      )}

      <section className="rounded-2xl border border-slate-200 bg-white p-6">
        <div className="flex items-start gap-4">
          <div className="rounded-xl bg-indigo-50 p-3 text-indigo-600">
            <Link2 className="h-6 w-6" />
          </div>

          <div className="min-w-0 flex-1">
            <h2 className="text-lg font-semibold">
              Google Workspace
            </h2>
            <p className="mt-1 text-sm text-slate-500">
              Connect Gmail and Google Calendar to Karya AI.
            </p>
          </div>

          {!loading && !error && (
            <span
              className={`rounded-full px-3 py-1 text-xs font-medium ${
                connected
                  ? "bg-emerald-50 text-emerald-700"
                  : "bg-slate-100 text-slate-600"
              }`}
            >
              {connected ? "Connected" : "Not connected"}
            </span>
          )}
        </div>

        <div className="mt-6 grid gap-3 sm:grid-cols-2">
          <div className="rounded-xl border p-4">
            <Mail className="mb-3 h-5 w-5 text-blue-600" />
            <h3 className="font-semibold">Gmail</h3>
            <p className="mt-1 text-sm text-slate-500">
              Create drafts and send approved emails.
            </p>
          </div>

          <div className="rounded-xl border p-4">
            <CalendarDays className="mb-3 h-5 w-5 text-emerald-600" />
            <h3 className="font-semibold">Google Calendar</h3>
            <p className="mt-1 text-sm text-slate-500">
              Check availability and create approved events.
            </p>
          </div>
        </div>

        <div className="mt-6 border-t pt-5">
          {loading ? (
            <div className="flex items-center gap-2 text-sm text-slate-500">
              <Loader2 className="h-4 w-4 animate-spin" />
              Loading account...
            </div>
          ) : connected ? (
            <div className="space-y-4">
              <div className="flex items-center gap-3">
                <CheckCircle2 className="h-5 w-5 shrink-0 text-emerald-600" />

                <div className="min-w-0">
                  <p className="break-all font-medium">
                    {connected.account_email}
                  </p>
                  <p className="text-xs text-slate-500">
                    Google account connected
                  </p>
                </div>
              </div>

              {confirmId === connected.id ? (
                <div className="space-y-3 rounded-xl border border-red-200 bg-red-50 p-4">
                  <p className="text-sm text-red-800">
                    Disconnect this account? Karya will remove its locally
                    stored Google credentials.
                  </p>

                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void disconnect(connected.id)}
                      className="rounded-lg bg-red-600 px-4 py-2 text-sm text-white disabled:opacity-50"
                    >
                      Confirm disconnect
                    </button>

                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => setConfirmId(null)}
                      className="rounded-lg border bg-white px-4 py-2 text-sm"
                    >
                      Cancel
                    </button>
                  </div>
                </div>
              ) : (
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => setConfirmId(connected.id)}
                  className="flex items-center gap-2 rounded-xl border border-red-200 px-4 py-2 text-sm text-red-600"
                >
                  <Unplug className="h-4 w-4" />
                  Disconnect account
                </button>
              )}
            </div>
          ) : (
            <button
              type="button"
              disabled={busy || loading}
              onClick={() => void connect()}
              className="flex items-center gap-2 rounded-xl bg-indigo-600 px-5 py-3 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
            >
              {busy ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <ExternalLink className="h-4 w-4" />
              )}
              Connect Google
            </button>
          )}
        </div>
      </section>

      <section className="flex gap-3 rounded-2xl border border-indigo-100 bg-indigo-50/60 p-5">
        <ShieldCheck className="h-5 w-5 shrink-0 text-indigo-600" />

        <div>
          <h3 className="font-semibold text-indigo-900">
            You stay in control
          </h3>
          <p className="mt-1 text-sm leading-relaxed text-slate-600">
            External actions require your approval. Google credentials
            are managed by the backend and are not exposed to the frontend.
            Disconnecting locally does not revoke permissions at Google.
          </p>
        </div>
      </section>

      <p className="text-center text-xs text-slate-400">
        Google integration is currently available in local development mode.
      </p>
    </div>
  );
}
