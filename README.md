# Knowledge Desk

A working portfolio demonstration of document retrieval and optional retrieval-augmented answer generation. It includes a FastAPI backend, persistent document storage, a deterministic BM25 search engine, and a browser workspace for managing the knowledge base.

The included policies are fictional sample data, not commercial-client work.

## Features

- Create, read, update and delete documents; import plain-text and Markdown files from the browser.
- Automatically split documents into overlapping, 100-word passages and re-index after edits.
- Rank relevant passages with BM25, return original text, source IDs and relevance scores.
- Answer locally using the strongest retrieved passage, or optionally request an OpenAI-generated response using the retrieved evidence.
- Reject generated responses with missing or unknown citation IDs; fall back to local retrieval when generation is unavailable.
- Persist documents in SQLite by default; optional PostgreSQL configuration and Compose setup.
- Optional admin token protects document writes, while a public read/search interface is intended for a local demonstration.
- Interactive OpenAPI documentation and automated tests for retrieval, persistence, validation and provider error handling.

## Quick start

Requirements: Python 3.12 (3.10+ should work), a shell, and access to install Python dependencies.

```bash
python -m venv .venv
# Linux / macOS
source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

- Workspace: http://127.0.0.1:8000/
- Swagger UI: http://127.0.0.1:8000/docs
- Health: http://127.0.0.1:8000/health

The first launch creates a local database and populates four fictional sample documents.
Create a document with the browser form, search its contents, edit it, and search again to observe re-indexing.

### Optional OpenAI generation

Local retrieval is the default and does not require an API key. To enable generation, set environment variables before starting Uvicorn:

```bash
export OPENAI_API_KEY="your-key"
export OPENAI_MODEL="gpt-4o-mini"
```

On Windows PowerShell:

```powershell
$env:OPENAI_API_KEY = "your-key"
$env:OPENAI_MODEL = "gpt-4o-mini"
```

Never place a real API key in source control. The UI offers an explicit generation checkbox when a key is configured. Selecting it sends the question and retrieved passages to the OpenAI API; this may incur charges. Do not submit data without permission to share it with the provider.

## Configuration

| Environment variable | Default | Purpose |
| --- | --- | --- |
| `DATABASE_PATH` | `data/knowledge.sqlite` | Local SQLite file |
| `DATABASE_URL` | Empty | PostgreSQL connection string; overrides SQLite |
| `OPENAI_API_KEY` | Empty | Optional generation |
| `OPENAI_MODEL` | `gpt-4o-mini` | Generation model |
| `ADMIN_TOKEN` | Empty | Require X-Admin-Token for document mutations |
| `SEED_DEMO` | `1` | Seed sample policies on first initialization |

The local Python process reads environment variables; it does not automatically load a .env file. Export them or use an appropriate shell configuration. An example environment file is included for Compose.

### Docker / PostgreSQL

For a local, persistent PostgreSQL instance and app container:

```bash
cp .env.example .env
docker compose up --build
```

Open http://127.0.0.1:8000/. The PostgreSQL database is not published to the host.
The included Compose sample is for development, not production. Change the demo database password for any non-local usage.

Alternatively, install PostgreSQL dependencies with `pip install -r requirements-postgres.txt` and set `DATABASE_URL` before starting the server.

## API

JSON request body examples:

```bash
curl -X POST http://127.0.0.1:8000/api/documents \
  -H 'Content-Type: application/json' \
  -d '{"title":"Warehouse guide","content":"Shipments are dispatched on weekdays."}'

curl -X POST http://127.0.0.1:8000/api/ask \
  -H 'Content-Type: application/json' \
  -d '{"question":"When are shipments dispatched?","top_k":4,"generate":false}'
```

Add the `X-Admin-Token` header to mutations when configured.

| Method | Path | Description |
| --- | --- | --- |
| GET | /health | Database-backed health check |
| GET | /api/stats | Document and passage counts; generation availability |
| GET | /api/documents | List document metadata |
| GET | /api/documents/{id} | Read a document |
| POST | /api/documents | Create and index a document |
| PUT | /api/documents/{id} | Replace content and re-index atomically |
| DELETE | /api/documents/{id} | Delete document and passages |
| POST | /api/ask | Search and optionally generate an answer |

The answer response includes `answer`, `mode`, `sources` and `warning`. Each source includes its citation identifier, document ID, title, passage position, text and BM25 score. A local answer is an extract of the highest-ranked matching passage rather than a generated summary.

## Design

```text
Browser (HTML/CSS/JS) ── JSON ── FastAPI
                                    │
                         Document repository
                           │               │
                    SQLite / PostgreSQL   Chunking
                                           │
                                      BM25 ranking
                                           │
               Local source extract ◄─────┴─────► Optional OpenAI
```

```text
app/
  main.py         HTTP routes, settings, authorization
  db.py           Transactional database adapter
  repository.py   Document persistence, indexing, initial samples
  retrieval.py    Chunking, tokenization and BM25 ranking
  llm.py          Optional bounded-context generation
  static/         Browser workspace
tests/            API and retrieval test suite
.github/          CI test workflow
```

## Verification

```bash
python -m unittest discover -v
node --check app/static/common.js
node --check app/static/app.js
```

20 backend and retrieval tests pass against a temporary SQLite database. The tests include mocked OpenAI HTTP requests, citation validation, error fallback, and generation opt-in behavior. The actual OpenAI service is not exercised by the tests and a live API key is not required. JavaScript syntax has been checked; end-to-end browser testing is not included. The PostgreSQL and Docker configurations are included but were not exercised in the current test environment.

## Scope and limitations

This is a runnable portfolio demo, not production infrastructure. The retriever uses lexical BM25 and does not implement embeddings, semantic vector search, large-scale indexing or a reranker; matching vocabulary matters. Document size is limited to 50,000 characters, with a 100-document demo limit. PDF/DOCX parsing is not included. Generation is optional, requires a real API key, and can still be factually incorrect even with valid citations. Prompt instructions and citation checks reduce some risks, but do not provide a robust guarantee against prompt injection or hallucinations.

Document reads and search are intentionally available without authentication in this local demo. For a public or multi-tenant deployment, add proper authentication, authorization, rate limiting, CSRF protections where applicable, quotas, TLS, monitoring, database migrations and backups, and content/privacy review. Bind to localhost unless you have implemented and verified appropriate security controls.
