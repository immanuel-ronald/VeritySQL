"""Pin and run the optional Windows x64 llama.cpp provider for local evaluation."""
import hashlib
import os
import secrets
import subprocess
import time
import zipfile
from pathlib import Path

import httpx

TOOLS = Path(__file__).resolve().parents[1] / ".tools"
NAME = "Qwen2.5-Coder-1.5B-Instruct-Q4_K_M"
WEIGHTS = TOOLS / "qwen.gguf"
SERVER = TOOLS / "llama" / "llama-server.exe"
KEY = TOOLS / "inference.key"
MODEL_SHA = "cc324af070c2ecbfd324a30884d2f951a7ff756aba85cb811a6ec436933bb046"
SERVER_SHA = "6ac73346eb5f5f1b561ea5e15e33f1db6199ea00d85c093d8ba399024a752c40"


if os.getenv("VERITY_SIZE") == "3B":
    NAME = "Qwen2.5-Coder-3B-Instruct-Q4_K_M"
    WEIGHTS = TOOLS / "qwen3b.gguf"
    MODEL_SHA = "724fb256bec1ff062b2f65e4569e871ad2e95ab2a3989723d1769c54294730b7"


def check(path, expected):
    with path.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != expected:
            raise ValueError(f"Checksum mismatch for {path.name}")


def download(url, path, sha):
    if path.exists():
        check(path, sha)
        return
    temp = path.with_suffix(".part")
    with httpx.stream("GET", url, follow_redirects=True, timeout=120) as response:
        response.raise_for_status()
        with temp.open("wb") as f:
            for chunk in response.iter_bytes(1024*1024):
                f.write(chunk)
    check(temp, sha)
    temp.replace(path)


def install():
    TOOLS.mkdir(exist_ok=True)
    archive = TOOLS / "llama-b13895.zip"
    download("https://github.com/ggml-org/llama.cpp/releases/download/b13895/"
             "llama-b13895-bin-win-vulkan-x64.zip", archive, SERVER_SHA)
    with zipfile.ZipFile(archive) as z:
        z.extractall(SERVER.parent)
    if os.getenv("VERITY_SIZE") == "3B":
        return download("https://huggingface.co/Qwen/Qwen2.5-Coder-3B-Instruct-GGUF/resolve/"
                        "f74adce6aa16316c625447af059dbebe4983757c/qwen2.5-coder-3b-instruct-q4_k_m.gguf",
                        WEIGHTS, MODEL_SHA)
    download("https://huggingface.co/Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF/resolve/"
             "f86cb2c1fa58255f8052cc32aeede1b7482d4361/qwen2.5-coder-1.5b-instruct-q4_k_m.gguf",
             WEIGHTS, MODEL_SHA)


def launch():
    check(WEIGHTS, MODEL_SHA)
    KEY.write_text(secrets.token_hex(32), encoding="ascii")
    with (TOOLS / "inference.log").open("w") as log:
        return subprocess.Popen([
            SERVER, "-m", WEIGHTS, "-a", NAME, "--host", "127.0.0.1", "--port", "8091",
            "--no-webui", "--api-key-file", KEY, "-c", "16384", "-np", "4",
            "--device", os.environ.get("VERITY_DEVICE", "Vulkan1"), "-ngl", "99",
            "--no-cache-prompt", "--cache-ram", "0"
        ], stdout=log, stderr=log)


def wait_ready(process):
    with httpx.Client(trust_env=False, timeout=2) as client:
        for _ in range(120):
            if process.poll() is not None:
                break
            try:
                if client.get("http://127.0.0.1:8091/health", headers=headers()).is_success:
                    return
            except httpx.HTTPError:
                pass
            time.sleep(1)
    raise RuntimeError("Local inference startup failed. Inspect .tools/inference.log")


def headers():
    if KEY.is_file():
        return {"Authorization": "Bearer " + KEY.read_text(encoding="ascii").strip()}
    return {}


if __name__ == "__main__":
    install()
