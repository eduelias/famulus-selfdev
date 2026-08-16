"""The selfdev sidecar: the only process that holds the GitHub token.

Runs in its own container with the token in its environment and NO shell tool
present. famulus talks to it over the compose network:

    uvicorn famulus_selfdev.server:app --host 0.0.0.0 --port 8080

Exposes exactly one action — open a PR on an allow-listed repo — so even if a
request reaching it were adversarial, the ceiling is a reviewable PR.
"""
from fastapi import FastAPI, Request, Response

from . import github

app = FastAPI(title="famulus-selfdev-agent")


@app.get("/health")
async def health():
    return {"ok": True, "repos": sorted(github.ALLOWED_REPOS)}


@app.post("/propose")
async def propose(request: Request):
    data = await request.json()
    try:
        return github.open_pr(
            data["repo"], data["branch"], data["title"],
            data.get("body", ""), data["files"])
    except (ValueError, RuntimeError) as e:
        return Response(str(e), status_code=400)
