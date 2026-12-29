import json
import os

import psycopg
import pymupdf
import pytest
from fastapi.testclient import TestClient
from tests.test_pipeline import FIELDS, MASTER, TEXT, Fixed, pdf

from finlens.api.app import Settings, create_app, parse_users
from finlens.observe import CapReached

URL = os.environ.get("TEST_DATABASE_URL")
needs_db = pytest.mark.skipif(not URL, reason="needs TEST_DATABASE_URL")
AUTH = ("asha", "a-long-password")
OTHER = ("ravi", "another-password")


class Embedder:
    model = "fake"

    def embed(self, texts):
        return [[1.0] * 768 for _ in texts]


class Model(Fixed):
    """Extraction, routing and SQL, chosen by the schema asked for."""

    def complete(self, system, user, schema):
        properties = schema["properties"]
        reply = super().complete(system, user, schema)
        if "route" in properties:
            return type(reply)(json.dumps({"route": "sql"}), 1, 1, 0.0)
        if "sql" in properties:
            query = "SELECT total AS answer, ARRAY[document_id] AS document_ids FROM invoices"
            return type(reply)(json.dumps({"sql": query, "field": "total"}), 1, 1, 0.0)
        return reply


@pytest.fixture
def app(tmp_path):
    def make(llm=None, per_minute=100):
        return TestClient(create_app(Settings(
            database_url=URL, schema="api_test", users=dict([AUTH, OTHER]), vendors=MASTER, llm=llm or Model(),
            embedder=Embedder(), requests_per_minute=per_minute, sql_log=tmp_path / "sql.log")))

    yield make
    with psycopg.connect(URL, autocommit=True) as conn:
        conn.execute("DROP SCHEMA IF EXISTS api_test CASCADE")


def upload(client, path, auth=AUTH):
    return client.post("/documents", files={"file": (path.name, path.read_bytes(), "application/pdf")},
                       auth=auth)


@needs_db
def test_everything_but_health_needs_a_login(app, tmp_path):
    client = app()
    assert client.get("/health").status_code == 200
    for response in (client.get("/reviews"), client.get("/audit"), client.post("/ask", json={"question": "x"}),
                     upload(client, pdf(tmp_path / "a.pdf", TEXT), auth=("asha", "wrong"))):
        assert response.status_code == 401


@needs_db
def test_upload_ask_queue_decide_and_audit(app, tmp_path):
    client, path = app(), pdf(tmp_path / "a.pdf", TEXT)
    assert upload(client, path).json()["decision"] == "approved"
    answer = client.post("/ask", json={"question": "What is the total on invoice A-1?"}, auth=AUTH).json()
    assert answer["value"] == FIELDS["total"] and answer["sources"] == [{"file": "a.pdf", "page": 1}]
    assert answer["query"].startswith("SELECT total")
    assert upload(client, path).json()["reasons"] == ["duplicate"]
    (review,) = client.get("/reviews", auth=AUTH).json()
    assert client.post(f"/reviews/{review['id']}", json={"approve": False}, auth=AUTH).status_code == 409
    assert client.post(f"/reviews/{review['id']}", json={"approve": False}, auth=OTHER).status_code == 200
    assert client.post(f"/reviews/{review['id']}", json={"approve": True}, auth=OTHER).status_code == 409
    events = [(e["event"], e["actor"]) for e in client.get("/audit", auth=AUTH).json()]
    assert ("review_rejected", "ravi") in events and ("question", "asha") in events


@needs_db
def test_only_a_small_pdf_is_accepted(app):
    client = app()
    for name, body, status in (("a.pdf", b"hello", 415), ("a.pdf", b"%PDF-" + b"0" * 5_000_001, 413),
                               ("a.pdf", b"%PDF-broken", 415)):
        response = client.post("/documents", files={"file": (name, body, "application/pdf")}, auth=AUTH)
        assert response.status_code == status


@needs_db
def test_rate_limit_and_spend_cap_answer_429(app, tmp_path):
    client = app(per_minute=2)
    assert [client.get("/reviews", auth=AUTH).status_code for _ in range(3)] == [200, 200, 429]

    class Spent(Model):
        def complete(self, *args):
            raise CapReached("used up")

    assert upload(app(Spent()), pdf(tmp_path / "a.pdf", TEXT)).status_code == 429


@needs_db
def test_wrong_guesses_elsewhere_do_not_lock_the_user_out(app):
    client = app(per_minute=20)
    wrong = {"X-Forwarded-For": "203.0.113.9"}
    codes = [client.get("/reviews", auth=("asha", "nope"), headers=wrong).status_code for _ in range(12)]
    assert codes[0] == 401 and codes[-1] == 429
    assert client.get("/reviews", auth=AUTH).status_code == 200


@needs_db
def test_the_schema_pages_and_huge_bodies_are_refused(app):
    client = app()
    assert [client.get(p).status_code for p in ("/docs", "/redoc", "/openapi.json")] == [404] * 3
    response = client.post("/documents", content=b"x", headers={"Content-Length": "90000000"})
    assert response.status_code == 413


@needs_db
def test_a_locked_pdf_is_refused_and_a_slow_model_is_503_and_audited(app, tmp_path):
    path = tmp_path / "locked.pdf"
    with pymupdf.open() as doc:
        doc.new_page()
        doc.save(path, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="x", owner_pw="y")
    client = app()
    assert upload(client, path).status_code == 415

    class Slow(Model):
        def complete(self, *args):
            raise TimeoutError

    client = app(Slow())
    assert upload(client, pdf(tmp_path / "a.pdf", TEXT)).status_code == 503
    assert client.post("/ask", json={"question": "What is the total?"}, auth=AUTH).status_code == 503
    events = [(e["event"], e["actor"]) for e in client.get("/audit", auth=AUTH).json()]
    assert ("failed", "asha") in events and ("question_failed", "asha") in events


@pytest.mark.parametrize("users", ["demo:ab,cd:ef,junk", "demo", ":x", "a:short"])
def test_bad_user_lists_are_refused(users):
    with pytest.raises(ValueError):
        parse_users(users)


def test_no_users_no_start():
    with pytest.raises(ValueError):
        create_app(Settings(database_url="x", users={}, vendors={}, llm=None, embedder=None))


def test_an_upload_that_does_not_say_its_length_is_refused(app):
    response = app().post("/documents", content=iter([b"x" * 10]), headers={"content-type": "multipart/form-data"})
    assert response.status_code == 411
