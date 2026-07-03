import os, subprocess, logging, time
from pathlib import Path
from threading import Thread, Lock
logger = logging.getLogger(__name__)

class VaultSync:
    SYNC_INTERVAL_SECONDS = int(os.environ.get("VAULT_SYNC_INTERVAL", "300"))
    def __init__(self, repo_url, local_path):
        self.repo_url = repo_url
        self.local_path = Path(local_path)
        self._lock = Lock()
        self._last_sync = 0.0
    @property
    def vault_path(self): return str(self.local_path)
    def ensure_ready(self):
        with self._lock:
            if not self.local_path.exists(): return self._clone()
            elif time.time() - self._last_sync > self.SYNC_INTERVAL_SECONDS: return self._pull()
            return True
    def start_background_sync(self):
        def _loop():
            while True:
                time.sleep(self.SYNC_INTERVAL_SECONDS)
                try: self.ensure_ready()
                except Exception as e: logger.error(f"Sync failed: {e}")
        Thread(target=_loop, daemon=True).start()
    def _clone(self):
        r = subprocess.run(["git","clone","--depth=1",self.repo_url,str(self.local_path)],capture_output=True,text=True,timeout=60)
        if r.returncode==0: self._last_sync=time.time(); return True
        logger.error(f"Clone failed: {r.stderr}"); return False
    def _pull(self):
        r = subprocess.run(["git","-C",str(self.local_path),"pull","--ff-only"],capture_output=True,text=True,timeout=30)
        self._last_sync=time.time(); return True
    def get_commit_hash(self):
        r = subprocess.run(["git","-C",str(self.local_path),"rev-parse","--short","HEAD"],capture_output=True,text=True,timeout=5)
        return r.stdout.strip() if r.returncode==0 else "unknown"
