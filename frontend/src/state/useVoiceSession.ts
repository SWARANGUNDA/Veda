import { useCallback, useEffect, useRef, useState } from "react";
import type { LanguageCode, OrbState, ProviderChoice } from "../services/api";

export type VoiceMode = "ptt" | "vad";

export interface VoiceTurnItem {
  id: string;
  turnId: number;
  role: "user" | "assistant";
  text: string;
  meta: string;
  simulated: boolean;
}

function downsampleTo16kPcm16(input: Float32Array, srcRate: number): ArrayBuffer {
  const targetRate = 16000;
  let samples: Float32Array;
  if (srcRate === targetRate) {
    samples = input;
  } else {
    const ratio = srcRate / targetRate;
    const outLen = Math.max(1, Math.floor(input.length / ratio));
    samples = new Float32Array(outLen);
    for (let i = 0; i < outLen; i++) {
      const idx = Math.min(input.length - 1, Math.floor(i * ratio));
      samples[i] = input[idx];
    }
  }
  const buf = new ArrayBuffer(samples.length * 2);
  const view = new DataView(buf);
  for (let i = 0; i < samples.length; i++) {
    const clamped = Math.max(-1, Math.min(1, samples[i]));
    view.setInt16(i * 2, clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff, true);
  }
  return buf;
}

function base64ToArrayBuffer(b64: string): ArrayBuffer {
  const binary = atob(b64);
  const len = binary.length;
  const bytes = new Uint8Array(len);
  for (let i = 0; i < len; i++) {
    bytes[i] = binary.charCodeAt(i);
  }
  return bytes.buffer;
}

export function useVoiceSession(token: string) {
  const [connected, setConnected] = useState(false);
  const [serverState, setServerState] = useState<OrbState>("offline");
  const [mode, setMode] = useState<VoiceMode>("ptt");
  const [language, setLanguage] = useState<LanguageCode>("auto");
  const [provider, setProvider] = useState<ProviderChoice>("default");
  const [sttProvider, setSttProvider] = useState<string>("bilingual");
  const [ttsProvider, setTtsProvider] = useState<string>("piper");
  const [speechRate, setSpeechRate] = useState<number>(1.0);
  const [micActive, setMicActive] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [items, setItems] = useState<VoiceTurnItem[]>([]);

  const wsRef = useRef<WebSocket | null>(null);
  const audioCtxRef = useRef<AudioContext | null>(null);
  const mediaStreamRef = useRef<MediaStream | null>(null);
  const processorRef = useRef<ScriptProcessorNode | null>(null);
  const activeTurnRef = useRef<number>(0);
  const activeSourcesRef = useRef<AudioBufferSourceNode[]>([]);
  const nextPlayTimeRef = useRef<number>(0);

  const stopPlayback = useCallback(() => {
    for (const src of activeSourcesRef.current) {
      try {
        src.stop();
        src.disconnect();
      } catch {
        // Ignore already stopped nodes
      }
    }
    activeSourcesRef.current = [];
    if (audioCtxRef.current) {
      nextPlayTimeRef.current = audioCtxRef.current.currentTime;
    }
  }, []);

  const ensureAudioContext = useCallback((): AudioContext => {
    if (!audioCtxRef.current) {
      audioCtxRef.current = new AudioContext();
    }
    if (audioCtxRef.current.state === "suspended") {
      void audioCtxRef.current.resume();
    }
    return audioCtxRef.current;
  }, []);

  const enqueueAudioChunk = useCallback(
    async (wavB64: string, turnId: number) => {
      if (turnId < activeTurnRef.current) {
        return;
      }
      const ctx = ensureAudioContext();
      const raw = base64ToArrayBuffer(wavB64);
      const decoded = await ctx.decodeAudioData(raw.slice(0));
      if (turnId < activeTurnRef.current) {
        return;
      }
      const source = ctx.createBufferSource();
      source.buffer = decoded;
      source.playbackRate.value = speechRate;
      source.connect(ctx.destination);
      const startAt = Math.max(ctx.currentTime + 0.02, nextPlayTimeRef.current);
      nextPlayTimeRef.current = startAt + decoded.duration / Math.max(0.6, speechRate);
      activeSourcesRef.current.push(source);
      source.onended = () => {
        activeSourcesRef.current = activeSourcesRef.current.filter((s) => s !== source);
      };
      source.start(startAt);
    },
    [ensureAudioContext, speechRate],
  );

  const sendConfig = useCallback(
    (overrides?: Partial<{ mode: VoiceMode; language: LanguageCode; provider: ProviderChoice; sttProvider: string; ttsProvider: string; speechRate: number }>) => {
      const ws = wsRef.current;
      if (!ws || ws.readyState !== WebSocket.OPEN) return;
      ws.send(
        JSON.stringify({
          type: "config",
          mode: overrides?.mode ?? mode,
          language: overrides?.language ?? language,
          provider: overrides?.provider ?? provider,
          stt_provider: overrides?.sttProvider ?? sttProvider,
          tts_provider: overrides?.ttsProvider ?? ttsProvider,
          speech_rate: overrides?.speechRate ?? speechRate,
          sample_rate: 16000,
        }),
      );
    },
    [language, mode, provider, speechRate, sttProvider, ttsProvider],
  );

  const stopMicCapture = useCallback(() => {
    processorRef.current?.disconnect();
    processorRef.current = null;
    mediaStreamRef.current?.getTracks().forEach((t) => t.stop());
    mediaStreamRef.current = null;
    setMicActive(false);
  }, []);

  const disconnect = useCallback(() => {
    stopMicCapture();
    stopPlayback();
    wsRef.current?.close();
    wsRef.current = null;
    setConnected(false);
    setServerState("offline");
  }, [stopMicCapture, stopPlayback]);

  const connect = useCallback(() => {
    if (!token.trim()) {
      setError("Enter VEDA_AUTH_TOKEN before connecting voice.");
      return;
    }
    if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) return;

    setError(null);
    const proto = window.location.protocol === "https:" ? "wss" : "ws";
    const ws = new WebSocket(`${proto}://${window.location.host}/ws/voice`);
    ws.binaryType = "arraybuffer";
    wsRef.current = ws;

    ws.onopen = () => {
      ws.send(JSON.stringify({ type: "auth", token }));
    };

    ws.onmessage = (event) => {
      const msg = JSON.parse(event.data as string) as Record<string, unknown>;
      const t = msg.type as string;
      if (t === "auth_ok") {
        setConnected(true);
        setServerState("idle");
        sendConfig();
      } else if (t === "state") {
        const st = msg.state as OrbState;
        const turnId = Number(msg.turn_id ?? 0);
        if (turnId > activeTurnRef.current) {
          activeTurnRef.current = turnId;
        }
        setServerState(st);
      } else if (t === "interrupted") {
        const turnId = Number(msg.turn_id ?? 0);
        activeTurnRef.current = Math.max(activeTurnRef.current, turnId);
        stopPlayback();
      } else if (t === "transcript") {
        const turnId = Number(msg.turn_id ?? 0);
        setItems((prev) => [
          ...prev,
          {
            id: `tr-${turnId}-${Date.now()}`,
            turnId,
            role: "user",
            text: String(msg.text ?? ""),
            meta: `${msg.detected_language} • ${msg.provider} (${msg.latency_ms}ms)`,
            simulated: Boolean(msg.simulated),
          },
        ]);
      } else if (t === "assistant_text") {
        const turnId = Number(msg.turn_id ?? 0);
        setItems((prev) => [
          ...prev,
          {
            id: `as-${turnId}-${Date.now()}`,
            turnId,
            role: "assistant",
            text: String(msg.text ?? ""),
            meta: `${msg.model} • ${msg.display_time_ist}`,
            simulated: Boolean(msg.simulated),
          },
        ]);
      } else if (t === "audio_chunk") {
        const turnId = Number(msg.turn_id ?? 0);
        const wavB64 = String(msg.wav_b64 ?? "");
        if (wavB64) {
          void enqueueAudioChunk(wavB64, turnId);
        }
      } else if (t === "error") {
        setError(`${String(msg.code)}: ${String(msg.message)}`);
        setServerState("error");
      }
    };

    ws.onclose = () => {
      setConnected(false);
      setServerState("offline");
      stopMicCapture();
    };

    ws.onerror = () => {
      setError("WebSocket connection error on /ws/voice.");
      setServerState("error");
    };
  }, [enqueueAudioChunk, sendConfig, stopMicCapture, stopPlayback, token]);

  useEffect(() => {
    return () => {
      disconnect();
    };
  }, [disconnect]);

  const startMicStream = useCallback(async () => {
    if (!navigator.mediaDevices?.getUserMedia) {
      setError("Microphone requires localhost or HTTPS browser origin.");
      return;
    }
    const ws = wsRef.current;
    if (!ws || ws.readyState !== WebSocket.OPEN) {
      setError("Connect voice session first.");
      return;
    }
    setError(null);
    stopPlayback();
    const ctx = ensureAudioContext();
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    });
    mediaStreamRef.current = stream;
    const source = ctx.createMediaStreamSource(stream);
    const processor = ctx.createScriptProcessor(4096, 1, 1);
    processorRef.current = processor;

    if (mode === "ptt") {
      ws.send(JSON.stringify({ type: "start_listening", sample_rate: 16000 }));
    }

    processor.onaudioprocess = (ev) => {
      if (!wsRef.current || wsRef.current.readyState !== WebSocket.OPEN) return;
      const pcm = downsampleTo16kPcm16(ev.inputBuffer.getChannelData(0), ctx.sampleRate);
      wsRef.current.send(pcm);
    };

    source.connect(processor);
    processor.connect(ctx.destination);
    setMicActive(true);
  }, [ensureAudioContext, mode, stopPlayback]);

  const stopMicStream = useCallback(() => {
    stopMicCapture();
    const ws = wsRef.current;
    if (ws && ws.readyState === WebSocket.OPEN && mode === "ptt") {
      ws.send(JSON.stringify({ type: "stop_listening" }));
    }
  }, [mode, stopMicCapture]);

  const cancelTurn = useCallback(() => {
    activeTurnRef.current += 1;
    stopPlayback();
    const ws = wsRef.current;
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ type: "cancel" }));
    }
  }, [stopPlayback]);

  return {
    connected,
    serverState,
    mode,
    setMode: (next: VoiceMode) => {
      setMode(next);
      sendConfig({ mode: next });
    },
    language,
    setLanguage: (next: LanguageCode) => {
      setLanguage(next);
      sendConfig({ language: next });
    },
    provider,
    setProvider: (next: ProviderChoice) => {
      setProvider(next);
      sendConfig({ provider: next });
    },
    sttProvider,
    setSttProvider: (next: string) => {
      setSttProvider(next);
      sendConfig({ sttProvider: next });
    },
    ttsProvider,
    setTtsProvider: (next: string) => {
      setTtsProvider(next);
      sendConfig({ ttsProvider: next });
    },
    speechRate,
    setSpeechRate: (next: number) => {
      setSpeechRate(next);
      sendConfig({ speechRate: next });
    },
    micActive,
    error,
    items,
    connect,
    disconnect,
    startMicStream,
    stopMicStream,
    cancelTurn,
    clearItems: () => setItems([]),
  };
}
