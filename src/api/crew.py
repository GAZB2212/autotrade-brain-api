"""Accept a corroborated outcome from a crew agent or staff review tool."""
import os
from secrets import compare_digest
from typing import Annotated, Literal

import requests
from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field, StringConstraints

from src.learning.crew import AGENTS

router = APIRouter()
Line = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1,
                                       max_length=2000, pattern=r"^[^\r\n]+$")]


class Outcome(BaseModel):
    case_ref: Line
    trigger: Line
    observation: Line
    evidence: Line
    lesson: Line
    near_miss: Line


def require_agent(agent, authorization):
    if agent not in AGENTS:
        raise HTTPException(404, "Unknown crew member")
    secret = os.getenv("CREW_OUTCOME_TOKEN_" + agent.upper().replace("-", "_"))
    if not secret:
        raise HTTPException(503, "Agent outcome integration is not configured")
    if not compare_digest(authorization.encode(), f"Bearer {secret}".encode()):
        raise HTTPException(401, "Invalid agent token")


def send_for_review(workflow, agent, inputs):
    workflow_token = os.getenv("CREW_VAULT_WORKFLOW_TOKEN")
    if not workflow_token:
        raise HTTPException(503, "Workflow dispatch not configured")
    repo = os.getenv("CREW_VAULT_REPO", "GAZB2212/autotrade-brain")
    try:
        r = requests.post(f"https://api.github.com/repos/{repo}/actions/workflows/{workflow}/dispatches",
                          headers={"Authorization": f"Bearer {workflow_token}"},
                          json={"ref": "main", "inputs": {"agent": agent, **inputs}},
                          timeout=10)
        r.raise_for_status()
    except requests.RequestException:
        raise HTTPException(502, "Could not confirm dispatch of outcome review")


@router.post("/crew/{agent}/outcomes", status_code=202)
def outcome(agent: str, item: Outcome, authorization: str = Header(default="")):
    require_agent(agent, authorization)
    if " ".join(item.trigger.casefold().split()) == " ".join(item.near_miss.casefold().split()):
        raise HTTPException(422, "Supply a distinct negative example")
    send_for_review("crew-lesson.yml", agent, item.model_dump())
    return {"agent": agent, "case_ref": item.case_ref, "status": "queued_for_review"}


class OwnerQuestion(BaseModel):
    case_ref: Annotated[Line, Field(max_length=180, pattern=r"^[A-Za-z0-9][A-Za-z0-9._:/-]*$")]
    scope: Annotated[Line, Field(max_length=160)]
    question: Annotated[Line, Field(max_length=500)]


@router.post("/crew/{agent}/owner-questions", status_code=202)
def owner_question(agent: str, item: OwnerQuestion, authorization: str = Header(default="")):
    require_agent(agent, authorization)
    if item.scope.casefold() in {"all", "*"}:
        raise HTTPException(422, "Supply the specific business or process scope")
    send_for_review("crew-question.yml", agent, item.model_dump())
    return {"status": "queued_for_gaffer", "agent": agent, "case_ref": item.case_ref}


class Capability(BaseModel):
    kind: Literal["tool", "skill"]
    name: Annotated[Line, Field(max_length=120)]
    case_ref: Annotated[Line, Field(max_length=180)]
    gap: Line
    example: Line
    acceptance: Line
    access: Line
    reuse: str = Field(default="", max_length=600)
    cost: str = Field(default="", max_length=600)


@router.post("/crew/{agent}/capability-requests", status_code=202)
def capability(agent: str, item: Capability, authorization: str = Header(default="")):
    require_agent(agent, authorization)
    send_for_review("crew-capability.yml", agent, item.model_dump())
    return {"status": "queued_for_gaffer", "agent": agent, "case_ref": item.case_ref}


PLAYBOOKS = {
    "gaffer": "Check the receiving team and final case owner before proposing a handoff rule.",
    "ava": "Confirm the caller's intent, reuse details already given, and ask one routing question.",
    "jay": "Confirm model and variant, retrieve a source, escalate uncertain or safety-critical faults.",
    "tom": "Confirm part variant and fitment, then verify the live catalogue and stock before quoting.",
    "ray": "Check the engineer's close-out and why any return visit was necessary.",
    "frank": "Verify dimensions, carrier limits and the actual acceptance or delivery outcome.",
    "nell": "Compare predicted demand with fulfilled units, receipts and stockouts before recommending a reorder.",
    "carl": "Qualify the enquiry and check the agreed next step against the CRM outcome and margin.",
    "max": "Answer the buyer's question first, retain known facts, and ask management about missing commercial policy.",
    "ask-autotrade": "Verify the staff member's access and answer against an authorised current record.",
    "mtvc-admin": "Check the current admin screen and role permissions before guiding a staff member.",
}


@router.get("/crew/{agent}/capabilities")
def catalogue(agent: str, authorization: str = Header(default="")):
    require_agent(agent, authorization)
    base = f"/crew/{agent}"
    return {"agent": agent, "skill": PLAYBOOKS[agent], "tools": [
        {"method": "POST", "path": base + "/outcomes", "purpose": "Submit a proposed lesson with outcome evidence"},
        {"method": "POST", "path": base + "/owner-questions", "purpose": "Ask Gareth for a missing fact or decision through Gaffer"},
        {"method": "POST", "path": base + "/capability-requests", "purpose": "Request a missing tool or skill for Gareth to review"},
    ]}
