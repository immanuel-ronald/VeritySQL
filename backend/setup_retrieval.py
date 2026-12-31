"""One-time download. API and evaluation use local files only."""
import os
from pathlib import Path

import httpx
import tiktoken

TOOLS = Path(__file__).resolve().parents[1] / ".tools"
REVISION = "bf8b056651a2c21b8d2565580b8569da283cab23"
MODEL = TOOLS / ("potion-" + REVISION)
TOKEN_CACHE = TOOLS / "tiktoken"


if __name__ == "__main__":
    MODEL.mkdir(parents=True, exist_ok=True)
    with httpx.Client(follow_redirects=True, timeout=90) as client:
        for name in ("config.json", "tokenizer.json", "model.safetensors"):
            dest = MODEL / name
            if not dest.exists():
                data = client.get(f"https://huggingface.co/minishlab/potion-base-8M/resolve/{REVISION}/{name}")
                data.raise_for_status()
                tmp = dest.with_suffix(".tmp")
                tmp.write_bytes(data.content)
                tmp.replace(dest)
    os.environ["TIKTOKEN_CACHE_DIR"] = str(TOKEN_CACHE)
    tiktoken.get_encoding("o200k_base")
    print("Retrieval assets ready")
