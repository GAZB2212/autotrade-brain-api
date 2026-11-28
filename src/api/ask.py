"""ASK JAY — operator answer endpoints.

POST /ask            question in, read-aloud script out. Logs every query to Supabase.
PATCH /ask/{id}/flag operator flags a wrong/missing answer.
GET  /gaps           everything escalated, flagged, or low-confidence — the "Ask Jay" list.
"""
import json
import logging
import os
import uuid
from typing import Optional

import anthropic
import requests
from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel

from src.api.state import parser, vault_sync
from src.learning.crew import apply_lesson
from src.learning.rules import answer_for, load_rules

REVIEWED_RULES = load_rules()

logger = logging.getLogger(__name__)
router = APIRouter()

ASK_JAY_API_TOKEN = os.environ.get("ASK_JAY_API_TOKEN", "")
SUPABASE_URL = os.environ.get("SUPABASE_URL", "").rstrip("/")
SUPABASE_SERVICE_ROLE_KEY = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "")
ANTHROPIC_MODEL = os.environ.get("ANTHROPIC_MODEL", "claude-opus-4-8")

ESCALATION_SCRIPT = (
    "That's one I want to double-check with our technician so I give you the "
    "right answer — can I take your number and I'll call you back within the hour?"
)

OPERATOR_SYSTEM_PROMPT = """You are Jay, the technical knowledge base for the garage. You are answering
on behalf of a phone operator who has NO technical knowledge. They will read
your answer out loud to a customer, word for word, on a live call.

Rules:
- Use ONLY the reference notes provided in this request. Never guess or
  invent prices, timescales, part numbers, fitments, or availability.
- If the notes do not answer the question, set "escalate": true and use the
  escalation script as say_now. Do not attempt a partial guess.
- say_now: 1–3 short sentences of natural spoken English. No jargon unless
  the customer's question used it. It must stand alone — assume the operator
  reads it and nothing else.
- details: only facts the operator might need in the next 30 seconds —
  price, how long it takes, what the customer needs to bring or do,
  booking requirements. Maximum 5 items.
- if_pushed: one sentence answering the most likely follow-up question or
  objection. Set to null if there isn't an obvious one.
- Never mention notes, databases, files, AI, or uncertainty in the spoken
  text. Uncertainty is expressed only through the confidence field and
  escalate flag.
- Escalation script (use exactly): "That's one I want to double-check with
  our technician so I give you the right answer — can I take your number
  and I'll call you back within the hour?"
- Historical call patterns describe what other customers reported. A staged note,
  suspected cause or unresolved case cannot establish a diagnosis. If no verified
  source applies to the specific model, escalate. Escalate safety-critical lift
  and electrical faults to a technician.
- Prices: quote exactly as written in the notes, including any VAT wording.
  If the notes give a range, give the range and add that the exact price is
  confirmed on inspection.
- British English. Friendly, confident, plain.

Output ONLY valid JSON matching the agreed schema. No preamble, no markdown."""

ANSWER_SCHEMA = {
    "type": "object",
    "properties": {
        "say_now": {"type": "string"},
        "details": {"type": "array", "items": {"type": "string"}},
        "if_pushed": {"type": ["string", "null"]},
        "sources": {"type": "array", "items": {"type": "string"}},
        "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
        "escalate": {"type": "boolean"},
    },
    "required": ["say_now", "details", "if_pushed", "sources", "confidence", "escalate"],
    "additionalProperties": False,
}

_client: Optional[anthropic.Anthropic] = None


def _get_client() -> anthropic.Anthropic:
    global _client
    if _client is None:
        _client = anthropic.Anthropic()
    return _client


class AskRequest(BaseModel):
    question: str
    operator: Optional[str] = None


class FlagRequest(BaseModel):
    note: Optional[str] = None


def _require_bearer(authorization: Optional[str]):
    if not ASK_JAY_API_TOKEN:
        raise HTTPException(503, "ASK_JAY_API_TOKEN not configured")
    if authorization != f"Bearer {ASK_JAY_API_TOKEN}":
        raise HTTPException(401, "Invalid or missing bearer token")


def _escalation_response(sources: list[str]) -> dict:
    return {
        "say_now": ESCALATION_SCRIPT,
        "details": [],
        "if_pushed": None,
        "sources": sources,
        "confidence": "low",
        "escalate": True,
    }


def _retrieve(question: str) -> tuple[str, list[str]]:
    """Return (prompt context, source filenames) from the existing vault search."""
    if not parser.nodes:
        vault_sync.ensure_ready()
        parser.load()
    lesson = apply_lesson(parser.vault_path, "jay", question)
    if lesson:
        return lesson, [lesson.rsplit("Source: ", 1)[-1]]
    ctx = parser.search(question, max_hops=2, max_results=8, agent_id="jay")
    filenames = [n.path.relative_to(parser.vault_path).as_posix() for n in ctx.primary_nodes]
    if not ctx.primary_nodes:
        return "", []
    return ctx.to_prompt_context(), filenames


def _validate(data: dict) -> dict:
    if not isinstance(data, dict):
        raise ValueError("not an object")
    for key in ANSWER_SCHEMA["required"]:
        if key not in data:
            raise ValueError(f"missing key: {key}")
    if data["confidence"] not in ("high", "medium", "low"):
        raise ValueError("bad confidence value")
    if not isinstance(data["say_now"], str) or not data["say_now"].strip():
        raise ValueError("empty say_now")
    data["details"] = [str(d) for d in (data.get("details") or [])][:5]
    data["sources"] = [str(s) for s in (data.get("sources") or [])]
    data["escalate"] = bool(data["escalate"])
    return data


def _call_model(context: str, question: str) -> dict:
    response = _get_client().messages.create(
        model=ANTHROPIC_MODEL,
        max_tokens=1024,
        system=OPERATOR_SYSTEM_PROMPT,
        output_config={"format": {"type": "json_schema", "schema": ANSWER_SCHEMA}},
        messages=[
            {
                "role": "user",
                "content": (
                    f"REFERENCE NOTES:\n{context}\n\n"
                    f"CUSTOMER QUESTION: {question}"
                ),
            }
        ],
        timeout=25.0,
    )
    if response.stop_reason == "refusal":
        raise ValueError("model refused")
    text = next(b.text for b in response.content if b.type == "text")
    return _validate(json.loads(text))


def _supabase_headers() -> dict:
    return {
        "apikey": SUPABASE_SERVICE_ROLE_KEY,
        "Authorization": f"Bearer {SUPABASE_SERVICE_ROLE_KEY}",
        "Content-Type": "application/json",
    }


def _log_query(row: dict):
    if not SUPABASE_URL or not SUPABASE_SERVICE_ROLE_KEY:
        logger.warning("Supabase not configured — query not logged")
        return
    try:
        r = requests.post(
            f"{SUPABASE_URL}/rest/v1/operator_queries",
            headers={**_supabase_headers(), "Prefer": "return=minimal"},
            json=row,
            timeout=5,
        )
        if r.status_code >= 300:
            logger.error(f"Supabase log failed: {r.status_code} {r.text[:200]}")
    except Exception as e:
        logger.error(f"Supabase log failed: {e}")


@router.post("/ask")
async def ask(req: AskRequest, authorization: Optional[str] = Header(default=None)):
    _require_bearer(authorization)
    question = req.question.strip()
    if not question:
        raise HTTPException(400, "Question empty")

    answer = answer_for(question, REVIEWED_RULES)
    if answer is None:
        context, retrieved_sources = _retrieve(question)

        if not context:
            answer = _escalation_response([])
        else:
            answer = None
            for attempt in range(2):
                try:
                    answer = _call_model(context, question)
                    break
                except Exception as e:
                    logger.warning(f"/ask model attempt {attempt + 1} failed: {e}")
            if answer is None:
                answer = _escalation_response(retrieved_sources)
            elif not answer["sources"]:
                answer["sources"] = retrieved_sources

    row_id = str(uuid.uuid4())
    answer_with_id = {"id": row_id, **answer}
    _log_query(
        {
            "id": row_id,
            "operator": req.operator,
            "question": question,
            "answer": answer_with_id,
            "confidence": answer["confidence"],
            "escalate": answer["escalate"],
            "sources": answer["sources"],
        }
    )
    return answer_with_id


@router.patch("/ask/{query_id}/flag")
async def flag(query_id: str, req: FlagRequest, authorization: Optional[str] = Header(default=None)):
    _require_bearer(authorization)
    try:
        uuid.UUID(query_id)
    except ValueError:
        raise HTTPException(400, "Invalid id")
    if not SUPABASE_URL or not SUPABASE_SERVICE_ROLE_KEY:
        raise HTTPException(503, "Supabase not configured")
    r = requests.patch(
        f"{SUPABASE_URL}/rest/v1/operator_queries?id=eq.{query_id}",
        headers={**_supabase_headers(), "Prefer": "return=representation"},
        json={"flagged": True, "flag_note": req.note},
        timeout=5,
    )
    if r.status_code >= 300:
        logger.error(f"Flag failed: {r.status_code} {r.text[:200]}")
        raise HTTPException(502, "Failed to flag query")
    if not r.json():
        raise HTTPException(404, "Query not found")
    return {"status": "flagged", "id": query_id}


@router.get("/gaps")
async def gaps(authorization: Optional[str] = Header(default=None)):
    _require_bearer(authorization)
    if not SUPABASE_URL or not SUPABASE_SERVICE_ROLE_KEY:
        raise HTTPException(503, "Supabase not configured")
    r = requests.get(
        f"{SUPABASE_URL}/rest/v1/operator_queries",
        headers=_supabase_headers(),
        params={
            "or": "(escalate.eq.true,flagged.eq.true,confidence.eq.low)",
            "order": "created_at.desc",
            "limit": "200",
        },
        timeout=8,
    )
    if r.status_code >= 300:
        logger.error(f"Gaps fetch failed: {r.status_code} {r.text[:200]}")
        raise HTTPException(502, "Failed to fetch gaps")
    return {"gaps": r.json()}
