import { useState } from "react";
import Dialog from "./Dialog";
const fields = [
  ["weekly_thrift_default", "Weekly thrift", "₹"],
  ["attendance_fine", "Attendance fine", "₹"],
  ["loan_interest_monthly_pct", "Monthly loan interest", "%"],
  ["late_repayment_fine", "Late repayment fine", "₹"],
  ["trip_fund_opening_balance", "Trip opening balance", "₹"],
];
export default function RulesModal({ rules, onClose, onSave, busy, error }) {
  const [values, setValues] = useState(rules);
  return (
    <Dialog title="Your group’s rules" onClose={onClose} busy={busy}>
      <p className="dialog-description">
        The same rules for everyone. These presets apply to your next entry.
      </p>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          onSave(
            Object.fromEntries(
              Object.entries(values).map(([k, v]) => [k, Number(v)]),
            ),
          );
        }}
      >
        {fields.map(([key, label, unit]) => (
          <label key={key}>
            {label}
            <div className="unit-input">
              <span>{unit}</span>
              <input
                required
                type="number"
                step="0.01"
                min={
                  [
                    "loan_interest_monthly_pct",
                    "trip_fund_opening_balance",
                  ].includes(key)
                    ? "0"
                    : "0.01"
                }
                value={values[key]}
                disabled={busy}
                onChange={(e) =>
                  setValues({ ...values, [key]: e.target.value })
                }
              />
            </div>
          </label>
        ))}
        {error && (
          <p role="alert" className="form-error">
            {error}
          </p>
        )}
        <button className="primary full" disabled={busy}>
          {busy ? "Saving…" : "Save rules"}
        </button>
      </form>
    </Dialog>
  );
}
