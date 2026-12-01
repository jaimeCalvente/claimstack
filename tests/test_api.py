from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from claimstack.api import create_app
from claimstack.settings import ROOT, from_env
from tests.conftest import BENTON, CASTILLO, WHITAKER, sample_paths

REVIEWER = {"reviewer": "Ana Moreno"}


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    data = tmp_path_factory.mktemp("data")
    settings = from_env({"CLAIMSTACK_DATA_DIR": str(data), "CLAIMSTACK_SEED": "1", "CLAIMSTACK_OCR": "off",
                         "CLAIMSTACK_REFERENCE_DIR": str(ROOT / "samples" / "reference")})
    with TestClient(create_app(settings)) as client:
        yield client


def test_health_and_seeded_claims(client):
    assert client.get("/health").json() == {"status": "ok", "claude": "recorded"}
    claims = {c["claim_number"]: c for c in client.get("/api/claims").json()}
    assert set(claims) == {WHITAKER, CASTILLO, BENTON}
    assert claims[WHITAKER]["still_owed"] == "4952.25"
    assert claims[WHITAKER]["insured"] == "Jordan Whitaker"


def test_overview_counts_and_documents(client):
    overview = client.get(f"/api/claims/{WHITAKER}").json()
    assert overview["status"] == "needs_review"
    assert overview["counts"]["documents_to_review"] == 2
    assert overview["reconciliation"]["summary_matches"] is True
    documents = client.get(f"/api/claims/{WHITAKER}/documents").json()
    assert {d["id"] for d in documents} >= {"WHITAKER_J_HAIL.pdf#1-4", "carrier_documents.pdf#3-4"}
    detail = client.get(f"/api/claims/{WHITAKER}/documents/{quote('carrier_documents.pdf#3-4')}").json()
    assert [p["number"] for p in detail["pages"]] == [3, 4]
    assert any(f["field"] == "finding.1.text" for f in detail["facts"])


def test_page_images_and_files(client):
    image = client.get(f"/api/claims/{WHITAKER}/files/WHITAKER_J_HAIL.pdf/pages/4.png?width=300")
    assert image.status_code == 200 and image.headers["content-type"] == "image/png"
    assert client.get(f"/api/claims/{WHITAKER}/files/IMG_0412.jpg/pages/1.png").status_code == 200
    assert client.get(f"/api/claims/{WHITAKER}/files/WHITAKER_J_HAIL.pdf/pages/9.png").status_code == 404
    assert client.get(f"/api/claims/{WHITAKER}/files/..%2Fsecret.txt").status_code == 404


def test_search_and_ask(client):
    hits = client.post(f"/api/claims/{WHITAKER}/search", json={"query": "wind hail deductible"}).json()
    assert any(h["reference"] for h in hits) and any(not h["reference"] for h in hits)
    answer = client.post(f"/api/claims/{WHITAKER}/ask",
                         json={"question": "What deductible applies to this claim?", **REVIEWER}).json()
    assert answer["found"] and answer["parts"][0]["sources"][0]["page"] == 1
    unknown = client.post(f"/api/claims/{WHITAKER}/ask", json={"question": "Who installed the roof?", **REVIEWER})
    assert unknown.status_code == 503 and "No recorded response" in unknown.json()["detail"]


def test_drafting_waits_for_the_review_queue(client):
    response = client.post(f"/api/claims/{WHITAKER}/drafts", json=REVIEWER)
    assert response.status_code == 409


def test_whitaker_from_review_to_issued_package(client):
    queue = client.get(f"/api/claims/{WHITAKER}/review").json()
    assert {g["document"]["id"] for g in queue} == {"field_notes_scan.pdf#1-1", "check_50214_scan.pdf#1-1"}
    for group in queue:
        for fact in group["facts"]:
            result = client.post(f"/api/claims/{WHITAKER}/facts/confirm", json={"fact_id": fact["id"], **REVIEWER})
            assert result.status_code == 200
    assert result.json()["status"] == "reconciled"

    sections = client.post(f"/api/claims/{WHITAKER}/drafts", json=REVIEWER).json()
    assert [s["state"] for s in sections] == ["in_review"] * 5
    assert client.post(f"/api/claims/{WHITAKER}/package", json=REVIEWER).status_code == 409
    for section in sections:
        client.post(f"/api/claims/{WHITAKER}/sections/{section['kind']}/approve", json=REVIEWER)
    assert client.get(f"/api/claims/{WHITAKER}").json()["status"] == "approved"

    issued = client.post(f"/api/claims/{WHITAKER}/package", json=REVIEWER).json()
    pdf = client.get(issued["url"])
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert client.get(f"/api/claims/{WHITAKER}").json()["status"] == "issued"
    actions = [e["action"] for e in client.get(f"/api/claims/{WHITAKER}/audit").json()]
    assert actions[0] == "import" and actions.count("fact_confirm") == 15
    assert actions[-7:] == ["draft"] + ["approve_section"] * 5 + ["issue_package"]


def test_castillo_guard_rejects_the_cover_letter(client):
    client.post(f"/api/claims/{CASTILLO}/facts/correct", json={
        "fact_id": "engineer_report.pdf#1-2/finding.2.text", **REVIEWER,
        "value": "The rear elevation gutter has pulled away from the fascia and two downspout sections are "
                 "detached.",
        "quote": "The rear elevation gutter has pulled away from the fascia and two downspout sections are "
                 "detached."})
    result = client.post(f"/api/claims/{CASTILLO}/facts/correct",
                         json={"fact_id": "declarations.pdf#1-2/coverage_b", "value": "32,000.00", **REVIEWER})
    assert result.json()["status"] == "reconciled"
    sections = {s["kind"]: s for s in client.post(f"/api/claims/{CASTILLO}/drafts", json=REVIEWER).json()}
    assert sections["cover_letter"]["state"] == "rejected"
    assert "5200" in sections["cover_letter"]["section"]["problems"][0]
    assert client.get(f"/api/claims/{CASTILLO}").json()["status"] == "drafting"
    refused = client.post(f"/api/claims/{CASTILLO}/sections/cover_letter/approve", json=REVIEWER)
    assert refused.status_code == 409
    letter = sections["cover_letter"]["section"]
    texts = [[s["template"] for s in paragraph] for paragraph in letter["paragraphs"]]
    texts = [[t if "5,200" not in t else "The engineer also found damage the estimate leaves out." for t in p]
             for p in texts]
    edited = client.post(f"/api/claims/{CASTILLO}/sections/cover_letter/edit",
                         json={"paragraphs": texts, **REVIEWER}).json()
    assert edited["state"] == "in_review" and edited["section"]["problems"] == []
    changes = client.post(f"/api/claims/{CASTILLO}/sections/photo_log/request-changes",
                          json={"note": "Name the skylight photo in the letter too", **REVIEWER})
    assert {s["kind"]: s["state"] for s in changes.json()["sections"]}["photo_log"] == "changes_requested"


def test_benton_is_blocked_with_reasons(client):
    for group in client.get(f"/api/claims/{BENTON}/review").json():
        for fact in group["facts"]:
            client.post(f"/api/claims/{BENTON}/facts/confirm", json={"fact_id": fact["id"], **REVIEWER})
    overview = client.get(f"/api/claims/{BENTON}").json()
    assert overview["status"] == "blocked"
    assert any("no policy declarations" in b for b in overview["reconciliation"]["blocks"])
    assert any("Totals disagree" in b for b in overview["reconciliation"]["blocks"])
    assert client.post(f"/api/claims/{BENTON}/drafts", json=REVIEWER).status_code == 409


def test_review_errors(client):
    missing = client.post(f"/api/claims/{WHITAKER}/facts/confirm", json={"fact_id": "nope", **REVIEWER})
    assert missing.status_code == 404
    assert client.post(f"/api/claims/{WHITAKER}/facts/confirm", json={"fact_id": "x", "reviewer": ""}).status_code \
        == 422
    assert client.get("/api/claims/CLM-00-0000").status_code == 404


def test_upload_of_an_unknown_claim_offline(client):
    paths = [p for p in sample_paths(WHITAKER) if p.suffix in (".pdf", ".csv")][:2]
    files = [("files", (p.name, p.read_bytes(), "application/octet-stream")) for p in paths]
    response = client.post("/api/claims", data={"claim_number": "CLM-26-9999", **REVIEWER}, files=files)
    assert response.status_code == 201
    overview = response.json()
    assert overview["counts"]["files"] == 2
    assert any("No recorded response" in p for p in overview["problems"])
    duplicate = client.post("/api/claims", data={"claim_number": "CLM-26-9999", **REVIEWER}, files=files)
    assert duplicate.status_code == 409
