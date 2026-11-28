import os, logging
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, Header
from fastapi.middleware.cors import CORSMiddleware
from typing import Optional
from pydantic import BaseModel
from src.api.state import parser, vault_sync
from src.api.ask import REVIEWED_RULES, router as ask_router
from src.api.reviews import router as review_router
from src.api.photos import router as photo_router
from src.api.crew_desk import router as desk_router
from src.api.crew import router as crew_router
from src.learning.rules import answer_for
from src.learning.crew import apply_lesson

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

API_SECRET = os.environ.get("API_SECRET", "")
# Comma-separated list of allowed browser origins (set to the ask-jay-web domain).
# Defaults to * so existing server-to-server consumers (ElevenLabs) are unaffected.
ALLOWED_ORIGINS = [o.strip() for o in os.environ.get("ALLOWED_ORIGINS", "*").split(",") if o.strip()]

@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("AutoTrade Brain API starting...")
    if vault_sync.ensure_ready():
        count = parser.load()
        logger.info(f"Vault loaded — {count} notes")
    vault_sync.start_background_sync()
    yield

app = FastAPI(title="AutoTrade Brain API", version="1.1.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=ALLOWED_ORIGINS, allow_methods=["*"], allow_headers=["*"])
app.include_router(ask_router)
app.include_router(review_router)
app.include_router(photo_router)
app.include_router(crew_router)
app.include_router(desk_router)

class SearchRequest(BaseModel):
    query: str
    max_hops: int = 2
    max_results: int = 12
    agent_id: str = "tom"
    context: str = ""

class SearchResponse(BaseModel):
    query: str
    context: str
    nodes_found: int
    connected_nodes: int
    vault_commit: str

def auth(secret):
    if not API_SECRET: return True
    return secret == API_SECRET

@app.get("/health")
async def health():
    return {"status":"ok","vault_notes":len(parser.nodes),"commit":vault_sync.get_commit_hash()}

@app.post("/search", response_model=SearchResponse)
async def search(req: SearchRequest, x_api_secret: Optional[str] = Header(default=None)):
    if not auth(x_api_secret): raise HTTPException(401, "Invalid secret")
    if not req.query.strip(): raise HTTPException(400, "Query empty")
    correction = answer_for(req.query, REVIEWED_RULES) if req.agent_id == "jay" and not req.context.strip() else None
    if correction:
        action = "Transfer to a technician. " if correction["escalate"] else ""
        return SearchResponse(query=req.query,
            context=action + correction["say_now"] + "\nSources: " + ", ".join(correction["sources"]),
            nodes_found=1, connected_nodes=0, vault_commit=vault_sync.get_commit_hash())
    if not parser.nodes:
        vault_sync.ensure_ready()
        parser.load()
    lesson = apply_lesson(parser.vault_path, req.agent_id, req.query) if not req.context.strip() else ""
    if lesson:
        return SearchResponse(query=req.query, context=lesson, nodes_found=1,
                              connected_nodes=0, vault_commit=vault_sync.get_commit_hash())
    if not parser.nodes: raise HTTPException(503, "Vault not loaded")
    ctx = parser.search(req.query, req.max_hops, req.max_results, req.agent_id)
    return SearchResponse(
        query=req.query,
        context=ctx.to_prompt_context(),
        nodes_found=len(ctx.primary_nodes),
        connected_nodes=len(ctx.connected_nodes),
        vault_commit=vault_sync.get_commit_hash()
    )

@app.get("/node/{name:path}")
async def get_node(name: str, x_api_secret: Optional[str] = Header(default=None)):
    if not auth(x_api_secret): raise HTTPException(401, "Invalid secret")
    node = parser.get_node(name)
    if not node: raise HTTPException(404, f"Note '{name}' not found")
    return {"name":node.name,"title":node.title,"content":node.content,"tags":node.tags,"links":node.links,"backlinks":node.backlinks}

@app.get("/stats")
async def stats(x_api_secret: Optional[str] = Header(default=None)):
    if not auth(x_api_secret): raise HTTPException(401, "Invalid secret")
    s = parser.stats()
    return {"total_notes":s["total_notes"],"total_links":s["total_links"],"commit":vault_sync.get_commit_hash()}

@app.post("/reload")
async def reload_vault():
    vault_sync.ensure_ready()
    count = parser.load()
    return {"status":"reloaded","notes":count,"commit":vault_sync.get_commit_hash()}
