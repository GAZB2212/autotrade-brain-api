import os, logging
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, Header
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from src.graph.parser import ObsidianVaultParser
from src.graph.vault_sync import VaultSync

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

GITHUB_REPO_URL = os.environ.get("GITHUB_REPO_URL", "https://github.com/GAZB2212/autotrade-brain.git")
VAULT_LOCAL_PATH = os.environ.get("VAULT_LOCAL_PATH", "/tmp/autotrade-brain")
API_SECRET = os.environ.get("API_SECRET", "")

vault_sync = VaultSync(GITHUB_REPO_URL, VAULT_LOCAL_PATH)
parser = ObsidianVaultParser(VAULT_LOCAL_PATH)

@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("AutoTrade Brain API starting...")
    if vault_sync.ensure_ready():
        count = parser.load()
        logger.info(f"Vault loaded — {count} notes")
    vault_sync.start_background_sync()
    yield

app = FastAPI(title="AutoTrade Brain API", version="1.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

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
async def search(req: SearchRequest, x_api_secret: str | None = Header(default=None)):
    if not auth(x_api_secret): raise HTTPException(401, "Invalid secret")
    if not req.query.strip(): raise HTTPException(400, "Query empty")
    if not parser.nodes:
        vault_sync.ensure_ready()
        parser.load()
    if not parser.nodes: raise HTTPException(503, "Vault not loaded")
    ctx = parser.search(req.query, req.max_hops, req.max_results, req.agent_id)
    return SearchResponse(
        query=req.query,
        context=ctx.to_prompt_context(),
        nodes_found=len(ctx.primary_nodes),
        connected_nodes=len(ctx.connected_nodes),
        vault_commit=vault_sync.get_commit_hash()
    )

@app.get("/node/{name}")
async def get_node(name: str, x_api_secret: str | None = Header(default=None)):
    if not auth(x_api_secret): raise HTTPException(401, "Invalid secret")
    node = parser.get_node(name)
    if not node: raise HTTPException(404, f"Note '{name}' not found")
    return {"name":node.name,"title":node.title,"content":node.content,"tags":node.tags,"links":node.links,"backlinks":node.backlinks}

@app.get("/stats")
async def stats(x_api_secret: str | None = Header(default=None)):
    if not auth(x_api_secret): raise HTTPException(401, "Invalid secret")
    s = parser.stats()
    return {"total_notes":s["total_notes"],"total_links":s["total_links"],"commit":vault_sync.get_commit_hash()}

@app.post("/reload")
async def reload_vault():
    vault_sync.ensure_ready()
    count = parser.load()
    return {"status":"reloaded","notes":count,"commit":vault_sync.get_commit_hash()}
