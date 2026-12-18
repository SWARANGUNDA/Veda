import type { OrbState } from "../services/api";

interface VedaOrbProps {
  state: OrbState;
  reducedMotion: boolean;
}

const STATE_LABELS: Record<OrbState, string> = {
  idle: "Idle • Ready",
  thinking: "Thinking • Generating reply",
  speaking: "Ready • Response delivered",
  offline: "Offline • Backend unreachable",
  error: "Error • Check status",
};

export function VedaOrb({ state, reducedMotion }: VedaOrbProps) {
  return (
    <div className="orb-wrapper" aria-live="polite">
      <div
        className={`veda-orb veda-orb--${state} ${reducedMotion ? "veda-orb--reduced" : ""}`}
        role="img"
        aria-label={`VEDA assistant state: ${STATE_LABELS[state]}`}
      >
        <div className="veda-orb__ring" />
        <div className="veda-orb__core" />
      </div>
      <span className={`orb-label orb-label--${state}`}>{STATE_LABELS[state]}</span>
    </div>
  );
}
