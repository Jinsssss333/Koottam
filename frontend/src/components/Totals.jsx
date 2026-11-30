import { ArrowDownLeft, ArrowUpRight } from "lucide-react";
import { money } from "../api";
export default function Totals({ totals }) {
  return (
    <section className="totals" aria-label="Meeting totals">
      <div className="total-card bank">
        <div className="total-label">
          BANK DEPOSIT <ArrowUpRight size={15} />
        </div>
        <strong
          className="total-value"
          key={totals.bank_deposit_total}
          data-testid="bank-total"
        >
          {money(totals.bank_deposit_total)}
        </strong>
        <p>
          {totals.bank_deposit_total < 0
            ? "Loans exceed collections"
            : "Net collection this meeting"}
        </p>
      </div>
      <div className="total-card trip">
        <div className="total-label">
          TRIP FUND <ArrowDownLeft size={15} />
        </div>
        <strong
          className="total-value"
          key={totals.trip_fund_total}
          data-testid="trip-total"
        >
          {money(totals.trip_fund_total)}
        </strong>
        <p>Kept separately, always</p>
      </div>
    </section>
  );
}
