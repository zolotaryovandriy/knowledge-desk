"""Knowledge Desk: persistent retrieval API and browser workspace."""

from contextlib import asynccontextmanager
from hmac import compare_digest
import os
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
import httpx
from pydantic import BaseModel, ConfigDict, Field

from .db import Database
from .llm import generate_answer
from .repository import DocumentRepository
from .retrieval import search


class DocumentInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    title: str = Field(min_length=2, max_length=120)
    content: str = Field(min_length=5, max_length=50000)


class Question(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    question: str = Field(min_length=2, max_length=500)
    top_k: int = Field(default=4, ge=1, le=6)
    generate: bool = False


STATIC = Path(__file__).with_name("static")


def create_app(database_path: str | None = None, database_url: str | None = None,
               api_key: str | None = None, admin_token: str | None = None,
               seed: bool | None = None) -> FastAPI:
    database = Database(database_path or os.getenv("DATABASE_PATH", "data/knowledge.sqlite"),
                        database_url if database_url is not None else os.getenv("DATABASE_URL"))
    repository = DocumentRepository(database)
    key = os.getenv("OPENAI_API_KEY", "") if api_key is None else api_key
    model = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
    token = os.getenv("ADMIN_TOKEN", "") if admin_token is None else admin_token
    if seed is None:
        seed = os.getenv("SEED_DEMO", "1") == "1"

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        repository.initialize(seed=seed)
        yield

    app = FastAPI(title="Knowledge Desk", version="1.0.0", lifespan=lifespan)
    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    def authorize(value: str | None):
        if token and not compare_digest((value or "").encode("utf-8"), token.encode("utf-8")):
            raise HTTPException(401, "A valid admin token is required")

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(STATIC / "index.html")

    @app.get("/health")
    def health():
        repository.stats()
        return {"status": "ok"}

    @app.get("/api/stats")
    def stats():
        return {**repository.stats(), "generation_enabled": bool(key),
                "write_auth_enabled": bool(token), "retrieval": "BM25"}

    @app.get("/api/documents")
    def documents():
        return repository.list()

    @app.get("/api/documents/{identifier}")
    def document(identifier: str):
        value = repository.get(identifier)
        if value is None:
            raise HTTPException(404, "Document not found")
        return value

    @app.post("/api/documents", status_code=201)
    def create_document(body: DocumentInput, x_admin_token: str | None = Header(default=None)):
        authorize(x_admin_token)
        try:
            return repository.create(body.title, body.content)
        except ValueError as e:
            raise HTTPException(409, str(e)) from e

    @app.put("/api/documents/{identifier}")
    def update_document(identifier: str, body: DocumentInput,
                        x_admin_token: str | None = Header(default=None)):
        authorize(x_admin_token)
        value = repository.update(identifier, body.title, body.content)
        if value is None:
            raise HTTPException(404, "Document not found")
        return value

    @app.delete("/api/documents/{identifier}", status_code=204)
    def delete_document(identifier: str, x_admin_token: str | None = Header(default=None)):
        authorize(x_admin_token)
        if not repository.delete(identifier):
            raise HTTPException(404, "Document not found")
        return Response(status_code=204)

    @app.post("/api/ask")
    def ask(body: Question):
        results = search(repository.chunks(), body.question, body.top_k)
        sources = [{**result, "citation": f"S{i}"} for i, result in enumerate(results, 1)]
        if not sources:
            return {"answer": "No matching sources were found. Add a relevant document or try different keywords.",
                    "sources": [], "mode": "retrieval-only", "warning": None}
        answer = f'[{sources[0]["citation"]}] {sources[0]["text"]}'
        mode, warning = "retrieval-only", None
        if body.generate:
            if not key:
                mode, warning = "retrieval-fallback", "OpenAI API key is not configured."
            else:
                try:
                    answer = generate_answer(body.question, sources, key, model)
                    mode = "openai"
                except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
                    # Keep credentials and raw provider errors out of the response.
                    mode, warning = "retrieval-fallback", "Generation unavailable; showing retrieved evidence."
        return {"answer": answer, "sources": sources, "mode": mode, "warning": warning}

    return app


app = create_app()
