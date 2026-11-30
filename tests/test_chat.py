from unittest import TestCase
from unittest.mock import Mock

from copilot.conversation import standalone_question
from copilot.web import Chat


class BrowserChatTests(TestCase):
    def test_amount_follow_up_keeps_fee_topic(self):
        model = Mock()
        first = "What is the processing fee for a personal loan of INR 75,000?"
        self.assertEqual(standalone_question("And for ₹100,001?", [first], model),
                         "What is the processing fee for a personal loan of INR 100,001?")
        model.rewrite.assert_not_called()

    def test_other_follow_ups_use_recent_questions(self):
        model = Mock()
        model.rewrite.return_value = "What KYC evidence is needed for a minor applicant?"
        current = "And for a minor?"
        history = ["Earlier question"] * 4 + ["What KYC evidence is needed?"]
        self.assertEqual(standalone_question(current, history, model), model.rewrite.return_value)
        model.rewrite.assert_called_once_with(current, history[-4:])

    def test_browser_rejects_invalid_history(self):
        chat = Chat([], Mock(), Mock(), Mock())
        with self.assertRaisesRegex(ValueError, "Invalid conversation history"):
            chat.ask({"question": "And for a minor?", "history": "not a list"})
