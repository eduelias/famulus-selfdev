"""famulus-selfdev: let the assistant propose fixes to its own tooling as PRs.

The safety model is the two-part rule the whole fleet uses:

  * This plugin holds a GitHub token but exposes exactly ONE verb — open a PR
    on an allow-listed repo, to a new branch, never to the default branch.
    There is no shell here, so a hijacked prompt can at most open a PR your CI
    and your merge button already gate.
  * The companion shell plugin has a shell but NO token. No single context ever
    holds both a credential and a shell.

Best driven by the escalation tier (a capable model that can actually write a
correct patch), with the always-on local model only *reporting* bugs. Opening a
PR is not gated (the human merge is the gate); it changes nothing you run until
you click merge.
"""
import os

from famulus.plugins import BasePlugin, spec

from . import github

__version__ = "0.1.0"

__all__ = ["SelfDevPlugin"]

# If set, the plugin is a thin client that POSTs to the selfdev sidecar (which
# holds the token). If unset, it calls the GitHub API in-process (dev/tests).
SELFDEV_AGENT_URL = os.environ.get("SELFDEV_AGENT_URL", "")


def _slug(text: str) -> str:
    keep = "".join(c if c.isalnum() else "-" for c in text.lower())
    return "-".join(p for p in keep.split("-") if p)[:40] or "change"


def propose_change(repo: str, title: str, body: str, files: dict,
                   branch: str = "") -> dict:
    branch = branch or f"famulus/{_slug(title)}"
    if SELFDEV_AGENT_URL:
        import httpx
        r = httpx.post(f"{SELFDEV_AGENT_URL.rstrip('/')}/propose",
                       json={"repo": repo, "title": title, "body": body,
                             "files": files, "branch": branch}, timeout=60)
        if r.status_code >= 400:
            raise ValueError(f"selfdev agent error ({r.status_code}): {r.text[:200]}")
        return r.json()
    return github.open_pr(repo, branch, title, body, files)


class SelfDevPlugin(BasePlugin):
    name = "selfdev"
    tools = [
        spec("propose_change",
             "Open a pull request that changes files in one of the assistant's "
             "own plugin repositories. Use to fix a bug you found in your own "
             "tooling. Opens a branch and a PR for the owner to review and "
             "merge — it never changes running code directly. Provide the FULL "
             "new content of each file.",
             {"repo": {"type": "string",
                       "description": "repo name, e.g. famulus-overseerr"},
              "title": {"type": "string"},
              "body": {"type": "string", "description": "what and why"},
              "files": {"type": "object",
                        "description": "map of path -> full new file content"}},
             ["repo", "title", "files"]),
    ]
    # not gated: the PR is harmless until a human merges it; CI runs on it first

    def execute(self, tool: str, args: dict) -> object:
        if tool == "propose_change":
            return propose_change(args["repo"], args["title"],
                                  args.get("body", ""), args["files"],
                                  args.get("branch", ""))
        raise ValueError(f"unknown tool {tool}")
