import { useState } from "react";
import { AuthGate } from "../components/AuthGate";
import { VedaOrb } from "../components/VedaOrb";
import type { LanguageCode, ProviderChoice } from "../services/api";
import type { useChatSession } from "../state/useChatSession";

const QUICK_PROMPTS: Array<{ label: string; lang: LanguageCode; text: string }> = [
  { label: "EN Intro", lang: "en", text: "Introduce yourself as VEDA in two short sentences." },
  { label: "తెలుగు పరిచయం", lang: "te", text: "నమస్కారం వేదా, మీరు తెలుగులో ఒక చిన్న వాక్యంలో పరిచయం చేసుకోండి." },
  { label: "Tenglish Mix", lang: "mixed", text: "Repu morning 9 AM ki study plan remind cheyagalava?" },
];

interface ChatPageProps {
  chat: ReturnType<typeof useChatSession>;
  reducedMotion: boolean;
}

export function ChatPage({ chat, reducedMotion }: ChatPageProps) {
  const [input, setInput] = useState("");

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!input.trim() || chat.loading) return;
    const text = input;
    setInput("");
    void chat.submitMessage(text);
  };

  return (
    <main className="workspace">
      <aside className="sidebar">
        <VedaOrb state={chat.orbState} reducedMotion={reducedMotion} />

        <div className="panel">
          <h2 className="panel__title">Session & Controls</h2>
          <p className="meta-line">
            Session: <code>{chat.sessionId}</code>
          </p>
          <div className="field">
            <label htmlFor="lang-select">Language Mode</label>
            <select
              id="lang-select"
              className="select"
              value={chat.language}
              onChange={(e) => chat.setLanguage(e.target.value as LanguageCode)}
            >
              <option value="auto">Auto (EN / TE / Mixed)</option>
              <option value="en">English (en)</option>
              <option value="te">Telugu — తెలుగు (te)</option>
              <option value="mixed">Tenglish Mix (mixed)</option>
            </select>
          </div>
          <div className="field">
            <label htmlFor="provider-select">LLM Provider</label>
            <select
              id="provider-select"
              className="select"
              value={chat.provider}
              onChange={(e) => chat.setProvider(e.target.value as ProviderChoice)}
            >
              <option value="default">
                Default ({chat.health?.llm_provider ?? "ollama"})
              </option>
              <option value="ollama">Local Ollama ({chat.health?.llm_model ?? "gemma3:4b"})</option>
              <option value="mock">Mock Echo (Simulated)</option>
            </select>
          </div>
          <button
            type="button"
            className="btn btn--ghost btn--full"
            onClick={() => void chat.resetSession()}
          >
            New Session
          </button>
        </div>

        <div className="panel">
          <h2 className="panel__title">Quick Bilingual Prompts</h2>
          <div className="quick-list">
            {QUICK_PROMPTS.map((q) => (
              <button
                key={q.label}
                type="button"
                className="btn btn--ghost btn--sm"
                disabled={chat.loading}
                onClick={() => {
                  chat.setLanguage(q.lang);
                  void chat.submitMessage(q.text, { language: q.lang, provider: chat.provider });
                }}
              >
                {q.label}
              </button>
            ))}
          </div>
        </div>
      </aside>

      <section className="chat-panel">
        <AuthGate token={chat.token} onSaveToken={chat.saveToken} />

        <div className="messages" aria-label="Conversation history">
          {chat.messages.length === 0 && (
            <div className="empty-state">
              <p>
                Start a local conversation with <strong>VEDA</strong> in English,{" "}
                <span lang="te">తెలుగు</span>, or mixed Tenglish.
              </p>
              <p className="empty-state__sub">
                Switch provider to <strong>Mock Echo</strong> anytime to test offline without Ollama.
              </p>
            </div>
          )}

          {chat.messages.map((m) => (
            <article key={m.id} className={`msg msg--${m.role}`}>
              <header className="msg__meta">
                <strong>{m.role === "user" ? "You" : "VEDA"}</strong>
                <span>{m.displayTimeIst}</span>
                {m.role === "assistant" && (
                  <>
                    <span className="tag">{m.model ?? m.provider}</span>
                    {m.simulated && <span className="tag tag--sim">SIMULATED</span>}
                    {typeof m.latencyMs === "number" && (
                      <span className="tag">{(m.latencyMs / 1000).toFixed(2)}s</span>
                    )}
                  </>
                )}
              </header>
              <p className="msg__body">{m.text}</p>
            </article>
          ))}

          {chat.loading && (
            <div className="loading-card" role="status">
              <span className="spinner" aria-hidden="true" />
              <span>VEDA is thinking locally...</span>
              <button
                type="button"
                className="btn btn--danger btn--sm"
                onClick={chat.cancelRequest}
              >
                Cancel
              </button>
            </div>
          )}
        </div>

        {chat.error && (
          <div className="error-banner" role="alert">
            <div>
              <strong>{chat.error.code}:</strong> {chat.error.message}
              {chat.error.correlation_id && (
                <span className="error-banner__corr"> (ID: {chat.error.correlation_id})</span>
              )}
            </div>
            {chat.canRetry && !chat.loading && (
              <button
                type="button"
                className="btn btn--primary btn--sm"
                onClick={chat.retryLastFailed}
              >
                Retry
              </button>
            )}
          </div>
        )}

        <form className="composer" onSubmit={handleSubmit}>
          <textarea
            className="composer__input"
            rows={2}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                handleSubmit(e);
              }
            }}
            placeholder="Ask VEDA in English, తెలుగు, or Tenglish... (Enter to send, Shift+Enter for newline)"
            disabled={chat.loading}
          />
          <button
            type="submit"
            className="btn btn--primary"
            disabled={chat.loading || !input.trim()}
          >
            Send
          </button>
        </form>
      </section>
    </main>
  );
}
