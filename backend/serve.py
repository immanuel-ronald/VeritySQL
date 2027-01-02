"""Start the built dashboard with the dedicated local synthetic fixture."""
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import urlopen

from store import ROOT, LOCAL, DATA, BIN, start, run

WEB = ROOT / "frontend"
STOP = LOCAL / "stop-dashboard"


def available(port):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", port))


def serve():
    if not (WEB / ".next/BUILD_ID").exists():
        raise SystemExit("Build frontend first with npm run build -- --webpack")
    if not (DATA / "PG_VERSION").exists():
        raise SystemExit("Initialize the local fixture first with backend/store.py init")
    for port in (3000, 8000):
        available(port)
    STOP.unlink(missing_ok=True)
    started = subprocess.run([str(BIN / "pg_ctl"), "-D", DATA, "status"],
                             stdout=subprocess.DEVNULL).returncode != 0
    processes = []
    if started:
        available(55489)
        start()
    try:
        env = {**os.environ, "VERITY_STORE": "local"}
        if "--qwen" in sys.argv:
            import local_model
            available(8091)
            processes.append(local_model.launch())
            local_model.wait_ready(processes[-1])
            env.update(VERITY_PROVIDER="llamacpp", VERITY_MODEL=local_model.NAME)
        processes.append(subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", "8000"],
            cwd=Path(__file__).parent, env=env))
        for _ in range(60):
            if processes[-1].poll() is not None:
                raise SystemExit("API stopped")
            try:
                with urlopen("http://127.0.0.1:8000/health", timeout=1):
                    break
            except OSError:
                time.sleep(0.5)
        else:
            raise SystemExit("API startup timed out")
        processes.append(subprocess.Popen(
            ["node", "node_modules/next/dist/bin/next", "start", "-H", "127.0.0.1", "-p", "3000"], cwd=WEB))
        while not STOP.exists():
            if any(p.poll() is not None for p in processes):
                raise SystemExit("Dashboard service exited")
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        for process in reversed(processes):
            if process.poll() is None:
                process.terminate()
            process.wait()
        if started:
            run("pg_ctl", "-D", DATA, "-m", "fast", "-w", "stop")
        STOP.unlink(missing_ok=True)


if __name__ == "__main__":
    if sys.argv[1:] == ["stop"]:
        STOP.touch()
    else:
        serve()
