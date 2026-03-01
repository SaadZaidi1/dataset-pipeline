"""
processors/instruction_generator.py

THE KEY FILE — converts raw code/docs into ChatML instruction-response pairs.

Two modes:
  1. LLM-based (Groq API, free): uses Llama 3.3 70B to generate realistic questions
  2. Local (Ollama): uses your local Qwen2.5 model — slower but fully private

Why we need this:
  Raw code files have no question attached to them. The model needs to see
  (question → answer) pairs to learn how to respond. This file generates
  the question side from the code.

Strategy:
  - GitHub code files  → LLM reads the file, generates a realistic dev question
  - Documentation      → Split on headings, heading becomes the question basis
  - Stack Overflow     → Already has Q&A, just reformat to ChatML
  - Flagged (insecure) → Frame as security review tasks
"""

import re
import json
import time
import httpx
import jsonlines
from pathlib import Path
from dotenv import load_dotenv
import os

load_dotenv()

SYSTEM_PROMPT = """You are an expert Python web developer specializing in Django, FastAPI, and Flask. \
You write secure, production-ready code following best practices: proper authentication, \
input validation, rate limiting, and protection against common web vulnerabilities (OWASP Top 10)."""


# ─────────────────────────────────────────────
# LLM backends
# ─────────────────────────────────────────────

class GroqBackend:
    """Free Groq API — Llama 3.3 70B. Get key at console.groq.com"""

    URL = "https://api.groq.com/openai/v1/chat/completions"
    RATE_LIMIT_SLEEP = 2.1  # 30 req/min on free tier

    def __init__(self):
        self.api_key = os.getenv("GROQ_API_KEY")
        if not self.api_key:
            raise ValueError("GROQ_API_KEY not set in .env")
        self.client = httpx.Client(timeout=60)

    def generate(self, prompt: str) -> str | None:
        try:
            resp = self.client.post(
                self.URL,
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json"
                },
                json={
                    "model": "llama-3.3-70b-versatile",
                    "messages": [{"role": "user", "content": prompt}],
                    "temperature": 0.7,
                    "max_tokens": 400
                }
            )
            time.sleep(self.RATE_LIMIT_SLEEP)
            return resp.json()["choices"][0]["message"]["content"]
        except Exception as e:
            print(f"  Groq error: {e}")
            return None


class OllamaBackend:
    """Local Ollama backend — uses whatever model you have running"""

    def __init__(self, model: str = "qwen2.5-coder:7b"):
        self.model = model
        self.client = httpx.Client(timeout=120)

    def generate(self, prompt: str) -> str | None:
        try:
            resp = self.client.post(
                "http://localhost:11434/api/chat",
                json={
                    "model": self.model,
                    "messages": [{"role": "user", "content": prompt}],
                    "stream": False,
                    "options": {"temperature": 0.7}
                }
            )
            return resp.json()["message"]["content"]
        except Exception as e:
            print(f"  Ollama error: {e}")
            return None


# ─────────────────────────────────────────────
# Instruction Generator
# ─────────────────────────────────────────────

class InstructionGenerator:

    def __init__(self, backend: str = "groq"):
        if backend == "groq":
            self.llm = GroqBackend()
        elif backend == "ollama":
            self.llm = OllamaBackend()
        else:
            raise ValueError("backend must be 'groq' or 'ollama'")

    # ── GitHub code files ──────────────────────────────────────────────────

    def code_to_chatml(self, item: dict) -> dict | None:
        """
        Sends the code to an LLM and asks it to generate a realistic
        developer question that would produce this code as the answer.
        """
        code = item["content"]
        filepath = item.get("path", "unknown")
        insecure = item.get("insecure_patterns", [])

        if insecure:
            return self._insecure_code_to_chatml(code, filepath, insecure)

        prompt = f"""You are creating a training dataset for a Python web development AI assistant.

Given the code file below (filepath: {filepath}), write a realistic question that a developer would ask in a coding assistant chat that would result in this code as the answer.

Rules:
- The question must be specific enough that this code is clearly the right answer
- Write naturally, as a developer would ask
- Do not invent features not present in the code
- Focus on what the code actually does

Code:
```python
{code[:3000]}
```

Respond ONLY with valid JSON, no markdown, no explanation:
{{"instruction": "the developer question here", "intro": "one sentence introducing your answer"}}"""

        raw = self.llm.generate(prompt)
        if not raw:
            return None

        parsed = self._parse_json(raw)
        if not parsed or "instruction" not in parsed:
            return None

        return {
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": parsed["instruction"]},
                {
                    "role": "assistant",
                    "content": f"{parsed.get('intro', 'Here is the implementation:')}\n\n```python\n{code}\n```"
                }
            ]
        }

    def _insecure_code_to_chatml(self, code: str, filepath: str,
                                   insecure: list[str]) -> dict:
        """
        Flagged code becomes a security review task.
        The model learns to identify AND fix insecure patterns.
        """
        issues_str = ", ".join(insecure)
        return {
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": f"Review this Python code for security issues and rewrite it securely:\n\n```python\n{code[:3000]}\n```"
                },
                {
                    "role": "assistant",
                    "content": (
                        f"This code contains security issues: **{issues_str}**.\n\n"
                        f"Here are the problems and how to fix them:\n\n"
                        f"[The model will learn to fill this in — "
                        f"for best results, manually write corrections for flagged files]"
                    )
                }
            ],
            "_needs_manual_review": True,
            "_insecure_patterns": insecure
        }

    # ── Documentation files ────────────────────────────────────────────────

    def docs_to_chatml(self, item: dict) -> list[dict]:
        """
        Splits a documentation page into sections.
        Each section heading becomes a question, the body becomes the answer.
        No LLM needed — headings are already natural question topics.
        """
        content = item["content"]
        source = item.get("source", "docs")
        pairs = []

        # split on markdown headings (## or ###)
        sections = re.split(r'\n(?=#{1,3} )', content)

        for section in sections:
            if len(section.strip()) < 150:
                continue

            lines = section.strip().split("\n")
            heading = lines[0].lstrip("#").strip()
            body = "\n".join(lines[1:]).strip()

            if not body or len(body) < 100:
                continue

            question = self._heading_to_question(heading)
            if not question:
                continue

            pairs.append({
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": question},
                    {"role": "assistant", "content": body}
                ],
                "_source": source,
                "_original_heading": heading
            })

        return pairs

    def _heading_to_question(self, heading: str) -> str | None:
        h = heading.strip()
        if not h or len(h) < 4:
            return None

        # map common doc heading patterns to questions
        lower = h.lower()
        if lower.startswith("how to "):
            return h + "?"
        elif lower.startswith("using "):
            return f"How do I use {h[6:]}?"
        elif lower.startswith("creating "):
            return f"How do I create {h[9:]}?"
        elif "authentication" in lower or "auth" in lower:
            return f"How do I implement {h}?"
        elif "security" in lower:
            return f"How do I handle {h} in my application?"
        elif "middleware" in lower:
            return f"How do I write {h}?"
        elif "configuration" in lower or "settings" in lower:
            return f"How do I configure {h}?"
        elif "example" in lower or "tutorial" in lower:
            return f"Can you show me an example of {h}?"
        else:
            return f"Explain {h} and how to use it in Python web development."

    # ── Stack Overflow Q&A ─────────────────────────────────────────────────

    def stackoverflow_to_chatml(self, item: dict) -> dict | None:
        """
        SO data already has question + answer — just reformat to ChatML.
        Uses the question title as the user message for cleaner prompts.
        """
        question = item.get("question_title") or item.get("question", "")
        answer = item.get("answer", "")

        if not question or not answer or len(answer) < 100:
            return None

        return {
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": question},
                {"role": "assistant", "content": answer}
            ],
            "_source": "stackoverflow",
            "_score": item.get("answer_score", 0)
        }

    # ── Helpers ────────────────────────────────────────────────────────────

    def _parse_json(self, raw: str) -> dict | None:
        try:
            cleaned = raw.replace("```json", "").replace("```", "").strip()
            return json.loads(cleaned)
        except Exception:
            # try to extract JSON object manually
            match = re.search(r'\{.*\}', raw, re.DOTALL)
            if match:
                try:
                    return json.loads(match.group())
                except Exception:
                    pass
        return None

    # ── Main processing methods ────────────────────────────────────────────

    def process_github_files(self, input_file: Path, output_file: Path):
        results = []
        needs_review = []
        failed = 0

        with jsonlines.open(input_file) as reader:
            items = list(reader)

        print(f"Generating instructions for {len(items)} code files...")

        for i, item in enumerate(items):
            result = self.code_to_chatml(item)
            if result:
                if result.get("_needs_manual_review"):
                    needs_review.append(result)
                else:
                    results.append(result)
            else:
                failed += 1

            if (i + 1) % 20 == 0:
                print(f"  {i+1}/{len(items)} | {len(results)} ok | {failed} failed")

        with jsonlines.open(output_file, "w") as w:
            w.write_all(results)

        review_out = output_file.parent / (output_file.stem + "_needs_review.jsonl")
        with jsonlines.open(review_out, "w") as w:
            w.write_all(needs_review)

        print(f"Done: {len(results)} formatted | {len(needs_review)} need review | {failed} failed")

    def process_docs(self, input_file: Path, output_file: Path):
        results = []

        with jsonlines.open(input_file) as reader:
            for item in reader:
                pairs = self.docs_to_chatml(item)
                results.extend(pairs)

        with jsonlines.open(output_file, "w") as w:
            w.write_all(results)

        print(f"{input_file.name}: {len(results)} doc Q&A pairs")

    def process_stackoverflow(self, input_file: Path, output_file: Path):
        results = []

        with jsonlines.open(input_file) as reader:
            for item in reader:
                pair = self.stackoverflow_to_chatml(item)
                if pair:
                    results.append(pair)

        with jsonlines.open(output_file, "w") as w:
            w.write_all(results)

        print(f"{input_file.name}: {len(results)} SO pairs")


if __name__ == "__main__":
    # default to groq, change to "ollama" if you want fully local
    gen = InstructionGenerator(backend="groq")

    final = Path("data/final")
    final.mkdir(exist_ok=True)

    # process github files
    for f in Path("data/processed").glob("*_deduped.jsonl"):
        out = final / f.name.replace("_deduped", "_instructions")
        gen.process_github_files(f, out)

    # process docs (no LLM needed)
    for f in Path("data/raw/docs").glob("*.jsonl"):
        out = final / f.name.replace(".jsonl", "_qa.jsonl")
        gen.process_docs(f, out)

    # process stackoverflow
    for f in Path("data/raw/stackoverflow").glob("*.jsonl"):
        out = final / f.name.replace("_raw", "_formatted")
        gen.process_stackoverflow(f, out)