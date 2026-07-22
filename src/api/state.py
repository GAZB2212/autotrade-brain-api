"""Shared singletons for the API — vault sync + parser, importable by any router."""
import os
from src.graph.parser import ObsidianVaultParser
from src.graph.vault_sync import VaultSync

GITHUB_REPO_URL = os.environ.get("GITHUB_REPO_URL", "https://github.com/GAZB2212/autotrade-brain.git")
VAULT_LOCAL_PATH = os.environ.get("VAULT_LOCAL_PATH", "/tmp/autotrade-brain")

vault_sync = VaultSync(GITHUB_REPO_URL, VAULT_LOCAL_PATH)
parser = ObsidianVaultParser(VAULT_LOCAL_PATH)
