"""Build a reviewable correction and permanent replay case from staff input."""
import json
import os
import re
import sys
from pathlib import Path
from uuid import UUID

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.learning.rules import RULE_DIR, load_rules, normalise


def build(case_id, model, questions, answer, source, escalate, near_miss, directory=RULE_DIR):
    case_id = str(UUID(case_id))
    model, source, answer, near_miss = [s.strip() for s in (model, source, answer, near_miss)]
    questions = list(dict.fromkeys(q.strip() for q in questions.splitlines() if q.strip()))
    if not all((model, source, questions, answer, near_miss)):
        raise ValueError("A model, source, question, correction and negative example are required")
    if escalate not in ("true", "false"):
        raise ValueError("Escalation must be true or false")
    model_pattern = r"(?<!\w)" + re.escape(normalise(model)) + r"(?!\w)"
    for question in questions:
        if not re.search(model_pattern, normalise(question)):
            raise ValueError("Every replay question must identify the applicable machine model")
    if normalise(near_miss) in {normalise(q) for q in questions}:
        raise ValueError("Negative example matches a correction question")
    rule = dict(case_id=case_id, model=model, questions=questions, answer=answer,
                source=source, escalate=escalate == "true", near_miss=near_miss)
    existing = load_rules(directory)
    for q in questions:
        other = existing.get(normalise(q))
        if other and other["case_id"] != case_id:
            raise ValueError("Question already belongs to another correction")
    directory.mkdir(parents=True, exist_ok=True)
    (directory / (case_id + ".json")).write_text(json.dumps(rule, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    build(**json.loads(os.environ["REVIEW_INPUTS"]))
