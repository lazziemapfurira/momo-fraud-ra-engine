"""FastAPI scoring service.

Phase 0: health check only.
Phase 4: add POST /score returning score, decision and top reasons, using the
model registered in MLflow and the rules engine.

Run:  uvicorn momo_fraud.api.main:app --reload
"""

from fastapi import FastAPI

from momo_fraud import __version__

app = FastAPI(title="MoMo Fraud & RA Engine", version=__version__)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "version": __version__}
