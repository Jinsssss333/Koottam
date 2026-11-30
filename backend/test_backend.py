"""Merged backend acceptance tests: python -m unittest backend.test_backend -v.

Uses temporary SQLite databases and the real FastAPI routes. No API keys,
provider requests, or existing application data are used.
"""
import csv
import io
import json
import os
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from backend import db
from backend.main import app


class BackendTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = str(Path(self.directory.name) / 'ledger.db')
        self.environment = patch.dict(os.environ, {'KOOTTAM_DB_PATH': self.path, 'SARVAM_API_KEY': '', 'GEMINI_API_KEY': ''})
        self.environment.start()
        self.addCleanup(self.environment.stop)
        self.client = TestClient(app)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)

    def state(self):
        response = self.client.get('/api/state')
        self.assertEqual(response.status_code, 200)
        return response.json()

    def start(self):
        response = self.client.post('/api/meeting/start')
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def parse(self, phrase, draft=None):
        data = {'text': phrase}
        if draft is not None:
            data['active_draft_json'] = json.dumps(draft)
        response = self.client.post('/api/voice/parse', data=data)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def confirm(self, draft):
        response = self.client.post('/api/transactions/confirm', json={k: draft.get(k) for k in ('member', 'items', 'remark')})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_overview_rules_are_available_before_start(self):
        response = self.client.get('/api/rules')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), db.DEFAULT_RULES)
        self.assertEqual(self.state()['meeting_status'], 'idle')

    def test_overview_reads_updated_rules(self):
        self.assertEqual(self.client.put('/api/rules', json={'attendance_fine': 15}).status_code, 200)
        self.assertEqual(self.client.get('/api/rules').json()['attendance_fine'], 15)

    def test_overview_trip_preset_is_separate_from_current_collections(self):
        self.start()
        state = self.confirm(self.parse('Suma 50 trip fund'))
        self.assertEqual(state['totals']['trip_fund_total'], 1500)
        self.assertEqual(self.client.get('/api/rules').json()['trip_fund_opening_balance'], 1450)

    def test_seed_health_and_openapi(self):
        self.assertEqual(self.client.get('/api/health').json(), {'status': 'ok', 'ai_mode': 'demo_fallback'})
        state = self.state()
        self.assertEqual(len(state['members']), 10)
        self.assertEqual([m['name'] for m in state['members'] if m['overdue']], ['Radha', 'Geetha'])
        self.assertEqual(state['totals']['trip_fund_total'], 1450)
        self.assertEqual(state['meeting_status'], 'idle')
        self.assertEqual(self.client.get('/docs').status_code, 200)
        schemas = self.client.get('/openapi.json').json()['components']['schemas']
        self.assertIn('VoiceParseResponse', schemas)
        self.assertIn('ConfirmTransactionRequest', schemas)

    def test_spec_demo_flow_and_pending_drafts(self):
        opening = self.start()
        self.assertIn('Radha, Geetha', opening['summary_text'])
        self.assertIsNone(opening['audio_base64'])
        draft = self.parse('Leela, 200 deposit, 10 absent fine')
        self.assertEqual(self.state()['transactions'], [])
        self.assertFalse(self.state()['panchasutra']['checks']['books_balanced'])
        command = self.parse('Sheri', draft)
        self.assertEqual(command['intent'], 'confirm')
        self.assertEqual(self.state()['transactions'], [])
        self.assertEqual(self.client.post('/api/meeting/end').status_code, 409)
        state = self.confirm(draft)
        self.assertEqual(state['totals']['bank_deposit_total'], 210)
        self.assertEqual(state['panchasutra']['score'], 5)
        loan = self.parse('Beena, 5000 loan, 10 months')
        self.assertEqual(loan['items'][0]['monthly_interest'], 50)
        self.assertEqual(loan['items'][0]['monthly_installment'], 550)
        self.assertEqual(self.confirm(loan)['totals']['bank_deposit_total'], -4790)
        state = self.confirm(self.parse('Suma, 50 trip fund'))
        self.assertEqual(state['totals']['trip_fund_total'], 1500)
        self.assertEqual(state['totals']['bank_deposit_total'], -4790)
        undone = self.client.post('/api/transactions/undo').json()
        self.assertEqual(undone['totals']['trip_fund_total'], 1450)
        csv_result = self.client.get('/api/export/csv')
        rows = list(csv.reader(io.StringIO(csv_result.text)))
        self.assertEqual(rows[0], ['Date','Group','Member','Transaction_Type','Amount_INR','Tenure_Months','Monthly_Interest_INR','Remark','Status'])
        self.assertEqual(len(rows), 4)
        closing = self.client.post('/api/meeting/end').json()
        self.assertIn('-4790 rupees', closing['summary_text'])
        self.assertEqual(closing['state']['meeting_status'], 'ended')

    def test_money_validation_and_server_calculations(self):
        self.start()
        for invalid in [0, -1, True, '200', 0.001]:
            with self.subTest(value=invalid):
                response = self.client.post('/api/transactions/confirm', json={'member':'Leela','items':[{'type':'thrift_deposit','amount':invalid}]})
                self.assertIn(response.status_code, (400,422))
                self.assertEqual(self.state()['transactions'], [])
        for tenure in [0, -1, True, 1.5]:
            response = self.client.post('/api/transactions/confirm', json={'member':'Beena','items':[{'type':'internal_loan','amount':5000,'tenure_months':tenure}]})
            self.assertEqual(response.status_code, 422)
        loan = {'member':'Beena', 'items':[{'type':'internal_loan','amount':5000,'tenure_months':10,'monthly_interest':999,'monthly_installment':1}]}
        state = self.confirm(loan)
        self.assertEqual(state['transactions'][0]['monthly_interest'], 50)
        self.assertEqual(state['transactions'][0]['monthly_installment'], 550)
        self.assertEqual(self.confirm({'member':'Leela','items':[{'type':'thrift_deposit'}]})['totals']['total_thrift_today'], 200)

    def test_finite_values_and_malformed_drafts(self):
        self.start()
        response = self.client.post('/api/transactions/confirm', content='{"member":"Leela","items":[{"type":"thrift_deposit","amount":1e309}]}', headers={'Content-Type':'application/json'})
        self.assertEqual(response.status_code, 422)
        for draft in ['[]', 'true', '"hello"', '{']:
            self.assertEqual(self.client.post('/api/voice/parse', data={'text':'correct','active_draft_json':draft}).status_code, 400)
        self.assertEqual(self.parse('')['intent'], 'unclear')
        self.assertEqual(self.client.put('/api/rules', json={'loan_interest_monthly_pct': -1}).status_code, 422)
        self.assertEqual(self.client.put('/api/rules', json={'unknown': 123}).status_code, 422)

    def test_rollover_preserves_balances_and_isolates_totals_and_undo(self):
        original = self.start()['summary_text']
        self.confirm(self.parse('Leela 200 deposit'))
        self.confirm(self.parse('Suma 50 trip fund'))
        self.assertEqual(self.start()['summary_text'], original)
        self.client.post('/api/meeting/end')
        next_state = self.start()['state']
        self.assertEqual(next_state['meeting_id'], 2)
        self.assertEqual(next_state['transactions'], [])
        self.assertEqual(next_state['totals']['bank_deposit_total'], 0)
        self.assertEqual(next_state['totals']['trip_fund_total'], 1500)
        self.assertEqual(next_state['rules']['trip_fund_opening_balance'], 1500)
        self.assertEqual(next_state['members'][0]['thrift_balance'], 5000)
        self.assertFalse(next_state['panchasutra']['checks']['savings_logged'])
        self.assertEqual(self.client.post('/api/transactions/undo').status_code, 400)
        self.assertEqual(len(list(csv.reader(io.StringIO(self.client.get('/api/export/csv').text)))), 1)
        with sqlite3.connect(self.path) as conn:
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM transactions').fetchone()[0], 2)

    def test_lifecycle_cancel_and_rule_changes(self):
        payload = {'member':'Leela','items':[{'type':'thrift_deposit','amount':200}]}
        self.assertEqual(self.client.post('/api/transactions/confirm', json=payload).status_code, 409)
        self.assertEqual(self.client.post('/api/meeting/end').status_code, 409)
        self.start()
        draft = self.parse('Sma 200 deposit')
        self.assertTrue(draft['needs_disambiguation'])
        self.assertEqual(self.client.put('/api/rules', json={'weekly_thrift_default':300}).status_code, 409)
        self.parse('Venda', draft)
        self.assertFalse(self.state()['has_pending_draft'])
        self.assertEqual(self.client.put('/api/rules', json={'weekly_thrift_default':300}).status_code, 200)
        self.assertEqual(self.parse('Leela deposit')['items'][0]['amount'], 300)
        self.parse('cancel', {})
        self.client.post('/api/meeting/end')
        self.assertEqual(self.client.post('/api/transactions/confirm', json=payload).status_code, 409)
        self.assertEqual(self.client.post('/api/transactions/undo').status_code, 409)

    def test_undo_restores_overdue_flags_and_whole_batch(self):
        self.start()
        before = self.state()['members']
        self.confirm(self.parse('Radha 500 loan return and 20 late fine'))
        self.assertFalse(next(m for m in self.state()['members'] if m['name']=='Radha')['overdue'])
        self.assertEqual(self.client.post('/api/transactions/undo').status_code, 200)
        self.assertEqual(self.state()['members'], before)
        self.assertEqual(self.state()['transactions'], [])
        # A bad second item must not leave a partially committed first item.
        with self.assertRaises(ValueError):
            db.confirm_transactions('Leela', [{'type':'thrift_deposit','amount':200},{'type':'invalid','amount':10}])
        self.assertEqual(self.state()['members'], before)

    def test_concurrent_confirmations_and_stale_parse(self):
        self.start()
        context = db.voice_context()
        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(lambda _: db.confirm_transactions('Leela',[{'type':'thrift_deposit','amount':1}]), range(20)))
        self.assertEqual(self.state()['members'][0]['thrift_balance'], 4820)
        self.assertEqual(self.state()['totals']['bank_deposit_total'], 20)
        with self.assertRaises(db.MeetingConflict):
            db.record_parse({'intent':'new_entry'}, context[2], context[3])

    def test_reset_and_restart_persistence(self):
        initial = self.state()
        self.start()
        self.confirm(self.parse('Leela 200 deposit'))
        db.init_db()
        self.assertEqual(self.state()['members'][0]['thrift_balance'], 5000)
        reset = self.client.post('/api/reset').json()
        for key in ('members','rules','transactions','meeting_status','meeting_id','totals'):
            self.assertEqual(reset[key], initial[key])

    def test_old_schema_migration_preserves_data(self):
        self.start()
        self.confirm(self.parse('Leela 200 deposit'))
        before = self.state()
        # Reproduce the pre-session schema by removing only the added metadata.
        with sqlite3.connect(self.path) as conn:
            conn.execute('DROP INDEX tx_meeting_id')
            conn.execute('ALTER TABLE transactions DROP COLUMN meeting_id')
            for col in ('meeting_id','opening_summary','pending_draft','revision'):
                conn.execute(f'ALTER TABLE meeting_state DROP COLUMN {col}')
            conn.execute('PRAGMA user_version=0')
        db.init_db()
        after = self.state()
        self.assertEqual(after['members'], before['members'])
        self.assertEqual(after['transactions'], before['transactions'])
        self.assertEqual(after['totals'], before['totals'])
        self.assertEqual(after['meeting_id'], 1)
        db.init_db()
        self.assertEqual(self.state(), after)

    def test_csv_and_upload_validation(self):
        self.start()
        self.confirm({'member':'Leela','items':[{'type':'thrift_deposit','amount':200}], 'remark':'=1+1'})
        rows=list(csv.reader(io.StringIO(self.client.get('/api/export/csv').text)))
        self.assertEqual(rows[1][7], "'=1+1")
        response=self.client.post('/api/voice/parse',files={'audio':('large.wav',b'0'*(10*1024*1024+1),'audio/wav')})
        self.assertEqual(response.status_code,413)

    def test_csv_uses_india_date_for_legacy_utc_rows(self):
        self.start()
        self.confirm(self.parse('Leela 200 deposit'))
        with sqlite3.connect(self.path) as conn:
            conn.execute("UPDATE transactions SET created_at='2026-11-29T20:30:00+00:00'")
        rows = list(csv.reader(io.StringIO(self.client.get('/api/export/csv').text)))
        self.assertEqual(rows[1][0], '2026-11-30')

    def test_newer_schema_is_not_silently_downgraded(self):
        with sqlite3.connect(self.path) as conn:
            conn.execute('PRAGMA user_version=2')
        with self.assertRaisesRegex(RuntimeError, 'newer'):
            db.init_db()
        with sqlite3.connect(self.path) as conn:
            self.assertEqual(conn.execute('PRAGMA user_version').fetchone()[0], 2)
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM members').fetchone()[0], 10)


if __name__ == '__main__':
    unittest.main(verbosity=2)
