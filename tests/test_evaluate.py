import json

from claimstack import evaluate, record
from claimstack.settings import from_env


def test_offline_evaluation_meets_its_targets(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAIMSTACK_OCR", "off")
    assert evaluate.main(["--check", "--out", str(tmp_path)]) == 0
    results = json.loads((tmp_path / "results.json").read_text(encoding="utf-8"))
    summary = results["summary"]
    assert summary["documents_sorted"] == "20/20"
    assert summary["wrong_values_passed_as_verified"] == 0
    assert summary["wrong_values_caught"] == 2
    assert summary["unsupported_figures_reaching_reviewer"] == 0
    assert summary["draft_sections_rejected"] == 1
    assert summary["blocked_as_expected"] is True
    benton = next(c for c in results["claims"] if c["claim_number"] == "CLM-26-1012")
    assert benton["fields"]["misses"][0].startswith("BENTON_H_HAIL.pdf#1-3/line.6.")
    assert (tmp_path / "results.md").read_text(encoding="utf-8").startswith("# Evaluation results")


def test_record_without_yes_only_prints_the_plan(capsys):
    assert record.main([]) == 0
    out = capsys.readouterr().out
    assert "Nothing was called" in out and "35 calls" in out


def test_cost_estimate_uses_list_prices():
    settings = from_env({})
    calls = [{"step": "extract", "input": 1_000_000, "output": 100_000}]
    assert str(record.cost(settings, calls)) == "6.00"
