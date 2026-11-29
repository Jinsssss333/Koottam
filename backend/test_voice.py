"""Standalone smoke checks for Koottam's keyless and optional live voice modes.

Run from ``backend/`` with ``python test_voice.py``. Live provider checks run only
when both API keys are configured; no key is required for the deterministic suite.
"""

from __future__ import annotations

import asyncio
import os
import unittest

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
