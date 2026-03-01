"""
utils/inspect_dataset.py

Utility to inspect and print stats about your dataset at any stage.
Run this frequently — the more you read your actual data, the better
your pipeline decisions will be.
"""

import json
import random
import jsonlines
from pathlib import Path


def print_stats(filepath: Path):
    items = []
    with jsonlines.open(filepath) as reader:
        items = list(reader)

    if not items:
        print(f"{filepath.name}: empty")
        return

    print(f"\n{'='*60}")
    print(f"File: {filepath.name}")
    print(f"Total examples: {len(items)}")

    # check structure
    has_messages = sum(1 for i in items if "messages" in i)
    print(f"Has ChatML structure: {has_messages}/{len(items)}")

    if has_messages:
        user_lengths = []
        asst_lengths = []
        for item in items:
            for msg in item["messages"]:
                if msg["role"] == "user":
                    user_lengths.append(len(msg["content"]))
                elif msg["role"] == "assistant":
                    asst_lengths.append(len(msg["content"]))

        if user_lengths:
            print(f"User msg length — avg: {sum(user_lengths)//len(user_lengths)} | "
                  f"min: {min(user_lengths)} | max: {max(user_lengths)}")
        if asst_lengths:
            print(f"Asst msg length — avg: {sum(asst_lengths)//len(asst_lengths)} | "
                  f"min: {min(asst_lengths)} | max: {max(asst_lengths)}")


def print_random_examples(filepath: Path, n: int = 3):
    items = []
    with jsonlines.open(filepath) as reader:
        items = list(reader)

    samples = random.sample(items, min(n, len(items)))

    for i, sample in enumerate(samples, 1):
        print(f"\n{'─'*60}")
        print(f"Example {i}")
        if "messages" in sample:
            for msg in sample["messages"]:
                role = msg["role"].upper()
                content = msg["content"][:300] + ("..." if len(msg["content"]) > 300 else "")
                print(f"\n[{role}]\n{content}")
        else:
            print(json.dumps(sample, indent=2)[:500])


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("Usage: python -m utils.inspect_dataset <path_to_jsonl> [--examples]")
        sys.exit(1)

    path = Path(sys.argv[1])
    print_stats(path)

    if "--examples" in sys.argv:
        print_random_examples(path, n=3)