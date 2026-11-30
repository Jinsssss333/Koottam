import { useEffect, useRef, useState } from "react";
import {
  ArrowRight,
  Check,
  Download,
  LoaderCircle,
  RefreshCw,
  RotateCcw,
  Square,
  Volume2,
  X,
  AlertCircle,
} from "lucide-react";
import {
  request,
  parseEntry,
  confirmTransaction,
  updateRules,
  money,
  labels,
  draftReadback,
} from "./api";
import { useAudioPlayer } from "./hooks/useAudioPlayer";
import TopBar from "./components/TopBar";
import Readiness from "./components/Readiness";
import Totals from "./components/Totals";
import VoiceRecorder from "./components/VoiceRecorder";
import ConfirmationCard from "./components/ConfirmationCard";
import LedgerTable from "./components/LedgerTable";
import RulesModal from "./components/RulesModal";
import Dialog from "./components/Dialog";
const storageKey = "koottam.pending-draft.v1";
function savedDraft(state) {
  try {
    const stored = JSON.parse(sessionStorage.getItem(storageKey));
    return state.has_pending_draft &&
      stored?.meeting === state.meeting_id &&
      stored?.draft?.items?.length
      ? stored.draft
      : null;
  } catch {
    return null;
  }
}
export default function App({ startOnEntry, onOverview }) {
  const [state, setState] = useState(null);
  const [draft, setDraft] = useState(null);
  const [busy, setBusy] = useState(false);
  const [recording, setRecording] = useState(false);
  const [editingDraft, setEditingDraft] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [modal, setModal] = useState(null);
  const [dialogError, setDialogError] = useState("");
  const [transcript, setTranscript] = useState("");
  const [recap, setRecap] = useState(null);
  const [retryToken, setRetryToken] = useState(0);
  const [uncertain, setUncertain] = useState(false);
  const [recentBatchIds, setRecentBatchIds] = useState([]);
  const highlightTimers = useRef(new Set());
  const lock = useRef(false);
  const audio = useAudioPlayer();
  const draftRef = useRef(null);
  const draftPanel = useRef(null);
  useEffect(() => {
    const timers = highlightTimers.current;
    return () => timers.forEach((timer) => window.clearTimeout(timer));
  }, []);
  useEffect(() => {
    if (draft)
      draftPanel.current?.scrollIntoView({
        behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches
          ? "instant"
          : "smooth",
        block: window.matchMedia("(min-width: 1024px)").matches
          ? "nearest"
          : "start",
      });
  }, [draft]);
  const stateRef = useRef(null);
  function updateState(next) {
    stateRef.current = next;
    setState(next);
  }
  function updateDraft(next, meeting = stateRef.current?.meeting_id) {
    draftRef.current = next;
    setDraft(next);
    try {
      if (next)
        sessionStorage.setItem(
          storageKey,
          JSON.stringify({ meeting, draft: next }),
        );
      else sessionStorage.removeItem(storageKey);
    } catch {
      /* Storage is optional; the server still tracks an unsaved draft. */
    }
  }
  useEffect(() => {
    const controller = new AbortController();
    request("/state", { signal: controller.signal })
      .then(async (next) => {
        if (controller.signal.aborted) return;
        if (startOnEntry && next.meeting_status !== "active") {
          const result = await request("/meeting/start", {
            method: "POST",
            signal: controller.signal,
          });
          if (controller.signal.aborted) return;
          openMeetingRecap(result);
        } else {
          updateState(next);
          updateDraft(savedDraft(next), next.meeting_id);
        }
      })
      .catch((e) => {
        if (e.name !== "AbortError") setError(e.message);
      });
    return () => controller.abort();
  }, []);
  useEffect(() => {
    const prevent = (event) => {
      if (draftRef.current || recording) {
        event.preventDefault();
        event.returnValue = "";
      }
    };
    window.addEventListener("beforeunload", prevent);
    return () => window.removeEventListener("beforeunload", prevent);
  }, [recording]);
  async function refresh() {
    const previousMeeting = stateRef.current?.meeting_id;
    const next = await request("/state");
    updateState(next);
    if (!next.has_pending_draft || next.meeting_id !== previousMeeting)
      updateDraft(null);
    setUncertain(false);
    return next;
  }
  async function run(task) {
    if (lock.current) return;
    lock.current = true;
    setBusy(true);
    setError("");
    setDialogError("");
    setNotice("");
    try {
      await task();
    } catch (e) {
      setError(e.message);
      setDialogError(e.message);
      if (e.status === 409) {
        try {
          await refresh();
        } catch {
          /* Keep original conflict visible. */
        }
      }
    } finally {
      lock.current = false;
      setBusy(false);
    }
  }
  function readDraft(next) {
    audio.play(next.readback_text || draftReadback(next), next.audio_base64);
  }
  async function commit(next = draftRef.current) {
    if (
      !next?.member ||
      next.needs_disambiguation ||
      !next.items.length ||
      uncertain
    )
      throw new Error(
        "Choose a member and review the draft before confirming.",
      );
    audio.stop();
    try {
      const result = await confirmTransaction(next);
      updateState(result);
      setRecentBatchIds((ids) => [...ids, result.batch_id]);
      const timer = window.setTimeout(() => {
        highlightTimers.current.delete(timer);
        setRecentBatchIds((ids) => ids.filter((id) => id !== result.batch_id));
      }, 2000);
      highlightTimers.current.add(timer);
      updateDraft(null);
      setNotice(`${next.member}’s entry is in the ledger.`);
    } catch (e) {
      if (e.status === 0 || e.status >= 500) {
        setUncertain(true);
        e.message =
          "Confirmation could not be verified. Refresh and check the ledger before retrying; the payment may already have saved.";
      }
      throw e;
    }
  }
  const parse = (input) =>
    run(async () => {
      audio.stop();
      const next = await parseEntry({ ...input, draft: draftRef.current });
      setTranscript(next.transcript);
      if (next.intent === "confirm") await commit();
      else if (next.intent === "cancel") {
        updateDraft(null);
        setNotice("Draft discarded. Nothing was saved.");
      } else if (["new_entry", "edit"].includes(next.intent)) {
        updateDraft(next);
        readDraft(next);
      } else {
        setNotice(next.readback_text);
        audio.play(next.readback_text, next.audio_base64);
      }
      updateState(await request("/state"));
    });
  const cancelDraft = () =>
    run(async () => {
      const result = await parseEntry({
        text: "cancel",
        draft: draftRef.current ?? {},
      });
      if (result.intent !== "cancel")
        throw new Error("Could not discard the draft. Please try again.");
      audio.stop();
      updateDraft(null);
      await refresh();
      setNotice("Draft discarded. Nothing was saved.");
    });
  function openMeetingRecap(result) {
    updateState(result.state);
    updateDraft(savedDraft(result.state), result.state.meeting_id);
    setTranscript("");
    setRecap(result);
    setModal(null);
    audio.play(result.summary_text, result.audio_base64);
  }
  const meeting = (action) =>
    run(async () => {
      audio.stop();
      const result = await request(`/meeting/${action}`, { method: "POST" });
      openMeetingRecap(result);
    });
  const selectMember = (member) => {
    const next = {
      ...draftRef.current,
      member,
      needs_disambiguation: false,
      candidate_members: [],
      audio_base64: null,
    };
    next.readback_text = draftReadback(next);
    updateDraft(next);
    readDraft(next);
  };
  const editDraft = (edited) => {
    // Re-parse edits on the server so interest and defaults match the confirmation math.
    const phrase = `${edited.member}, ${edited.items.map((i) => `${i.amount} ${labels[i.type].toLowerCase()}${i.type === "internal_loan" ? ` ${i.tenure_months || 10} months` : ""}`).join(", ")}${edited.remark ? `, remark ${edited.remark}` : ""}`;
    run(async () => {
      const next = await parseEntry({ text: phrase });
      if (!["new_entry", "edit"].includes(next.intent))
        throw new Error(
          "Could not validate this edit. Please retry with the member, amount and entry type.",
        );
      updateDraft(next);
      setTranscript(next.transcript);
      readDraft(next);
      updateState(await request("/state"));
    });
  };
  const pending = Boolean(draft || state?.has_pending_draft);
  const disabled = busy || recording;
  function speakSummary() {
    const t = state.totals;
    audio.play(
      `Meeting summary. Thrift deposits ${t.total_thrift_today} rupees. Repayments ${t.total_repayments_today} rupees. Fines ${t.total_fines_today} rupees. Loans disbursed ${t.total_loans_disbursed_today} rupees. Net bank deposit ${t.bank_deposit_total} rupees. Separate trip fund ${t.trip_fund_total} rupees.${pending ? " There is an unconfirmed draft." : ""}`,
    );
  }
  if (!state)
    return (
      <div className="app-shell loading-screen">
        <a href="/" onClick={onOverview}>
          ← Overview
        </a>
        <span className="loading-brand">koottam.</span>
        {error ? (
          <>
            <p role="alert">{error}</p>
            <button className="primary" onClick={() => run(refresh)}>
              <RefreshCw size={17} />
              Try again
            </button>
          </>
        ) : (
          <>
            <LoaderCircle className="spin" size={26} />
            <p>Opening your group’s ledger…</p>
          </>
        )}
      </div>
    );
  return (
    <div className="app-shell mx-auto max-w-[480px] lg:max-w-6xl">
      <a className="skip-link" href="#main">
        Skip to meeting
      </a>
      <TopBar
        onOverview={onOverview}
        state={state}
        busy={disabled}
        muted={audio.muted}
        onMute={audio.toggleMute}
        onRules={() => {
          setDialogError("");
          setModal("rules");
        }}
        onReset={() => {
          setDialogError("");
          setModal("reset");
        }}
      />
      <main id="main" className="pb-28">
        <div className="meeting-workspace">
          <Readiness score={state.panchasutra} />
          <Totals totals={state.totals} />
          <div className="meeting-control">
            <div>
              <span
                className={`status-dot ${state.meeting_status === "active" ? "active" : ""}`}
              />
              <span>
                {state.meeting_status === "active"
                  ? `Meeting ${state.meeting_id} in progress`
                  : state.meeting_status === "ended"
                    ? "Meeting closed · all accounted for"
                    : "Ready when your group is"}
              </span>
            </div>
            {state.meeting_status === "active" ? (
              <button
                disabled={disabled || pending}
                onClick={() => setModal("end")}
              >
                End meeting <Square size={11} />
              </button>
            ) : (
              <button
                className="start-button"
                disabled={disabled}
                onClick={() => meeting("start")}
              >
                {busy
                  ? "Starting…"
                  : state.meeting_status === "ended"
                    ? "New meeting"
                    : "Start meeting"}
                <ArrowRight size={15} />
              </button>
            )}
          </div>
          {error && (
            <div className="alert error" role="alert">
              <AlertCircle size={18} />
              <div>
                <p>{error}</p>
                <button onClick={() => run(refresh)} disabled={disabled}>
                  <RefreshCw size={13} />
                  Refresh ledger
                </button>
              </div>
              <button
                className="dismiss"
                aria-label="Dismiss error"
                onClick={() => setError("")}
              >
                <X size={16} />
              </button>
            </div>
          )}
          {notice && (
            <div className="alert notice" role="status">
              <Check size={17} />
              <p>{notice}</p>
            </div>
          )}
          {audio.audioNotice && (
            <p className="audio-notice" role="status">
              {audio.audioNotice}
            </p>
          )}
          {audio.speaking && (
            <button className="speaking-indicator" onClick={audio.stop}>
              <AudioIndicator />
              Speaking to the group <Square size={10} /> Stop
            </button>
          )}
          {recap && (
            <details className="recap">
              <summary>
                {state.meeting_status === "ended"
                  ? "Closing recap"
                  : "Opening recap"}
                <Volume2 size={14} />
              </summary>
              <p>{recap.summary_text}</p>
              <button
                onClick={() =>
                  audio.play(recap.summary_text, recap.audio_base64)
                }
                disabled={recording || audio.muted}
              >
                Read aloud
              </button>
            </details>
          )}
          {state.has_pending_draft && !draft && (
            <div className="alert recovery">
              <AlertCircle size={18} />
              <div>
                <strong>An unsaved draft needs attention.</strong>
                <p>
                  It may be open in another tab. Discard it here to continue, or
                  return to that tab to confirm it.
                </p>
                <button onClick={cancelDraft} disabled={disabled}>
                  Discard pending draft
                </button>
              </div>
            </div>
          )}
          {draft && (
            <div ref={draftPanel} className="draft-anchor">
              <ConfirmationCard
                key={`${draft.transcript}-${draft.readback_text}`}
                draft={draft}
                members={state.members}
                loanInterestRate={state.rules.loan_interest_monthly_pct}
                busy={disabled || uncertain}
                muted={audio.muted}
                onConfirm={() => run(() => commit())}
                onCancel={cancelDraft}
                onSelect={selectMember}
                onEdit={editDraft}
                onRetry={() => {
                  setRetryToken((v) => v + 1);
                  document
                    .getElementById("voice-section")
                    ?.scrollIntoView({ behavior: "smooth", block: "center" });
                }}
                onRead={() => readDraft(draft)}
                onEditingChange={setEditingDraft}
              />
            </div>
          )}
          <div id="voice-section">
            <VoiceRecorder
              active={
                state.meeting_status === "active" &&
                !editingDraft &&
                !(state.has_pending_draft && !draft) &&
                !uncertain
              }
              busy={disabled}
              live={state.ai_mode === "live"}
              draft={draft}
              onSubmit={parse}
              onRecording={(value) => {
                setRecording(value);
                if (value) audio.stop();
              }}
              onError={setError}
              transcript={transcript}
              retryToken={retryToken}
            />
          </div>
        </div>
        <LedgerTable state={state} recentBatchIds={recentBatchIds} />
      </main>
      <footer className="footer-actions">
        <button onClick={speakSummary} disabled={disabled || audio.muted}>
          <Volume2 size={19} />
          <span>Speak summary</span>
        </button>
        <button
          disabled={
            disabled ||
            pending ||
            !state.transactions.length ||
            state.meeting_status !== "active"
          }
          onClick={() => setModal("undo")}
        >
          <RotateCcw size={19} />
          <span>Undo last</span>
        </button>
        <a href="/api/export/csv" download="koottam_sreelekshmi_lokos.csv">
          <Download size={19} />
          <span>Export CSV</span>
        </a>
      </footer>
      {modal === "rules" && (
        <RulesModal
          rules={state.rules}
          onClose={() => setModal(null)}
          busy={busy}
          error={dialogError}
          onSave={(rules) =>
            run(async () => {
              const next = await updateRules(rules);
              updateState(next);
              setModal(null);
              setNotice("Group rules updated.");
            })
          }
        />
      )}
      {["end", "undo", "reset"].includes(modal) && (
        <Dialog
          title={
            modal === "end"
              ? "Close this meeting?"
              : modal === "undo"
                ? "Undo the last entry?"
                : "Reset the demo?"
          }
          onClose={() => setModal(null)}
          busy={busy}
        >
          <p className="dialog-description">
            {modal === "end"
              ? `The final bank deposit is ${money(state.totals.bank_deposit_total)}. ${audio.muted ? "You can review the closing recap." : "We’ll read the closing recap."} Entries cannot be changed after closing.`
              : modal === "undo"
                ? `Remove the last confirmed batch for ${state.transactions[0]?.member} and restore their previous balances?`
                : "This erases every meeting and payment and restores the ten demo members. This cannot be undone."}
          </p>
          {dialogError && (
            <p className="form-error" role="alert">
              {dialogError}
            </p>
          )}
          <button
            className="primary full"
            disabled={busy}
            onClick={() =>
              modal === "end"
                ? meeting("end")
                : run(async () => {
                    const next = await request(
                      modal === "undo" ? "/transactions/undo" : "/reset",
                      { method: "POST" },
                    );
                    updateState(next);
                    updateDraft(null);
                    setModal(null);
                    audio.stop();
                    setNotice(
                      modal === "undo"
                        ? "Last batch undone. Balances restored."
                        : "Demo reset. Ready for a fresh start.",
                    );
                    if (modal === "reset") {
                      setRecap(null);
                      setTranscript("");
                    }
                  })
            }
          >
            {busy
              ? "Working…"
              : modal === "end"
                ? audio.muted
                  ? "Close meeting"
                  : "Close & read summary"
                : modal === "undo"
                  ? "Undo this batch"
                  : "Erase & reset demo"}
          </button>
          <button
            className="secondary full mt-2"
            disabled={busy}
            onClick={() => setModal(null)}
          >
            Keep it as it is
          </button>
        </Dialog>
      )}
    </div>
  );
}
function AudioIndicator() {
  return (
    <span className="audio-bars" aria-hidden="true">
      <i />
      <i />
      <i />
    </span>
  );
}
