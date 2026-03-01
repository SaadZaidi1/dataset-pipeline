"""
collectors/docs_collector.py

Collects official documentation from FastAPI, Django, Flask, and OWASP GitHub repos.
Documentation is the highest-quality, most accurate training data you can get.
"""

import os
import re
import time
import jsonlines
from pathlib import Path
from github import Github
from dotenv import load_dotenv

load_dotenv()


class DocsCollector:
    def __init__(self):
        self.gh = Github(os.getenv("GITHUB_TOKEN"))
        self.output_dir = Path("data/raw/docs")
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def _collect_repo_files(self, repo_name: str, path: str,
                             extensions: tuple, skip_dirs: list = None) -> list[dict]:
        skip_dirs = skip_dirs or []
        docs = []

        try:
            repo = self.gh.get_repo(repo_name)

            def recurse(current_path):
                try:
                    contents = repo.get_contents(current_path)
                    for item in contents:
                        if item.type == "dir":
                            if item.name not in skip_dirs:
                                recurse(item.path)
                        elif item.name.endswith(extensions):
                            try:
                                text = item.decoded_content.decode("utf-8")
                                if len(text.strip()) > 100:  # skip empty/tiny files
                                    docs.append({
                                        "source": repo_name,
                                        "path": item.path,
                                        "content": text
                                    })
                                time.sleep(0.2)
                            except Exception:
                                pass
                except Exception:
                    pass

            recurse(path)

        except Exception as e:
            print(f"  Error collecting {repo_name}: {e}")

        return docs

    def collect_fastapi_docs(self):
        print("Collecting FastAPI docs...")
        docs = self._collect_repo_files(
            repo_name="tiangolo/fastapi",
            path="docs/en/docs",
            extensions=(".md",)
        )
        self._save(docs, "fastapi_docs.jsonl")
        print(f"  FastAPI: {len(docs)} pages\n")

    def collect_django_docs(self):
        print("Collecting Django docs...")
        docs = self._collect_repo_files(
            repo_name="django/django",
            path="docs",
            extensions=(".txt", ".rst"),
            skip_dirs=["_ext", "_theme", "releases"]
        )
        self._save(docs, "django_docs.jsonl")
        print(f"  Django: {len(docs)} pages\n")

    def collect_flask_docs(self):
        print("Collecting Flask docs...")
        docs = self._collect_repo_files(
            repo_name="pallets/flask",
            path="docs",
            extensions=(".rst", ".md")
        )
        self._save(docs, "flask_docs.jsonl")
        print(f"  Flask: {len(docs)} pages\n")

    def collect_owasp(self):
        print("Collecting OWASP cheat sheets...")
        docs = self._collect_repo_files(
            repo_name="OWASP/CheatSheetSeries",
            path="cheatsheets",
            extensions=(".md",)
        )
        self._save(docs, "owasp.jsonl")
        print(f"  OWASP: {len(docs)} cheat sheets\n")

    def collect_all(self):
        self.collect_fastapi_docs()
        self.collect_django_docs()
        self.collect_flask_docs()
        self.collect_owasp()

    def _save(self, docs: list, filename: str):
        output = self.output_dir / filename
        with jsonlines.open(output, "w") as w:
            w.write_all(docs)


if __name__ == "__main__":
    collector = DocsCollector()
    collector.collect_all()