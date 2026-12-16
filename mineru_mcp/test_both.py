import os
import subprocess
import sys
import time
import urllib.request
from settings import ROOT, URL, mineru_env

if __name__ == "__main__":
    os.environ["NO_PROXY"] = "127.0.0.1,localhost"
    py = sys.executable
    with (ROOT / "api-test.log").open("wb") as log:
        server = subprocess.Popen([py, "start_api.py"], cwd=ROOT, stdout=log,
                                  stderr=subprocess.STDOUT, env=mineru_env())
        try:
            for i in range(90):
                if server.poll() is not None:
                    raise RuntimeError("API could not start, check api-test.log")
                try:
                    with urllib.request.urlopen(URL + "/v1/health", timeout=2):
                        break
                except OSError:
                    time.sleep(1)
            else:
                raise TimeoutError("API startup")
            for backend in ["http", "cli"]:
                subprocess.run([py, "tests/smoke.py", backend], cwd=ROOT, check=True)
        finally:
            if server.poll() is None:
                subprocess.run(["taskkill.exe", "/PID", str(server.pid), "/T", "/F"])
