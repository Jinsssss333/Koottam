import { useState } from "react";
import { ArrowDownLeft, ArrowUpRight, Users, List, Check } from "lucide-react";
import { money, labels } from "../api";
export default function LedgerTable({ state, recentBatchIds }) {
  const [tab, setTab] = useState("members");
  const overdueMembers = state.members.filter(
    (member) => member.overdue === true,
  );
  const updatedMembers = new Set(
    state.transactions
      .filter((tx) => recentBatchIds.includes(tx.batch_id))
      .map((tx) => tx.member),
  );
  return (
    <section className="ledger" aria-label="Group ledger">
      <div className="section-line">
        <div>
          <span className="eyebrow">ALL ACCOUNTED FOR</span>
          <h2>The ledger</h2>
        </div>
        <div className="segmented" role="group" aria-label="Ledger view">
          <button
            aria-pressed={tab === "members"}
            onClick={() => setTab("members")}
          >
            <Users size={15} /> Members ({state.members.length})
          </button>
          <button
            aria-pressed={tab === "entries"}
            onClick={() => setTab("entries")}
          >
            <List size={15} /> Today's Entries ({state.transactions.length})
          </button>
        </div>
      </div>
      {overdueMembers.length > 0 && (
        <p className="overdue-callout" role="status">
          {overdueMembers.length} Overdue:{" "}
          {overdueMembers.map((member) => member.name).join(", ")}
        </p>
      )}
      {tab === "entries" ? (
        <div className="entry-list">
          {!state.transactions.length ? (
            <div className="empty-ledger">
              <span className="empty-icon">
                <List size={23} strokeWidth={1.4} />
              </span>
              <h3>A fresh page for this meeting.</h3>
              <p>
                Confirmed entries will appear here.
                <br />
                Let’s begin with a name and an amount.
              </p>
            </div>
          ) : (
            state.transactions.map((tx) => (
              <div className="entry-row" key={tx.id}>
                <span className="entry-icon">
                  {tx.type === "internal_loan" ? (
                    <ArrowUpRight size={19} />
                  ) : (
                    <ArrowDownLeft size={19} />
                  )}
                </span>
                <div className="entry-info">
                  <strong>{tx.member}</strong>
                  <p>
                    {labels[tx.type]}
                    {tx.remark && ` · ${tx.remark}`}
                  </p>
                  {tx.type === "internal_loan" && (
                    <small>
                      {tx.tenure_months} months · {money(tx.monthly_interest)}{" "}
                      interest/mo
                    </small>
                  )}
                </div>
                <div className="entry-amount">
                  <strong>
                    {tx.type === "internal_loan" ? "−" : "+"}
                    {money(tx.amount)}
                  </strong>
                  <span>
                    <Check size={10} /> Confirmed
                  </span>
                </div>
              </div>
            ))
          )}
        </div>
      ) : (
        <div
          className="table-scroll"
          tabIndex={0}
          aria-label="Member balances, scroll horizontally"
        >
          <table>
            <caption className="sr-only">
              All member balances across meetings
            </caption>
            <thead>
              <tr>
                <th scope="col">Member</th>
                <th scope="col">Thrift</th>
                <th scope="col">Loan</th>
                <th scope="col">Fines</th>
              </tr>
            </thead>
            <tbody>
              {state.members.map((m) => (
                <tr
                  key={m.id}
                  className={
                    updatedMembers.has(m.name) ? "member-updated" : undefined
                  }
                >
                  <th scope="row">
                    <div className="member-name">
                      <span>{m.name}</span>
                      {m.overdue === true && (
                        <small className="overdue">
                          Overdue {money(m.overdue_amount)}
                        </small>
                      )}
                    </div>
                  </th>
                  <td>{money(m.thrift_balance)}</td>
                  <td>{money(m.active_loan)}</td>
                  <td>{money(m.fines_paid)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
