import { useId, useState } from "react";
import { Check } from "lucide-react";
import { money } from "../api";

const titles = {
  regular_meeting: "Meeting",
  savings_logged: "Savings",
  internal_lending: "Lending",
  repayments_tracked: "Repayment",
  books_balanced: "Books",
};

function explanation(key, state) {
  const {
    totals,
    members,
    meeting_status: status,
    has_pending_draft: pending,
  } = state;
  switch (key) {
    case "regular_meeting":
      if (status === "ended")
        return "This meeting has closed. Its start is recorded.";
      if (status === "active")
        return "This meeting is in progress. Starting it recorded this check.";
      return "Start the weekly meeting when the group gathers.";
    case "savings_logged":
      if (totals.total_thrift_today > 0)
        return `Confirmed thrift deposits total ${money(totals.total_thrift_today)} this meeting.`;
      return "This check counts the first confirmed thrift deposit of the meeting.";
    case "internal_lending": {
      if (totals.total_loans_disbursed_today > 0)
        return `New internal loans confirmed this meeting total ${money(totals.total_loans_disbursed_today)}.`;
      const borrowers = members.filter(
        (member) => member.active_loan > 0,
      ).length;
      if (borrowers > 0)
        return `${borrowers === 1 ? "One member carries" : `${borrowers} members carry`} an existing loan balance. These balances count toward lending.`;
      return "This check counts an outstanding member loan or a new loan confirmed during the meeting.";
    }
    case "repayments_tracked": {
      const posted = [];
      if (totals.total_repayments_today > 0)
        posted.push(
          `${money(totals.total_repayments_today)} in loan repayments`,
        );
      if (totals.total_fines_today > 0)
        posted.push(`${money(totals.total_fines_today)} in fines`);
      return posted.length
        ? `Confirmed this meeting: ${posted.join(" and ")}. Either counts toward this check.`
        : "This check counts confirmed loan repayments or fines received during the meeting.";
    }
    case "books_balanced":
      if (status === "idle")
        return "Once the meeting starts, this check is complete while there are no pending drafts.";
      if (pending)
        return "A draft is waiting for review. Confirm it if correct, or cancel it to clear the draft.";
      return "All drafts are cleared for this meeting. Opening another draft puts this check on hold.";
    default:
      return "";
  }
}

export default function Readiness({ state }) {
  const { score, max_score, checks } = state.panchasutra;
  const [selected, setSelected] = useState(null);
  const id = useId();
  return (
    <section className="readiness" aria-label="Panchasutra bank readiness">
      <div className="section-line">
        <div>
          <span className="eyebrow">BANK READINESS</span>
          <h2>Panchasutra</h2>
        </div>
        <div className="score" aria-live="polite" aria-atomic="true">
          {score}
          <span>/ {max_score}</span>
        </div>
      </div>
      <p className="readiness-hint">Tap a check to see what counts.</p>
      <div className="readiness-track">
        {Object.entries(titles).map(([key, title]) => (
          <button
            key={key}
            className={checks[key] ? "done" : ""}
            type="button"
            aria-expanded={key === selected}
            aria-controls={`${id}-${key}`}
            onClick={() => setSelected((open) => (open === key ? null : key))}
          >
            <span className="score-line" aria-hidden="true">
              {checks[key] && <Check size={11} />}
            </span>
            <span>{title}</span>
            <span className="sr-only">
              {checks[key] ? " complete" : " pending"}
            </span>
          </button>
        ))}
      </div>
      {Object.keys(titles).map((key) => (
        <div
          key={key}
          id={`${id}-${key}`}
          hidden={selected !== key}
          className="readiness-detail"
        >
          <strong>
            {titles[key]} · {checks[key] ? "Complete" : "Pending"}
          </strong>
          <p>{explanation(key, state)}</p>
        </div>
      ))}
    </section>
  );
}
