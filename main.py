"""
main.py — Full dataset pipeline runner

Runs all stages in order:
  1. Collect  → GitHub, Docs, Stack Overflow
  2. Clean    → filter, detect insecure patterns
  3. Dedupe   → remove duplicate files
  4. Generate → convert raw code/docs → ChatML instruction pairs
  5. Validate → final quality gate
  6. Merge    → single train.jsonl + eval.jsonl

Run individual stages with: python main.py --stage collect
Run everything:             python main.py
"""

import argparse
import random
import jsonlines
from pathlib import Path

from collectors.github_collector import GitHubCollector
from collectors.docs_collector import DocsCollector
from collectors.stackoverflow_collector import StackOverflowCollector
from processors.cleaner import Cleaner
from processors.deduplicator import Deduplicator
from processors.instruction_generator import InstructionGenerator
from validators.quality_filter import QualityFilter


# ─── Stage definitions ────────────────────────────────────────────────────────

def stage_collect():
    print("\n" + "="*60)
    print("STAGE 1: COLLECTING")
    print("="*60)

    # GitHub
    github = GitHubCollector()
    github.run("fastapi", ["from fastapi", "FastAPI(", "APIRouter", "Depends"])
    github.run("django",  ["from django", "models.Model", "django.db", "HttpResponse"])
    github.run("flask",   ["from flask", "Flask(", "@app.route", "Blueprint"])

    # Official docs
    docs = DocsCollector()
    docs.collect_all()

    # Stack Overflow
    so = StackOverflowCollector()
    so.collect_all()


def stage_clean():
    print("\n" + "="*60)
    print("STAGE 2: CLEANING")
    print("="*60)

    cleaner = Cleaner()
    processed = Path("data/processed")
    processed.mkdir(exist_ok=True)

    for raw_file in Path("data/raw/github").glob("*_raw.jsonl"):
        cleaner.process_file(raw_file, processed)


def stage_dedupe():
    print("\n" + "="*60)
    print("STAGE 3: DEDUPLICATING")
    print("="*60)

    dedup = Deduplicator()
    processed = Path("data/processed")

    for clean_file in processed.glob("*_clean.jsonl"):
        out = processed / clean_file.name.replace("_clean", "_deduped")
        dedup.deduplicate(clean_file, out)


def stage_generate(backend: str = "groq"):
    print("\n" + "="*60)
    print(f"STAGE 4: GENERATING INSTRUCTIONS (backend: {backend})")
    print("="*60)

    gen = InstructionGenerator(backend=backend)
    final = Path("data/final")
    final.mkdir(exist_ok=True)

    # GitHub code → instruction pairs (needs LLM)
    for f in Path("data/processed").glob("*_deduped.jsonl"):
        out = final / f.name.replace("_deduped", "_instructions")
        gen.process_github_files(f, out)

    # Docs → Q&A pairs (rule-based, no LLM needed)
    for f in Path("data/raw/docs").glob("*.jsonl"):
        out = final / f.name.replace(".jsonl", "_qa.jsonl")
        gen.process_docs(f, out)

    # Stack Overflow → ChatML (just reformatting)
    for f in Path("data/raw/stackoverflow").glob("*.jsonl"):
        out = final / f.name.replace("_raw", "_formatted")
        gen.process_stackoverflow(f, out)


def stage_validate():
    print("\n" + "="*60)
    print("STAGE 5: VALIDATING")
    print("="*60)

    filt = QualityFilter()
    final = Path("data/final")

    for f in final.glob("*.jsonl"):
        if "_validated" in f.name or "train" in f.name or "eval" in f.name:
            continue
        out = final / f.name.replace(".jsonl", "_validated.jsonl")
        filt.filter_file(f, out)


def stage_merge(eval_split: float = 0.1):
    print("\n" + "="*60)
    print("STAGE 6: MERGING INTO TRAIN/EVAL")
    print("="*60)

    final = Path("data/final")
    all_examples = []

    for f in final.glob("*_validated.jsonl"):
        with jsonlines.open(f) as reader:
            batch = list(reader)
            all_examples.extend(batch)
            print(f"  {f.name}: {len(batch)} examples")

    random.shuffle(all_examples)

    split_idx = int(len(all_examples) * (1 - eval_split))
    train = all_examples[:split_idx]
    eval_set = all_examples[split_idx:]

    with jsonlines.open(final / "train.jsonl", "w") as w:
        w.write_all(train)
    with jsonlines.open(final / "eval.jsonl", "w") as w:
        w.write_all(eval_set)

    print(f"\nFinal dataset: {len(train)} train | {len(eval_set)} eval")
    print(f"Saved to data/final/train.jsonl and data/final/eval.jsonl")


# ─── Entry point ──────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Dataset pipeline")
    parser.add_argument("--stage", choices=["collect", "clean", "dedupe",
                                             "generate", "validate", "merge", "all"],
                        default="all")
    parser.add_argument("--backend", choices=["groq", "ollama"], default="groq",
                        help="LLM backend for instruction generation")
    args = parser.parse_args()

    stages = {
        "collect":  stage_collect,
        "clean":    stage_clean,
        "dedupe":   stage_dedupe,
        "generate": lambda: stage_generate(args.backend),
        "validate": stage_validate,
        "merge":    stage_merge,
    }

    if args.stage == "all":
        for name, fn in stages.items():
            fn()
    else:
        stages[args.stage]()


if __name__ == "__main__":
    main()