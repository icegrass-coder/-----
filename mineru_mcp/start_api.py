"""仅启动本地 MinerU HTTP 后端。按 Ctrl+C 关闭。"""
import subprocess
from settings import KIT, PORT, ROOT, mineru_env

if __name__ == "__main__":
    raise SystemExit(subprocess.call(
        [KIT, "api-server", "--host", "127.0.0.1", "--port", str(PORT),
         "--tier", "advanced", "--concurrency", "1", "--upload-dir", ROOT / ".uploads",
         "--retention-seconds", "3600"], cwd=ROOT, env=mineru_env()))