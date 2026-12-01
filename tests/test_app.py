import re
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from claimstack.app import STATIC, create_ui_app
from claimstack.settings import ROOT, from_env
from tests.conftest import CASTILLO, WHITAKER

REVIEWER = {"reviewer": "Elena Ruiz"}


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    data = tmp_path_factory.mktemp("ui-data")
    settings = from_env({"CLAIMSTACK_DATA_DIR": str(data), "CLAIMSTACK_SEED": "demo", "CLAIMSTACK_OCR": "off",
                         "CLAIMSTACK_REVIEWER": "Elena Ruiz",
                         "CLAIMSTACK_REFERENCE_DIR": str(ROOT / "samples" / "reference")})
    with TestClient(create_ui_app(settings)) as client:
        yield client


@pytest.mark.parametrize("path", ["/", f"/claims/{WHITAKER}", f"/claims/{WHITAKER}/documents",
                                  f"/claims/{WHITAKER}/documents/{quote('WHITAKER_J_HAIL.pdf#1-4')}",
                                  f"/claims/{WHITAKER}/review", f"/claims/{WHITAKER}/package",
                                  f"/claims/{WHITAKER}/assistant", f"/claims/{WHITAKER}/search"])
def test_every_page_gets_the_shell_with_a_strict_policy(client, path):
    response = client.get(path)
    assert response.status_code == 200 and "<main id=\"view\"" in response.text
    policy = response.headers["content-security-policy"]
    assert "script-src 'self'" in policy and "style-src 'self'" in policy and "unsafe-inline" not in policy
    assert response.headers["x-frame-options"] == "DENY"


def test_no_inline_script_or_style_and_fonts_are_local():
    html = (STATIC / "app.html").read_text(encoding="utf-8")
    assert not re.search(r"<script(?![^>]*\bsrc=)", html) and "style=" not in html and "<style" not in html
    css = (STATIC / "css" / "app.css").read_text(encoding="utf-8")
    assert "googleapis" not in css + html and "http" not in re.sub(r"http://www\.w3\.org", "", css)
    for font in ("instrument-sans-latin-400-normal.woff2", "jetbrains-mono-latin-500-normal.woff2",
                 "OFL-InstrumentSans.txt", "OFL-JetBrainsMono.txt"):
        assert (STATIC / "fonts" / font).exists()
    for script in (STATIC / "js").glob("*.js"):
        assert "innerHTML" not in script.read_text(encoding="utf-8"), script.name


def test_static_files_and_reviewer(client):
    assert "javascript" in client.get("/static/js/main.js").headers["content-type"]
    assert client.get("/static/fonts/jetbrains-mono-latin-500-normal.woff2").status_code == 200
    assert client.get("/api/me").json() == {"reviewer": "Elena Ruiz", "initials": "ER"}


def test_demo_seed_takes_whitaker_part_way_through_review(client):
    overview = client.get(f"/api/claims/{WHITAKER}").json()
    assert overview["status"] == "in_review" and overview["counts"]["facts_to_review"] == 0
    approved = {s["kind"]: s["approved_by"] for s in overview["sections"] if s["state"] == "approved"}
    assert approved == {"damage_summary": "Elena Ruiz", "reconciliation": "Elena Ruiz"}
    castillo = client.get(f"/api/claims/{CASTILLO}").json()
    assert castillo["counts"]["documents_to_review"] == 2


def test_highlights_place_quotes_on_the_page(client):
    marks = client.get(f"/api/claims/{WHITAKER}/highlights/{quote('WHITAKER_J_HAIL.pdf#1-4')}").json()
    rcv = marks["WHITAKER_J_HAIL.pdf#1-4/summary.rcv"]
    assert rcv["page"] == 4 and 0 < rcv["boxes"][0]["x"] < 50 and 0 < rcv["boxes"][0]["y"] < 50
    scan = client.get(f"/api/claims/{WHITAKER}/highlights/{quote('check_50214_scan.pdf#1-1')}").json()
    assert scan == {}


def test_assistant_answers_with_citations_and_saves_drafts_for_review(client):
    suggestions = client.get(f"/api/claims/{CASTILLO}/assistant/suggestions").json()
    assert suggestions["offline"] and len(suggestions["questions"]) == 1
    reply = client.post(f"/api/claims/{CASTILLO}/assistant",
                        json={"question": suggestions["questions"][0], **REVIEWER}).json()
    assert reply["drafts_saved"] == 1 and reply["removed"]
    drafts = client.get(f"/api/claims/{CASTILLO}/assistant-drafts").json()
    assert drafts[0]["state"] == "waiting_for_review"
    unknown = client.post(f"/api/claims/{CASTILLO}/assistant", json={"question": "Who built the house?", **REVIEWER})
    assert unknown.status_code == 503
