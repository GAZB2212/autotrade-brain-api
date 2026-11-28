"""Versioned technician corrections shared by Ask Jay and the voice lookup."""
import json
from pathlib import Path

RULE_DIR = Path(__file__).with_name("corrections")


def normalise(text):
    # Preserve part-number punctuation and leading zeroes.
    return " ".join(text.casefold().split())


def load_rules(directory=RULE_DIR):
    rules = {}
    for path in sorted(directory.glob("*.json")):
        rule = json.loads(path.read_text(encoding="utf-8"))
        for question in rule["questions"]:
            key = normalise(question)
            if key in rules:
                raise ValueError(f"Overlapping correction at {path.name}")
            rules[key] = rule
    return rules


def answer_for(question, rules):
    rule = rules.get(normalise(question))
    if rule is None:
        return None
    return {
        "say_now": rule["answer"],
        "details": [],
        "if_pushed": None,
        "sources": [rule["source"], "technician-review/" + rule["case_id"]],
        "confidence": "high",
        "escalate": rule["escalate"],
    }
