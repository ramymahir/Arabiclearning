"""FastAPI application. Implements the public part of api/openapi.yaml (x-implemented: true).
Auth, like/save, admin routes are specified in the contract and land in the next tickets."""
from __future__ import annotations

import os

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from starlette.exceptions import HTTPException as StarletteHTTPException

from .db import engine
from .problems import http_exc, problem, validation_exc
from .routers import public

app = FastAPI(title="Sudan News Agent API", version="1.0.0", docs_url="/docs", openapi_url="/openapi.json")
app.add_exception_handler(StarletteHTTPException, http_exc)  # type: ignore[arg-type]
app.add_exception_handler(RequestValidationError, validation_exc)  # type: ignore[arg-type]
app.add_middleware(CORSMiddleware, allow_origins=os.environ.get("CORS_ORIGINS", "*").split(","),
                   allow_methods=["GET"], allow_headers=["*"])
app.include_router(public.router)


@app.get("/healthz")
def healthz() -> dict:
    return {"status": "ok"}


@app.get("/readyz", response_model=None)
def readyz():  # type: ignore[no-untyped-def]
    try:
        with engine().connect() as c:
            c.execute(text("SELECT 1"))
        return {"status": "ready"}
    except Exception:
        return problem(503, "Database unavailable")
