import {
  ArrowUpRight,
  RotateCcw,
  Settings2,
  Volume2,
  VolumeX,
} from "lucide-react";

export default function TopBar({
  state,
  onOverview,
  onRules,
  onReset,
  busy,
  muted,
  onMute,
}) {
  const idle = state.meeting_status === "idle";
  const live = state.ai_mode === "live";
  const mode = (
    <span className={`mode ${live ? "live" : ""}`}>
      <i />
      {live ? "Live AI" : "Demo Mode"}
    </span>
  );

  return (
    <header className={idle ? "hero" : "meeting-header"}>
      <div className="brand-row">
        <div className="brand-identity">
          <a href="#main" className="brand" aria-label="Koottam home">
            <span className="brand-mark" aria-hidden="true">
              k<span>.</span>
            </span>
            <span>
              koottam<span className="brand-dot">.</span>
            </span>
          </a>
          <a
            className="overview-return"
            href={busy ? undefined : "/"}
            aria-disabled={busy || undefined}
            onClick={busy ? undefined : onOverview}
          >
            ← Overview
          </a>
          {!idle && <span className="meeting-group">{state.group_name}</span>}
        </div>
        {!idle && mode}
        <div className="header-actions">
          <button
            className="icon-button inverse"
            onClick={onMute}
            aria-label="Mute audio"
            aria-pressed={muted}
            title={muted ? "Unmute audio" : "Mute audio"}
          >
            {muted ? <VolumeX size={19} /> : <Volume2 size={19} />}
            <span>{muted ? "Muted" : "Mute"}</span>
          </button>
          <button
            className="icon-button inverse"
            onClick={onRules}
            disabled={busy}
            aria-label="Group rules"
            title="Group rules"
          >
            <Settings2 size={20} />
            <span>Rules</span>
          </button>
          <button
            className="icon-button inverse"
            onClick={onReset}
            disabled={busy}
            aria-label="Reset demo"
            title="Reset demo"
          >
            <RotateCcw size={18} />
            <span>Reset</span>
          </button>
        </div>
      </div>
      {idle && (
        <>
          <div className="hero-meta">
            <span className="eyebrow light">THE WEEKLY MEETING</span>
            {mode}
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
        </>
      )}
    </header>
  );
}
