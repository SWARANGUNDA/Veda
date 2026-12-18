export type LanguageCode = "auto" | "en" | "te" | "mixed";
export type ProviderChoice = "default" | "mock" | "ollama";
export type OrbState = "idle" | "listening" | "thinking" | "speaking" | "offline" | "error";

export interface HealthResponse {
  status: "ok" | "degraded";
  mode: string;
  llm_provider: string;
  llm_model: string;
  ollama_reachable: boolean;
  voice_framework?: string;
  stt_provider?: string;
  tts_provider?: string;
  paid_services_enabled: boolean;
  auth_configured: boolean;
  timezone: string;
  timestamp_utc: string;
}

export interface ProposedAction {
  id: string;
  tool: string;
  args: Record<string, unknown>;
  status: "pending" | "approved" | "rejected";
}

export interface ChatResponse {
  event_id: string;
  session_id: string;
  correlation_id: string;
  language: LanguageCode;
  response: string;
  provider: string;
  model: string;
  simulated: boolean;
  latency_ms: number;
  proposed_actions: ProposedAction[];
  timestamp_utc: string;
  display_time_ist: string;
}

export interface ApiErrorPayload {
  code: string;
  message: string;
  correlation_id?: string;
  retryable: boolean;
  statusCode: number;
}

export class ApiClientError extends Error {
  readonly payload: ApiErrorPayload;

  constructor(payload: ApiErrorPayload) {
    super(payload.message);
    this.name = "ApiClientError";
    this.payload = payload;
  }
}

export async function fetchHealth(signal?: AbortSignal): Promise<HealthResponse> {
  const res = await fetch("/health", { signal });
  if (!res.ok) {
    throw new ApiClientError({
      code: "health_unreachable",
      message: `Health probe failed with HTTP ${res.status}`,
      retryable: true,
      statusCode: res.status,
    });
  }
  return (await res.json()) as HealthResponse;
}

export async function sendChat(
  params: {
    sessionId: string;
    text: string;
    language: LanguageCode;
    provider: ProviderChoice;
    token: string;
  },
  signal?: AbortSignal,
): Promise<ChatResponse> {
  const res = await fetch("/api/chat", {
    method: "POST",
    signal,
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${params.token}`,
    },
    body: JSON.stringify({
      session_id: params.sessionId,
      text: params.text,
      language: params.language,
      provider: params.provider,
    }),
  });

  if (!res.ok) {
    let parsed: { error?: Partial<ApiErrorPayload> } | null = null;
    try {
      parsed = (await res.json()) as { error?: Partial<ApiErrorPayload> };
    } catch {
      parsed = null;
    }
    const err = parsed?.error;
    throw new ApiClientError({
      code: err?.code ?? `http_${res.status}`,
      message: err?.message ?? `Request failed with HTTP ${res.status}`,
      correlation_id: err?.correlation_id,
      retryable: err?.retryable ?? res.status >= 500,
      statusCode: res.status,
    });
  }

  return (await res.json()) as ChatResponse;
}

export async function clearRemoteSession(sessionId: string, token: string): Promise<void> {
  await fetch(`/api/chat/${encodeURIComponent(sessionId)}`, {
    method: "DELETE",
    headers: { Authorization: `Bearer ${token}` },
  });
}
