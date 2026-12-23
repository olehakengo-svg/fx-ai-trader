"""Pin: every third-party GitHub Action used by .github/workflows/*.yml is
referenced by a full 40-hex commit SHA (immutable), never by a mutable tag
such as ``@v4`` / ``@v5`` (rule:R3, 2026-12-23).

Why: the workflows hold secrets (PAT_TOKEN / DISCORD_*_WEBHOOK_URL /
ANTHROPIC_API_KEY). A mutable tag can be re-pointed upstream, so a tag-pinned
``uses:`` is a supply-chain surface the repo cannot observe. semgrep flagged
this as a WARNING on every workflow; ci.yml was already SHA-pinned, the
scheduled monitoring workflows were not.

Also pins: one action -> one SHA across the whole repo (no version drift
between workflows), and each SHA line carries a ``# vX.Y.Z`` comment so the
human-readable version survives next to the hash.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = sorted((ROOT / ".github" / "workflows").glob("*.yml"))

USES_RE = re.compile(r"^\s*-?\s*uses:\s*(?P<ref>\S+)(?P<rest>.*)$")
PINNED_RE = re.compile(
    r"^(?P<action>[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)@(?P<sha>[0-9a-f]{40})$"
)
VERSION_COMMENT_RE = re.compile(r"#\s*v\d+(\.\d+){1,2}\b")


def _uses_lines():
    for wf in WORKFLOWS:
        for lineno, line in enumerate(wf.read_text().splitlines(), 1):
            m = USES_RE.match(line)
            if m:
                yield wf.name, lineno, m.group("ref"), m.group("rest")


def test_workflow_files_exist():
    assert WORKFLOWS, "no workflow files found"
    assert any(True for _ in _uses_lines()), "no `uses:` lines found"


@pytest.mark.parametrize("wf,lineno,ref,rest", list(_uses_lines()))
def test_every_uses_is_sha_pinned(wf, lineno, ref, rest):
    if ref.startswith("./"):
        pytest.skip("local composite action")
    m = PINNED_RE.match(ref)
    assert m, f"{wf}:{lineno} `uses: {ref}` is not pinned to a 40-hex commit SHA"
    assert VERSION_COMMENT_RE.search(rest), (
        f"{wf}:{lineno} `uses: {ref}` lacks a `# vX.Y.Z` version comment"
    )


def test_one_sha_per_action_across_repo():
    seen: dict[str, set[str]] = {}
    for _wf, _ln, ref, _rest in _uses_lines():
        m = PINNED_RE.match(ref)
        if not m:
            continue
        seen.setdefault(m.group("action"), set()).add(m.group("sha"))
    drift = {a: s for a, s in seen.items() if len(s) > 1}
    assert not drift, f"same action pinned to multiple SHAs: {drift}"


# ---- positive controls: the regexes must reject what we mean them to ----

@pytest.mark.parametrize(
    "bad",
    [
        "actions/checkout@v4",
        "actions/setup-python@v5",
        "actions/checkout@v4.3.1",
        "actions/checkout@main",
        "actions/checkout@34e11487",  # short SHA is still mutable-ish / ambiguous
    ],
)
def test_pinned_regex_rejects_mutable_refs(bad):
    assert PINNED_RE.match(bad) is None


def test_pinned_regex_accepts_full_sha():
    assert PINNED_RE.match(
        "actions/checkout@34e114876b0b11c390a56381ad16ebd13914f8d5"
    )
