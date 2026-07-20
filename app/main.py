"""Small web front end for watching the loop work on a single narrative.

Exists so a reviewer can paste a narrative, press a button, and see each round
of extraction and repair with the violations that drove it. Everything it shows
comes from the same code path the CLI and the benchmark use.
"""

from __future__ import annotations

import json
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from ontoloop.config import settings
from ontoloop.llm import OllamaError, health
from ontoloop.loop import run_case

app = FastAPI(title="ontoloop", version="0.1.0")

TEMPLATE = (Path(__file__).parent / "index.html").read_text()

SAMPLE = (
    "A 68-year-old woman was started on Zestril (Lisinopril) 15.3 mg oral on 30 March 2026. "
    "Past medical history includes hypertension and hyperlipidaemia. On day 10 of therapy the "
    "patient developed hepatotoxicity, of moderate intensity. The patient is improving at the "
    "time of reporting. The case was reported on 04/05/2026."
)


class RunRequest(BaseModel):
    narrative: str
    case_number: int = 1
    extract_model: str | None = None
    repair_model: str | None = None


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    return TEMPLATE.replace("{{SAMPLE}}", json.dumps(SAMPLE))


@app.get("/api/health")
def api_health() -> dict:
    try:
        models = health()
    except OllamaError as exc:
        return {"ok": False, "detail": str(exc), "models": []}
    return {
        "ok": True,
        "models": models,
        "extract_model": settings.extract_model,
        "repair_model": settings.repair_model,
    }


@app.post("/api/run")
def api_run(request: RunRequest) -> dict:
    result = run_case(
        request.narrative,
        request.case_number,
        extract_model=request.extract_model,
        repair_model=request.repair_model,
    )
    payload = result.summary()
    payload["record"] = (
        result.best_case.model_dump(exclude_none=False) if result.best_case else None
    )
    return payload
