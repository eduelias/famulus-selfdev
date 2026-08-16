# famulus-selfdev

Lets the assistant **propose fixes to its own plugin code** as pull requests —
so when it hits a bug in one of its tools, it can offer a patch you review and
merge, and the loop closes:

```
famulus-shell (local model) diagnoses a bug → reports it
        │
famulus-selfdev (capable model) writes the fix → opens a PR
        │
your CI runs → you merge → rebuild → the fixed tool ships
```

## The safety rule this plugin embodies

The whole fleet follows one invariant: **no single context ever holds both a
bearer token and a shell.**

- **famulus-selfdev holds a GitHub token** but exposes exactly one verb —
  `propose_change`, which opens a PR on an **allow-listed** repo, to a **new
  branch**, **never** the default branch. There is no shell here.
- **famulus-shell has a shell** but **no token**.

So even if a prompt injection reached either one, the worst outcomes are: a
reviewable PR (selfdev) or a thrashed-but-recoverable service (shell). Neither
can be turned into "read a credential *and* run arbitrary code."

Opening a PR is **not gated** — it changes nothing you run until you click
merge, and CI checks it first. The merge button is the gate.

## Deploy: a dedicated sidecar that holds the token

Run selfdev in its **own container** with the token and no shell tool:

```yaml
  selfdev:
    image: famulus-selfdev            # pip install "famulus-selfdev[server]"
    command: uvicorn famulus_selfdev.server:app --host 0.0.0.0 --port 8080
    environment:
      - SELFDEV_GITHUB_TOKEN=${SELFDEV_GITHUB_TOKEN}
      - SELFDEV_OWNER=eduelias
      - SELFDEV_REPOS=famulus,famulus-shell,famulus-overseerr,famulus-homeassistant,famulus-google,famulus-msgraph,famulus-linkedin,famulus-selfdev
    # NO media mount, NO shell, NO other tokens
```

Then famulus (which does **not** carry the token) talks to it:

```bash
SELFDEV_AGENT_URL=http://selfdev:8080
```

## The GitHub credential

Use a **dedicated machine-user** account added as a collaborator to only the
`famulus-*` repos, or a **fine-grained PAT** scoped to those repos with
**Contents: write** and **Pull requests: write** — never a classic `repo`
token and never account-wide. `SELFDEV_REPOS` is a second, in-process
allow-list on top, so a mis-scoped token still can't reach other repos.

## Who should drive it

Writing a correct patch is exactly what a small local model is worst at. Let
the always-on model *report* bugs and let a capable model (the escalation
tier) author the `propose_change` call. selfdev doesn't care which model calls
it — but you'll get mergeable PRs from the capable one.

## License

Apache-2.0.
