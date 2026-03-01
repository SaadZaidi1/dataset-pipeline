"""
processors/cleaner.py

Cleans raw collected data:
- Filters out files that are too short/long
- Detects hardcoded secrets (exclude from positive examples)
- Detects insecure patterns (keep as negative/review examples)
- Normalizes whitespace
"""

import re
import jsonlines
from pathlib import Path


class Cleaner:
    MIN_LINES = 15
    MAX_LINES = 500
    MIN_MEANINGFUL_LINES = 8

    # these files get discarded entirely — never use as positive examples
    DISCARD_PATTERNS = [
        (r'password\s*=\s*["\'][^"\']{4,}["\']', "hardcoded_password"),
        (r'SECRET_KEY\s*=\s*["\'][^"\']{8,}["\']', "hardcoded_secret_key"),
        (r'api_key\s*=\s*["\'][^"\']{8,}["\']', "hardcoded_api_key"),
        (r'AWS_SECRET', "hardcoded_aws"),
    ]

    # these files are kept but flagged — useful as "what not to do" examples
    INSECURE_PATTERNS = [
        (r'f["\'].*SELECT.*\{', "sql_injection_risk"),
        (r"f['\"].*SELECT.*\{", "sql_injection_risk"),
        (r'%.*SELECT.*%s', "sql_injection_risk"),
        (r'shell=True', "shell_injection_risk"),
        (r'pickle\.loads\(', "unsafe_deserialization"),
        (r'eval\(request', "code_injection_risk"),
        (r'MD5|md5', "weak_hashing"),
        (r'debug\s*=\s*True', "debug_enabled"),
        (r'verify\s*=\s*False', "ssl_verification_disabled"),
    ]

    def should_discard(self, content: str) -> tuple[bool, str]:
        for pattern, label in self.DISCARD_PATTERNS:
            if re.search(pattern, content, re.IGNORECASE):
                return True, label
        return False, ""

    def detect_insecure(self, content: str) -> list[str]:
        found = []
        for pattern, label in self.INSECURE_PATTERNS:
            if re.search(pattern, content):
                if label not in found:
                    found.append(label)
        return found

    def is_quality_file(self, content: str) -> tuple[bool, str]:
        lines = content.split("\n")

        if len(lines) < self.MIN_LINES:
            return False, "too_short"
        if len(lines) > self.MAX_LINES:
            return False, "too_long"

        meaningful = [l for l in lines if l.strip() and not l.strip().startswith("#")]
        if len(meaningful) < self.MIN_MEANINGFUL_LINES:
            return False, "mostly_comments"

        return True, "ok"

    def clean_content(self, content: str) -> str:
        lines = [line.rstrip() for line in content.split("\n")]
        cleaned = re.sub(r'\n{3,}', '\n\n', "\n".join(lines))
        return cleaned.strip()

    def process_file(self, input_file: Path, output_dir: Path):
        output_dir.mkdir(parents=True, exist_ok=True)
        stem = input_file.stem.replace("_raw", "")

        clean = []
        flagged = []
        discarded = 0
        filtered = 0

        with jsonlines.open(input_file) as reader:
            for item in reader:
                content = item.get("content", "")

                # hard discard
                should_drop, reason = self.should_discard(content)
                if should_drop:
                    discarded += 1
                    continue

                # quality filter
                passed, reason = self.is_quality_file(content)
                if not passed:
                    filtered += 1
                    continue

                item["content"] = self.clean_content(content)
                item["insecure_patterns"] = self.detect_insecure(content)

                if item["insecure_patterns"]:
                    flagged.append(item)
                else:
                    clean.append(item)

        clean_out = output_dir / f"{stem}_clean.jsonl"
        flagged_out = output_dir / f"{stem}_flagged.jsonl"

        with jsonlines.open(clean_out, "w") as w:
            w.write_all(clean)
        with jsonlines.open(flagged_out, "w") as w:
            w.write_all(flagged)

        print(f"{input_file.name}: {len(clean)} clean | {len(flagged)} flagged "
              f"| {discarded} discarded | {filtered} filtered")


if __name__ == "__main__":
    cleaner = Cleaner()
    for raw_file in Path("data/raw/github").glob("*_raw.jsonl"):
        cleaner.process_file(raw_file, Path("data/processed"))