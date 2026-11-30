import { Check } from "lucide-react";
const titles = {
  regular_meeting: "Meeting",
  savings_logged: "Savings",
  internal_lending: "Lending",
  repayments_tracked: "Repayment",
  books_balanced: "Books",
};
export default function Readiness({ score }) {
  return (
    <section className="readiness" aria-label="Panchasutra bank readiness">
      <div className="section-line">
        <div>
          <span className="eyebrow">BANK READINESS</span>
          <h2>Panchasutra</h2>
        </div>
        <div className="score">
          {score.score}
          <span>/ 5</span>
        </div>
      </div>
      <div className="readiness-track">
        {Object.entries(score.checks).map(([key, done]) => (
          <div key={key} className={done ? "done" : ""}>
            <div className="score-line">{done && <Check size={11} />}</div>
            <span>{titles[key]}</span>
            <span className="sr-only">{done ? " complete" : " pending"}</span>
          </div>
        ))}
      </div>
    </section>
  );
}
