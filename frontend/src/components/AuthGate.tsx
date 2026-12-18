import { useState } from "react";

interface AuthGateProps {
  token: string;
  onSaveToken: (token: string) => void;
}

export function AuthGate({ token, onSaveToken }: AuthGateProps) {
  const [draft, setDraft] = useState(token);
  const [editing, setEditing] = useState(!token);

  if (token && !editing) {
    return (
      <div className="auth-bar">
        <span className="badge badge--ok">Local Token Active (sessionStorage)</span>
        <button
          type="button"
          className="btn btn--ghost btn--sm"
          onClick={() => {
            setDraft("");
            onSaveToken("");
            setEditing(true);
          }}
        >
          Lock / Change Token
        </button>
      </div>
    );
  }

  return (
    <form
      className="auth-card"
      onSubmit={(e) => {
        e.preventDefault();
        if (draft.trim()) {
          onSaveToken(draft);
          setEditing(false);
        }
      }}
    >
      <label htmlFor="veda-token-input" className="auth-card__label">
        Local Access Token (<code>VEDA_AUTH_TOKEN</code> from <code>.env</code>)
      </label>
      <div className="auth-card__row">
        <input
          id="veda-token-input"
          type="password"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          placeholder="Paste local VEDA_AUTH_TOKEN..."
          className="input"
          autoComplete="off"
        />
        <button type="submit" className="btn btn--primary" disabled={!draft.trim()}>
          Unlock
        </button>
      </div>
      <p className="auth-card__hint">
        Stored only in browser <code>sessionStorage</code>; never bundled in client code.
      </p>
    </form>
  );
}
