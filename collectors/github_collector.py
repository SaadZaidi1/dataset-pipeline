"""
collectors/github_collector.py

Collects Python files from GitHub repositories related to Django, FastAPI, Flask.
Focuses on security, authentication, rate limiting, and middleware patterns.

Rate limit strategy:
- Checks remaining requests before starting
- Uses code search API instead of crawling entire repos (saves ~100x requests)
- Sleeps between every request to stay well under limits
- GitHub free tier: 5000 core requests/hour, 30 search requests/minute
"""

import os
import time
from datetime import datetime, timezone
import jsonlines
from pathlib import Path
from github import Github
from dotenv import load_dotenv

load_dotenv()

SKIP_PATHS = ["migration", "test_", "_test", "setup.py", "manage.py", "wsgi", "asgi", "conftest"]


class GitHubCollector:
    def __init__(self):
        self.gh = Github(os.getenv("GITHUB_TOKEN"))
        self.output_dir = Path("data/raw/github")
        self.output_dir.mkdir(parents=True, exist_ok=True)

    # ── Rate limit management ──────────────────────────────────────────────

    def check_rate_limit(self) -> bool:
        """Check remaining API quota. Returns False if too low to continue."""
        rate = self.gh.get_rate_limit()
        core = rate.resources.core
        search = rate.resources.search

        print(f"  Core API:   {core.remaining}/{core.limit} requests remaining")
        print(f"  Search API: {search.remaining}/{search.limit} requests remaining")

        if core.remaining < 100:
            reset_in = (core.reset - datetime.now(timezone.utc)).seconds
            print(f"  ⚠ Core rate limit too low. Resets in {reset_in // 60}m {reset_in % 60}s")
            return False

        if search.remaining < 5:
            print(f"  ⚠ Search rate limit too low. Waiting 60s...")
            time.sleep(60)

        return True

    def _safe_sleep(self, seconds: float):
        """Sleep to respect rate limits."""
        time.sleep(seconds)

    # ── Repository search ──────────────────────────────────────────────────

    def search_repositories(self, query: str, max_repos: int = 10) -> list:
        print(f"  Searching repos: {query}")
        repos = []
        self._safe_sleep(2)  # search API: max 30 req/min

        try:
            result = self.gh.search_repositories(query=query, sort="stars", order="desc")
            for repo in result[:max_repos]:
                repos.append({
                    "name": repo.full_name,
                    "stars": repo.stargazers_count,
                    "description": repo.description,
                    "url": repo.html_url
                })
                self._safe_sleep(0.5)
        except Exception as e:
            print(f"  Search error: {e}")

        return repos

    # ── File collection (code search — much cheaper than repo crawling) ────

    def collect_python_files(self, repo_full_name: str, keywords: list[str]) -> list[dict]:
        """
        Uses GitHub code search to find specific files within a repo.
        This uses ~5 requests per repo instead of ~200+ from crawling.
        """
        collected = []

        try:
            # only search first 2 keywords to conserve search quota
            for keyword in keywords[:2]:
                query = f'"{keyword}" repo:{repo_full_name} language:Python'
                self._safe_sleep(2)  # search rate limit

                try:
                    results = self.gh.search_code(query=query)

                    for file in results[:5]:  # max 5 files per keyword
                        # skip noise files
                        if any(skip in file.path for skip in SKIP_PATHS):
                            continue

                        try:
                            self._safe_sleep(1)  # core API rate limit
                            content = file.decoded_content.decode("utf-8")

                            if len(content.strip()) < 100:
                                continue

                            collected.append({
                                "repo": repo_full_name,
                                "path": file.path,
                                "content": content,
                                "stars": 0
                            })

                        except Exception:
                            continue

                except Exception as e:
                    print(f"    Code search error for {keyword}: {e}")
                    self._safe_sleep(5)
                    continue

        except Exception as e:
            print(f"  Error collecting {repo_full_name}: {e}")

        return collected

    # ── Main run ───────────────────────────────────────────────────────────

    def run(self, framework: str, keywords: list[str], max_repos: int = 10):
        print(f"\n{'='*50}")
        print(f"Collecting: {framework}")
        print(f"{'='*50}")

        # always check rate limit before starting
        if not self.check_rate_limit():
            print(f"Skipping {framework} — rate limit too low. Try again later.")
            return []

        queries = [
            f"{framework} python security authentication stars:>50",
            f"{framework} python rate limiting middleware stars:>50",
            f"{framework} python REST API production stars:>100",
        ]

        all_files = []
        seen_repos = set()

        for query in queries:
            repos = self.search_repositories(query, max_repos=max_repos // len(queries))

            for repo in repos:
                if repo["name"] in seen_repos:
                    continue
                seen_repos.add(repo["name"])

                # check rate limit every 5 repos
                if len(seen_repos) % 5 == 0:
                    if not self.check_rate_limit():
                        print("Rate limit low — stopping early, saving what we have.")
                        break

                files = self.collect_python_files(repo["name"], keywords)
                all_files.extend(files)
                print(f"  {repo['name']}: {len(files)} files collected")

                self._safe_sleep(3)  # wait between repos

        output_file = self.output_dir / f"{framework}_raw.jsonl"
        with jsonlines.open(output_file, mode="w") as writer:
            writer.write_all(all_files)

        print(f"\nSaved {len(all_files)} files → {output_file}")
        return all_files


if __name__ == "__main__":
    collector = GitHubCollector()

    collector.run(
        framework="fastapi",
        keywords=["from fastapi", "FastAPI(", "APIRouter", "Depends"],
        max_repos=10
    )
    collector.run(
        framework="django",
        keywords=["from django", "models.Model", "django.db", "HttpResponse"],
        max_repos=10
    )
    collector.run(
        framework="flask",
        keywords=["from flask", "Flask(", "@app.route", "Blueprint"],
        max_repos=10
    )