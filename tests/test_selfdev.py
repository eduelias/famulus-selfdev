import pytest

import famulus_selfdev as sd
from famulus_selfdev import SelfDevPlugin, github


class FakeResp:
    def __init__(self, code, payload=None):
        self.status_code = code
        self._p = payload or {}
        self.text = "err"

    def json(self):
        return self._p

    def raise_for_status(self):
        if self.status_code >= 400:
            raise AssertionError(f"HTTP {self.status_code}")


def test_contract_not_gated():
    p = SelfDevPlugin()
    names = [t["function"]["name"] for t in p.tools]
    assert names == ["propose_change"]
    assert not p.is_gated("propose_change", {})   # human merge is the gate


def test_repo_allowlist_enforced(monkeypatch):
    monkeypatch.setattr(github, "GITHUB_TOKEN", "t")
    monkeypatch.setattr(github, "ALLOWED_REPOS", {"famulus-overseerr"})
    with pytest.raises(ValueError) as e:
        github.open_pr("some-private-repo", "b", "t", "", {"a.py": "x"})
    assert "allow-list" in str(e.value)


def test_missing_token_is_clear(monkeypatch):
    monkeypatch.setattr(github, "GITHUB_TOKEN", "")
    monkeypatch.setattr(github, "ALLOWED_REPOS", {"famulus-shell"})
    with pytest.raises(RuntimeError) as e:
        github.open_pr("famulus-shell", "b", "t", "", {"a.py": "x"})
    assert "SELFDEV_GITHUB_TOKEN" in str(e.value)


def test_open_pr_happy_path(monkeypatch):
    monkeypatch.setattr(github, "GITHUB_TOKEN", "t")
    monkeypatch.setattr(github, "GITHUB_OWNER", "eduelias")
    monkeypatch.setattr(github, "ALLOWED_REPOS", {"famulus-shell"})
    calls = []

    def fake_api(method, path, **kw):
        calls.append((method, path))
        if method == "GET" and path.endswith("/famulus-shell"):
            return FakeResp(200, {"default_branch": "main"})
        if "git/ref/heads/main" in path:
            return FakeResp(200, {"object": {"sha": "base123"}})
        if method == "POST" and path.endswith("/git/refs"):
            return FakeResp(201, {})
        if method == "GET" and "/contents/" in path:
            return FakeResp(404, {})           # new file
        if method == "PUT" and "/contents/" in path:
            return FakeResp(201, {})
        if method == "POST" and path.endswith("/pulls"):
            return FakeResp(201, {"number": 7,
                                  "html_url": "https://github.com/eduelias/famulus-shell/pull/7"})
        raise AssertionError(f"unexpected {method} {path}")

    monkeypatch.setattr(github, "_api", fake_api)
    out = github.open_pr("famulus-shell", "famulus/fix", "Fix bug", "why",
                         {"src/x.py": "new content"})
    assert out["pr_number"] == 7 and "pull/7" in out["url"]
    # it created a branch ref and a PR, and never PUT onto main
    assert ("POST", "/repos/eduelias/famulus-shell/git/refs") in calls
    assert ("POST", "/repos/eduelias/famulus-shell/pulls") in calls


def test_existing_branch_is_rejected(monkeypatch):
    monkeypatch.setattr(github, "GITHUB_TOKEN", "t")
    monkeypatch.setattr(github, "ALLOWED_REPOS", {"famulus-shell"})

    def fake_api(method, path, **kw):
        if method == "GET" and path.endswith("/famulus-shell"):
            return FakeResp(200, {"default_branch": "main"})
        if "git/ref/heads/main" in path:
            return FakeResp(200, {"object": {"sha": "s"}})
        if method == "POST" and path.endswith("/git/refs"):
            return FakeResp(422, {})           # branch exists
        raise AssertionError(f"unexpected {method} {path}")

    monkeypatch.setattr(github, "_api", fake_api)
    with pytest.raises(ValueError) as e:
        github.open_pr("famulus-shell", "dup", "t", "", {"a": "b"})
    assert "already exists" in str(e.value)


def test_plugin_uses_remote_agent_when_configured(monkeypatch):
    monkeypatch.setattr(sd, "SELFDEV_AGENT_URL", "http://selfdev:8080")
    seen = {}

    class R:
        status_code = 200
        def json(self): return {"pr_number": 3, "url": "u", "repo": "famulus-shell"}

    def fake_post(url, json=None, timeout=None):
        seen["url"] = url
        seen["json"] = json
        return R()

    import httpx
    monkeypatch.setattr(httpx, "post", fake_post)
    out = sd.propose_change("famulus-shell", "t", "b", {"a": "x"})
    assert out["pr_number"] == 3
    assert seen["url"] == "http://selfdev:8080/propose"
    assert seen["json"]["repo"] == "famulus-shell"


def test_branch_name_is_slugged():
    # slug logic is deterministic and filesystem/ref-safe
    assert sd._slug("Fix Overseerr status map!") == "fix-overseerr-status-map"
    assert sd._slug("") == "change"
