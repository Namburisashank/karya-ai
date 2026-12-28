"use client";

import { useEffect, useRef, useState } from "react";
import { Mic, Square, Loader2 } from "lucide-react";
import { api } from "@/lib/api";
import type { Language } from "@/lib/types";

interface Props {
  language: Language;
  disabled?: boolean;
  onTranscript: (text: string) => void;
  onError: (message: string) => void;
  onBusyChange: (busy: boolean) => void;
}

export default function VoiceInput({
  language,
  disabled,
  onTranscript,
  onError,
  onBusyChange,
}: Props) {
  const [status, setStatus] = useState<
    "idle" | "starting" | "recording" | "processing"
  >("idle");

  const recorder = useRef<MediaRecorder | null>(null);
  const stream = useRef<MediaStream | null>(null);
  const timer = useRef<number | null>(null);
  const mounted = useRef(true);

  useEffect(() => {
    mounted.current = true;

    return () => {
      mounted.current = false;

      if (timer.current !== null) {
        window.clearTimeout(timer.current);
      }

      if (recorder.current) {
        recorder.current.onstop = null;

        if (recorder.current.state !== "inactive") {
          recorder.current.stop();
        }
      }

      stream.current?.getTracks().forEach(
        (track) => track.stop()
      );
    };
  }, []);

  function stopRecording() {
    if (recorder.current?.state === "recording") {
      recorder.current.stop();
    }
  }

  async function startRecording() {
    if (status !== "idle" || disabled) return;

    if (!navigator.mediaDevices?.getUserMedia ||
        typeof MediaRecorder === "undefined") {
      onError("Microphone recording is unavailable in this browser.");
      return;
    }

    setStatus("starting");
    onBusyChange(true);
    onError("");

    try {
      const media = await navigator.mediaDevices.getUserMedia({
        audio: true,
      });

      if (!mounted.current) {
        media.getTracks().forEach((track) => track.stop());
        return;
      }

      stream.current = media;

      const mimeType = [
        "audio/webm;codecs=opus",
        "audio/webm",
        "audio/mp4",
        "audio/ogg;codecs=opus",
      ].find((type) => MediaRecorder.isTypeSupported(type));

      if (!mimeType) {
        throw new Error("No supported recording format found.");
      }

      const instance = new MediaRecorder(media, {
        mimeType,
        audioBitsPerSecond: 64000,
      });

      recorder.current = instance;

      const chunks: Blob[] = [];

      instance.ondataavailable = (event) => {
        if (event.data.size > 0) {
          chunks.push(event.data);
        }
      };

      instance.onstop = async () => {
        if (timer.current !== null) {
          window.clearTimeout(timer.current);
          timer.current = null;
        }

        media.getTracks().forEach((track) => track.stop());
        stream.current = null;

        if (!mounted.current) return;

        setStatus("processing");

        try {
          const audio = new Blob(chunks, {
            type: instance.mimeType || mimeType,
          });

          if (!audio.size) {
            throw new Error("No audio was recorded.");
          }

          if (audio.size > 10 * 1024 * 1024) {
            throw new Error("Recording exceeds the 10 MB limit.");
          }

          const result = await api.transcribe(audio, language);

          if (mounted.current) {
            onTranscript(result.transcript);
          }
        } catch (error) {
          if (mounted.current) {
            onError(
              error instanceof Error
                ? error.message
                : "Transcription failed."
            );
          }
        } finally {
          if (mounted.current) {
            setStatus("idle");
            onBusyChange(false);
          }
        }
      };

      instance.onerror = () => {
        instance.onstop = null;

        if (timer.current !== null) {
          window.clearTimeout(timer.current);
          timer.current = null;
        }

        if (instance.state !== "inactive") {
          instance.stop();
        }

        media.getTracks().forEach((track) => track.stop());

        if (mounted.current) {
          setStatus("idle");
          onBusyChange(false);
          onError("Microphone recording failed.");
        }
      };

      instance.start(250);
      setStatus("recording");

      timer.current = window.setTimeout(stopRecording, 60000);
    } catch (error) {
      stream.current?.getTracks().forEach(
        (track) => track.stop()
      );

      if (mounted.current) {
        setStatus("idle");
        onBusyChange(false);

        onError(
          error instanceof Error
            ? error.message
            : "Unable to access the microphone."
        );
      }
    }
  }

  const recording = status === "recording";
  const loading = status === "starting" || status === "processing";

  return (
    <button
      type="button"
      disabled={loading || (disabled && !recording)}
      onClick={recording ? stopRecording : startRecording}
      aria-label={recording ? "Stop recording" : "Record voice"}
      title={recording ? "Stop recording" : "Speak your task"}
      className={`flex items-center gap-2 rounded-lg border px-3 py-2 text-sm
        disabled:opacity-50 ${
          recording
            ? "animate-pulse border-red-200 bg-red-50 text-red-600"
            : "border-slate-200 text-slate-600 hover:bg-indigo-50"
        }`}
    >
      {loading ? (
        <Loader2 className="size-4 animate-spin" />
      ) : recording ? (
        <Square className="size-4 fill-current" />
      ) : (
        <Mic className="size-4" />
      )}

      {recording
        ? "Stop"
        : status === "processing"
          ? "Transcribing..."
          : status === "starting"
            ? "Connecting..."
            : "Speak"}
    </button>
  );
}
