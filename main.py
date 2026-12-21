import json
import os
from urllib.error import URLError
from urllib.request import urlopen

from fastapi import FastAPI, HTTPException


OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


@app.get("/health")
def health():
    try:
        with urlopen(f"{OLLAMA_BASE_URL}/api/tags", timeout=5) as response:
            json.load(response)
    except (URLError, TimeoutError, json.JSONDecodeError) as error:
        raise HTTPException(status_code=503, detail="Ollama is unavailable") from error

    return {"status": "ok", "ollama": "ok"}
