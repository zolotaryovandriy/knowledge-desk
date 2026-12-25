import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
import httpx

from app.main import create_app

PAYLOAD = {"title": "Refund handbook", "content": "Approved refunds take 5 business days."}


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = str(Path(self.tmp.name) / "db.sqlite")
        self.app = create_app(self.path, database_url="", api_key="", admin_token="", seed=False)
        self.client = TestClient(self.app)
        self.client.__enter__()

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.tmp.cleanup()

    def create(self, title="Refund handbook", content="Approved refunds take 5 business days."):
        response = self.client.post("/api/documents", json={"title": title, "content": content})
        self.assertEqual(response.status_code, 201)
        return response.json()

    def ask(self, question, **kwargs):
        response = self.client.post("/api/ask", json={"question": question, **kwargs})
        self.assertEqual(response.status_code, 200)
        return response.json()

    def test_endpoints_and_frontend(self):
        self.assertEqual(self.client.get("/health").json(), {"status": "ok"})
        self.assertEqual(self.client.get("/").status_code, 200)
        self.assertIn("Knowledge Desk", self.client.get("/").text)
        self.assertEqual(self.client.get("/static/app.js").status_code, 200)
        self.assertEqual(self.client.get("/api/stats").json()["documents"], 0)

    def test_create_list_and_get(self):
        doc = self.create()
        self.assertEqual(doc["chunk_count"], 1)
        self.assertEqual(self.client.get("/api/documents").json()[0]["id"], doc["id"])
        self.assertEqual(self.client.get("/api/documents/" + doc["id"]).json()["content"], PAYLOAD["content"])
        self.assertEqual(self.client.get("/api/stats").json()["chunks"], 1)

    def test_retrieval_with_source(self):
        doc = self.create()
        self.create("Shipping", "A parcel arrives tomorrow.")
        result = self.ask("How do refunds work?")
        self.assertEqual(result["mode"], "retrieval-only")
        self.assertIn("5 business days", result["answer"])
        self.assertEqual(result["sources"][0]["document_id"], doc["id"])
        self.assertEqual(result["sources"][0]["citation"], "S1")

    def test_empty_query_result(self):
        self.create()
        response = self.ask("quantum chemistry")
        self.assertEqual(response["sources"], [])
        self.assertIn("No matching", response["answer"])

    def test_update_reindexes_and_delete_cascades(self):
        doc = self.create()
        url = "/api/documents/" + doc["id"]
        update = self.client.put(url, json={"title": "Exchange guide", "content": "Exchange clothing within 2 days."})
        self.assertEqual(update.status_code, 200)
        self.assertEqual(update.json()["id"], doc["id"])
        self.assertEqual(self.ask("refund")["sources"], [])
        self.assertIn("2 days", self.ask("exchange")["answer"])
        self.assertEqual(self.client.delete(url).status_code, 204)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.get("/api/stats").json()["chunks"], 0)

    def test_validation_and_missing_document(self):
        self.assertEqual(self.client.post("/api/documents", json={"title": " ", "content": "x"}).status_code, 422)
        self.assertEqual(self.client.post("/api/documents", json={"title": "OK", "content": "a" * 50001}).status_code, 422)
        self.assertEqual(self.client.post("/api/ask", json={"question": "?", "top_k": 20}).status_code, 422)
        self.assertEqual(self.client.put("/api/documents/unknown", json=PAYLOAD).status_code, 404)
        self.assertEqual(self.client.delete("/api/documents/unknown").status_code, 404)

    def test_persistence_across_restart(self):
        doc = self.create()
        with TestClient(create_app(self.path, database_url="", api_key="", admin_token="", seed=False)) as restarted:
            self.assertEqual(restarted.get("/api/documents/" + doc["id"]).json()["title"], doc["title"])

    def test_optional_admin_token(self):
        other = str(Path(self.tmp.name) / "secure.sqlite")
        with TestClient(create_app(other, database_url="", api_key="", admin_token="test-secret", seed=False)) as secured:
            self.assertEqual(secured.post("/api/documents", json=PAYLOAD).status_code, 401)
            headers = {"X-Admin-Token": "test-secret"}
            doc = secured.post("/api/documents", json=PAYLOAD, headers=headers).json()
            url = "/api/documents/" + doc["id"]
            self.assertEqual(secured.delete(url).status_code, 401)
            self.assertEqual(secured.delete(url, headers=headers).status_code, 204)

    def test_no_key_fallback(self):
        self.create()
        response = self.ask("refund", generate=True)
        self.assertEqual(response["mode"], "retrieval-fallback")
        self.assertIn("not configured", response["warning"])


class ProviderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = str(Path(self.tmp.name) / "demo.sqlite")
        self.client = TestClient(create_app(self.path, database_url="", api_key="fake-key", admin_token="", seed=True))
        self.client.__enter__()

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.tmp.cleanup()

    def ask(self, generate=True):
        return self.client.post("/api/ask", json={"question": "refund", "generate": generate}).json()

    @patch("app.llm.httpx.post")
    def test_opt_in_required(self, post):
        self.assertEqual(self.ask(generate=False)["mode"], "retrieval-only")
        post.assert_not_called()

    @patch("app.llm.httpx.post")
    def test_valid_generation_and_context(self, post):
        post.return_value = httpx.Response(200, request=httpx.Request("POST", "https://api.openai.com"),
            json={"choices": [{"message": {"content": "Refunds take 5–7 business days. [S1]"}}]})
        result = self.ask()
        self.assertEqual(result["mode"], "openai")
        self.assertIn("[S1]", result["answer"])
        args = post.call_args.kwargs
        context = json.loads(args["json"]["messages"][1]["content"])
        self.assertEqual(context["question"], "refund")
        self.assertEqual(context["sources"][0]["id"], "S1")
        self.assertEqual(args["headers"]["Authorization"], "Bearer fake-key")

    @patch("app.llm.httpx.post", side_effect=httpx.ConnectError("Secret diagnostic"))
    def test_provider_failure_uses_safe_fallback(self, _):
        result = self.ask()
        self.assertEqual(result["mode"], "retrieval-fallback")
        self.assertNotIn("Secret diagnostic", str(result))
        self.assertTrue(result["sources"])

    @patch("app.llm.httpx.post")
    def test_invented_citation_rejected(self, post):
        post.return_value = httpx.Response(200, request=httpx.Request("POST", "https://api.openai.com"),
            json={"choices": [{"message": {"content": "Unsupported claim. [S999]"}}]})
        self.assertEqual(self.ask()["mode"], "retrieval-fallback")

    @patch("app.llm.httpx.post")
    def test_no_evidence_never_calls_provider(self, post):
        result = self.client.post("/api/ask", json={"question": "volcano", "generate": True}).json()
        self.assertEqual(result["sources"], [])
        post.assert_not_called()

    def test_deleted_sample_documents_are_not_reseeded(self):
        docs = self.client.get("/api/documents").json()
        self.assertEqual(len(docs), 4)
        for doc in docs:
            self.client.delete("/api/documents/" + doc["id"])
        with TestClient(create_app(self.path, database_url="", api_key="", admin_token="", seed=True)) as restarted:
            self.assertEqual(restarted.get("/api/documents").json(), [])
