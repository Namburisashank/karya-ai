"use client";

import { useEffect, useRef, useState } from "react";
import { Volume2, Loader2 } from "lucide-react";
import { api } from "@/lib/api";
import { voiceLabels } from "@/lib/result-localization";
import type { Language } from "@/lib/types";

interface Props {
  text: string;
  language: Language;
}

export default function VoiceOutput({ text, language }: Props) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [audioUrl, setAudioUrl] = useState("");

  const mounted = useRef(true);
  const currentUrl = useRef("");

  useEffect(() => {
    mounted.current = true;

    return () => {
      mounted.current = false;

      if (currentUrl.current) {
        URL.revokeObjectURL(currentUrl.current);
      }
    };
  }, []);

  async function generateAudio() {
    if (busy || !text.trim()) return;

    setBusy(true);
    setError("");

    try {
      const audio = await api.synthesize(
        Array.from(text).slice(0, 1000).join(""),
        language
      );

      if (!mounted.current) return;

      if (currentUrl.current) {
        URL.revokeObjectURL(currentUrl.current);
      }

      const url = URL.createObjectURL(audio);
      currentUrl.current = url;
      setAudioUrl(url);
    } catch (err) {
      if (mounted.current) {
        setError(
          err instanceof Error
            ? err.message
            : "Speech generation failed."
        );
      }
    } finally {
      if (mounted.current) {
        setBusy(false);
      }
    }
  }

  return (
    <div className="mt-3 space-y-2">
      <button
        type="button"
        disabled={busy}
        onClick={generateAudio}
        className="flex items-center gap-2 rounded-lg border border-indigo-200 px-3 py-2 text-xs font-semibold text-indigo-600 disabled:opacity-50"
      >
        {busy ? (
          <Loader2 className="size-4 animate-spin" />
        ) : (
          <Volume2 className="size-4" />
        )}

        {busy ? voiceLabels[language].generating : voiceLabels[language].listen}
      </button>

      {audioUrl && (
        <audio
          key={audioUrl}
          controls
          src={audioUrl}
          className="w-full max-w-sm"
        />
      )}

      {error && (
        <p role="alert" className="text-xs text-red-600">
          {error}
        </p>
      )}
    </div>
  );
}
