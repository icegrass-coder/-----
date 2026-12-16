import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent
INPUT = ROOT / "input"
OUTPUT = ROOT / "output"
SCRIPTS = Path.home() / "MinerU" / ".venv" / "Scripts"
KIT = SCRIPTS / "mineru-kit.exe"
PORT = 8000
URL = f"http://127.0.0.1:{PORT}"
TIMEOUT = 1800


def mineru_env():
    env = dict(os.environ, PYTHONUTF8="1", MINERU_MODEL_SOURCE="modelscope",
               MINERU_TELEMETRY_DISABLED="1", VIRTUAL_ENV=str(SCRIPTS.parent),
               PATH=str(SCRIPTS) + os.pathsep + os.environ["PATH"])
    for key in ("PYTHONPATH", "PYTHONHOME", "MINERU_API_KEY", "MINERU_API_URL"):
        env.pop(key, None)
    return env