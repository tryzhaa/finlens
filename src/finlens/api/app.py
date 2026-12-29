"""The HTTP API: upload an invoice, ask a question, work the queue, read the audit log.

Every route but /health needs a login. Each request opens its own database connections."""
import os
import secrets
import tempfile
import time
import urllib.error
from collections import defaultdict, deque
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Annotated

import psycopg
import pymupdf
from fastapi import Depends, FastAPI, File, HTTPException, UploadFile
from fastapi.responses import JSONResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from psycopg import sql
from psycopg.rows import dict_row
from pydantic import BaseModel, Field

from finlens.agent.invoice import process
from finlens.ask.answer import Context, ask
from finlens.observe import CapReached
from finlens.sql.run import connect_readonly, grant
from finlens.store.db import init
from finlens.store.ledger import decide_review, pending_reviews

MAX_BYTES, MAX_PAGES = 5_000_000, 20


@dataclass
class Settings:
    database_url: str
    users: dict[str, str]  # name -> password
    vendors: dict  # the vendor master by name
    llm: object
    embedder: object
    schema: str = "public"
    requests_per_minute: int = 30
    sql_log: Path | None = None
    ocr: object = None  # reads scans; without it they are queued unread


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=500)


class Decision(BaseModel):
    approve: bool


def create_app(settings: Settings) -> FastAPI:
    if not settings.users or not all(settings.users.values()):
        raise ValueError("set at least one user with a password")

    def connect():
        conn = psycopg.connect(settings.database_url, autocommit=True)
        conn.execute(sql.SQL("SET search_path TO {}, public").format(sql.Identifier(settings.schema)))
        return conn

    with psycopg.connect(settings.database_url) as conn:
        conn.execute(sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(sql.Identifier(settings.schema)))
        conn.execute(sql.SQL("SET search_path TO {}, public").format(sql.Identifier(settings.schema)))
        init(conn)
        grant(conn, settings.schema)

    app = FastAPI(title="FinLens")
    basic = HTTPBasic()
    recent: dict[str, deque] = defaultdict(deque)

    def user(given: Annotated[HTTPBasicCredentials, Depends(basic)]) -> str:
        # Counted before the password is checked, so guessing is limited too.
        now, calls = time.monotonic(), recent[given.username]
        while calls and now - calls[0] > 60:
            calls.popleft()
        if len(calls) >= settings.requests_per_minute:
            raise HTTPException(429, "too many requests, wait a minute")
        calls.append(now)
        expected = settings.users.get(given.username, "")
        if not (secrets.compare_digest(given.password.encode(), expected.encode()) and expected):
            raise HTTPException(401, "wrong name or password", {"WWW-Authenticate": "Basic"})
        return given.username

    Login = Annotated[str, Depends(user)]

    @app.exception_handler(CapReached)
    def capped(_, problem):
        return JSONResponse({"detail": str(problem)}, 429)

    @app.exception_handler(urllib.error.URLError)
    def unreachable(_, problem):
        return JSONResponse({"detail": "the model is not reachable"}, 503)

    @app.get("/health")
    def health():
        return {"ok": True}

    @app.post("/documents")
    def upload(file: Annotated[UploadFile, File()], name: Login):
        body = file.file.read(MAX_BYTES + 1)
        if len(body) > MAX_BYTES:
            raise HTTPException(413, "the file is over 5 MB")
        if not body.startswith(b"%PDF-"):
            raise HTTPException(415, "only PDF files")
        filename = Path(file.filename or "upload.pdf").name[-100:]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "upload.pdf"
            path.write_bytes(body)
            try:
                with pymupdf.open(path) as pdf:
                    pages = pdf.page_count
            except pymupdf.FileDataError:
                raise HTTPException(415, "the PDF cannot be opened") from None
            if not 0 < pages <= MAX_PAGES:
                raise HTTPException(415, f"a PDF of 1 to {MAX_PAGES} pages")
            with connect() as conn, conn.transaction():
                # One arrival at a time, or two copies sent together would both look new.
                conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (settings.schema,))
                outcome = process(conn, path, settings.llm, settings.vendors, embedder=settings.embedder,
                                  filename=filename, ocr=settings.ocr)
        return asdict(outcome)

    @app.post("/ask")
    def question(body: Question, name: Login):
        with connect() as admin, connect_readonly(settings.database_url, settings.schema) as readonly:
            context = Context(admin, readonly, settings.llm, settings.embedder, list(settings.vendors),
                              settings.sql_log, user=name)
            answer = ask(body.question, context)
        return {"value": answer.value, "sources": [asdict(s) for s in answer.sources],
                "route": answer.route, "query": answer.query}

    @app.get("/reviews")
    def reviews(name: Login):
        with connect() as conn:
            return pending_reviews(conn)

    @app.post("/reviews/{review_id}")
    def decide(review_id: int, body: Decision, name: Login):
        with connect() as conn:
            try:
                decide_review(conn, review_id, body.approve, name)
            except ValueError as problem:
                raise HTTPException(409, str(problem)) from None
        return {"ok": True}

    @app.get("/audit")
    def audit_log(name: Login, limit: int = 100):
        with connect() as conn, conn.cursor(row_factory=dict_row) as cursor:
            return cursor.execute("SELECT id, at, actor, event, file_hash, detail FROM audit_log "
                                  "ORDER BY id DESC LIMIT %s", (max(1, min(limit, 500)),)).fetchall()

    return app


def settings_from_env() -> Settings:
    """FINLENS_USERS is "name:password,name:password". FINLENS_LLM is "ollama" (default) or "hosted"."""
    import json

    from finlens.extract.hosted import HostedLLM
    from finlens.extract.llm import OllamaLLM
    from finlens.index.embed import OllamaEmbedder
    from finlens.ingest.ocr import RapidOCREngine
    from finlens.observe import TracedLLM, langfuse_sink

    users = dict(pair.split(":", 1) for pair in os.environ.get("FINLENS_USERS", "").split(",") if ":" in pair)
    ollama = os.environ.get("OLLAMA_URL", "http://localhost:11434")
    inner = HostedLLM() if os.environ.get("FINLENS_LLM") == "hosted" else OllamaLLM(url=ollama)
    data = Path(os.environ.get("FINLENS_DATA", "data"))
    state = Path(os.environ.get("FINLENS_STATE", "var"))
    state.mkdir(parents=True, exist_ok=True)
    llm = TracedLLM(inner, state / "trace.jsonl", float(os.environ.get("FINLENS_DAILY_CAP_USD", "1")),
                    langfuse_sink())
    vendors = {v["name"]: v for v in json.loads((data / "vendors.json").read_text())}
    return Settings(os.environ["DATABASE_URL"], users, vendors, llm, OllamaEmbedder(url=ollama),
                    sql_log=state / "sql.log", ocr=RapidOCREngine())


def app() -> FastAPI:
    """uv run uvicorn --factory finlens.api.app:app"""
    return create_app(settings_from_env())
