import tempfile
import unittest
from pathlib import Path

from scripts.build_correction import build
from src.learning.rules import answer_for, load_rules

CASE = "c61dc65a-4283-4c50-9b45-3f19e08a56fc"


class CorrectionTests(unittest.TestCase):
    def test_publication_and_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            question = "Example M-1 displays E08"
            other = "Example M-1 displays E80"
            build(CASE, "M-1", question, "Refer to the technician.", "Test manual",
                  "true", other, folder)
            rules = load_rules(folder)
            self.assertTrue(answer_for(question.upper(), rules)["escalate"])
            self.assertIsNone(answer_for(other, rules))
            self.assertIsNone(answer_for("Example M-10 displays E08", rules))
            with self.assertRaises(ValueError):
                build(CASE, "M-1", "M-10 displays E08", "A", "B", "false", other, folder)
            with self.assertRaises(ValueError):
                build("a61dc65a-4283-4c50-9b45-3f19e08a56fc", "M-1", question,
                      "Different advice", "B", "false", other, folder)

    def test_all_published_replays(self):
        rules = load_rules()
        for rule in rules.values():
            for question in rule["questions"]:
                with self.subTest(question=question):
                    result = answer_for(question, rules)
                    self.assertEqual(result["say_now"], rule["answer"])
                    self.assertEqual(result["escalate"], rule["escalate"])
                    self.assertIn(rule["source"], result["sources"])
            other = answer_for(rule["near_miss"], rules)
            self.assertTrue(other is None or rule["case_id"] not in other["sources"][-1])
