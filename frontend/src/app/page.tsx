"use client";

import { useState } from "react";
import VoiceInput from "@/components/karya/voice-input";
import { api } from "@/lib/api";
import type { Workflow, WorkflowDetail } from "@/lib/types";
import { WorkflowPanel } from "@/components/karya/workflow-panel";
import GoogleConnections from "@/components/karya/google-connections";
import {
  ArrowUp,
  ArrowUpRight,
  CalendarDays,
  CheckCircle2,
  ChevronDown,
  FileText,
  History,
  Languages,
  Link2,
  Mail,
  Menu,
  Plus,
  Settings,
  ShieldCheck,
  Sparkles,
  X,
  Zap,
} from "lucide-react";

type Language = "en-IN" | "te-IN" | "hi-IN";
type View = "workspace" | "history" | "connections" | "settings";

const suggestions = [
  {
    title: "Prepare interview notes",
    description: "Create a ready-to-download document",
    prompt: "Create Python interview preparation notes with examples.",
    icon: FileText,
    color: "bg-indigo-50 text-indigo-600",
  },
  {
    title: "Draft an email",
    description: "Write a professional email",
    prompt: "Prepare a professional email for a software developer job application.",
    icon: Mail,
    color: "bg-blue-50 text-blue-600",
  },
  {
    title: "Plan my schedule",
    description: "Check availability and create events",
    prompt: "Help me schedule an interview preparation session tomorrow.",
    icon: CalendarDays,
    color: "bg-emerald-50 text-emerald-600",
  },
  {
    title: "Get things done",
    description: "Turn a goal into actionable steps",
    prompt: "Create interview preparation notes and help me schedule a practice session.",
    icon: Zap,
    color: "bg-amber-50 text-amber-600",
  },
];

const languages = [
  { value: "en-IN", label: "English" },
  { value: "te-IN", label: "Telugu" },
  { value: "hi-IN", label: "Hindi" },
];

const navigation = [
  { id: "workspace", label: "Workspace", icon: Sparkles },
  { id: "history", label: "Workflow history", icon: History },
  { id: "connections", label: "Connections", icon: Link2 },
  { id: "settings", label: "Settings", icon: Settings },
] as const;

export default function Home() {
  const [request, setRequest] = useState("");
  const [language, setLanguage] = useState<Language>("en-IN");
  const [view, setView] = useState<View>("workspace");
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [voiceBusy, setVoiceBusy] = useState(false);
  const [inputType, setInputType] = useState<"text" | "voice">("text");
  const [workflow, setWorkflow] = useState<WorkflowDetail | null>(null);
  const [history, setHistory] = useState<Workflow[]>([]);

  function newTask() {
    if (busy || voiceBusy) return;
    setWorkflow(null);
    setRequest("");
    setInputType("text");
    setNotice("");
    setView("workspace");
    setSidebarOpen(false);
  }

  async function navigate(nextView: View) {
    if (busy || voiceBusy) return;

    setView(nextView);
    setNotice("");
    setSidebarOpen(false);

    if (nextView === "history") {
      setBusy(true);

      try {
        const result = await api.listWorkflows(100);
        setHistory(result.items);
      } catch (err) {
        setNotice(err instanceof Error ? err.message : "History unavailable.");
      } finally {
        setBusy(false);
      }
    }
  }

  async function openWorkflow(id: string) {
    if (busy || voiceBusy) return;

    setBusy(true);
    setNotice("");

    try {
      const result = await api.getWorkflow(id);
      setWorkflow(result);
      setRequest(result.original_request);
      setInputType(result.input_type);
      setLanguage(result.language);
      setView("workspace");
    } catch (err) {
      setNotice(err instanceof Error ? err.message : "Workflow unavailable.");
    } finally {
      setBusy(false);
    }
  }

  async function submitRequest() {
    if (busy || voiceBusy || request.trim().length < 3) return;

    setBusy(true);
    setNotice("");
    setWorkflow(null);

    try {
      const created = await api.createWorkflow(
        request.trim(),
        language,
        inputType
      );

      setWorkflow(await api.getWorkflow(created.id));
    } catch (err) {
      setNotice(
        err instanceof Error
          ? err.message
          : "Workflow creation failed."
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="min-h-dvh bg-[#f8f9fc] text-slate-900">

      {sidebarOpen && (
        <button
          aria-label="Close navigation"
          className="fixed inset-0 z-30 bg-slate-950/30 lg:hidden"
          onClick={() => setSidebarOpen(false)}
        />
      )}

      <aside
        className={`fixed inset-y-0 left-0 z-40 flex w-64 flex-col border-r
        border-slate-200 bg-white transition-transform
        ${sidebarOpen ? "translate-x-0" : "-translate-x-full"}
        lg:translate-x-0`}
      >
        <div className="flex items-center gap-3 px-6 py-7">
          <div className="flex size-10 items-center justify-center rounded-xl bg-indigo-600 text-white">
            <Zap className="size-5" />
          </div>

          <div>
            <h1 className="text-lg font-bold tracking-tight">
              Karya<span className="text-indigo-600"> AI</span>
            </h1>
            <p className="text-[10px] text-slate-500">
              YOUR WORDS. REAL ACTIONS.
            </p>
          </div>

          <button
            aria-label="Close sidebar"
            onClick={() => setSidebarOpen(false)}
            className="ml-auto lg:hidden"
          >
            <X className="size-5" />
          </button>
        </div>

        <div className="px-4">
          <button
            onClick={newTask}
            className="flex w-full items-center justify-center gap-2 rounded-xl bg-indigo-600 px-4 py-3 text-sm font-semibold text-white hover:bg-indigo-700"
          >
            <Plus className="size-4" />
            New task
          </button>
        </div>

        <nav className="mt-8 space-y-1 px-3">
          <p className="mb-3 px-3 text-[11px] font-semibold uppercase tracking-widest text-slate-400">
            Workspace
          </p>

          {navigation.map((item) => {
            const Icon = item.icon;

            return (
              <button
                key={item.id}
                onClick={() => navigate(item.id)}
                aria-current={view === item.id ? "page" : undefined}
                className={`flex w-full items-center gap-3 rounded-lg px-3 py-3 text-left text-sm font-medium transition-colors
                  ${
                    view === item.id
                      ? "bg-indigo-50 text-indigo-700"
                      : "text-slate-600 hover:bg-slate-50"
                  }`}
              >
                <Icon className="size-[18px]" />
                {item.label}
              </button>
            );
          })}
        </nav>

        <div className="mt-auto p-4">
          <div className="rounded-xl border border-indigo-100 bg-indigo-50/70 p-4">
            <div className="flex items-center gap-2 text-sm font-semibold text-indigo-700">
              <ShieldCheck className="size-4" />
              You stay in control
            </div>
            <p className="mt-2 text-xs leading-5 text-slate-600">
              External actions require your approval before execution.
            </p>
          </div>

          <div className="mt-4 flex items-center gap-3 border-t border-slate-100 pt-4">
            <div className="flex size-9 items-center justify-center rounded-full bg-indigo-100 font-semibold text-indigo-700">
              K
            </div>
            <div>
              <p className="text-sm font-semibold">Karya Workspace</p>
              <p className="text-xs text-slate-500">Development mode</p>
            </div>
          </div>
        </div>
      </aside>

      <div className="lg:pl-64">

        <header className="flex h-17 items-center justify-between border-b border-slate-200 bg-white px-5 sm:px-8">
          <div className="flex items-center gap-3">
            <button
              aria-label="Open navigation"
              onClick={() => setSidebarOpen(true)}
              className="lg:hidden"
            >
              <Menu className="size-5" />
            </button>

            <span className="text-sm font-semibold capitalize">
              {view}
            </span>
          </div>

          <div className="flex items-center gap-2 rounded-full border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-600">
            <Sparkles className="size-3.5 text-indigo-600" />
            Powered by Sarvam AI
          </div>
        </header>

        {view === "workspace" ? (
          <main className="mx-auto max-w-5xl px-5 pb-12 pt-12 sm:px-8 sm:pt-20">

            <section className="text-center">
              <div className="mx-auto mb-6 flex size-16 items-center justify-center rounded-2xl bg-indigo-600 text-white shadow-lg shadow-indigo-200">
                <Sparkles className="size-8" />
              </div>

              <div className="mb-4 inline-flex items-center gap-2 rounded-full border border-indigo-100 bg-indigo-50 px-3 py-1 text-xs font-medium text-indigo-700">
                <Zap className="size-3" />
                Your AI action assistant
              </div>

              <h2 className="text-3xl font-bold tracking-tight sm:text-5xl">
                Less planning.{" "}
                <span className="text-indigo-600">More doing.</span>
              </h2>

              <p className="mx-auto mt-4 max-w-xl text-sm leading-7 text-slate-500 sm:text-base">
                Tell Karya what you need to get done. Turn everyday
                requests into documents, emails, calendar events,
                and real actions.
              </p>
            </section>

            <section className="mx-auto mt-10 max-w-3xl">

              <form
                onSubmit={(event) => {
                  event.preventDefault();
                  submitRequest();
                }}
                className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm focus-within:border-indigo-300 focus-within:ring-4 focus-within:ring-indigo-50"
              >
                <textarea
                  value={request}
                  onChange={(event) => {
                    setRequest(event.target.value);
                    setNotice("");
                  }}
                  aria-label="Describe your task"
                  maxLength={10000}
                  placeholder="What would you like to get done today?"
                  className="min-h-32 w-full resize-y bg-transparent px-5 py-5 text-base leading-7 outline-none placeholder:text-slate-400"
                />

                <div className="flex flex-wrap items-center justify-between gap-3 px-4 pb-4">

                  <div className="flex items-center gap-2">
                    <div className="relative flex items-center gap-2 rounded-lg border border-slate-200 px-3 py-2 text-sm text-slate-600">
                      <Languages className="size-4" />
                      <select
                        aria-label="Task language"
                        disabled={busy || voiceBusy}
                        value={language}
                        onChange={(event) =>
                          setLanguage(event.target.value as Language)
                        }
                        className="appearance-none bg-transparent pr-5 outline-none"
                      >
                        {languages.map((item) => (
                          <option key={item.value} value={item.value}>
                            {item.label}
                          </option>
                        ))}
                      </select>
                      <ChevronDown className="pointer-events-none absolute right-2 size-3" />
                    </div>

                    <VoiceInput
                      language={language}
                      disabled={busy}
                      onBusyChange={setVoiceBusy}
                      onError={setNotice}
                      onTranscript={(text) => {
                        setRequest(text);
                        setInputType("voice");
                        setNotice("Voice transcribed. Review your request before creating the workflow.");
                      }}
                    />
                  </div>

                  <button
                    type="submit"
                    disabled={busy || voiceBusy || request.trim().length < 3}
                    className="flex items-center gap-2 rounded-xl bg-indigo-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-indigo-700 disabled:cursor-not-allowed disabled:opacity-40"
                  >
                    {busy ? "Please wait..." : "Create workflow"}
                    <ArrowUp className="size-4" />
                  </button>
                </div>
              </form>

              {notice && (
                <div role="status" className="mt-3 rounded-lg border border-indigo-100 bg-indigo-50 p-3 text-sm text-indigo-700">
                  {notice}
                </div>
              )}

              <p className="mt-3 text-center text-xs text-slate-400">
                English, Telugu and Hindi supported by Sarvam AI.
              </p>

              {workflow && (
                <WorkflowPanel
                  key={workflow.id}
                  workflow={workflow}
                  onUpdate={setWorkflow}
                />
              )}

              <div className="mt-10">
                <h3 className="mb-4 text-sm font-semibold text-slate-600">
                  Try something to get started
                </h3>

                <div className="grid gap-3 sm:grid-cols-2">
                  {suggestions.map((item) => {
                    const Icon = item.icon;

                    return (
                      <button
                        key={item.title}
                        onClick={() => {
                          if (voiceBusy || busy) return;
                          setRequest(item.prompt);
                          setInputType("text");
                          setNotice("");
                        }}
                        className="group flex items-center gap-4 rounded-xl border border-slate-200 bg-white p-4 text-left transition hover:border-indigo-300 hover:shadow-sm"
                      >
                        <div className={`rounded-xl p-3 ${item.color}`}>
                          <Icon className="size-5" />
                        </div>

                        <div className="min-w-0 flex-1">
                          <p className="text-sm font-semibold">
                            {item.title}
                          </p>
                          <p className="mt-1 text-xs leading-5 text-slate-500">
                            {item.description}
                          </p>
                        </div>

                        <ArrowUpRight className="size-4 shrink-0 text-slate-300 group-hover:text-indigo-600" />
                      </button>
                    );
                  })}
                </div>
              </div>

              <div className="mt-9 flex flex-wrap justify-center gap-x-6 gap-y-3 text-xs text-slate-500">
                {[
                  "Action-oriented workflows",
                  "Human approval",
                  "Verified results",
                ].map((item) => (
                  <span key={item} className="flex items-center gap-1.5">
                    <CheckCircle2 className="size-3.5 text-emerald-600" />
                    {item}
                  </span>
                ))}
              </div>

            </section>
          </main>
        ) : view === "history" ? (
          <main className="mx-auto max-w-5xl px-5 py-10 sm:px-8">
            <div className="flex items-center justify-between">
              <h2 className="text-2xl font-bold">Workflow history</h2>

              <button
                disabled={busy}
                onClick={() => void navigate("history")}
                className="rounded-lg border bg-white px-4 py-2 text-sm"
              >
                Refresh
              </button>
            </div>

            {notice && (
              <p role="alert" className="mt-4 text-sm text-red-600">
                {notice}
              </p>
            )}

            <div className="mt-6 space-y-3">
              {busy && (
                <p className="text-sm text-slate-500">Loading workflows...</p>
              )}

              {!busy && history.length === 0 && (
                <p className="text-sm text-slate-500">No workflows found.</p>
              )}

              {history.map((item) => (
                <button
                  key={item.id}
                  disabled={busy}
                  onClick={() => void openWorkflow(item.id)}
                  className="flex w-full items-center gap-4 rounded-xl border border-slate-200 bg-white p-4 text-left hover:border-indigo-300 disabled:opacity-50"
                >
                  <div className="rounded-lg bg-indigo-50 p-3 text-indigo-600">
                    <History className="size-5" />
                  </div>

                  <div className="min-w-0 flex-1">
                    <p className="font-semibold">{item.title}</p>

                    <p className="mt-1 truncate text-xs text-slate-500">
                      {item.original_request}
                    </p>

                    <p className="mt-1 text-xs text-slate-400">
                      {new Date(item.created_at).toLocaleString()}
                    </p>
                  </div>

                  <span className="rounded-full bg-slate-100 px-3 py-1 text-xs capitalize">
                    {item.status.replaceAll("_", " ")}
                  </span>
                </button>
              ))}
            </div>
          </main>
        ) : view === "connections" ? (
          <GoogleConnections />
        ) : (
          <main className="mx-auto max-w-5xl px-5 py-10 sm:px-8">
            <h2 className="text-2xl font-bold capitalize">{view}</h2>

            <div className="mt-6 rounded-2xl border border-slate-200 bg-white p-10 text-center">
              <div className="mx-auto flex size-12 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600">
                <Settings />
              </div>

              <h3 className="mt-4 font-semibold">
                Workspace settings
              </h3>

              <p className="mt-2 text-sm text-slate-500">
                This section will be connected to the backend in the next implementation step.
              </p>

              <button
                onClick={() => navigate("workspace")}
                className="mt-6 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700"
              >
                Back to workspace
              </button>
            </div>
          </main>
        )}

        <footer className="pb-6 text-center text-xs text-slate-400">
          Karya AI - Built with Sarvam AI
        </footer>

      </div>
    </div>
  );
}
