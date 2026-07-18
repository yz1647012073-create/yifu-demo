import json
import io
import unittest
from unittest.mock import patch
from pathlib import Path

from pydantic import ValidationError

from app import (
    AnalysisResult,
    IntentLevel,
    IntentType,
    analyze_mock,
    load_conversations,
    load_local_env,
    read_pasted_conversation,
)


ROOT = Path(__file__).resolve().parents[1]


class DemoTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.conversations = load_conversations(ROOT / "data" / "chats.json")

    def test_all_five_conversations_validate(self) -> None:
        self.assertEqual(len(self.conversations), 5)
        for conversation in self.conversations:
            self.assertIsInstance(analyze_mock(conversation), AnalysisResult)

    def test_after_sales_is_not_treated_as_purchase_intent(self) -> None:
        result = analyze_mock(self.conversations[3])
        self.assertEqual(result.intent_type, IntentType.AFTER_SALES)
        self.assertEqual(result.intent_level, IntentLevel.NOT_APPLICABLE)

    def test_json_input_is_utf8(self) -> None:
        raw = json.loads((ROOT / "data" / "chats.json").read_text(encoding="utf-8"))
        self.assertEqual(raw[0]["customer"], "林")

    def test_customer_facing_script_is_rejected(self) -> None:
        unsafe = analyze_mock(self.conversations[2]).model_dump()
        unsafe["follow_up_suggestion"] = "发消息说：“这件衣服很适合您。”"
        with self.assertRaises(ValidationError):
            AnalysisResult.model_validate(unsafe)

    def test_unverified_business_claim_is_rejected(self) -> None:
        unsafe = analyze_mock(self.conversations[4]).model_dump()
        unsafe["follow_up_suggestion"] = "直接告诉顾客已经留好货。"
        unsafe["must_verify"] = []
        with self.assertRaises(ValidationError):
            AnalysisResult.model_validate(unsafe)

    def test_paste_mode_reads_until_end(self) -> None:
        terminal_input = "林\n小美\n林 10:32 在吗\n林 10:33 我要一件S的\nEND\n"
        with patch("sys.stdin", io.StringIO(terminal_input)), patch(
            "sys.stdout", io.StringIO()
        ):
            conversation = read_pasted_conversation()
        self.assertEqual(conversation["customer"], "林")
        self.assertEqual(conversation["advisor"], "小美")
        self.assertIn("我要一件S的", conversation["chat"])

    def test_local_env_does_not_override_existing_value(self) -> None:
        env_file = ROOT / "tests" / "sample.env"
        with patch.object(Path, "exists", return_value=True), patch.object(
            Path, "read_text", return_value="DEMO_SETTING=file-value\n"
        ), patch.dict("os.environ", {"DEMO_SETTING": "system-value"}, clear=False):
            load_local_env(env_file)
            self.assertEqual(__import__("os").environ["DEMO_SETTING"], "system-value")


if __name__ == "__main__":
    unittest.main()
