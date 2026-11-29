"""Standalone smoke checks for Koottam's keyless and optional live voice modes.

Run from ``backend/`` with ``python test_voice.py``. Live provider checks run only
when both API keys are configured; no key is required for the deterministic suite.
"""

from __future__ import annotations

import os
import unittest

try:
    from .fallback_parser import parse_manglish
    from .voice_services import process_voice_input
except ImportError:
    from fallback_parser import parse_manglish
    from voice_services import process_voice_input

MEMBERS = ["Leela", "Beena", "Suma", "Bindu", "Radha", "Mini", "Sheela", "Usha", "Geetha", "Kavitha"]
RULES = {
    "weekly_thrift_default": 200,
    "attendance_fine": 10,
    "loan_interest_monthly_pct": 1,
    "late_repayment_fine": 20,
}

PHRASES = [
    ("Leela, 200 deposit, 10 absent fine", "Leela", ["thrift_deposit", "attendance_fine"]),
    ("Beena, 5000 loan, 10 months", "Beena", ["internal_loan"]),
    ("Suma, 50 trip fund", "Suma", ["trip_fund"]),
    ("Bindu, irunnooru nikshepam", "Bindu", ["thrift_deposit"]),
    ("Radha, 500 loan return", "Radha", ["loan_repayment"]),
    ("Mini, vannilla", "Mini", ["attendance_fine"]),
    ("Sheela, 20 pizha", "Sheela", ["attendance_fine"]),
    ("Usha, 200 deposit and 20 late fine", "Usha", ["thrift_deposit", "late_fine"]),
    ("Geetha, anjaayiram vaaypa", "Geetha", ["internal_loan"]),
    ("Kavitha, 50 yathra", "Kavitha", ["trip_fund"]),
]


class KeylessParserTests(unittest.TestCase):
    def test_ten_manglish_phrases(self) -> None:
        for utterance, expected_member, expected_types in PHRASES:
            with self.subTest(utterance=utterance):
                result = parse_manglish(utterance, MEMBERS, RULES)
                self.assertEqual(result["intent"], "new_entry")
                self.assertEqual(result["member"], expected_member)
                self.assertEqual([item["type"] for item in result["items"]], expected_types)
                self.assertTrue(result["readback_text"])
                expected_amounts = [[200, 10], [5000], [50], [200], [500], [10], [20], [200, 20], [5000], [50]]
                self.assertEqual([item["amount"] for item in result["items"]], expected_amounts[PHRASES.index((utterance, expected_member, expected_types))])

    def test_defaults_and_loan_math(self) -> None:
        thrift = parse_manglish("Leela deposit", MEMBERS, RULES)
        fine = parse_manglish("Leela absent", MEMBERS, RULES)
        loan = parse_manglish("Beena 5000 loan 10 months", MEMBERS, RULES)
        self.assertEqual(thrift["items"][0]["amount"], 200)
        self.assertEqual(fine["items"][0]["amount"], 10)
        self.assertEqual(loan["items"][0]["monthly_interest"], 50)
        self.assertEqual(loan["items"][0]["monthly_installment"], 550)

    def test_unclear_and_active_draft_commands(self) -> None:
        self.assertEqual(parse_manglish("", MEMBERS, RULES)["intent"], "unclear")
        draft = {"member": "Leela", "items": [{"type": "thrift_deposit", "amount": 200}]}
        self.assertEqual(parse_manglish("Sheri", MEMBERS, RULES, draft)["intent"], "confirm")
        self.assertEqual(parse_manglish("Venda", MEMBERS, RULES, draft)["intent"], "cancel")
        edited = parse_manglish("No, 300", MEMBERS, RULES, draft)
        self.assertEqual(edited["intent"], "edit")
        self.assertEqual(edited["items"][0]["amount"], 300)

    def test_amount_placement_and_tenure(self):
        for phrase, amounts in [
            ("Leela deposit 300 and absent fine 20", [300, 20]),
            ("Leela 300 deposit 20 absent fine", [300, 20]),
            ("Beena 5,000 loan, 5 months", [5000]),
            ("Beena loan 5000 for ten months", [5000]),
            ("Leela two hundred deposit and pathu fine", [200, 10]),
            ("Suma 50.25 trip fund", [50.25]),
        ]:
            with self.subTest(phrase=phrase):
                self.assertEqual([i["amount"] for i in parse_manglish(phrase, MEMBERS, RULES)["items"]], amounts)

    def test_remarks_are_not_transactions(self):
        result = parse_manglish("Radha, 500 loan return, remark paid late", MEMBERS, RULES)
        self.assertEqual([i["type"] for i in result["items"]], ["loan_repayment"])
        self.assertEqual(result["remark"], "paid late")

    def test_invalid_financial_input_returns_unclear(self):
        for phrase in ["Beena 5000 loan 0 months", "Beena 5000 loan -1 months",
                       "Beena 5000 loan 1.5 months", "Leela -200 deposit", "Leela 0 deposit",
                       "Leela 200 deposit and loan", "Leela 200 300 deposit", "fine", "hello"]:
            with self.subTest(phrase=phrase):
                result = parse_manglish(phrase, MEMBERS, RULES)
                self.assertEqual(result["intent"], "unclear")
                self.assertEqual(result["items"], [])

    def test_ambiguous_and_exact_names(self):
        for name in ["Suma", "Usha"]:
            self.assertEqual(parse_manglish(f"{name} 200 deposit", MEMBERS, RULES)["member"], name)
        result = parse_manglish("Sma 200 deposit", MEMBERS, RULES)
        self.assertTrue(result["needs_disambiguation"])
        self.assertIsNone(result["member"])
        self.assertIn("Suma", result["candidate_members"])
        self.assertEqual(result["items"][0]["amount"], 200)
        tied = parse_manglish("Eela 200 deposit", ["Leela", "Sheela"], RULES)
        self.assertEqual(set(tied["candidate_members"]), {"Leela", "Sheela"})
        weak = parse_manglish("Lia 200 deposit", ["Leela"], RULES)
        self.assertTrue(weak["needs_disambiguation"])

    def test_edits_recalculate_loans_and_do_not_mutate_drafts(self):
        draft = parse_manglish("Beena 5000 loan 10 months", MEMBERS, RULES)
        result = parse_manglish("No, 3000", MEMBERS, RULES, draft)
        self.assertEqual(result["intent"], "edit")
        self.assertEqual(result["items"][0]["monthly_interest"], 30)
        self.assertEqual(result["items"][0]["monthly_installment"], 330)
        self.assertIn("330 rupees", result["readback_text"])
        self.assertEqual(draft["items"][0]["amount"], 5000)
        batch = parse_manglish("Leela 200 deposit 10 fine", MEMBERS, RULES)
        self.assertEqual(parse_manglish("No, 300", MEMBERS, RULES, batch)["intent"], "unclear")
        changed = parse_manglish("make it 300 deposit", MEMBERS, RULES, batch)
        self.assertEqual([i["amount"] for i in changed["items"]], [300, 10])
        pending = parse_manglish("Sma 200 deposit", MEMBERS, RULES)
        self.assertEqual(parse_manglish("sheri", MEMBERS, RULES, pending)["intent"], "unclear")

    def test_rule_overrides(self):
        custom = dict(RULES, weekly_thrift_default=300, attendance_fine=15, late_repayment_fine=25, loan_interest_monthly_pct=2)
        result = parse_manglish("Leela deposit and absent fine and late fine", MEMBERS, custom)
        self.assertEqual([i["amount"] for i in result["items"]], [300, 15, 25])
        loan = parse_manglish("Beena 5000 loan", MEMBERS, custom)["items"][0]
        self.assertEqual((loan["monthly_interest"], loan["monthly_installment"]), (100, 600))


class LiveProviderTests(unittest.IsolatedAsyncioTestCase):
    @unittest.skipUnless(os.getenv("SARVAM_API_KEY") and os.getenv("GEMINI_API_KEY"), "live API keys not configured")
    async def test_ten_phrases_through_live_extractor(self) -> None:
        for utterance, expected_member, expected_types in PHRASES:
            with self.subTest(utterance=utterance):
                result = await process_voice_input(None, None, utterance, MEMBERS, RULES)
                self.assertEqual(result["ai_mode"], "live")
                self.assertEqual(result["member"], expected_member)
                self.assertEqual([item["type"] for item in result["items"]], expected_types)


if __name__ == "__main__":
    unittest.main(verbosity=2)
