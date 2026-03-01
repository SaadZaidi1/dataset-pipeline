"""
collectors/stackoverflow_collector.py

Collects high-quality Q&A pairs from Stack Overflow via the Stack Exchange API.
Focuses on Python web framework questions with accepted, high-score answers.
Free API, no key needed for read-only access (but rate limited to 300 req/day without key).
Get a free key at: https://stackapps.com/apps/oauth/register
"""

import time
import jsonlines
import requests
from pathlib import Path
from dotenv import load_dotenv
import os

load_dotenv()


class StackOverflowCollector:
    BASE_URL = "https://api.stackexchange.com/2.3"

    def __init__(self):
        self.output_dir = Path("data/raw/stackoverflow")
        self.output_dir.mkdir(parents=True, exist_ok=True)
        # optional: add STACKOVERFLOW_KEY to .env for higher rate limits
        self.api_key = os.getenv("STACKOVERFLOW_KEY", None)

    def _get(self, endpoint: str, params: dict) -> dict:
        if self.api_key:
            params["key"] = self.api_key
        params["site"] = "stackoverflow"
        
        resp = requests.get(f"{self.BASE_URL}/{endpoint}", params=params)
        resp.raise_for_status()
        data = resp.json()
        
        # respect backoff if API asks for it
        if "backoff" in data:
            print(f"  API backoff: sleeping {data['backoff']}s")
            time.sleep(data["backoff"])
        
        return data

    def search_questions(self, tags: list[str], min_score: int = 5,
                          max_questions: int = 100) -> list[dict]:
        questions = []
        page = 1
        tag_str = ";".join(tags)

        while len(questions) < max_questions:
            data = self._get("questions", {
                "tagged": tag_str,
                "sort": "votes",
                "order": "desc",
                "filter": "withbody",
                "min": min_score,
                "pagesize": 50,
                "page": page
            })

            for q in data.get("items", []):
                if q.get("is_answered") and q.get("accepted_answer_id"):
                    questions.append(q)

            if not data.get("has_more"):
                break
            page += 1
            time.sleep(1)  # be polite to the API

        return questions[:max_questions]

    def get_answers(self, question_ids: list[int]) -> dict[int, str]:
        """Fetch accepted answer bodies for a list of question IDs"""
        answers = {}
        # API accepts up to 100 IDs at once
        for i in range(0, len(question_ids), 100):
            batch = question_ids[i:i + 100]
            ids_str = ";".join(str(qid) for qid in batch)

            data = self._get(f"questions/{ids_str}/answers", {
                "sort": "votes",
                "order": "desc",
                "filter": "withbody"
            })

            for answer in data.get("items", []):
                qid = answer["question_id"]
                # only keep the highest-scored answer per question
                if qid not in answers or answer["score"] > answers[qid]["score"]:
                    answers[qid] = answer

            time.sleep(1)

        return answers

    def clean_html(self, html: str) -> str:
        """Strip HTML tags from SO content"""
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(html, "html.parser")
        
        # preserve code blocks
        for code in soup.find_all("code"):
            code.replace_with(f"`{code.get_text()}`")
        for pre in soup.find_all("pre"):
            pre.replace_with(f"\n```\n{pre.get_text()}\n```\n")
        
        return soup.get_text(separator="\n").strip()

    def collect(self, tags: list[str], label: str, max_questions: int = 200):
        print(f"Collecting SO questions: {tags}")
        questions = self.search_questions(tags, max_questions=max_questions)
        print(f"  Found {len(questions)} answered questions")

        # fetch answers in batch
        q_ids = [q["question_id"] for q in questions if q.get("accepted_answer_id")]
        answers = self.get_answers(q_ids)

        pairs = []
        for q in questions:
            qid = q["question_id"]
            if qid not in answers:
                continue

            answer = answers[qid]
            if answer.get("score", 0) < 3:  # skip low-quality answers
                continue

            pairs.append({
                "source": "stackoverflow",
                "tags": q.get("tags", []),
                "question": self.clean_html(q.get("body", "")),
                "question_title": q.get("title", ""),
                "answer": self.clean_html(answer.get("body", "")),
                "question_score": q.get("score", 0),
                "answer_score": answer.get("score", 0),
                "question_url": q.get("link", "")
            })

        output = self.output_dir / f"{label}_raw.jsonl"
        with jsonlines.open(output, "w") as w:
            w.write_all(pairs)

        print(f"  Saved {len(pairs)} Q&A pairs → {output}\n")
        return pairs

    def collect_all(self):
        self.collect(["python", "fastapi", "security"], "fastapi_security")
        self.collect(["python", "fastapi", "authentication"], "fastapi_auth")
        self.collect(["python", "django", "security"], "django_security")
        self.collect(["python", "django", "rest-framework"], "django_drf")
        self.collect(["python", "flask", "authentication"], "flask_auth")
        self.collect(["python", "jwt", "fastapi"], "jwt_fastapi")
        self.collect(["python", "rate-limiting", "api"], "rate_limiting")


if __name__ == "__main__":
    collector = StackOverflowCollector()
    collector.collect_all()