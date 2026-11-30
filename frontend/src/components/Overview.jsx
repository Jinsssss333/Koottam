import "../overview.css";

const rupees = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  minimumFractionDigits: 0,
  maximumFractionDigits: 2,
});
const register = [
  ["Thrift deposit", "₹200"],
  ["Attendance fine", "₹10"],
  ["Internal loan (1%/mo)", "₹50"],
];
const steps = [
  [
    "Speak in Manglish or Malayalam",
    "Say deposits, loans, fines, or trip fund naturally. No typing.",
  ],
  [
    "Hear it read back aloud",
    "Every entry pauses on a draft card so the whole room verifies it.",
  ],
  [
    "Confirm and export",
    "Plain Python balances the ledger and exports a LokOS-ready CSV.",
  ],
];
const ruleRows = [
  ["Thrift", "weekly_thrift_default", (n) => rupees.format(n)],
  ["Absent fine", "attendance_fine", (n) => rupees.format(n)],
  ["Loan interest", "loan_interest_monthly_pct", (n) => `${n}%/mo`],
  [
    "Trip fund",
    "trip_fund_opening_balance",
    (n) => `${rupees.format(n)} separate`,
  ],
];

export default function Overview({ rules, sourceUrl, onEnter }) {
  return (
    <div className="overview-page">
      <div className="overview-column">
        <header className="overview-nav">
          <a
            href="/"
            aria-label="Koottam overview"
            className="overview-wordmark"
          >
            <span aria-hidden="true">k.</span> koottam.
          </a>
          <nav aria-label="Overview navigation">
            <a href="#how-it-works">How it works</a>
            <span className="overview-language">
              <span lang="ml">മലയാളം</span> + English
            </span>
          </nav>
        </header>
        <main className="overview-main">
          <section className="overview-hero" aria-labelledby="overview-title">
            <h1 id="overview-title">
              SPEAK THE MEETING.
              <br />
              SKIP THE MATH.
            </h1>
            <figure className="overview-register">
              <figcaption>
                SREELEKSHMI NHG <span>·</span> WEEKLY REGISTER
              </figcaption>
              <dl>
                {register.map(([label, value]) => (
                  <div key={label}>
                    <dt>{label}</dt>
                    <dd>{value}</dd>
                  </div>
                ))}
              </dl>
              <p>
                <strong>0 min</strong> manual math{" "}
                <span aria-hidden="true">·</span> Read aloud to the room
              </p>
            </figure>
            <p className="overview-context">
              3.17 lakh Kudumbashree NHGs run weekly financial meetings out loud
              — still on paper.{" "}
              <a href={sourceUrl} title="Source for the Kerala NHG count">
                Source: Kudumbashree
              </a>
            </p>
            <a href="/meeting" className="overview-start" onClick={onEnter}>
              START WEEKLY MEETING
            </a>
          </section>
          <section
            className="overview-section"
            id="how-it-works"
            aria-labelledby="overview-how"
          >
            <h2 id="overview-how">How it works</h2>
            <ol className="overview-steps">
              {steps.map(([title, description]) => (
                <li key={title}>
                  <strong>{title}</strong> — {description}
                </li>
              ))}
            </ol>
          </section>
          <section
            className="overview-trust"
            aria-labelledby="overview-trust-title"
          >
            <h2 id="overview-trust-title">Why trust this?</h2>
            <p>
              AI listens to Manglish, but plain Python calculates every rupee
              using exact Decimal math. Nothing saves until you confirm it
              aloud, and any entry can be undone in one tap.
            </p>
          </section>
          <section
            className="overview-section"
            aria-labelledby="overview-rules-title"
          >
            <h2 id="overview-rules-title">Same meeting, your group's rules</h2>
            <p className="overview-stats">
              <span>
                <strong>3.17L</strong> Kerala NHGs
              </span>
              <span>
                <a
                  href="https://sansad.in/getFile/loksabhaquestions/annex/1712/AU3152.pdf?source=pqals"
                  title="86.18 lakh DAY-NRLM groups, July 2023"
                >
                  <strong>86L</strong> India SHGs
                </a>
              </span>
              <span>
                <strong>49</strong> passing backend tests
              </span>
            </p>
            <table className="overview-rules">
              <caption>Sreelekshmi NHG · Preset rules</caption>
              <tbody>
                {ruleRows.map(([label, key, format]) => (
                  <tr key={key}>
                    <th scope="row">{label}</th>
                    <td>
                      {Number.isFinite(rules?.[key])
                        ? format(rules[key])
                        : "Unavailable"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        </main>
        <footer className="overview-footer">
          All you need: a phone or computer. No account. Works offline in demo
          mode.
        </footer>
      </div>
    </div>
  );
}
