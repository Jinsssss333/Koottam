import { ArrowUpRight, RotateCcw, Settings2 } from "lucide-react";
export default function TopBar({ state, onRules, onReset, busy }) {
  const live = state.ai_mode === "live";
  return (
    <header className="hero">
      <div className="brand-row">
        <a href="#main" className="brand" aria-label="Koottam home">
          <span className="brand-mark">
            k<span>•</span>
          </span>
          koottam<span className="brand-dot">.</span>
        </a>
        <div className="flex gap-1">
          <button
            className="icon-button inverse"
            onClick={onRules}
            disabled={busy}
            aria-label="Group rules"
          >
            <Settings2 size={20} />
          </button>
          <button
            className="icon-button inverse"
            onClick={onReset}
            disabled={busy}
            aria-label="Reset demo"
          >
            <RotateCcw size={18} />
          </button>
        </div>
      </div>
      <div className="hero-meta">
        <span className="eyebrow light">THE WEEKLY MEETING</span>
        <span className={`mode ${live ? "live" : ""}`}>
          <i />
          {live ? "Live AI" : "Keyless demo"}
        </span>
      </div>
      <h1>
        Every voice.
        <br />
        Every rupee.
      </h1>
      <div className="group-line">
        <div>
          <strong>{state.group_name}</strong>
          <p>{state.ward}</p>
        </div>
        <ArrowUpRight size={23} strokeWidth={1.3} aria-hidden="true" />
      </div>
    </header>
  );
}
