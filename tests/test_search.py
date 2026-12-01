import json

import pytest

from claimstack.answer import NOT_FOUND, answer, question_key
from claimstack.recorded import RecordedClaude
from claimstack.search import REFERENCE, SearchIndex, fts_query, passages_of
from claimstack.settings import ROOT
from tests.conftest import BENTON, CASTILLO, WHITAKER
from tests.test_extract import read_and_check


@pytest.fixture
def index(claude, settings):
    index = SearchIndex()
    for number in (WHITAKER, CASTILLO, BENTON):
        index.add_claim(read_and_check(claude, settings, number))
    index.add_reference(ROOT / "samples" / "reference")
    return index


def test_query_drops_stopwords_and_quotes_words():
    assert fts_query("What is the O&P on the roof?") == '"o&p" OR "roof"'
    assert fts_query("the of and") == ""


def test_passages_keep_lines_together():
    text = "\n".join(f"line {n} " + "x" * 90 for n in range(9))
    groups = passages_of(text)
    assert [len(g) for g in groups] == [5, 4]


def test_search_stays_inside_one_claim_plus_reference(index):
    hits = index.search(WHITAKER, "windstorm hail deductible Coverage A")
    assert hits and {h.claim for h in hits} <= {WHITAKER, REFERENCE}
    assert any("1% of Coverage A $3,850.00" in h.text for h in hits)
    assert all(h.claim == WHITAKER for h in index.search(WHITAKER, "deductible", reference=False))


def test_scanned_pages_are_not_indexed(index):
    assert not [h for h in index.search(WHITAKER, "fiber cement boards cracked") if "scan" in h.file]


def test_cited_answer_points_at_pages(claude, settings, index):
    result = answer(claude, settings, index, WHITAKER, "What deductible applies to this claim?")
    assert result.found and result.dropped == []
    pages = {(s.document_id, s.page) for p in result.parts for s in p.sources}
    assert ("carrier_documents.pdf#1-2", 1) in pages


def test_uncited_figure_is_dropped(claude, settings, index):
    result = answer(claude, settings, index, CASTILLO, "Does the estimate include overhead and profit?")
    assert result.found
    assert result.dropped == [" Adding it would be worth about $3,100."]
    assert "3,100" not in result.text


def test_citation_to_text_that_was_not_sent_is_dropped(settings, index, tmp_path):
    question = "What deductible applies to this claim?"
    key = question_key(WHITAKER, question)
    path = tmp_path / f"{key}.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"stop_reason": "end_turn", "content": [
        {"text": "The deductible is 5,000.00.", "citations": [
            {"document_index": 0, "cited_text": "Deductible 5,000.00", "start_block_index": 0, "end_block_index": 1}]},
        {"text": "It is a wind and hail deductible.", "citations": [
            {"document_index": 99, "cited_text": "x", "start_block_index": 0, "end_block_index": 1}]},
    ]}), encoding="utf-8")
    result = answer(RecordedClaude(tmp_path), settings, index, WHITAKER, question)
    assert not result.found and result.text == NOT_FOUND
    assert len(result.dropped) == 2


def test_no_matching_passage_means_no_claude_call(claude, settings, index):
    result = answer(claude, settings, index, WHITAKER, "zebra xylophone")
    assert not result.found and claude.calls == [c for c in claude.calls if c.step != "answer"]
