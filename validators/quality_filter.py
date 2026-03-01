"""
validators/quality_filter.py

Final quality gate before training.
Validates every example in the final dataset:
- Correct ChatML structure
- Minimum content length
- No empty messages
- No leaked secrets
- Prints a report of what passes/fails
"""

import re
import jsonlines
from pathlib import Path


class QualityFilter:

    MIN_USER_LEN = 10
    MIN_ASSISTANT_LEN = 50

    SECRET_PATTERNS = [
        r'sk-[a-zA-Z0-9]{20,}',        # OpenAI keys
        r'ghp_[a-zA-Z0-9]{36}',        # GitHub tokens
        r'[a-z0-9]{32}',               # generic 32-char tokens (loose check)
    ]

    def validate_example(self, example: dict) -> tuple[bool, str]:
        messages = example.get("messages")

        if not isinstance(messages, list):
            return False, "missing_messages_list"

        roles = [m.get("role") for m in messages]
        if "user" not in roles or "assistant" not in roles:
            return False, "missing_user_or_assistant"

        for msg in messages:
            if not msg.get("content", "").strip():
                return False, "empty_message_content"

        user_msg = next((m["content"] for m in messages if m["role"] == "user"), "")
        asst_msg = next((m["content"] for m in messages if m["role"] == "assistant"), "")

        if len(user_msg) < self.MIN_USER_LEN:
            return False, "user_message_too_short"
        if len(asst_msg) < self.MIN_ASSISTANT_LEN:
            return False, "assistant_message_too_short"

        # check for leaked secrets in final output
        for pattern in self.SECRET_PATTERNS:
            if re.search(pattern, asst_msg):
                return False, "possible_leaked_secret"

        return True, "ok"

    def filter_file(self, input_file: Path, output_file: Path) -> dict:
        valid = []
        invalid_reasons: dict[str, int] = {}

        with jsonlines.open(input_file) as reader:
            for example in reader:
                passed, reason = self.validate_example(example)
                if passed:
                    valid.append(example)
                else:
                    invalid_reasons[reason] = invalid_reasons.get(reason, 0) + 1

        with jsonlines.open(output_file, "w") as w:
            w.write_all(valid)

        total = len(valid) + sum(invalid_reasons.values())
        print(f"{input_file.name}: {len(valid)}/{total} passed")
        if invalid_reasons:
            for reason, count in invalid_reasons.items():
                print(f"  ✗ {reason}: {count}")

        return {"valid": len(valid), "reasons": invalid_reasons}


if __name__ == "__main__":
    filt = QualityFilter()
    for f in Path("data/final").glob("*_instructions.jsonl"):
        out = f.parent / f.name.replace("_instructions", "_validated")
        filt.filter_file(f, out)