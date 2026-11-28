"""Turn a reviewed /gaps item into a replayable correction or code repair."""
import os
from secrets import compare_digest
from typing import Literal
from uuid import UUID

import requests
from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field

from src.api.ask import SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY, _supabase_headers

router = APIRouter()


class Correction(BaseModel):
    kind: Literal["knowledge"]
    model: str = Field(min_length=1, max_length=160)
    question: str = Field(min_length=1, max_length=1000)
    answer: str = Field(min_length=1, max_length=2000)
    source: str = Field(min_length=1, max_length=400)
    near_miss: str = Field(min_length=1, max_length=1000)
    escalate: bool = True


class Repair(BaseModel):
    kind: Literal["software"]
    finding: str = Field(min_length=10, max_length=3000)


@router.post("/ask/{case_id}/review", status_code=202)
def review(case_id: UUID, req: Correction | Repair, authorization: str = Header(default="")):
    token = os.environ.get("JAY_REVIEW_TOKEN")
    dispatch = os.environ.get("JAY_WORKFLOW_TOKEN")
    if not all((token, dispatch, SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY)):
        raise HTTPException(503, "Reviewer integration is not configured")
    if not compare_digest(authorization.encode(), f"Bearer {token}".encode()):
        raise HTTPException(401, "Reviewer credentials required")
    try:
        record = requests.get(f"{SUPABASE_URL}/rest/v1/operator_queries",
                              headers=_supabase_headers(),
                              params={"id": f"eq.{case_id}", "select": "id"}, timeout=5)
        record.raise_for_status()
        if not record.json():
            raise HTTPException(404, "Original query not found")
        if isinstance(req, Repair):
            workflow = "jay-repair.yml"
            inputs = {"finding": req.finding}
        else:
            workflow = "jay-review.yml"
            inputs = {"case_id": str(case_id), "model": req.model, "questions": req.question,
                      "answer": req.answer, "source": req.source, "near_miss": req.near_miss,
                      "escalate": str(req.escalate).lower()}
        repo = os.getenv("JAY_REVIEW_REPO", "GAZB2212/autotrade-brain-api")
        result = requests.post(f"https://api.github.com/repos/{repo}/actions/workflows/{workflow}/dispatches",
                               headers={"Authorization": f"Bearer {dispatch}"},
                               json={"ref": "main", "inputs": inputs}, timeout=10)
        result.raise_for_status()
    except requests.RequestException:
        raise HTTPException(502, "Could not verify the case or confirm workflow dispatch")
    return {"case_id": str(case_id), "workflow": workflow, "status": "queued"}
