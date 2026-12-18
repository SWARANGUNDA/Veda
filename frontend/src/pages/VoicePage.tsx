import { AuthGate } from "../components/AuthGate";
import { VedaOrb } from "../components/VedaOrb";
import type { LanguageCode, ProviderChoice } from "../services/api";
import { type VoiceMode, useVoiceSession } from "../state/useVoiceSession";

interface VoicePageProps {
  token: string;
  onSaveToken: (token: string) => void;
  reducedMotion: boolean;
}

export function VoicePage({ token, onSaveToken, reducedMotion }: VoicePageProps) {
  const voice = useVoiceSession(token);

  return (
    <main className="workspace">
      <aside className="sidebar">
        <VedaOrb state={voice.serverState} reducedMotion={reducedMotion} />

        <div className="panel">
          <h2 className="panel__title">Voice Pipeline (Pipecat)</h2>
          <div className="quick-list">
            {!voice.connected ? (
              <button
                type="button"
                className="btn btn--primary btn--full"
                onClick={voice.connect}
                disabled={!token}
              >
                Connect /ws/voice
              </button>
            ) : (
              <button type="button" className="btn btn--ghost btn--full" onClick={voice.disconnect}>
                Disconnect Voice
              </button>
            )}
          </div>

          <div className="field">
            <label htmlFor="voice-mode">Capture Mode</label>
            <select
              id="voice-mode"
              className="select"
              value={voice.mode}
              onChange={(e) => voice.setMode(e.target.value as VoiceMode)}
            >
              <option value="ptt">Push-to-Talk (Recommended first)</option>
              <option value="vad">Continuous VAD (Silero)</option>
            </select>
          </div>

          <div className="field">
            <label htmlFor="voice-lang">Language Mode</label>
            <select
              id="voice-lang"
              className="select"
              value={voice.language}
              onChange={(e) => voice.setLanguage(e.target.value as LanguageCode)}
            >
              <option value="auto">Auto (EN / TE)</option>
              <option value="en">English (Whisper)</option>
              <option value="te">Telugu (IndicConformer)</option>
              <option value="mixed">Mixed Tenglish</option>
            </select>
          </div>

          <div className="field">
            <label htmlFor="voice-stt">STT Adapter</label>
            <select
              id="voice-stt"
              className="select"
              value={voice.sttProvider}
              onChange={(e) => voice.setSttProvider(e.target.value)}
            >
              <option value="bilingual">Bilingual (Whisper + IndicConformer)</option>
              <option value="whisper">Faster Whisper Only</option>
              <option value="indic">IndicConformer Telugu Only</option>
              <option value="mock">Mock STT (Simulated)</option>
            </select>
          </div>

          <div className="field">
            <label htmlFor="voice-llm">LLM Adapter</label>
            <select
              id="voice-llm"
              className="select"
              value={voice.provider}
              onChange={(e) => voice.setProvider(e.target.value as ProviderChoice)}
            >
              <option value="default">Default (Ollama)</option>
              <option value="ollama">Local Ollama</option>
              <option value="mock">Mock Echo (Simulated)</option>
            </select>
          </div>

          <div className="field">
            <label htmlFor="voice-tts">TTS Adapter</label>
            <select
              id="voice-tts"
              className="select"
              value={voice.ttsProvider}
              onChange={(e) => voice.setTtsProvider(e.target.value)}
            >
              <option value="piper">Local Piper (EN + TE)</option>
              <option value="mock">Mock Tone (Simulated)</option>
            </select>
          </div>

          <div className="field">
            <label htmlFor="voice-rate">Speech Rate: {voice.speechRate.toFixed(2)}x</label>
            <input
              id="voice-rate"
              type="range"
              min="0.75"
              max="1.4"
              step="0.05"
              value={voice.speechRate}
              onChange={(e) => voice.setSpeechRate(Number(e.target.value))}
            />
          </div>
        </div>
      </aside>

      <section className="chat-panel">
        <AuthGate token={token} onSaveToken={onSaveToken} />

        <div className="voice-controls">
          {!voice.micActive ? (
            <button
              type="button"
              className="btn btn--primary"
              disabled={!voice.connected}
              onClick={() => void voice.startMicStream()}
            >
              {voice.mode === "ptt" ? "Start Speaking (Push-to-Talk)" : "Start Continuous VAD Mic"}
            </button>
          ) : (
            <button type="button" className="btn btn--danger" onClick={voice.stopMicStream}>
              {voice.mode === "ptt" ? "Stop & Send Audio" : "Stop VAD Mic"}
            </button>
          )}
          <button
            type="button"
            className="btn btn--danger"
            disabled={!voice.connected}
            onClick={voice.cancelTurn}
          >
            Interrupt / Stop Output
          </button>
          <button type="button" className="btn btn--ghost" onClick={voice.clearItems}>
            Clear Log
          </button>
        </div>

        {voice.error && (
          <div className="error-banner" role="alert">
            <span>{voice.error}</span>
          </div>
        )}

        <div className="messages" aria-label="Voice transcript and responses">
          {voice.items.length === 0 && (
            <div className="empty-state">
              <p>
                Connect <code>/ws/voice</code>, click <strong>Start Speaking</strong>, and speak in
                English, <span lang="te">తెలుగు</span>, or Tenglish.
              </p>
              <p className="empty-state__sub">
                Use <strong>Interrupt / Stop Output</strong> anytime for immediate barge-in
                cancellation.
              </p>
            </div>
          )}

          {voice.items.map((item) => (
            <article key={item.id} className={`msg msg--${item.role}`}>
              <header className="msg__meta">
                <strong>{item.role === "user" ? "Transcript" : "VEDA Voice"}</strong>
                <span className="tag">Turn #{item.turnId}</span>
                <span>{item.meta}</span>
                {item.simulated && <span className="tag tag--sim">SIMULATED</span>}
              </header>
              <p className="msg__body">{item.text}</p>
            </article>
          ))}
        </div>
      </section>
    </main>
  );
}
