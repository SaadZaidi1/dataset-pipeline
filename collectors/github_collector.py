"""
collectors/github_collector.py

Collects Python files from GitHub repositories related to Django, FastAPI, Flask.
Focuses on security, authentication, rate limiting, and middleware patterns.
"""

import os
import time
import jsonlines
from pathlib import Path
from github import Github
from dotenv import load_dotenv

load_dotenv()


class GitHubCollector:
    def __init__(self):
        self.gh = Github(os.getenv("GITHUB_TOKEN"))
        self.output_dir = Path("data/raw/github")
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def search_repositories(self, query: str, max_repos: int = 20) -> list:
        print(f"  Searching: {query}")
        repos = []
        try:
            result = self.gh.search_repositories(query=query, sort="stars", order="desc")
            for repo in result[:max_repos]:
                repos.append({
                    "name": repo.full_name,
                    "stars": repo.stargazers_count,
                    "description": repo.description,
                    "url": repo.html_url
                })
                time.sleep(0.5)
        except Exception as e:
            print(f"  Search error: {e}")
        return repos

    def collect_python_files(self, repo_full_name: str, keywords: list[str]) -> list[dict]:
        collected = []
        try:
            repo = self.gh.get_repo(repo_full_name)
            contents = self._get_all_files(repo, "")

            for file in contents:
                if not file.name.endswith(".py"):
                    continue
                # skip noise files
                if any(skip in file.path for skip in
                       ["migration", "test_", "_test", "setup.py", "manage.py", "wsgi", "asgi"]):
                    continue
                try:
                    content = file.decoded_content.decode("utf-8")
                    if any(kw in content for kw in keywords):
                        collected.append({
                            "repo": repo_full_name,
                            "path": file.path,
                            "content": content,
                            "stars": repo.stargazers_count
                        })
                except Exception:
                    continue
                time.sleep(0.3)

        except Exception as e:
            print(f"  Error collecting {repo_full_name}: {e}")

        return collected

    def _get_all_files(self, repo, path: str) -> list:
        files = []
        try:
            contents = repo.get_contents(path)
            for item in contents:
                if item.type == "dir":
                    files.extend(self._get_all_files(repo, item.path))
                else:
                    files.append(item)
        except Exception:
            pass
        return files

    def run(self, framework: str, keywords: list[str], max_repos: int = 30):
        queries = [
            f"{framework} python security authentication stars:>50",
            f"{framework} python rate limiting middleware stars:>50",
            f"{framework} python REST API production stars:>100",
            f"{framework} python JWT authentication stars:>50",
        ]

        all_files = []
        seen_repos = set()

        for query in queries:
            repos = self.search_repositories(query, max_repos=max_repos // len(queries))
            for repo in repos:
                if repo["name"] in seen_repos:
                    continue
                seen_repos.add(repo["name"])
                files = self.collect_python_files(repo["name"], keywords)
                all_files.extend(files)
                print(f"  {repo['name']}: {len(files)} files")

        output_file = self.output_dir / f"{framework}_raw.jsonl"
        with jsonlines.open(output_file, mode="w") as writer:
            writer.write_all(all_files)

        print(f"Saved {len(all_files)} files → {output_file}\n")
        return all_files


if __name__ == "__main__":
    collector = GitHubCollector()

    collector.run(
        framework="fastapi",
        keywords=["from fastapi", "import fastapi", "APIRouter", "FastAPI("],
        max_repos=40
    )
    collector.run(
        framework="django",
        keywords=["from django", "import django", "models.Model", "django.db"],
        max_repos=40
    )
    collector.run(
        framework="flask",
        keywords=["from flask", "import flask", "Flask(", "@app.route"],
        max_repos=40
    )