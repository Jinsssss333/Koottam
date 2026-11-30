from __future__ import annotations

import os
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any

DB_PATH = os.getenv("KOOTTAM_DB_PATH", "/app/data/koottam.db")

GROUP_NAME = "Sreelekshmi NHG"
GROUP_WARD = "Ward 14, Ernakulam, Kerala"

DEFAULT_RULES: dict[str, float] = {
    "weekly_thrift_default": 200.0,
    "attendance_fine": 10.0,
    "loan_interest_monthly_pct": 1.0,
    "late_repayment_fine": 20.0,
    "trip_fund_opening_balance": 1450.0,
}

SEED_MEMBERS: list[dict[str, Any]] = [
    {"name": "Leela", "thrift_balance": 4800.0, "active_loan": 0.0, "overdue": 0, "overdue_amount": 0.0},
    {"name": "Beena", "thrift_balance": 4600.0, "active_loan": 2000.0, "overdue": 0, "overdue_amount": 0.0},
    {"name": "Suma", "thrift_balance": 5000.0, "active_loan": 0.0, "overdue": 0, "overdue_amount": 0.0},
    {"name": "Bindu", "thrift_balance": 4400.0, "active_loan": 1500.0, "overdue": 0, "overdue_amount": 0.0},
    {"name": "Radha", "thrift_balance": 4200.0, "active_loan": 3000.0, "overdue": 1, "overdue_amount": 500.0},
    {"name": "Mini", "thrift_balance": 4800.0, "active_loan": 0.0, "overdue": 0, "overdue_amount": 0.0},
    {"name": "Sheela", "thrift_balance": 4600.0, "active_loan": 1000.0, "overdue": 0, "overdue_amount": 0.0},
    {"name": "Usha", "thrift_balance": 4800.0, "active_loan": 0.0, "overdue": 0, "overdue_amount": 0.0},
    {"name": "Geetha", "thrift_balance": 4000.0, "active_loan": 2500.0, "overdue": 1, "overdue_amount": 500.0},
    {"name": "Kavitha", "thrift_balance": 5000.0, "active_loan": 0.0, "overdue": 0, "overdue_amount": 0.0},
]

VALID_TX_TYPES = {
    "thrift_deposit",
    "internal_loan",
    "loan_repayment",
    "attendance_fine",
    "late_fine",
    "trip_fund",
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def get_conn():
    db_dir = os.path.dirname(DB_PATH)
    if db_dir:
        os.makedirs(db_dir, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    with get_conn() as conn:
        cur = conn.cursor()

        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS members (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT UNIQUE NOT NULL,
                thrift_balance REAL NOT NULL DEFAULT 0.0,
                active_loan REAL NOT NULL DEFAULT 0.0,
                fines_paid REAL NOT NULL DEFAULT 0.0,
                overdue INTEGER NOT NULL DEFAULT 0,
                overdue_amount REAL NOT NULL DEFAULT 0.0
            )
            """
        )

        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS rules (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                weekly_thrift_default REAL NOT NULL,
                attendance_fine REAL NOT NULL,
                loan_interest_monthly_pct REAL NOT NULL,
                late_repayment_fine REAL NOT NULL,
                trip_fund_opening_balance REAL NOT NULL
            )
            """
        )

        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS meeting_state (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                group_name TEXT NOT NULL,
                ward TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'idle',
                started_at TEXT,
                ended_at TEXT
            )
            """
        )

        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                batch_id TEXT NOT NULL,
                created_at TEXT NOT NULL,
                member_name TEXT NOT NULL,
                type TEXT NOT NULL,
                amount REAL NOT NULL,
                tenure_months INTEGER,
                monthly_interest REAL,
                monthly_installment REAL,
                remark TEXT,
                status TEXT NOT NULL DEFAULT 'confirmed',
                prev_thrift_balance REAL NOT NULL,
                prev_active_loan REAL NOT NULL,
                prev_fines_paid REAL NOT NULL,
                prev_overdue INTEGER NOT NULL,
                prev_overdue_amount REAL NOT NULL
            )
            """
        )

        _seed_if_empty(conn)


def _seed_if_empty(conn: sqlite3.Connection) -> None:
    cur = conn.cursor()

    if cur.execute("SELECT COUNT(*) FROM members").fetchone()[0] == 0:
        cur.executemany(
            """
            INSERT INTO members (name, thrift_balance, active_loan, fines_paid, overdue, overdue_amount)
            VALUES (:name, :thrift_balance, :active_loan, 0.0, :overdue, :overdue_amount)
            """,
            SEED_MEMBERS,
        )

    if cur.execute("SELECT COUNT(*) FROM rules").fetchone()[0] == 0:
        cur.execute(
            """
            INSERT INTO rules (
                id, weekly_thrift_default, attendance_fine,
                loan_interest_monthly_pct, late_repayment_fine, trip_fund_opening_balance
            )
            VALUES (
                1, :weekly_thrift_default, :attendance_fine,
                :loan_interest_monthly_pct, :late_repayment_fine, :trip_fund_opening_balance
            )
            """,
            DEFAULT_RULES,
        )

    if cur.execute("SELECT COUNT(*) FROM meeting_state").fetchone()[0] == 0:
        cur.execute(
            """
            INSERT INTO meeting_state (id, group_name, ward, status, started_at, ended_at)
            VALUES (1, ?, ?, 'idle', NULL, NULL)
            """,
            (GROUP_NAME, GROUP_WARD),
        )


def reset_db() -> None:
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute("DELETE FROM transactions")
        cur.execute("DELETE FROM members")
        cur.execute("DELETE FROM rules")
        cur.execute("DELETE FROM meeting_state")
        _seed_if_empty(conn)


def get_rules() -> dict[str, float]:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM rules WHERE id = 1").fetchone()
        return {
            "weekly_thrift_default": float(row["weekly_thrift_default"]),
            "attendance_fine": float(row["attendance_fine"]),
            "loan_interest_monthly_pct": float(row["loan_interest_monthly_pct"]),
            "late_repayment_fine": float(row["late_repayment_fine"]),
            "trip_fund_opening_balance": float(row["trip_fund_opening_balance"]),
        }


def update_rules(updates: dict[str, float]) -> dict[str, float]:
    current = get_rules()
    for key in DEFAULT_RULES:
        if key in updates and updates[key] is not None:
            current[key] = float(updates[key])

    with get_conn() as conn:
        conn.execute(
            """
            UPDATE rules
            SET weekly_thrift_default = :weekly_thrift_default,
                attendance_fine = :attendance_fine,
                loan_interest_monthly_pct = :loan_interest_monthly_pct,
                late_repayment_fine = :late_repayment_fine,
                trip_fund_opening_balance = :trip_fund_opening_balance
            WHERE id = 1
            """,
            current,
        )
    return current


def get_members() -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM members ORDER BY id ASC").fetchall()
        return [
            {
                "id": row["id"],
                "name": row["name"],
                "thrift_balance": round(float(row["thrift_balance"]), 2),
                "active_loan": round(float(row["active_loan"]), 2),
                "fines_paid": round(float(row["fines_paid"]), 2),
                "overdue": bool(row["overdue"]),
                "overdue_amount": round(float(row["overdue_amount"]), 2),
            }
            for row in rows
        ]


def get_member_names() -> list[str]:
    with get_conn() as conn:
        rows = conn.execute("SELECT name FROM members ORDER BY id ASC").fetchall()
        return [row["name"] for row in rows]


def get_transactions(order_desc: bool = True) -> list[dict[str, Any]]:
    direction = "DESC" if order_desc else "ASC"
    with get_conn() as conn:
        rows = conn.execute(f"SELECT * FROM transactions ORDER BY id {direction}").fetchall()
        return [
            {
                "id": row["id"],
                "batch_id": row["batch_id"],
                "created_at": row["created_at"],
                "member": row["member_name"],
                "type": row["type"],
                "amount": round(float(row["amount"]), 2),
                "tenure_months": row["tenure_months"],
                "monthly_interest": row["monthly_interest"],
                "monthly_installment": row["monthly_installment"],
                "remark": row["remark"],
                "status": row["status"],
            }
            for row in rows
        ]


def set_meeting_status(status: str) -> None:
    if status not in {"idle", "active", "ended"}:
        raise ValueError(f"Invalid meeting status: {status}")
    now = _now_iso()
    with get_conn() as conn:
        if status == "active":
            conn.execute(
                "UPDATE meeting_state SET status = 'active', started_at = ?, ended_at = NULL WHERE id = 1",
                (now,),
            )
        elif status == "ended":
            conn.execute(
                "UPDATE meeting_state SET status = 'ended', ended_at = ? WHERE id = 1",
                (now,),
            )
        else:
            conn.execute(
                "UPDATE meeting_state SET status = 'idle', started_at = NULL, ended_at = NULL WHERE id = 1"
            )


def confirm_transactions(
    member_name: str,
    items: list[dict[str, Any]],
    remark: str | None = None,
) -> tuple[str, str]:
    if not items:
        raise ValueError("At least one transaction item is required.")

    rules = get_rules()
    batch_id = str(uuid.uuid4())
    now = _now_iso()

    with get_conn() as conn:
        cur = conn.cursor()
        member = cur.execute(
            "SELECT * FROM members WHERE LOWER(name) = LOWER(?)",
            (member_name.strip(),),
        ).fetchone()
        if not member:
            raise ValueError(f"Member '{member_name}' not found in Sreelekshmi NHG.")

        canonical_name = member["name"]
        thrift_bal = float(member["thrift_balance"])
        active_loan = float(member["active_loan"])
        fines_paid = float(member["fines_paid"])
        overdue = int(member["overdue"])
        overdue_amount = float(member["overdue_amount"])

        for item in items:
            tx_type = item["type"]
            if tx_type not in VALID_TX_TYPES:
                raise ValueError(f"Unsupported transaction type: {tx_type}")

            raw_amount = item.get("amount")
            if raw_amount is None or float(raw_amount) <= 0:
                if tx_type == "attendance_fine":
                    amount = rules["attendance_fine"]
                elif tx_type == "late_fine":
                    amount = rules["late_repayment_fine"]
                elif tx_type == "thrift_deposit":
                    amount = rules["weekly_thrift_default"]
                else:
                    raise ValueError(f"Positive amount required for {tx_type}.")
            else:
                amount = round(float(raw_amount), 2)

            tenure_months = item.get("tenure_months")
            monthly_interest = item.get("monthly_interest")
            monthly_installment = item.get("monthly_installment")

            if tx_type == "internal_loan":
                tenure_months = int(tenure_months) if tenure_months else 10
                if monthly_interest is None:
                    monthly_interest = round(amount * (rules["loan_interest_monthly_pct"] / 100.0), 2)
                if monthly_installment is None:
                    monthly_installment = round((amount / tenure_months) + monthly_interest, 2)

            cur.execute(
                """
                INSERT INTO transactions (
                    batch_id, created_at, member_name, type, amount,
                    tenure_months, monthly_interest, monthly_installment,
                    remark, status,
                    prev_thrift_balance, prev_active_loan, prev_fines_paid,
                    prev_overdue, prev_overdue_amount
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'confirmed', ?, ?, ?, ?, ?)
                """,
                (
                    batch_id,
                    now,
                    canonical_name,
                    tx_type,
                    amount,
                    tenure_months,
                    monthly_interest,
                    monthly_installment,
                    remark,
                    thrift_bal,
                    active_loan,
                    fines_paid,
                    overdue,
                    overdue_amount,
                ),
            )

            if tx_type == "thrift_deposit":
                thrift_bal = round(thrift_bal + amount, 2)
            elif tx_type == "internal_loan":
                active_loan = round(active_loan + amount, 2)
            elif tx_type == "loan_repayment":
                active_loan = round(max(0.0, active_loan - amount), 2)
                if overdue and amount >= overdue_amount:
                    overdue = 0
                    overdue_amount = 0.0
            elif tx_type in ("attendance_fine", "late_fine"):
                fines_paid = round(fines_paid + amount, 2)
            elif tx_type == "trip_fund":
                pass

        cur.execute(
            """
            UPDATE members
            SET thrift_balance = ?,
                active_loan = ?,
                fines_paid = ?,
                overdue = ?,
                overdue_amount = ?
            WHERE id = ?
            """,
            (thrift_bal, active_loan, fines_paid, overdue, overdue_amount, member["id"]),
        )

    return batch_id, canonical_name


def undo_last_batch() -> dict[str, Any] | None:
    with get_conn() as conn:
        cur = conn.cursor()
        latest = cur.execute(
            "SELECT batch_id FROM transactions ORDER BY id DESC LIMIT 1"
        ).fetchone()
        if not latest:
            return None

        batch_id = latest["batch_id"]
        rows = cur.execute(
            "SELECT * FROM transactions WHERE batch_id = ? ORDER BY id DESC",
            (batch_id,),
        ).fetchall()

        for row in rows:
            cur.execute(
                """
                UPDATE members
                SET thrift_balance = ?,
                    active_loan = ?,
                    fines_paid = ?,
                    overdue = ?,
                    overdue_amount = ?
                WHERE name = ?
                """,
                (
                    row["prev_thrift_balance"],
                    row["prev_active_loan"],
                    row["prev_fines_paid"],
                    row["prev_overdue"],
                    row["prev_overdue_amount"],
                    row["member_name"],
                ),
            )

        cur.execute("DELETE FROM transactions WHERE batch_id = ?", (batch_id,))
        return {
            "batch_id": batch_id,
            "member": rows[0]["member_name"],
            "items_removed": len(rows),
        }


def get_full_state(ai_mode: str, has_pending_draft: bool = False) -> dict[str, Any]:
    with get_conn() as conn:
        ms = conn.execute("SELECT * FROM meeting_state WHERE id = 1").fetchone()

    rules = get_rules()
    members = get_members()
    transactions = get_transactions(order_desc=True)

    thrift_today = 0.0
    repayments_today = 0.0
    attendance_fines_today = 0.0
    late_fines_today = 0.0
    loans_today = 0.0
    trip_fund_today = 0.0

    has_thrift_today = False
    has_loan_today = False
    has_repayment_or_fine_today = False

    for tx in transactions:
        t = tx["type"]
        amt = float(tx["amount"])
        if t == "thrift_deposit":
            thrift_today += amt
            has_thrift_today = True
        elif t == "loan_repayment":
            repayments_today += amt
            has_repayment_or_fine_today = True
        elif t == "attendance_fine":
            attendance_fines_today += amt
            has_repayment_or_fine_today = True
        elif t == "late_fine":
            late_fines_today += amt
            has_repayment_or_fine_today = True
        elif t == "internal_loan":
            loans_today += amt
            has_loan_today = True
        elif t == "trip_fund":
            trip_fund_today += amt

    fines_today = round(attendance_fines_today + late_fines_today, 2)
    bank_deposit_total = round(
        thrift_today + repayments_today + attendance_fines_today + late_fines_today - loans_today,
        2,
    )
    trip_fund_total = round(rules["trip_fund_opening_balance"] + trip_fund_today, 2)

    meeting_status = ms["status"]
    meeting_started = meeting_status in ("active", "ended")
    any_active_loan = any(m["active_loan"] > 0 for m in members)

    checks = {
        "regular_meeting": meeting_started,
        "savings_logged": has_thrift_today,
        "internal_lending": any_active_loan or has_loan_today,
        "repayments_tracked": has_repayment_or_fine_today,
        "books_balanced": meeting_started and (not has_pending_draft),
    }

    return {
        "group_name": ms["group_name"],
        "ward": ms["ward"],
        "meeting_status": meeting_status,
        "ai_mode": ai_mode,
        "rules": rules,
        "members": members,
        "transactions": transactions,
        "totals": {
            "total_thrift_today": round(thrift_today, 2),
            "total_repayments_today": round(repayments_today, 2),
            "total_fines_today": fines_today,
            "total_loans_disbursed_today": round(loans_today, 2),
            "bank_deposit_total": bank_deposit_total,
            "trip_fund_total": trip_fund_total,
        },
        "panchasutra": {
            "score": sum(1 for v in checks.values() if v),
            "max_score": 5,
            "checks": checks,
        },
    }