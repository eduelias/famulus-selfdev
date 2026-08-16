"""Open a pull request against an allow-listed repo, via the GitHub REST API.

Pure API (no git binary), so it runs in a minimal container. It only ever
pushes to a *new branch* and opens a PR — it never touches the default branch.
Merging is a human's job, gated by CI. The token this uses lives only in the
context that imports this module (the selfdev sidecar); it is never exposed to
the shell.
"""
import base64
import os

import httpx

GITHUB_TOKEN = os.environ.get("SELFDEV_GITHUB_TOKEN", "")
GITHUB_OWNER = os.environ.get("SELFDEV_OWNER", "eduelias")
# Comma-separated allow-list. A PR may only be opened against these repos.
ALLOWED_REPOS = {
    r.strip() for r in os.environ.get("SELFDEV_REPOS", "").split(",") if r.strip()
}
API = "https://api.github.com"


def _headers() -> dict:
    if not GITHUB_TOKEN:
        raise RuntimeError(
            "SELFDEV_GITHUB_TOKEN is not set. Create a dedicated machine-user "
            "or fine-grained token scoped to the famulus repos (Contents: "
            "write, Pull requests: write) — never an account-wide token."
        )
    return {"Authorization": f"Bearer {GITHUB_TOKEN}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28"}


def _check_repo(repo: str) -> None:
    if repo not in ALLOWED_REPOS:
        raise ValueError(
            f"'{repo}' is not in the allow-list. Permitted repos: "
            f"{', '.join(sorted(ALLOWED_REPOS)) or '(none configured)'}."
        )


def _api(method: str, path: str, **kw) -> httpx.Response:
    return httpx.request(method, f"{API}{path}", headers=_headers(), timeout=30, **kw)


def open_pr(repo: str, branch: str, title: str, body: str,
            files: dict[str, str]) -> dict:
    """Create `branch` off the default branch, commit `files` onto it, open a PR.

    files: {path: new_full_content}. Returns the PR url and number.
    """
    _check_repo(repo)
    if not files:
        raise ValueError("no files to change")
    base = f"/repos/{GITHUB_OWNER}/{repo}"

    info = _api("GET", base)
    info.raise_for_status()
    default_branch = info.json()["default_branch"]

    ref = _api("GET", f"{base}/git/ref/heads/{default_branch}")
    ref.raise_for_status()
    head_sha = ref.json()["object"]["sha"]

    # create the working branch (fail clearly if it already exists)
    mk = _api("POST", f"{base}/git/refs",
              json={"ref": f"refs/heads/{branch}", "sha": head_sha})
    if mk.status_code == 422:
        raise ValueError(f"branch '{branch}' already exists on {repo}; pick a new name")
    mk.raise_for_status()

    for path, content in files.items():
        existing = _api("GET", f"{base}/contents/{path}", params={"ref": branch})
        payload = {
            "message": f"{title} ({path})",
            "content": base64.b64encode(content.encode()).decode(),
            "branch": branch,
        }
        if existing.status_code == 200:
            payload["sha"] = existing.json()["sha"]
        put = _api("PUT", f"{base}/contents/{path}", json=payload)
        put.raise_for_status()

    pr = _api("POST", f"{base}/pulls",
              json={"title": title, "body": body,
                    "head": branch, "base": default_branch})
    if pr.status_code >= 400:
        raise ValueError(f"PR creation failed ({pr.status_code}): {pr.text[:200]}")
    data = pr.json()
    return {"pr_number": data["number"], "url": data["html_url"],
            "branch": branch, "repo": repo}
