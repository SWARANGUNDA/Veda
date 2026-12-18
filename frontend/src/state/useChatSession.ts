import { useCallback, useEffect, useRef, useState } from "react";
import {
  ApiClientError,
  type ApiErrorPayload,
  type HealthResponse,
  type LanguageCode,
  type OrbState,
  type ProviderChoice,
  clearRemoteSession,
  fetchHealth,
  sendChat,
} from "../services/api";

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  text: string;
  language: LanguageCode;
  provider?: string;
  model?: string;
  simulated?: boolean;
  latencyMs?: number;
  displayTimeIst: string;
}

interface FailedTurn {
  text: string;
  language: LanguageCode;
  provider: ProviderChoice;
}

const TOKEN_STORAGE_KEY = "veda.local.auth_token";

function generateSessionId(): string {
  return `veda-${Math.random().toString(36).slice(2, 10)}`;
}

function nowIstString(): string {
  return new Intl.DateTimeFormat("en-IN", {
    timeZone: "Asia/Kolkata",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
  }).format(new Date());
}

export function useChatSession() {
  const [token, setTokenState] = useState<string>(() => {
    try {
      return sessionStorage.getItem(TOKEN_STORAGE_KEY) ?? "";
    } catch {
      return "";
    }
  });
  const [sessionId, setSessionId] = useState<string>(generateSessionId);
  const [language, setLanguage] = useState<LanguageCode>("auto");
  const [provider, setProvider] = useState<ProviderChoice>("default");
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [backendOnline, setBackendOnline] = useState<boolean>(false);
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<ApiErrorPayload | null>(null);
  const [failedTurn, setFailedTurn] = useState<FailedTurn | null>(null);
  const [orbPulse, setOrbPulse] = useState<"idle" | "speaking">("idle");

  const abortRef = useRef<AbortController | null>(null);

  const saveToken = useCallback((nextToken: string) => {
    const cleaned = nextToken.trim();
    setTokenState(cleaned);
    setError(null);
    try {
      if (cleaned) {
        sessionStorage.setItem(TOKEN_STORAGE_KEY, cleaned);
      } else {
        sessionStorage.removeItem(TOKEN_STORAGE_KEY);
      }
    } catch {
      // Ignore storage restrictions
    }
  }, []);

  const refreshHealth = useCallback(async () => {
    try {
      const h = await fetchHealth();
      setHealth(h);
      setBackendOnline(true);
    } catch {
      setBackendOnline(false);
    }
  }, []);

  useEffect(() => {
    void refreshHealth();
    const timer = window.setInterval(() => {
      void refreshHealth();
    }, 10000);
    return () => window.clearInterval(timer);
  }, [refreshHealth]);

  const submitMessage = useCallback(
    async (rawText: string, override?: { language: LanguageCode; provider: ProviderChoice; skipUserAppend?: boolean }) => {
      const text = rawText.trim();
      if (!text || loading) return;

      const activeLang = override?.language ?? language;
      const activeProvider = override?.provider ?? provider;

      if (!token) {
        setError({
          code: "auth_required",
          message: "Enter your local VEDA_AUTH_TOKEN before sending messages.",
          retryable: false,
          statusCode: 401,
        });
        return;
      }

      if (!override?.skipUserAppend) {
        setMessages((prev) => [
          ...prev,
          {
            id: `u-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
            role: "user",
            text,
            language: activeLang,
            displayTimeIst: nowIstString(),
          },
        ]);
      }

      setError(null);
      setFailedTurn(null);
      setLoading(true);
      const controller = new AbortController();
      abortRef.current = controller;

      try {
        const res = await sendChat(
          {
            sessionId,
            text,
            language: activeLang,
            provider: activeProvider,
            token,
          },
          controller.signal,
        );
        setMessages((prev) => [
          ...prev,
          {
            id: res.event_id,
            role: "assistant",
            text: res.response,
            language: res.language,
            provider: res.provider,
            model: res.model,
            simulated: res.simulated,
            latencyMs: res.latency_ms,
            displayTimeIst: res.display_time_ist,
          },
        ]);
        setOrbPulse("speaking");
        window.setTimeout(() => setOrbPulse("idle"), 1600);
      } catch (err) {
        if (err instanceof DOMException && err.name === "AbortError") {
          setError({
            code: "request_cancelled",
            message: "Generation cancelled by user.",
            retryable: true,
            statusCode: 499,
          });
          setFailedTurn({ text, language: activeLang, provider: activeProvider });
        } else if (err instanceof ApiClientError) {
          setError(err.payload);
          setFailedTurn({ text, language: activeLang, provider: activeProvider });
        } else {
          setError({
            code: "network_error",
            message: "Could not reach VEDA backend on 127.0.0.1:8000.",
            retryable: true,
            statusCode: 0,
          });
          setFailedTurn({ text, language: activeLang, provider: activeProvider });
        }
      } finally {
        abortRef.current = null;
        setLoading(false);
      }
    },
    [language, loading, provider, sessionId, token],
  );

  const cancelRequest = useCallback(() => {
    abortRef.current?.abort();
  }, []);

  const retryLastFailed = useCallback(() => {
    if (!failedTurn) return;
    void submitMessage(failedTurn.text, {
      language: failedTurn.language,
      provider: failedTurn.provider,
      skipUserAppend: true,
    });
  }, [failedTurn, submitMessage]);

  const resetSession = useCallback(async () => {
    abortRef.current?.abort();
    const oldId = sessionId;
    setMessages([]);
    setError(null);
    setFailedTurn(null);
    setSessionId(generateSessionId());
    if (token) {
      try {
        await clearRemoteSession(oldId, token);
      } catch {
        // Ignore cleanup failure
      }
    }
  }, [sessionId, token]);

  let orbState: OrbState = "idle";
  if (!backendOnline) {
    orbState = "offline";
  } else if (loading) {
    orbState = "thinking";
  } else if (error) {
    orbState = "error";
  } else if (orbPulse === "speaking") {
    orbState = "speaking";
  }

  return {
    token,
    saveToken,
    sessionId,
    language,
    setLanguage,
    provider,
    setProvider,
    messages,
    health,
    backendOnline,
    loading,
    error,
    canRetry: Boolean(failedTurn),
    orbState,
    refreshHealth,
    submitMessage,
    cancelRequest,
    retryLastFailed,
    resetSession,
  };
}
