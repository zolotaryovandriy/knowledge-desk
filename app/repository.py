"""Document persistence. Updates re-index all chunks within one transaction."""

from __future__ import annotations
from datetime import datetime, timezone
from uuid import uuid4
from .db import Database
from .retrieval import split_text

SAMPLES = [
    ("Returns & refunds", "Customers can return unused products within 30 days of delivery. To request a refund, provide the order reference and the reason for the return. After approval and inspection, refunds are normally processed within 5–7 business days to the original payment method. Final-sale items are not eligible unless they arrived damaged. These are fictional demonstration policies."),
    ("Shipping & delivery", "Standard domestic shipping takes 3–5 business days. Express shipping takes 1–2 business days. Orders placed before 14:00 local time on working days are normally dispatched the same day. Tracking details are emailed once the order leaves the warehouse. These are fictional demonstration policies."),
    ("Account security", "Enable two-factor authentication in the Security section of account settings. Scan the authentication QR code with an authenticator app, then enter the six-digit confirmation code. Store backup codes somewhere secure. If you suspect unauthorized access, change your password and revoke active sessions."),
    ("Customer support", "The support team is available Monday to Friday, 09:00–18:00 UTC. Customers can open a support ticket from the help center. Provide your order reference and a concise description of the issue. The team aims to respond within one business day. These are fictional demonstration service hours."),
]


def timestamp() -> str:
    return datetime.now(timezone.utc).isoformat()


def _insert(session, title: str, content: str) -> dict:
    identifier, now = uuid4().hex, timestamp()
    session.execute("INSERT INTO documents VALUES(?,?,?,?,?)",
                    (identifier, title, content, now, now))
    _index(session, identifier, content)
    return _get(session, identifier)


def _index(session, identifier: str, content: str) -> None:
    for position, chunk in enumerate(split_text(content), 1):
        session.execute("INSERT INTO chunks VALUES(?,?,?)", (identifier, position, chunk))


def _get(session, identifier: str) -> dict | None:
    return session.one("""SELECT d.*, (SELECT COUNT(*) FROM chunks c WHERE c.document_id=d.id)
                          AS chunk_count FROM documents d WHERE d.id=?""", (identifier,))


class DocumentRepository:
    def __init__(self, db: Database):
        self.db = db

    def initialize(self, seed: bool = True) -> None:
        with self.db.transaction(write=True) as session:
            session.execute("""CREATE TABLE IF NOT EXISTS documents (
                id TEXT PRIMARY KEY, title TEXT NOT NULL, content TEXT NOT NULL,
                created_at TEXT NOT NULL, updated_at TEXT NOT NULL)""")
            session.execute("""CREATE TABLE IF NOT EXISTS chunks (
                document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
                position INTEGER NOT NULL, text TEXT NOT NULL,
                PRIMARY KEY (document_id, position))""")
            session.execute("CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
            # A persistent marker prevents deleted demo documents from reappearing.
            marker = session.execute(
                "INSERT INTO metadata VALUES('initialized','1') ON CONFLICT(key) DO NOTHING"
            )
            if marker.rowcount == 1 and seed:
                for title, content in SAMPLES:
                    _insert(session, title, content)

    def list(self) -> list[dict]:
        with self.db.transaction() as session:
            return session.all("""SELECT d.id, d.title, d.created_at, d.updated_at,
                (SELECT COUNT(*) FROM chunks c WHERE c.document_id=d.id) AS chunk_count
                FROM documents d ORDER BY updated_at DESC, id""")

    def get(self, identifier: str) -> dict | None:
        with self.db.transaction() as session:
            return _get(session, identifier)

    def create(self, title: str, content: str) -> dict:
        with self.db.transaction(write=True) as session:
            if session.one("SELECT COUNT(*) AS count FROM documents")["count"] >= 100:
                raise ValueError("This demo supports up to 100 documents")
            return _insert(session, title, content)

    def update(self, identifier: str, title: str, content: str) -> dict | None:
        with self.db.transaction(write=True) as session:
            result = session.execute("UPDATE documents SET title=?,content=?,updated_at=? WHERE id=?",
                                     (title, content, timestamp(), identifier))
            if result.rowcount != 1:
                return None
            session.execute("DELETE FROM chunks WHERE document_id=?", (identifier,))
            _index(session, identifier, content)
            return _get(session, identifier)

    def delete(self, identifier: str) -> bool:
        with self.db.transaction(write=True) as session:
            return session.execute("DELETE FROM documents WHERE id=?", (identifier,)).rowcount == 1

    def chunks(self) -> list[dict]:
        with self.db.transaction() as session:
            return session.all("""SELECT c.document_id,c.position,c.text,d.title
                FROM chunks c JOIN documents d ON d.id=c.document_id""")

    def stats(self) -> dict:
        with self.db.transaction() as session:
            return {
                "documents": session.one("SELECT COUNT(*) AS count FROM documents")["count"],
                "chunks": session.one("SELECT COUNT(*) AS count FROM chunks")["count"],
            }
