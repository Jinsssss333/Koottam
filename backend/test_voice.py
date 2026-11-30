"""Branch 2 verification, Python 3.11+. Run from the repository root:

  python backend/test_voice.py                    # offline regression/protocol checks
  python backend/test_voice.py --check-config     # key presence only, never secret values
  python backend/test_voice.py --list-phrases      # guide for ten human recordings
  python backend/test_voice.py --live-text        # real Gemini + TTS, no STT claim
  python backend/test_voice.py --live --audio-dir /path/to/recordings --report /tmp/voice-live.json

Both live modes require SARVAM_API_KEY and GEMINI_API_KEY in the environment;
they make real, billable requests. No .env loader is implied. Full --live fails
preflight unless all ten 01–10 recordings exist. Each must be under 30 seconds.
The offline suite never contacts providers even when keys exist in the shell.
Dependencies for protocol/live checks: httpx, google-genai, Pydantic 2. The core
keyless pipeline uses only the standard library. Shared dependencies and Docker
are owned by Branch 1; no backend/core files are modified by this script.
"""

from __future__ import annotations

import argparse
import base64
import importlib.util
import importlib.metadata
import io
import json
import os
import platform
from pathlib import Path
import sys
from types import SimpleNamespace
import tempfile
import time
import unittest
from unittest.mock import AsyncMock, patch
import wave

try:
    from . import voice_services as voice
except ImportError:
    import voice_services as voice

LIVE_ENABLED = False
LIVE_AUDIO_FILES = []

try:
    HAS_GENAI = importlib.util.find_spec("google.genai") is not None
except ModuleNotFoundError:
    HAS_GENAI = False
HAS_HTTPX = importlib.util.find_spec("httpx") is not None


def sample_wav():
    stream = io.BytesIO()
    with wave.open(stream, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16000)
        wav.writeframes(b"\x00\x00" * 160)
    return stream.getvalue()


WAV = sample_wav()
AUDIO_BASE64 = base64.b64encode(WAV).decode()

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

EXPECTED_AMOUNTS = [[200, 10], [5000], [50], [200], [500], [10], [20], [200, 20], [5000], [50]]


class KeylessParserTests(unittest.TestCase):
    def test_name_restart_keeps_one_payment_and_original_transcript(self):
        for phrase in ("Leela, sorry, Leela അല്ല, Suma 300 trip fund",
                       "Leela, no not Leela Suma 300 trip fund",
                       "Leela sorry Suma 300 trip fund"):
            result = parse_manglish(phrase, MEMBERS, RULES)
            self.assertEqual(result["member"], "Suma")
            self.assertEqual(result["items"][0]["amount"], 300)
            self.assertEqual(result["transcript"], phrase)
        for phrase in ("Leela 200 deposit and Suma 300 trip fund",
                       "Leela 200 deposit sorry Suma 300 trip fund"):
            self.assertEqual(parse_manglish(phrase, MEMBERS, RULES)["intent"], "unclear")

    def test_ten_manglish_phrases(self) -> None:
        for index, (utterance, expected_member, expected_types) in enumerate(PHRASES):
            with self.subTest(utterance=utterance):
                result = parse_manglish(utterance, MEMBERS, RULES)
                self.assertEqual(result["intent"], "new_entry")
                self.assertEqual(result["member"], expected_member)
                self.assertEqual([item["type"] for item in result["items"]], expected_types)
                self.assertTrue(result["readback_text"])
                self.assertEqual([item["amount"] for item in result["items"]], EXPECTED_AMOUNTS[index])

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

    def test_punctuation_grouping_and_spoken_tenure(self):
        cases = [
            ("Leela deposit 300.", [300]),
            ("Leela .50 deposit", [0.5]),
            ("Leela 1,00,000 deposit", [100000]),
            ("Leela 1,234,567.89 deposit", [1234567.89]),
            ("Leela 200 cash deposit", [200]),
            ("Mini vannilla pizha", [10]),
            ("Leela two hundred and fifty deposit", [250]),
            ("Leela thirty-five deposit", [35]),
            ("Leela deposit 200, fine 10.", [200, 10]),
        ]
        for phrase, amounts in cases:
            with self.subTest(phrase=phrase):
                result = parse_manglish(phrase, MEMBERS, RULES)
                self.assertEqual(result["intent"], "new_entry")
                self.assertEqual([i["amount"] for i in result["items"]], amounts)
                self.assertNotIn("e+", result["readback_text"])
        result = parse_manglish("Beena five thousand loan five months", MEMBERS, RULES)
        self.assertEqual(result["items"][0]["tenure_months"], 5)
        self.assertEqual(result["items"][0]["monthly_installment"], 1050)
        result = parse_manglish("Leela 1234567.89 deposit", MEMBERS, RULES)
        self.assertIn("1234567.89 rupees", result["readback_text"])

    def test_unsafe_statements_are_not_converted_to_defaults(self):
        for phrase in ["Leela 200 deposit and Beena 300 deposit", "Leela did not deposit 200",
                       "Leela minus 200 deposit", "Leela 2e3 deposit", "Leela 1.2.3 deposit",
                       "Leela 12,34 deposit", "Leela half deposit", "Leela 50% deposit",
                       "Leela two three deposit", "Beena 5000 loan half month"]:
            with self.subTest(phrase=phrase):
                result = parse_manglish(phrase, MEMBERS, RULES)
                self.assertEqual(result["intent"], "unclear")
                self.assertEqual(result["items"], [])

    def test_correction_punctuation_and_invalid_draft(self):
        draft = parse_manglish("Leela deposit", MEMBERS, RULES)
        edited = parse_manglish("No, 300.", MEMBERS, RULES, draft)
        self.assertEqual(edited["items"][0]["amount"], 300)
        edited = parse_manglish("change amount to two hundred and fifty", MEMBERS, RULES, draft)
        self.assertEqual(edited["items"][0]["amount"], 250)
        for phrase in ["No, 1.2.3", "No, -200", "No, half", "No, 50%"]:
            self.assertEqual(parse_manglish(phrase, MEMBERS, RULES, draft)["intent"], "unclear")
        self.assertEqual(parse_manglish("correct", MEMBERS, RULES, [draft])["intent"], "unclear")

    def test_native_malayalam_confirmation_commands(self):
        draft = parse_manglish("Leela 200 deposit", MEMBERS, RULES)
        for phrase, intent in [("ശരി", "confirm"), ("ശരി.", "confirm"), ("അതെ", "confirm"),
                               ("വേണ്ട", "cancel"), ("ഇല്ല", "cancel"), ("അല്ല, 300", "edit")]:
            with self.subTest(phrase=phrase):
                result = parse_manglish(phrase, MEMBERS, RULES, draft)
                self.assertEqual(result["intent"], intent)
                self.assertEqual(result["transcript"], phrase)
                if intent == "edit":
                    self.assertEqual(result["items"][0]["amount"], 300)


class PipelineTests(unittest.IsolatedAsyncioTestCase):
    async def test_keyless_pipeline_never_contacts_providers(self):
        with patch.dict(os.environ, {"SARVAM_API_KEY": "", "GEMINI_API_KEY": ""}):
            for index, (phrase, member, kinds) in enumerate(PHRASES):
                result = await process_voice_input(None, None, phrase, MEMBERS, RULES)
                self.assertEqual(result["ai_mode"], "demo_fallback")
                self.assertEqual(result["member"], member)
                self.assertEqual([i["amount"] for i in result["items"]], EXPECTED_AMOUNTS[index])
                self.assertIsNone(result["audio_base64"])
            silent = await process_voice_input(b"", "silent.wav", None, MEMBERS, RULES)
            self.assertEqual(silent["intent"], "unclear")
            self.assertEqual(await voice.generate_tts(""), None)

    async def test_draft_commands_bypass_gemini(self):
        draft = parse_manglish("Beena 5000 loan", MEMBERS, RULES)
        draft["ai_mode"] = "live"
        with patch.object(voice, "_extract_with_gemini", new_callable=AsyncMock) as extract, patch.object(voice, "generate_tts", new_callable=AsyncMock, return_value=None):
            for phrase, expected in [("Sheri", "confirm"), ("Venda", "cancel"), ("No, 3000", "edit")]:
                result = await process_voice_input(None, None, phrase, MEMBERS, RULES, draft)
                self.assertEqual(result["intent"], expected)
                self.assertEqual(result["ai_mode"], "live")
            extract.assert_not_awaited()

    async def test_invalid_model_drafts_fall_back_without_partial_entries(self):
        for items in [[{"type": "internal_loan", "amount": 5000, "tenure_months": 0}],
                      [{"type": "thrift_deposit", "amount": float("nan")}],
                      [{"type": "thrift_deposit", "amount": 200}, {"type": "unknown", "amount": 10}]]:
            with self.subTest(items=items), patch.object(voice, "_extract_with_gemini", new_callable=AsyncMock, return_value={"intent": "new_entry", "member": "Beena", "items": items}), patch.object(voice, "generate_tts", new_callable=AsyncMock, return_value=None):
                result = await process_voice_input(None, None, "Beena 5000 loan", MEMBERS, RULES)
                self.assertEqual(result["ai_mode"], "demo_fallback")
                self.assertEqual(result["items"][0]["monthly_interest"], 50)

    async def test_provider_readback_is_rebuilt_from_calculated_items(self):
        payload = {"intent": "new_entry", "member": "Beena", "items": [{"type": "internal_loan", "amount": 5000, "monthly_interest": 999}], "readback_text": "999 rupees interest"}
        with patch.object(voice, "_extract_with_gemini", new_callable=AsyncMock, return_value=payload), patch.object(voice, "generate_tts", new_callable=AsyncMock, return_value=None):
            result = await process_voice_input(None, None, "Beena 5000 loan", MEMBERS, RULES)
            self.assertEqual(result["ai_mode"], "live")
            self.assertIn("50 rupees", result["readback_text"])
            self.assertIn("550 rupees", result["readback_text"])
            self.assertNotIn("999", result["readback_text"])

    async def test_model_cannot_resolve_an_ambiguous_name_silently(self):
        payload = {"intent": "new_entry", "member": "Suma", "items": [{"type": "thrift_deposit", "amount": 200}]}
        with patch.object(voice, "_extract_with_gemini", new_callable=AsyncMock, return_value=payload), patch.object(voice, "generate_tts", new_callable=AsyncMock, return_value=None):
            result = await process_voice_input(None, None, "Sma 200 deposit", MEMBERS, RULES)
            self.assertTrue(result["needs_disambiguation"])
            self.assertIsNone(result["member"])

    async def test_explicit_multiple_members_cannot_be_combined_by_model(self):
        payload = {"intent": "new_entry", "member": "Leela", "items": [{"type": "thrift_deposit", "amount": 500}]}
        with patch.object(voice, "_extract_with_gemini", new_callable=AsyncMock, return_value=payload), patch.object(voice, "generate_tts", new_callable=AsyncMock, return_value=None):
            result = await process_voice_input(None, None, "Leela 200 deposit and Beena 300 deposit", MEMBERS, RULES)
            self.assertEqual(result["intent"], "unclear")
            self.assertEqual(result["items"], [])
            result = await process_voice_input(None, None, "Leela 500 deposit REMARK collected by Beena", MEMBERS, RULES)
            self.assertEqual(result["member"], "Leela")
            self.assertFalse(result["needs_disambiguation"])

    async def test_partial_credentials_have_defined_fallback_behavior(self):
        payload = {"intent": "new_entry", "member": "Leela", "items": [{"type": "thrift_deposit", "amount": 200}]}
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test", "SARVAM_API_KEY": ""}), patch.object(voice, "_extract_with_gemini", new_callable=AsyncMock, return_value=payload):
            result = await process_voice_input(None, None, "Leela 200 deposit", MEMBERS, RULES)
            self.assertEqual(result["ai_mode"], "live")
            self.assertIsNone(result["audio_base64"])
        with patch.dict(os.environ, {"GEMINI_API_KEY": "", "SARVAM_API_KEY": "test"}), patch.object(voice, "generate_tts", new_callable=AsyncMock, return_value=AUDIO_BASE64):
            result = await process_voice_input(None, None, "Leela 200 deposit", MEMBERS, RULES)
            self.assertEqual(result["ai_mode"], "demo_fallback")
            self.assertEqual(result["audio_base64"], AUDIO_BASE64)
        result = await process_voice_input(None, None, "correct", MEMBERS, RULES, [])
        self.assertEqual(result["intent"], "unclear")


@unittest.skipUnless(HAS_HTTPX, "httpx not installed")
class SarvamTransportTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        import httpx
        self.httpx = httpx
        self.client_class = httpx.AsyncClient
        self.keys = patch.dict(os.environ, {"SARVAM_API_KEY": "unit-test-key", "GEMINI_API_KEY": ""})
        self.keys.start()
        self.addCleanup(self.keys.stop)

    def transport(self, handler):
        return patch.object(self.httpx, "AsyncClient", side_effect=lambda **kw: self.client_class(transport=self.httpx.MockTransport(handler), **kw))

    async def test_stt_multipart_contract(self):
        from email.parser import BytesParser
        from email.policy import default
        async def handler(request):
            self.assertEqual(str(request.url), voice.SARVAM_STT_URL)
            self.assertEqual(request.headers["api-subscription-key"], "unit-test-key")
            content = await request.aread()
            envelope = b"Content-Type: " + request.headers["Content-Type"].encode() + b"\r\n\r\n" + content
            parts = BytesParser(policy=default).parsebytes(envelope).iter_parts()
            fields = {p.get_param("name", header="content-disposition"): p.get_payload(decode=True) for p in parts}
            self.assertEqual(fields["model"], b"saaras:v4")
            self.assertEqual(fields["mode"], b"codemix")
            self.assertEqual(fields["language_code"], b"ml-IN")
            self.assertEqual(json.loads(fields["keyterms"]), voice.SARVAM_KEYTERMS)
            self.assertEqual(fields["file"], WAV)
            return self.httpx.Response(200, json={"transcript": "Leela 200 deposit"})
        with self.transport(handler):
            self.assertEqual(await voice._transcribe(WAV, "phrase.wav"), "Leela 200 deposit")

    async def test_tts_contract_and_wav(self):
        def handler(request):
            self.assertEqual(str(request.url), voice.SARVAM_TTS_URL)
            data = json.loads(request.content)
            self.assertEqual(data, {"text": "Leela, 200 rupees deposit.", "language_code": "en-IN", "model": "bulbul:v4-flash", "speaker": "simran_en_customer", "pace": 0.92, "output_audio_codec": "wav"})
            return self.httpx.Response(200, json={"audios": [AUDIO_BASE64]})
        with self.transport(handler):
            self.assertEqual(await voice.generate_tts("Leela, 200 rupees deposit."), AUDIO_BASE64)

    async def test_malformed_audio_and_transcripts(self):
        for payload in [{}, {"audios": []}, {"audios": ["not base64"]}, {"audios": ["aGVsbG8="]}]:
            with self.subTest(payload=payload), self.transport(lambda request: self.httpx.Response(200, json=payload)):
                self.assertIsNone(await voice.generate_tts("Hello"))
        with self.transport(lambda request: self.httpx.Response(200, json={"transcript": None})):
            self.assertEqual(await voice._transcribe(WAV, "speech.wav"), "")

    async def test_provider_failures_and_text_backup(self):
        for status in (401, 429, 500):
            with self.subTest(status=status), self.transport(lambda request: self.httpx.Response(status)):
                result = await process_voice_input(WAV, "phrase.wav", "Leela 200 deposit", MEMBERS, RULES)
                self.assertEqual(result["items"][0]["amount"], 200)
                self.assertIsNone(result["audio_base64"])
        def timeout(request):
            raise self.httpx.ReadTimeout("test timeout", request=request)
        with self.transport(timeout):
            self.assertEqual(await voice._transcribe(WAV, "phrase.wav"), "")
            self.assertIsNone(await voice.generate_tts("Hello"))

    async def test_truncated_wav_and_oversized_text_are_rejected(self):
        for content in [b"RIFF0000WAVE", WAV[:30], WAV[:-2]]:
            encoded = base64.b64encode(content).decode()
            with self.subTest(length=len(content)), self.transport(lambda request: self.httpx.Response(200, json={"audios": [encoded]})):
                self.assertIsNone(await voice.generate_tts("Hello"))
        with patch.object(self.httpx, "AsyncClient") as constructor:
            self.assertIsNone(await voice.generate_tts("a" * 2501))
            self.assertIsNone(await voice.generate_tts("   "))
            constructor.assert_not_called()

    async def test_total_deadline_and_cancellation(self):
        import asyncio
        async def slow(request):
            await asyncio.sleep(0.1)
            return self.httpx.Response(200, json={"transcript": "Leela 200 deposit"})
        with patch.object(voice, "PROVIDER_TIMEOUT_SECONDS", 0.001), self.transport(slow):
            self.assertEqual(await voice._transcribe(WAV, "speech.wav"), "")
            self.assertIsNone(await voice.generate_tts("Hello"))
        async def cancelled(request):
            raise asyncio.CancelledError()
        with self.transport(cancelled), self.assertRaises(asyncio.CancelledError):
            await voice._transcribe(WAV, "speech.wav")


@unittest.skipUnless(HAS_GENAI, "google-genai not installed")
class GeminiSDKTests(unittest.IsolatedAsyncioTestCase):
    async def test_ten_phrases_with_real_schema_and_mocked_sdk(self):
        from google import genai
        with patch.dict(os.environ, {"GEMINI_API_KEY": "unit-test-key", "SARVAM_API_KEY": ""}), patch.object(genai, "Client") as constructor:
            generate = constructor.return_value.aio.__aenter__.return_value.models.generate_content = AsyncMock()
            for index, (phrase, member, kinds) in enumerate(PHRASES):
                payload = {"intent": "new_entry", "member": member, "items": [{"type": kind, "amount": amount} for kind, amount in zip(kinds, EXPECTED_AMOUNTS[index])]}
                generate.return_value = SimpleNamespace(parsed=None, text=json.dumps(payload))
                result = await process_voice_input(None, None, phrase, MEMBERS, RULES)
                self.assertEqual(result["ai_mode"], "live")
                self.assertEqual(result["member"], member)
                self.assertEqual([i["type"] for i in result["items"]], kinds)
                self.assertEqual([i["amount"] for i in result["items"]], EXPECTED_AMOUNTS[index])
                call = generate.call_args.kwargs
                self.assertEqual(call["model"], "gemini-3.5-flash-lite")
                self.assertEqual(json.loads(call["contents"])["utterance"], phrase)
                self.assertIn("$defs", call["config"].response_schema.model_json_schema())
            self.assertEqual(constructor.return_value.aio.__aexit__.await_count, 10)

    async def test_sdk_error_and_invalid_json_fall_back(self):
        from google import genai
        with patch.dict(os.environ, {"GEMINI_API_KEY": "unit-test-key", "SARVAM_API_KEY": ""}), patch.object(genai, "Client") as constructor:
            generate = constructor.return_value.aio.__aenter__.return_value.models.generate_content = AsyncMock(side_effect=RuntimeError("provider unavailable"))
            result = await process_voice_input(None, None, "Leela 200 deposit", MEMBERS, RULES)
            self.assertEqual(result["ai_mode"], "demo_fallback")
            generate.side_effect = None
            generate.return_value = SimpleNamespace(parsed=None, text="invalid JSON")
            result = await process_voice_input(None, None, "Leela 200 deposit", MEMBERS, RULES)
            self.assertEqual(result["ai_mode"], "demo_fallback")
            self.assertEqual(result["items"][0]["amount"], 200)

    @unittest.skipUnless(HAS_HTTPX, "httpx not installed")
    async def test_actual_sdk_serializes_schema_and_parses_wire_response(self):
        """Exercise the real SDK; only the remote HTTP server is replaced."""
        import httpx
        from google import genai
        real_client = genai.Client
        requests = []
        for index, (phrase, member, kinds) in enumerate(PHRASES):
            async def handler(request):
                body = json.loads(await request.aread())
                requests.append(body)
                self.assertEqual(request.method, "POST")
                self.assertTrue(request.url.path.endswith("models/gemini-3.5-flash-lite:generateContent"))
                config = body["generationConfig"]
                self.assertEqual(config["responseMimeType"], "application/json")
                schema = config["responseSchema"]
                self.assertIn("items", schema["properties"])
                self.assertNotIn("exclusiveMinimum", json.dumps(schema))
                self.assertIn("systemInstruction", body)
                payload = {"intent": "new_entry", "member": member,
                           "items": [{"type": kind, "amount": amount} for kind, amount in zip(kinds, EXPECTED_AMOUNTS[index])]}
                return httpx.Response(200, json={"candidates": [{"content": {"role": "model", "parts": [{"text": json.dumps(payload)}]}, "finishReason": "STOP"}]})
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as transport_client:
                def client_factory(**kwargs):
                    kwargs["http_options"].httpx_async_client = transport_client
                    return real_client(**kwargs)
                with patch.dict(os.environ, {"GEMINI_API_KEY": "unit-test-key", "SARVAM_API_KEY": ""}), patch.object(genai, "Client", side_effect=client_factory):
                    result = await process_voice_input(None, None, phrase, MEMBERS, RULES)
                    self.assertEqual(result["ai_mode"], "live")
                    self.assertEqual(result["member"], member)
                    self.assertEqual([i["amount"] for i in result["items"]], EXPECTED_AMOUNTS[index])
                    assert_response_contract(self, result)
        self.assertEqual(len(requests), 10)

    def test_schema_rejects_boolean_and_nonfinite_financial_values(self):
        schema = voice._extraction_schema()
        for bad in [True, float("nan"), float("inf"), "200"]:
            with self.subTest(value=bad), self.assertRaises(ValueError):
                schema.model_validate({"intent": "new_entry", "member": "Leela", "items": [{"type": "thrift_deposit", "amount": bad}]})
        for bad in [True, 1.5, "10"]:
            with self.subTest(value=bad), self.assertRaises(ValueError):
                schema.model_validate({"items": [{"type": "internal_loan", "amount": 5000, "tenure_months": bad}]})


class LiveProviderTests(unittest.IsolatedAsyncioTestCase):
    """Real remote calls. Enabled exclusively by main() after preflight succeeds."""
    async def asyncSetUp(self):
        if not LIVE_ENABLED:
            self.skipTest("real providers require explicit CLI mode and preflight")

    def check_result(self, result, member, kinds, amounts):
        assert_response_contract(self, result)
        self.assertEqual(result["ai_mode"], "live")
        self.assertEqual(result["intent"], "new_entry")
        self.assertEqual(result["member"], member)
        self.assertFalse(result["needs_disambiguation"])
        self.assertEqual([i["type"] for i in result["items"]], kinds)
        self.assertEqual([i["amount"] for i in result["items"]], amounts)
        assert_playable_wav(self, result["audio_base64"])
        for item in result["items"]:
            if item["type"] == "internal_loan":
                self.assertEqual(item["monthly_interest"], 50)
                self.assertEqual(item["monthly_installment"], 550)
                self.assertEqual(item["tenure_months"], 10)
                self.assertIn("550 rupees", result["readback_text"])

    async def test_ten_live_text_phrases(self):
        for index, (phrase, member, kinds) in enumerate(PHRASES):
            with self.subTest(phrase_number=index + 1):
                result = await process_voice_input(None, None, phrase, MEMBERS, RULES)
                self.check_result(result, member, kinds, EXPECTED_AMOUNTS[index])

    async def test_live_defaults_remarks_and_commands(self):
        for phrase, member, kind, amount in [
            ("Leela deposit", "Leela", "thrift_deposit", 200),
            ("Mini absent fine", "Mini", "attendance_fine", 10),
            ("Geetha late fine", "Geetha", "late_fine", 20),
            ("Radha 500 loan return, remark paid late", "Radha", "loan_repayment", 500),
        ]:
            result = await process_voice_input(None, None, phrase, MEMBERS, RULES)
            self.check_result(result, member, [kind], [amount])
            if "remark" in phrase:
                self.assertEqual(result["remark"], "paid late")
        draft = await process_voice_input(None, None, "Beena 5000 loan", MEMBERS, RULES)
        self.check_result(draft, "Beena", ["internal_loan"], [5000])
        for command, intent in [("Sheri", "confirm"), ("Venda", "cancel"), ("No, 3000", "edit")]:
            result = await process_voice_input(None, None, command, MEMBERS, RULES, draft)
            assert_response_contract(self, result)
            self.assertEqual(result["intent"], intent)
            assert_playable_wav(self, result["audio_base64"])
            if intent == "edit":
                self.assertEqual(result["items"][0]["monthly_interest"], 30)
                self.assertEqual(result["items"][0]["monthly_installment"], 330)
        result = await process_voice_input(None, None, "Sma 200 deposit", MEMBERS, RULES)
        self.assertTrue(result["needs_disambiguation"])
        self.assertIn("Suma", result["candidate_members"])
        self.assertIsNone(result["member"])
        assert_playable_wav(self, result["audio_base64"])

    async def test_ten_recorded_phrases(self):
        self.assertEqual(len(LIVE_AUDIO_FILES), len(PHRASES), "full live preflight must supply ten recordings")
        for index, (audio_path, (_, member, kinds)) in enumerate(zip(LIVE_AUDIO_FILES, PHRASES)):
            with self.subTest(recording_number=index + 1):
                # Intentionally no text backup: a failed STT must fail this test.
                result = await process_voice_input(audio_path.read_bytes(), audio_path.name, None, MEMBERS, RULES)
                self.assertTrue(result["transcript"].strip())
                self.check_result(result, member, kinds, EXPECTED_AMOUNTS[index])


def assert_playable_wav(case, encoded):
    case.assertIsInstance(encoded, str)
    with wave.open(io.BytesIO(base64.b64decode(encoded, validate=True)), "rb") as recording:
        case.assertGreater(recording.getnframes(), 0)
        expected = recording.getnframes() * recording.getsampwidth() * recording.getnchannels()
        case.assertEqual(len(recording.readframes(recording.getnframes())), expected)


def assert_response_contract(case, response):
    case.assertEqual(set(response), {"ai_mode", "transcript", "intent", "member", "needs_disambiguation",
                                   "candidate_members", "items", "remark", "readback_text", "audio_base64"})
    case.assertIn(response["ai_mode"], {"live", "demo_fallback"})
    case.assertIn(response["intent"], {"new_entry", "confirm", "cancel", "edit", "unclear"})
    case.assertIsInstance(response["transcript"], str)
    case.assertIsInstance(response["readback_text"], str)
    case.assertIsInstance(response["needs_disambiguation"], bool)
    case.assertIsInstance(response["candidate_members"], list)
    case.assertIsInstance(response["items"], list)
    case.assertTrue(response["member"] is None or response["member"] in MEMBERS)
    case.assertTrue(response["remark"] is None or isinstance(response["remark"], str))
    case.assertTrue(response["audio_base64"] is None or isinstance(response["audio_base64"], str))
    for item in response["items"]:
        case.assertEqual(set(item), {"type", "amount", "tenure_months", "monthly_interest", "monthly_installment", "confidence"})
        case.assertIn(item["type"], voice.TransactionType.__args__)
        case.assertGreater(item["amount"], 0)
        case.assertIn(item["confidence"], {"high", "low"})
        if item["type"] != "internal_loan":
            case.assertIsNone(item["tenure_months"])
            case.assertIsNone(item["monthly_interest"])
            case.assertIsNone(item["monthly_installment"])


class RunnerTests(unittest.TestCase):
    def test_preflight_fails_without_keys_and_never_prints_values(self):
        with patch.dict(os.environ, {"SARVAM_API_KEY": "", "GEMINI_API_KEY": "secret-sentinel"}):
            config = configuration()
            errors, _ = live_preflight(False, None)
            self.assertTrue(any("SARVAM_API_KEY" in e for e in errors))
            self.assertNotIn("secret-sentinel", json.dumps(config))
            self.assertEqual(config["keys"]["GEMINI_API_KEY"], "PRESENT")

    def test_full_live_requires_all_recordings(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {"SARVAM_API_KEY": "test", "GEMINI_API_KEY": "test"}):
            errors, files = live_preflight(True, folder)
            self.assertEqual(len(files), 0)
            self.assertTrue(any("01" in e for e in errors))
            for index in range(1, 11):
                (Path(folder) / f"{index:02d}.wav").write_bytes(WAV)
            errors, files = live_preflight(True, folder)
            self.assertEqual(len(files), 10)
            self.assertFalse(any("recording" in e for e in errors))
            (Path(folder) / "01.webm").write_bytes(b"duplicate")
            errors, _ = live_preflight(True, folder)
            self.assertTrue(any("01" in e for e in errors))

    def test_live_without_prerequisites_exits_nonzero(self):
        with patch.dict(os.environ, {"SARVAM_API_KEY": "", "GEMINI_API_KEY": ""}), patch("sys.stderr", new_callable=io.StringIO):
            self.assertEqual(main(["--live"]), 2)


def configuration():
    dependencies = {}
    for package in ("httpx", "pydantic", "google-genai"):
        try:
            dependencies[package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            dependencies[package] = "MISSING"
    return {"python": platform.python_version(), "required_runtime": "3.11",
            "dependencies": dependencies,
            "keys": {key: "PRESENT" if os.getenv(key, "").strip() else "MISSING"
                     for key in ("SARVAM_API_KEY", "GEMINI_API_KEY")}}


def live_preflight(include_audio, folder):
    config = configuration()
    errors = [f"Set {key} in the local environment." for key, status in config["keys"].items() if status == "MISSING"]
    errors += [f"Install {key}." for key, status in config["dependencies"].items() if status == "MISSING"]
    pydantic_version = config["dependencies"]["pydantic"]
    if pydantic_version != "MISSING" and not pydantic_version.startswith("2."):
        errors.append("Install Pydantic 2.")
    files = []
    if include_audio:
        if not folder:
            errors.append("Full live verification requires --audio-dir with 01–10 recordings; use --list-phrases.")
        else:
            directory = Path(folder)
            for index in range(1, 11):
                matches = [directory / f"{index:02d}{ext}" for ext in (".wav", ".webm", ".ogg", ".mp3", ".m4a")
                           if (directory / f"{index:02d}{ext}").is_file()]
                if len(matches) != 1:
                    errors.append(f"Provide exactly one recording {index:02d} (.wav/.webm/.ogg/.mp3/.m4a).")
                    continue
                path = matches[0]
                try:
                    if path.stat().st_size == 0:
                        raise ValueError("empty")
                    if path.suffix == ".wav":
                        with wave.open(str(path), "rb") as recording:
                            frames = recording.getnframes()
                            if not 0 < frames / recording.getframerate() <= 30:
                                raise ValueError("duration")
                            expected = frames * recording.getsampwidth() * recording.getnchannels()
                            if len(recording.readframes(frames)) != expected:
                                raise ValueError("truncated")
                except (OSError, ValueError, wave.Error, EOFError):
                    errors.append(f"Recording {index:02d} is empty, unreadable, truncated, or exceeds 30 seconds.")
                    continue
                files.append(path)
    return errors, files


class SafeTestResult(unittest.TextTestResult):
    """Report failure identifiers; never print provider exception bodies or keys."""
    def _exc_info_to_string(self, err, test):
        return f"{err[0].__name__}: {test.id()} failed; no provider payloads or credentials are included."


def load_tests(loader, tests, pattern):
    # unittest discovery always stays offline, even if the shell contains real keys.
    return offline_suite(loader)


def offline_suite(loader):
    classes = (KeylessParserTests, PipelineTests, SarvamTransportTests, GeminiSDKTests, RunnerTests)
    return unittest.TestSuite(loader.loadTestsFromTestCase(cls) for cls in classes)


def main(argv=None):
    global LIVE_ENABLED, LIVE_AUDIO_FILES
    parser = argparse.ArgumentParser(description="Koottam Branch 2 verification. Default: offline, no remote calls.")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--live", action="store_true", help="Real STT + Gemini + TTS; requires ten recordings and both keys")
    modes.add_argument("--live-text", action="store_true", help="Real Gemini + TTS only; explicitly excludes STT verification")
    modes.add_argument("--check-config", action="store_true", help="Show dependencies and key presence without secret values")
    modes.add_argument("--list-phrases", action="store_true", help="Print the ten recording prompts")
    parser.add_argument("--audio-dir", default=os.getenv("KOOTTAM_TEST_AUDIO_DIR"))
    parser.add_argument("--report", type=Path, help="Write a JSON result with verification scope")
    args = parser.parse_args(argv)
    if args.check_config:
        print(json.dumps(configuration(), indent=2))
        return 0
    if args.list_phrases:
        print("Record natural Malayalam/Manglish speech, one phrase per file, under 30 seconds each.")
        for index, (phrase, _, _) in enumerate(PHRASES, 1):
            print(f"{index:02d}.wav (or .webm/.ogg/.mp3/.m4a): {phrase}")
        return 0
    scope = "live_audio_text" if args.live else "live_text_only" if args.live_text else "offline"
    report = {"scope": scope, "configuration": configuration(), "stt_verified": False, "remote_providers_verified": False}
    if args.live or args.live_text:
        errors, files = live_preflight(args.live, args.audio_dir)
        if errors:
            for error in errors:
                print(error, file=sys.stderr)
            report.update(status="preflight_failed", errors=errors, tests_run=0)
            if args.report:
                args.report.write_text(json.dumps(report, indent=2) + "\n")
            return 2
        LIVE_ENABLED, LIVE_AUDIO_FILES = True, files
        names = ["test_ten_live_text_phrases", "test_live_defaults_remarks_and_commands"]
        if args.live:
            names.append("test_ten_recorded_phrases")
        suite = unittest.TestSuite(LiveProviderTests(name) for name in names)
    else:
        suite = offline_suite(unittest.defaultTestLoader)
    started = time.monotonic()
    try:
        result = unittest.TextTestRunner(verbosity=2, resultclass=SafeTestResult).run(suite)
    finally:
        LIVE_ENABLED, LIVE_AUDIO_FILES = False, []
    success = result.wasSuccessful() and (not result.skipped if scope != "offline" else True)
    report.update(status="passed" if success else "failed", tests_run=result.testsRun,
                  failures=[t.id() for t, _ in result.failures], errors=[t.id() for t, _ in result.errors],
                  skipped=[t.id() for t, _ in result.skipped], seconds=round(time.monotonic() - started, 3),
                  stt_verified=bool(args.live and success), remote_providers_verified=bool(scope != "offline" and success))
    if args.report:
        args.report.write_text(json.dumps(report, indent=2) + "\n")
    return 0 if success else 1


if __name__ == "__main__":
    raise SystemExit(main())
