from __future__ import annotations

import json
import os
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime
from zoneinfo import ZoneInfo
from decimal import Decimal, InvalidOperation
from .money import _decimal, money_sum, normalize_items
from .layerbase import LayerbaseConnection
from typing import Any

# Resolved after dotenv loading and at connection time; tests can override DB_PATH.
DB_PATH = None


class MeetingConflict(ValueError):
    """Operation conflicts with the current meeting lifecycle."""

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
    return datetime.now(ZoneInfo("Asia/Kolkata")).isoformat()


@contextmanager
def get_conn(write: bool = False):
    path = DB_PATH or os.getenv("KOOTTAM_DB_PATH")
    url, token = os.getenv("LIBSQL_URL"), os.getenv("LIBSQL_AUTH_TOKEN")
    if not path and (url or token or os.getenv("VERCEL") == "1"):
        if not (url and token):
            raise RuntimeError("Set both LIBSQL_URL and LIBSQL_AUTH_TOKEN.")
        conn = LayerbaseConnection(url, token)
    else:
        path = path or "/app/data/koottam.db"
        directory = os.path.dirname(path)
        if directory:
            os.makedirs(directory, exist_ok=True)
        conn = sqlite3.connect(path, timeout=10)
        conn.row_factory = sqlite3.Row
    transaction_started = False
    try:
        conn.execute("PRAGMA foreign_keys=ON")
        # Lock before read/modify/write, preventing concurrent updates from losing balances.
        conn.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        transaction_started = True
        yield conn
        conn.commit()
    except Exception:
        if transaction_started:
            try:
                conn.rollback()
            except Exception:
                # Preserve the original error if the remote transaction was lost.
                pass
        raise
    finally:
        conn.close()


def init_db() -> None:
    with get_conn(write=True) as conn:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if version > 1:
            raise RuntimeError("Database schema is newer than this backend supports")
        if version == 1:
            return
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
        _migrate(conn)


def _seed_if_empty(conn: sqlite3.Connection) -> None:
    cur = conn.cursor()

    if cur.execute("SELECT COUNT(*) FROM members").fetchone()[0] == 0:
        values = ", ".join(["(?, ?, ?, 0.0, ?, ?)"] * len(SEED_MEMBERS))
        fields = ("name", "thrift_balance", "active_loan", "overdue", "overdue_amount")
        cur.execute(
            """
            INSERT INTO members (name, thrift_balance, active_loan, fines_paid, overdue, overdue_amount)
            VALUES """ + values,
            tuple(member[field] for member in SEED_MEMBERS for field in fields),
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


def _migrate(conn):
    """Add session metadata without dropping any existing balances or ledger rows."""
    state_columns = {row[1] for row in conn.execute("PRAGMA table_info(meeting_state)")}
    for name, definition in {
        "meeting_id": "INTEGER NOT NULL DEFAULT 0",
        "opening_summary": "TEXT",
        "pending_draft": "INTEGER NOT NULL DEFAULT 0",
        "revision": "INTEGER NOT NULL DEFAULT 0",
    }.items():
        if name not in state_columns:
            conn.execute(f"ALTER TABLE meeting_state ADD COLUMN {name} {definition}")
    tx_columns = {row[1] for row in conn.execute("PRAGMA table_info(transactions)")}
    if "meeting_id" not in tx_columns:
        conn.execute("ALTER TABLE transactions ADD COLUMN meeting_id INTEGER NOT NULL DEFAULT 0")
        state = conn.execute("SELECT * FROM meeting_state WHERE id=1").fetchone()
        has_entries = conn.execute("SELECT 1 FROM transactions LIMIT 1").fetchone()
        if has_entries or state['status'] != 'idle':
            # The old schema had no session boundaries. Preserve its existing ledger as session 1.
            conn.execute("UPDATE transactions SET meeting_id=1")
            conn.execute("UPDATE meeting_state SET meeting_id=1 WHERE id=1")
    conn.execute("CREATE INDEX IF NOT EXISTS tx_meeting_id ON transactions(meeting_id, id)")
    conn.execute("CREATE INDEX IF NOT EXISTS tx_batch_id ON transactions(batch_id)")
    conn.execute("PRAGMA user_version=1")


def reset_db() -> None:
    with get_conn(write=True) as conn:
        for table in ('transactions', 'members', 'rules', 'meeting_state'):
            conn.execute(f"DELETE FROM {table}")
        conn.execute("DELETE FROM sqlite_sequence WHERE name IN ('members', 'transactions')")
        _seed_if_empty(conn)


def _rules(conn):
    row = conn.execute("SELECT * FROM rules WHERE id=1").fetchone()
    return {key: float(row[key]) for key in DEFAULT_RULES}


def get_rules():
    with get_conn() as conn:
        return _rules(conn)


def update_rules(updates):
    validated = {}
    for key, value in updates.items():
        if key not in DEFAULT_RULES:
            raise ValueError(f"Unknown rule: {key}")
        number = _decimal(value, allow_zero=key in {'loan_interest_monthly_pct', 'trip_fund_opening_balance'})
        try:
            rounded = number.quantize(Decimal('0.01'))
            if number != rounded:
                raise ValueError("Rules must have at most two decimal places")
        except InvalidOperation as exc:
            raise ValueError("Rule is out of range") from exc
        validated[key] = float(number)
    with get_conn(write=True) as conn:
        state = _meeting(conn)
        if state['pending_draft']:
            raise MeetingConflict("Confirm or cancel the pending draft before changing rules.")
        for key, value in validated.items():
            conn.execute(f"UPDATE rules SET {key}=? WHERE id=1", (value,))
        conn.execute("UPDATE meeting_state SET revision=revision+1 WHERE id=1")
        return _rules(conn)


def _members(conn):
    result = []
    for row in conn.execute("SELECT * FROM members ORDER BY id"):
        member = dict(row)
        member['overdue'] = bool(member['overdue'])
        result.append(member)
    return result


def get_members():
    with get_conn() as conn:
        return _members(conn)


def get_member_names():
    return [m['name'] for m in get_members()]


def _meeting(conn):
    return dict(conn.execute("SELECT * FROM meeting_state WHERE id=1").fetchone())


def _require_active(conn):
    state = _meeting(conn)
    if state['status'] != 'active':
        raise MeetingConflict("Start a meeting before recording or undoing entries.")
    return state


def _transactions(conn, order_desc=True):
    direction = 'DESC' if order_desc else 'ASC'
    meeting_id = _meeting(conn)['meeting_id']
    rows = conn.execute(f"SELECT * FROM transactions WHERE meeting_id=? ORDER BY id {direction}", (meeting_id,))
    return [{
        'id': row['id'], 'batch_id': row['batch_id'], 'created_at': row['created_at'],
        'member': row['member_name'], 'type': row['type'], 'amount': row['amount'],
        'tenure_months': row['tenure_months'], 'monthly_interest': row['monthly_interest'],
        'monthly_installment': row['monthly_installment'], 'remark': row['remark'], 'status': row['status'],
    } for row in rows]


def get_transactions(order_desc=True):
    with get_conn() as conn:
        return _transactions(conn, order_desc)


def start_meeting():
    with get_conn(write=True) as conn:
        state = _meeting(conn)
        if state['status'] == 'active' and state['opening_summary']:
            return json.loads(state['opening_summary'])
        rules = _rules(conn)
        if state['status'] == 'ended':
            trip = money_sum([rules['trip_fund_opening_balance']] +
                             [tx['amount'] for tx in _transactions(conn) if tx['type'] == 'trip_fund'])
            # Carry the separate fund forward into this meeting's opening balance.
            conn.execute("UPDATE rules SET trip_fund_opening_balance=? WHERE id=1", (trip,))
        else:
            trip = rules['trip_fund_opening_balance']
        members = _members(conn)
        opening = {'savings': money_sum(m['thrift_balance'] for m in members),
                   'loans': money_sum(m['active_loan'] for m in members), 'trip_fund': trip,
                   'overdue': [m['name'] for m in members if m['overdue']]}
        meeting_id = state['meeting_id'] if state['status'] == 'active' else state['meeting_id'] + 1
        conn.execute("""UPDATE meeting_state SET status='active', meeting_id=?, started_at=?,
                     ended_at=NULL, opening_summary=?, pending_draft=0, revision=revision+1 WHERE id=1""",
                     (meeting_id, _now_iso(), json.dumps(opening)))
        return opening


def end_meeting():
    with get_conn(write=True) as conn:
        state = _meeting(conn)
        if state['status'] == 'ended':
            return
        _require_active(conn)
        if state['pending_draft']:
            raise MeetingConflict("Confirm or cancel the pending draft before ending the meeting.")
        conn.execute("UPDATE meeting_state SET status='ended', ended_at=?, revision=revision+1 WHERE id=1", (_now_iso(),))


def voice_context():
    with get_conn() as conn:
        state = _require_active(conn)
        return [m['name'] for m in _members(conn)], _rules(conn), state['meeting_id'], state['revision']


def record_parse(result, meeting_id, revision):
    """Track a pending draft only. A parse/voice command never commits financial rows."""
    with get_conn(write=True) as conn:
        state = _require_active(conn)
        if state['meeting_id'] != meeting_id or state['revision'] != revision:
            raise MeetingConflict("The meeting changed while parsing. Please retry the entry.")
        pending = state['pending_draft']
        if result['intent'] in ('new_entry', 'edit'):
            pending = 1
        elif result['intent'] == 'cancel':
            pending = 0
        conn.execute("UPDATE meeting_state SET pending_draft=?, revision=revision+1 WHERE id=1", (pending,))


def confirm_transactions(member_name, items, remark=None):
    with get_conn(write=True) as conn:
        state = _require_active(conn)
        items = normalize_items(items, _rules(conn))
        member = conn.execute("SELECT * FROM members WHERE LOWER(name)=LOWER(?)", (member_name.strip(),)).fetchone()
        if not member:
            raise ValueError("Member not found in Sreelekshmi NHG.")
        values = dict(member)
        batch_id, now = str(uuid.uuid4()), _now_iso()
        for item in items:
            conn.execute("""INSERT INTO transactions (
                batch_id, created_at, member_name, type, amount, tenure_months,
                monthly_interest, monthly_installment, remark, status,
                prev_thrift_balance, prev_active_loan, prev_fines_paid, prev_overdue,
                prev_overdue_amount, meeting_id) VALUES (?,?,?,?,?,?,?,?,?,'confirmed',?,?,?,?,?,?)""",
                (batch_id, now, member['name'], item['type'], item['amount'], item['tenure_months'],
                 item['monthly_interest'], item['monthly_installment'], remark,
                 values['thrift_balance'], values['active_loan'], values['fines_paid'],
                 values['overdue'], values['overdue_amount'], state['meeting_id']))
            kind, amount = item['type'], item['amount']
            if kind == 'thrift_deposit':
                values['thrift_balance'] = money_sum([values['thrift_balance'], amount])
            elif kind == 'internal_loan':
                values['active_loan'] = money_sum([values['active_loan'], amount])
            elif kind == 'loan_repayment':
                values['active_loan'] = max(0, money_sum([values['active_loan'], -amount]))
                if amount >= values['overdue_amount']:
                    values['overdue'], values['overdue_amount'] = 0, 0
            elif kind in ('attendance_fine', 'late_fine'):
                values['fines_paid'] = money_sum([values['fines_paid'], amount])
        conn.execute("""UPDATE members SET thrift_balance=:thrift_balance, active_loan=:active_loan,
                     fines_paid=:fines_paid, overdue=:overdue, overdue_amount=:overdue_amount WHERE id=:id""", values)
        conn.execute("UPDATE meeting_state SET pending_draft=0, revision=revision+1 WHERE id=1")
        return batch_id, member['name']


def undo_last_batch():
    with get_conn(write=True) as conn:
        state = _require_active(conn)
        if state['pending_draft']:
            raise MeetingConflict("Confirm or cancel the pending draft before undoing an entry.")
        latest = conn.execute("SELECT batch_id FROM transactions WHERE meeting_id=? ORDER BY id DESC LIMIT 1", (state['meeting_id'],)).fetchone()
        if not latest:
            return None
        rows = conn.execute("SELECT * FROM transactions WHERE batch_id=? ORDER BY id DESC", (latest['batch_id'],)).fetchall()
        for row in rows:
            conn.execute("""UPDATE members SET thrift_balance=?, active_loan=?, fines_paid=?,
                         overdue=?, overdue_amount=? WHERE name=?""", (row['prev_thrift_balance'],
                         row['prev_active_loan'], row['prev_fines_paid'], row['prev_overdue'],
                         row['prev_overdue_amount'], row['member_name']))
        conn.execute("DELETE FROM transactions WHERE batch_id=?", (latest['batch_id'],))
        conn.execute("UPDATE meeting_state SET revision=revision+1 WHERE id=1")
        return {'batch_id': latest['batch_id'], 'member': rows[0]['member_name'], 'items_removed': len(rows)}


def get_full_state(ai_mode, has_pending_draft=False):
    # One read transaction: balances, totals, and score all describe the same snapshot.
    with get_conn() as conn:
        state, rules, members = _meeting(conn), _rules(conn), _members(conn)
        transactions = _transactions(conn)
        totals_by_type = {kind: money_sum(t['amount'] for t in transactions if t['type'] == kind) for kind in VALID_TX_TYPES}
        thrift, repayments, loans = (totals_by_type[k] for k in ('thrift_deposit', 'loan_repayment', 'internal_loan'))
        fines = money_sum([totals_by_type['attendance_fine'], totals_by_type['late_fine']])
        started = state['status'] in ('active', 'ended')
        pending = bool(state['pending_draft'] or has_pending_draft)
        checks = {'regular_meeting': started, 'savings_logged': thrift > 0,
                  'internal_lending': any(m['active_loan'] > 0 for m in members) or loans > 0,
                  'repayments_tracked': repayments > 0 or fines > 0,
                  'books_balanced': started and not pending}
        return {'group_name': state['group_name'], 'ward': state['ward'], 'meeting_status': state['status'],
                'meeting_id': state['meeting_id'], 'has_pending_draft': pending,
                'ai_mode': ai_mode, 'rules': rules, 'members': members, 'transactions': transactions,
                'totals': {'total_thrift_today': thrift, 'total_repayments_today': repayments,
                           'total_fines_today': fines, 'total_loans_disbursed_today': loans,
                           'bank_deposit_total': money_sum([thrift, repayments, fines, -loans]),
                           'trip_fund_total': money_sum([rules['trip_fund_opening_balance'], totals_by_type['trip_fund']])},
                'panchasutra': {'score': sum(checks.values()), 'max_score': 5, 'checks': checks}}
