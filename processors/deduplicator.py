"""
processors/deduplicator.py

Removes duplicate examples from the dataset.
Uses MD5 hashing on normalized content for exact deduplication.
"""

import hashlib
import jsonlines
from pathlib import Path


class Deduplicator:

    def deduplicate(self, input_file: Path, output_file: Path):
        seen = set()
        unique = []
        dupes = 0

        with jsonlines.open(input_file) as reader:
            for item in reader:
                content = item.get("content", "")
                # normalize: collapse all whitespace before hashing
                normalized = " ".join(content.split())
                h = hashlib.md5(normalized.encode()).hexdigest()

                if h not in seen:
                    seen.add(h)
                    unique.append(item)
                else:
                    dupes += 1

        with jsonlines.open(output_file, "w") as w:
            w.write_all(unique)

        print(f"{input_file.name}: kept {len(unique)}, removed {dupes} duplicates")
        return unique


if __name__ == "__main__":
    dedup = Deduplicator()
    for clean_file in Path("data/processed").glob("*_clean.jsonl"):
        out = clean_file.parent / clean_file.name.replace("_clean", "_deduped")
        dedup.deduplicate(clean_file, out)