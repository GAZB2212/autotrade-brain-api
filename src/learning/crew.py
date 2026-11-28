"""Read approved lessons from an agent's own vault folder, on exact scoped queries."""
import json
import logging
from pathlib import Path

VAULT_AGENTS = ("gaffer", "ava", "jay", "tom", "ray", "frank", "nell", "carl")

NATIVE_AGENTS = ("max", "ask-autotrade", "mtvc-admin")
AGENTS = VAULT_AGENTS + NATIVE_AGENTS


def folder(agent):
    if agent == "max":
        return "03-MTVC/MAX"
    return ("02-GEG/" if agent in ("jay", "tom") else "01-AGENTS-SHARED/") + agent.upper()


def apply_lesson(root, agent, query):
    if agent not in VAULT_AGENTS:
        return ""
    key = " ".join(query.casefold().split())
    matches = []
    for path in (Path(root) / folder(agent) / "Reviewed-Lessons").glob("*.json"):
        try:
            data = json.loads(path.read_text())
            def normal(field):
                return " ".join(data[field].casefold().split())
            if data["agent"] == agent and normal("trigger") == key and normal("near_miss") != key:
                matches.append(f"Reviewed {agent} guidance: {data['lesson']}\nSource: {data['evidence']}")
        except (KeyError, AttributeError, TypeError, ValueError, OSError):
            logging.getLogger(__name__).warning("Invalid lesson file: %s", path.name)
    return matches[0] if len(matches) == 1 else ""
