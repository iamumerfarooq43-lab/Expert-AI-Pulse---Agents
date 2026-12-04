"""Evaluate the Fact-Checker on a labelled dataset.

  uv run python evals/run_evals.py           # LangSmith experiment (needs LANGSMITH_API_KEY)
  uv run python evals/run_evals.py --local   # just print accuracy locally

Compare models by changing FACT_CHECKER_MODEL in .env and running again: each
run becomes an experiment in LangSmith that you can compare side by side.
"""

import argparse
import sys
from collections import Counter
from pathlib import Path

from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).parent))
load_dotenv()

from fact_check_dataset import EXAMPLES, as_langsmith_examples  # noqa: E402

from ai_pulse.agents.fact_checker import judge_claims  # noqa: E402
from ai_pulse.llm import model_id  # noqa: E402

DATASET_NAME = "ai-pulse-fact-checker"


def target(inputs: dict) -> dict:
    verdict = judge_claims([(inputs["claim"], inputs["source_text"])])[0]
    return {"verdict": verdict.verdict, "confidence": verdict.confidence, "explanation": verdict.explanation}


def verdict_match(outputs: dict, reference_outputs: dict) -> dict:
    return {"key": "correct_verdict", "score": int(outputs["verdict"] == reference_outputs["verdict"])}


def no_false_verified(outputs: dict, reference_outputs: dict) -> dict:
    """The costly error: publishing a claim that isn't supported."""
    bad = outputs["verdict"] == "verified" and reference_outputs["verdict"] != "verified"
    return {"key": "no_false_verified", "score": int(not bad)}


def run_local() -> None:
    verdicts = judge_claims([(c, s) for c, s, _ in EXAMPLES])
    confusion = Counter()
    for (claim, _, expected), got in zip(EXAMPLES, verdicts):
        confusion[(expected, got.verdict)] += 1
        mark = "OK " if got.verdict == expected else "BAD"
        print(f"{mark} expected={expected:<12} got={got.verdict:<12} {claim}")
    correct = sum(n for (e, g), n in confusion.items() if e == g)
    false_verified = sum(n for (e, g), n in confusion.items() if g == "verified" and e != "verified")
    print(f"\nModel: {model_id('fact_checker')}")
    print(f"Accuracy: {correct}/{len(EXAMPLES)} = {correct / len(EXAMPLES):.0%}")
    print(f"False 'verified' verdicts (most dangerous): {false_verified}")


def run_langsmith() -> None:
    from langsmith import Client, evaluate

    client = Client()
    if not client.has_dataset(dataset_name=DATASET_NAME):
        ds = client.create_dataset(DATASET_NAME, description="Claims + source text with expected verdicts")
        client.create_examples(dataset_id=ds.id, examples=as_langsmith_examples())
        print(f"Created dataset {DATASET_NAME!r} with {len(EXAMPLES)} examples")

    results = evaluate(
        target,
        data=DATASET_NAME,
        evaluators=[verdict_match, no_false_verified],
        experiment_prefix=f"fact-checker-{model_id('fact_checker').replace(':', '-')}",
        max_concurrency=2,
    )
    print(f"Done. Open the experiment in LangSmith: {results.experiment_name}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--local", action="store_true", help="skip LangSmith and print accuracy")
    args = parser.parse_args()
    run_local() if args.local else run_langsmith()
