"""Record real Claude responses for the sample claims, in the format the recorded client replays.

    uv run python -m claimstack.record                  # shows the calls and an estimated cost; calls nothing
    uv run python -m claimstack.record --yes            # calls the Claude API: this costs money
    uv run python -m claimstack.record CLM-26-0871 --yes --out fixtures/recorded-real

Credentials come from ANTHROPIC_API_KEY or an `ant auth login` profile. Recordings go to a separate
folder; check them before copying any into fixtures/recorded.
"""

import argparse
import json
import sys
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

from claimstack.answer import answer
from claimstack.draft import DraftBlocked, draft_package
from claimstack.evaluate import EXPECTED, QUESTIONS, simulate_review
from claimstack.local import LocalFolder
from claimstack.pipeline import Services, process_claim
from claimstack.ports import ClaudeError
from claimstack.reconcile import reconcile
from claimstack.search import SearchIndex
from claimstack.settings import ROOT, Settings, from_env

# Dollars per million input and output tokens, from Anthropic's published prices.
PRICES = {"claude-opus-5-5": (Decimal(4), Decimal(20)), "claude-opus-5": (Decimal(5), Decimal(25)),
          "claude-sonnet-5-5": (Decimal(2), Decimal(10)), "claude-haiku-5-5": (Decimal("0.10"), Decimal("0.50"))}
# Rough sizes for the estimate. A PDF page is sent as its text and an image of the page.
PAGE_TOKENS, PHOTO_TOKENS, PROMPT_TOKENS = 2300, 1450, 1500
THINKING = {"classify": 400, "extract": 2000, "answer": 800, "draft": 3000}


def plan(claim_numbers: list[str]) -> list[dict]:
    """The calls a recording run makes, with estimated tokens, worked out from the expected results."""
    calls = []
    for number in claim_numbers:
        expected = json.loads((EXPECTED / f"{number}.json").read_text(encoding="utf-8"))
        files: dict[str, int] = {}
        for d in expected["documents"]:
            files[d["file"]] = max(files.get(d["file"], 0), d["last_page"])
        for name, pages in files.items():
            if name.endswith(".pdf"):
                calls.append({"claim": number, "step": "classify", "what": name,
                              "input": PROMPT_TOKENS + pages * PAGE_TOKENS, "output": 300})
        for d in expected["documents"]:
            facts = expected["facts"][d["id"]]
            pages = d["last_page"] - d["first_page"] + 1
            if d["kind"] == "photo":
                calls.append({"claim": number, "step": "extract", "what": d["id"],
                              "input": PROMPT_TOKENS + PHOTO_TOKENS + 400, "output": 250})
            elif not d["file"].endswith(".csv"):
                calls.append({"claim": number, "step": "extract", "what": d["id"],
                              "input": PROMPT_TOKENS + 1500 + pages * PAGE_TOKENS, "output": 60 * len(facts) + 200})
        for question in QUESTIONS.get(number, []):
            calls.append({"claim": number, "step": "answer", "what": question, "input": PROMPT_TOKENS + 3000,
                          "output": 400})
        if not expected["reconciliation"]["blocked"]:
            calls.append({"claim": number, "step": "draft", "what": "package", "input": PROMPT_TOKENS + 4500,
                          "output": 3000})
    for call in calls:
        call["output"] += THINKING[call["step"]]
    return calls


def cost(settings: Settings, calls: list[dict]) -> Decimal:
    total = Decimal(0)
    for call in calls:
        price_in, price_out = PRICES.get(settings.step(call["step"]).model, PRICES["claude-opus-5-5"])
        total += (call["input"] * price_in + call["output"] * price_out) / Decimal(1_000_000)
    return total.quantize(Decimal("0.01"))


def record(services: Services, number: str, index: SearchIndex) -> None:
    expected = json.loads((EXPECTED / f"{number}.json").read_text(encoding="utf-8"))
    claim = process_claim(services, number, LocalFolder(services.settings.samples_dir).files(number))
    index.add_claim(claim)
    for question in QUESTIONS.get(number, []):
        answer(services.claude, services.settings, index, number, question)
    simulate_review(claim, expected["facts"])
    try:
        draft_package(services.claude, services.settings, claim, reconcile(claim))
    except DraftBlocked as e:
        print(f"{number}: no draft ({e})")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Record real Claude responses for the sample claims")
    parser.add_argument("claims", nargs="*", default=sorted(QUESTIONS))
    parser.add_argument("--out", type=Path, default=ROOT / "fixtures" / "recorded-real")
    parser.add_argument("--yes", action="store_true", help="really call the Claude API (costs money)")
    args = parser.parse_args(argv)
    settings = replace(from_env(), claude="anthropic", recordings=args.out)
    calls = plan(args.claims)
    tokens_in, tokens_out = sum(c["input"] for c in calls), sum(c["output"] for c in calls)
    print(f"{len(calls)} calls, about {tokens_in:,} input and {tokens_out:,} output tokens, "
          f"about ${cost(settings, calls)} at list prices.")
    for step in ("classify", "extract", "answer", "draft"):
        print(f"  {step}: {len([c for c in calls if c['step'] == step])} calls, model {settings.step(step).model}, "
              f"effort {settings.step(step).effort}")
    if not args.yes:
        print("Nothing was called. Add --yes to record.")
        return 0

    from claimstack.claude import AnthropicClaude
    from claimstack.ocr import make_ocr
    from claimstack.recording import RecordingClaude

    recorder = RecordingClaude(AnthropicClaude(fallbacks=settings.fallbacks), args.out)
    services = Services(settings=settings, claude=recorder, ocr=make_ocr(settings))
    index = SearchIndex()
    index.add_reference(settings.reference_dir or ROOT / "samples" / "reference")
    try:
        for number in args.claims:
            record(services, number, index)
    except ClaudeError as e:
        print(f"Stopped: {e}")
        return 1
    finally:
        used_in = sum(u.get("input_tokens", 0) for u in recorder.usage)
        used_out = sum(u.get("output_tokens", 0) for u in recorder.usage)
        spent = cost(settings, [{"step": "extract", "input": used_in, "output": used_out}])
        print(f"Recorded {len(recorder.usage)} calls into {args.out}: {used_in:,} input and {used_out:,} output "
              f"tokens, about ${spent}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
