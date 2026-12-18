import { useState } from "react";
import { ChatPage } from "./pages/ChatPage";
import { VoicePage } from "./pages/VoicePage";
import { useChatSession } from "./state/useChatSession";

export function App() {
  const chat = useChatSession();
  const [activeTab, setActiveTab] = useState<"chat" | "voice">("chat");
  const [reducedMotion, setReducedMotion] = useState<boolean>(() => {
    if (typeof window === "undefined") return false;
    return window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
  });

  return (
    <div className="veda-shell">
      <header className="topbar">
        <div className="topbar__brand">
          <span className="brand-mark">VEDA</span>
          <span className="brand-sub">Phase 2 • Bilingual Text & Voice</span>
          <nav className="nav-tabs" aria-label="Workspace views">
            <button
              type="button"
              className={`tab-btn ${activeTab === "chat" ? "tab-btn--active" : ""}`}
              onClick={() => setActiveTab("chat")}
            >
              Chat
            </button>
            <button
              type="button"
              className={`tab-btn ${activeTab === "voice" ? "tab-btn--active" : ""}`}
              onClick={() => setActiveTab("voice")}
            >
              Voice
            </button>
          </nav>
        </div>

        <div className="topbar__status">
          <span className={`pill ${chat.backendOnline ? "pill--ok" : "pill--err"}`}>
            API: {chat.backendOnline ? "Online" : "Offline"}
          </span>
          <span className={`pill ${chat.health?.ollama_reachable ? "pill--ok" : "pill--warn"}`}>
            Ollama: {chat.health?.ollama_reachable ? `Ready (${chat.health.llm_model})` : "Unreachable"}
          </span>
          <span className="pill pill--neutral">
            Voice: {chat.health?.voice_framework ?? "pipecat"} ({chat.health?.stt_provider ?? "bilingual"})
          </span>
          <span className="pill pill--neutral">
            Cost: {chat.health?.paid_services_enabled ? "Paid Enabled" : "₹0 Local Only"}
          </span>
          <button
            type="button"
            className="btn btn--ghost btn--sm"
            onClick={() => void chat.refreshHealth()}
          >
            Refresh
          </button>
          <label className="motion-toggle">
            <input
              type="checkbox"
              checked={reducedMotion}
              onChange={(e) => setReducedMotion(e.target.checked)}
            />
            Reduced motion
          </label>
        </div>
      </header>

      {activeTab === "chat" ? (
        <ChatPage chat={chat} reducedMotion={reducedMotion} />
      ) : (
        <VoicePage
          token={chat.token}
          onSaveToken={chat.saveToken}
          reducedMotion={reducedMotion}
        />
      )}
    </div>
  );
}

export default App;
