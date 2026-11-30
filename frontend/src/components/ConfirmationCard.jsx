import { useEffect, useState } from "react";
import { Check, Pencil, Volume2, X, Mic, ArrowRight } from "lucide-react";
import { labels, money } from "../api";
export default function ConfirmationCard({
  draft,
  members,
  loanInterestRate,
  busy,
  muted,
  onConfirm,
  onCancel,
  onSelect,
  onEdit,
  onRetry,
  onRead,
  onEditingChange,
}) {
  const [editing, setEditing] = useState(false);
  useEffect(() => {
    onEditingChange(editing);
    return () => onEditingChange(false);
  }, [editing, onEditingChange]);
  const [items, setItems] = useState(draft.items);
  const [member, setMember] = useState(draft.member || "");
  const [remark, setRemark] = useState(draft.remark || "");
  return (
    <section className="confirmation" aria-label="Confirm entry">
      <div className="section-line">
        <span className="eyebrow">
          {editing ? "EDIT DRAFT" : "CHECK BEFORE WE SAVE"}
        </span>
        <span className="draft-label">Unsaved draft</span>
      </div>
      {draft.ai_mode === "demo_fallback" && (
        <p className="parser-note">Parsed locally · please check the details</p>
      )}
      <h2>
        {draft.needs_disambiguation
          ? "Who did you mean?"
          : draft.member || "Choose a member"}
      </h2>
      {!editing &&
        draft.needs_disambiguation === true &&
        draft.candidate_members.length > 0 && (
          <div
            className="name-options"
            role="group"
            aria-label="Choose a member"
          >
            {draft.candidate_members.map((name) => (
              <button disabled={busy} key={name} onClick={() => onSelect(name)}>
                {name}
                <ArrowRight size={16} />
              </button>
            ))}
          </div>
        )}
      {editing ? (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            onEdit({ member, items, remark });
            setEditing(false);
          }}
        >
          <label>
            Member
            <select
              value={member}
              onChange={(e) => setMember(e.target.value)}
              required
            >
              <option value="" disabled>
                Select member
              </option>
              {members.map((m) => (
                <option key={m.id}>{m.name}</option>
              ))}
            </select>
          </label>
          {items.map((item, index) => (
            <div className="edit-item" key={index}>
              <label>
                Entry type
                <select
                  value={item.type}
                  onChange={(e) =>
                    setItems(
                      items.map((v, i) =>
                        i === index ? { ...v, type: e.target.value } : v,
                      ),
                    )
                  }
                >
                  {Object.entries(labels).map(([key, value]) => (
                    <option key={key} value={key}>
                      {value}
                    </option>
                  ))}
                </select>
              </label>
              <div className="flex gap-3">
                <label className="flex-1">
                  Amount (₹)
                  <input
                    required
                    type="number"
                    min="0.01"
                    step="0.01"
                    value={item.amount}
                    onChange={(e) =>
                      setItems(
                        items.map((v, i) =>
                          i === index ? { ...v, amount: e.target.value } : v,
                        ),
                      )
                    }
                  />
                </label>
                {item.type === "internal_loan" && (
                  <label className="flex-1">
                    Months
                    <input
                      required
                      type="number"
                      min="1"
                      step="1"
                      value={item.tenure_months ?? 10}
                      onChange={(e) =>
                        setItems(
                          items.map((v, i) =>
                            i === index
                              ? { ...v, tenure_months: e.target.value }
                              : v,
                          ),
                        )
                      }
                    />
                  </label>
                )}
              </div>
            </div>
          ))}
          <label>
            Remark
            <input
              value={remark}
              maxLength={1000}
              onChange={(e) => setRemark(e.target.value)}
            />
          </label>
          <button className="primary full" disabled={busy}>
            Review updated draft <ArrowRight size={16} />
          </button>
          <button
            type="button"
            className="secondary full mt-2"
            onClick={() => setEditing(false)}
          >
            Back
          </button>
        </form>
      ) : (
        <>
          <div className="draft-items">
            {draft.items.map((item, i) => (
              <div
                key={i}
                className={`draft-item${item.confidence === "low" ? " border-dashed" : ""}`}
              >
                <div className="section-line">
                  <span>
                    {labels[item.type]}
                    {item.confidence === "low" && (
                      <small className="low-confidence">Verify</small>
                    )}
                  </span>
                  <strong>{money(item.amount)}</strong>
                </div>
                {item.type === "internal_loan" && (
                  <dl className="loan-breakdown">
                    <dt>Tenure</dt>
                    <dd>
                      {item.tenure_months}{" "}
                      {item.tenure_months === 1 ? "month" : "months"}
                    </dd>
                    <dt>Monthly interest</dt>
                    <dd>
                      {loanInterestRate}%/mo · {money(item.monthly_interest)}/mo
                    </dd>
                    <dt>Monthly installment (EMI)</dt>
                    <dd>{money(item.monthly_installment)}/mo</dd>
                  </dl>
                )}
              </div>
            ))}
          </div>
          {draft.remark && <p className="remark">Remark: {draft.remark}</p>}
          <button
            className="readback"
            onClick={onRead}
            disabled={busy || muted}
          >
            <Volume2 size={17} />
            <span>Read aloud</span>
          </button>
          <button
            className="primary full"
            disabled={
              busy ||
              !draft.member ||
              draft.needs_disambiguation ||
              !draft.items.length
            }
            onClick={onConfirm}
          >
            <Check size={18} />
            Confirm · Sheri
          </button>
          <div className="draft-actions">
            <button
              disabled={busy}
              onClick={() => {
                setItems(draft.items);
                setMember(draft.member || "");
                setRemark(draft.remark || "");
                setEditing(true);
              }}
            >
              <Pencil size={15} />
              Edit
            </button>
            <button disabled={busy} onClick={onRetry}>
              <Mic size={15} />
              Retry voice
            </button>
            <button disabled={busy} onClick={onCancel}>
              <X size={15} />
              Cancel
            </button>
          </div>
        </>
      )}
    </section>
  );
}
