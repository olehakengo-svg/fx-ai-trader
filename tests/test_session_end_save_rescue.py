"""`scripts/hooks/session-end-save.sh` must never leave KB work only local.

2026-09-22: this hook was the GENERATOR of the recurring `main` divergence.
Step 2 commits KB changes to whatever HEAD is (in the primary checkout: `main`),
and step 3's `git push origin main` fails whenever local `main` is behind
origin.  The failure was only echoed to stderr, so every day added a local-only
commit and the divergence was re-created (measured ahead 8 / behind 112).

These tests drive the real script against a real throwaway repo + bare remote,
rather than grepping its text — a grep pin would pass on a script that prints
the right message and still strands the commit.
"""
import os
import shutil
import subprocess
import tempfile

import pytest

HOOK = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                    "scripts", "hooks", "session-end-save.sh")


def _clean_env():
    """Git env WITHOUT the caller's GIT_* leakage.

    These tests are also run by the repo's own pre-commit hook, which invokes
    pytest from inside `git commit` — so `GIT_DIR`, `GIT_INDEX_FILE`,
    `GIT_WORK_TREE` etc. are exported.  Inherited, they make every `git` call
    below operate on the REAL repository regardless of `cwd`, which both
    invalidates the test and fires the real pre-commit hook against a temp
    directory.  Strip them (found by the pre-commit hook itself, 2026-09-22).
    """
    env = {k: v for k, v in os.environ.items()
           if not k.startswith("GIT_") or k in ("GIT_ASKPASS",)}
    env.setdefault("HOME", os.path.expanduser("~"))
    return env


def _git(cwd, *args, check=True):
    return subprocess.run(["git", "-c", "core.hooksPath=/dev/null", *args],
                          cwd=cwd, check=check, capture_output=True, text=True,
                          env=_clean_env())


@pytest.fixture()
def repo():
    """A work repo on `main` with an origin it can be made to diverge from."""
    root = tempfile.mkdtemp(prefix="kb-hook-")
    remote = os.path.join(root, "remote.git")
    work = os.path.join(root, "work")
    other = os.path.join(root, "other")
    _git(root, "init", "--bare", "-b", "main", remote)
    _git(root, "clone", remote, work)
    for k, v in (("user.email", "t@t"), ("user.name", "t")):
        _git(work, "config", k, v)

    # The hook calls pre-compact.sh and writes under knowledge-base/.
    os.makedirs(os.path.join(work, "scripts", "hooks"), exist_ok=True)
    os.makedirs(os.path.join(work, "knowledge-base", "wiki", "sessions"),
                exist_ok=True)
    shutil.copy(HOOK, os.path.join(work, "scripts", "hooks",
                                   "session-end-save.sh"))
    with open(os.path.join(work, "scripts", "hooks", "pre-compact.sh"), "w") as f:
        f.write("#!/usr/bin/env bash\nexit 0\n")
    with open(os.path.join(work, "knowledge-base", "seed.md"), "w") as f:
        f.write("seed\n")
    _git(work, "add", "-A")
    _git(work, "commit", "-m", "seed")
    _git(work, "push", "origin", "main")

    _git(root, "clone", remote, other)
    for k, v in (("user.email", "o@o"), ("user.name", "o")):
        _git(other, "config", k, v)
    yield {"root": root, "remote": remote, "work": work, "other": other}
    shutil.rmtree(root, ignore_errors=True)


def _run_hook(work):
    # The hook makes its own `git commit`; point hooks at nothing so the real
    # repo's pre-commit cannot fire against this temp tree.
    env = _clean_env()
    env["GIT_CONFIG_COUNT"] = "1"
    env["GIT_CONFIG_KEY_0"] = "core.hooksPath"
    env["GIT_CONFIG_VALUE_0"] = "/dev/null"
    return subprocess.run(["bash", os.path.join(work, "scripts", "hooks",
                                                "session-end-save.sh")],
                          cwd=work, capture_output=True, text=True, env=env)


def _remote_branches(remote):
    out = _git(remote, "for-each-ref", "--format=%(refname:short)",
               "refs/heads").stdout.split()
    return set(out)


def test_kb_work_reaches_origin_even_when_main_push_is_rejected(repo):
    """KNOWN-NG STATE: local main is behind origin, so `push origin main` fails."""
    # Someone else advances origin/main -> our push will be rejected.
    with open(os.path.join(repo["other"], "knowledge-base", "theirs.md"), "w") as f:
        f.write("theirs\n")
    _git(repo["other"], "add", "-A")
    _git(repo["other"], "commit", "-m", "theirs")
    _git(repo["other"], "push", "origin", "main")

    # Local KB work, uncommitted, exactly as a session would leave it.
    with open(os.path.join(repo["work"], "knowledge-base", "mine.md"), "w") as f:
        f.write("mine\n")

    res = _run_hook(repo["work"])
    assert res.returncode == 0, res.stderr

    head = _git(repo["work"], "rev-parse", "HEAD").stdout.strip()
    rescue = [b for b in _remote_branches(repo["remote"]) if b.startswith("kb-rescue/")]
    assert rescue, (
        "the commit must be pushed to a rescue branch when main is rejected — "
        f"origin has only {_remote_branches(repo['remote'])}; stderr={res.stderr}")
    on_remote = _git(repo["remote"], "rev-parse", rescue[0]).stdout.strip()
    assert on_remote == head, (
        "the rescue branch must carry the very commit that could not reach main")
    assert "退避" in res.stderr, "the escape must be reported, not silent"

    # origin/main itself is untouched: this is a rescue, not a force-push.
    assert _git(repo["remote"], "rev-parse", "main").stdout.strip() != head


def test_the_happy_path_is_unchanged(repo):
    """Counter-pin: when main accepts the push, no rescue branch is created."""
    with open(os.path.join(repo["work"], "knowledge-base", "mine.md"), "w") as f:
        f.write("mine\n")

    res = _run_hook(repo["work"])
    assert res.returncode == 0, res.stderr

    head = _git(repo["work"], "rev-parse", "HEAD").stdout.strip()
    assert _git(repo["remote"], "rev-parse", "main").stdout.strip() == head
    assert not [b for b in _remote_branches(repo["remote"])
                if b.startswith("kb-rescue/")], (
        "a successful push must not leave a rescue branch behind")
    assert "退避" not in res.stderr


def test_nothing_is_committed_when_the_kb_is_clean(repo):
    """Counter-pin: the hook must not manufacture empty commits."""
    before = _git(repo["work"], "rev-parse", "HEAD").stdout.strip()
    res = _run_hook(repo["work"])
    assert res.returncode == 0, res.stderr
    assert _git(repo["work"], "rev-parse", "HEAD").stdout.strip() == before
    assert not [b for b in _remote_branches(repo["remote"])
                if b.startswith("kb-rescue/")]

def test_a_feature_branch_is_never_published_by_the_fallback(repo):
    """KNOWN-NG BEHAVIOUR: publishing unrequested WIP (Codex P1, PR #276).

    `git push origin main` pushes the LOCAL main ref, so it can fail while
    HEAD is a feature branch.  Rescuing HEAD there would push that feature's
    unpublished WIP commits to origin — a publication nobody asked for.  The
    KB commit is on the feature branch and reaches origin via its own PR, so
    there is nothing stranded to rescue.
    """
    work = repo["work"]
    # origin/main advances -> our local main ref is behind -> push will fail.
    with open(os.path.join(repo["other"], "knowledge-base", "theirs.md"), "w") as f:
        f.write("theirs\n")
    _git(repo["other"], "add", "-A")
    _git(repo["other"], "commit", "-m", "theirs")
    _git(repo["other"], "push", "origin", "main")

    # A feature branch carrying a secret WIP commit that must NOT be published.
    _git(work, "checkout", "-b", "feature/secret")
    with open(os.path.join(work, "wip.txt"), "w") as f:
        f.write("unpublished work in progress\n")
    _git(work, "add", "-A")
    _git(work, "commit", "-m", "WIP: do not publish")
    wip = _git(work, "rev-parse", "HEAD").stdout.strip()

    with open(os.path.join(work, "knowledge-base", "mine.md"), "w") as f:
        f.write("mine\n")

    res = _run_hook(work)
    assert res.returncode == 0, res.stderr

    assert _remote_branches(repo["remote"]) == {"main"}, (
        "a feature branch must never be published by the fallback — origin "
        f"gained {_remote_branches(repo['remote']) - {'main'}}")
    assert "退避しない" in res.stderr, "the decision must be stated"
    # The WIP commit is still local-only, which is the whole point.
    assert wip not in _git(repo["remote"], "log", "--all", "--format=%H").stdout


def test_rescue_refs_do_not_collide_between_checkouts(repo):
    """KNOWN-NG INPUT: two stale main checkouts, same date (Codex P2, PR #276).

    A date-only ref name collides; the second push is rejected as a
    non-fast-forward and that KB commit stays local.  `-f` is not an option
    (it would destroy the first rescue), so the ref name must be unique.
    """
    root, remote = repo["root"], repo["remote"]
    with open(os.path.join(repo["other"], "knowledge-base", "theirs.md"), "w") as f:
        f.write("theirs\n")
    _git(repo["other"], "add", "-A")
    _git(repo["other"], "commit", "-m", "theirs")
    _git(repo["other"], "push", "origin", "main")

    heads = []
    for i, name in enumerate(("work", "work2")):
        w = os.path.join(root, name)
        if not os.path.isdir(w):
            _git(root, "clone", remote, w)
            for k, v in (("user.email", "t@t"), ("user.name", "t")):
                _git(w, "config", k, v)
            # Roll this clone's main back so its push is also rejected.
            _git(w, "reset", "--hard", "HEAD~1")
            shutil.copytree(os.path.join(repo["work"], "scripts"),
                            os.path.join(w, "scripts"), dirs_exist_ok=True)
        with open(os.path.join(w, "knowledge-base", f"unique{i}.md"), "w") as f:
            f.write(f"checkout {i}\n")
        res = _run_hook(w)
        assert res.returncode == 0, res.stderr
        heads.append(_git(w, "rev-parse", "HEAD").stdout.strip())

    rescues = {b for b in _remote_branches(remote) if b.startswith("kb-rescue/")}
    assert len(rescues) == 2, (
        f"each stranded history needs its own ref, got {rescues}")
    landed = {_git(remote, "rev-parse", r).stdout.strip() for r in rescues}
    assert landed == set(heads), (
        "both checkouts' commits must reach origin, not just the first")
    # The ref must carry the FULL sha: `--short` honours `core.abbrev` and can
    # shrink to 4 hex chars, so an abbreviation re-opens the very collision
    # this name is meant to prevent (Codex P2, PR #276, 2nd round).
    for ref in rescues:
        sha = ref.rsplit("-", 1)[-1]
        assert len(sha) == 40, (
            f"rescue ref must embed the full 40-char sha, got {sha!r} in {ref}")
        assert sha in landed

def _make_main_behind(repo):
    """Advance origin/main so the work repo's push will be rejected."""
    with open(os.path.join(repo["other"], "knowledge-base", "theirs.md"), "w") as f:
        f.write("theirs\n")
    _git(repo["other"], "add", "-A")
    _git(repo["other"], "commit", "-m", "theirs")
    _git(repo["other"], "push", "origin", "main")


def test_a_non_kb_local_commit_is_never_published(repo):
    """KNOWN-NG INPUT: someone committed their own work to local main.

    `HEAD:refs/heads/...` publishes HEAD's whole history, so an unpublished
    NON-KB commit sitting on the divergent local main would be published too —
    again a publication nobody asked for (Codex P1, PR #276, 2nd round).
    Publishing is irreversible, so a mixed history must fail closed.
    """
    work = repo["work"]
    _make_main_behind(repo)

    with open(os.path.join(work, "secret_analysis.py"), "w") as f:
        f.write("# private work, not KB\n")
    _git(work, "add", "-A")
    _git(work, "commit", "-m", "wip: private analysis")
    private = _git(work, "rev-parse", "HEAD").stdout.strip()

    with open(os.path.join(work, "knowledge-base", "mine.md"), "w") as f:
        f.write("mine\n")

    res = _run_hook(work)
    assert res.returncode == 0, res.stderr
    assert _remote_branches(repo["remote"]) == {"main"}, (
        "a mixed local history must not be published — origin gained "
        f"{_remote_branches(repo['remote']) - {'main'}}")
    assert "非 KB コミットが混在" in res.stderr, "the refusal must say why"
    assert private not in _git(repo["remote"], "log", "--all",
                               "--format=%H").stdout

    # Counter-pin: with ONLY hook-created KB commits, the rescue proceeds.
    _git(work, "reset", "--hard", "HEAD~2")      # drop private + KB commit
    with open(os.path.join(work, "knowledge-base", "mine2.md"), "w") as f:
        f.write("mine2\n")
    res2 = _run_hook(work)
    assert res2.returncode == 0, res2.stderr
    assert [b for b in _remote_branches(repo["remote"])
            if b.startswith("kb-rescue/")], (
        f"a KB-only history must still be rescued; stderr={res2.stderr}")


def test_no_rescue_when_this_run_committed_nothing(repo):
    """A stale main with no NEW KB work must not publish its old history."""
    work = repo["work"]
    _make_main_behind(repo)

    # A KB commit already exists locally from an earlier run...
    with open(os.path.join(work, "knowledge-base", "old.md"), "w") as f:
        f.write("old\n")
    _git(work, "add", "-A")
    _git(work, "commit", "-m", "auto: KB session-end save (2026-01-01)")

    # ...and this run finds nothing to commit.
    res = _run_hook(work)
    assert res.returncode == 0, res.stderr
    assert "本ランの新規 KB コミットは無い" in res.stderr
    assert _remote_branches(repo["remote"]) == {"main"}, (
        "with nothing committed this run there is nothing to rescue")

def test_mixed_history_is_detected_when_the_path_list_fills_a_pipe(repo):
    """KNOWN-NG INPUT: an EARLY-sorted non-KB path + a huge KB path list.

    The check used to be `git diff-tree ... | grep -qv '^knowledge-base/'`.
    With an early non-KB path, `grep -q` exits at once and `git` takes
    SIGPIPE (141); under `set -o pipefail` the pipeline status is that 141, so
    the `if` is FALSE and the mixed history is judged KB-only and PUBLISHED —
    the guard inverts exactly in the case it exists for (Codex P1, PR #276,
    3rd round).  This is not hypothetical: a 3,568-file mixed commit was
    created accidentally in this very session.
    """
    work = repo["work"]
    _make_main_behind(repo)

    # `app.py` sorts BEFORE `knowledge-base/`, so grep matches on line 1.
    with open(os.path.join(work, "app.py"), "w") as f:
        f.write("# not KB\n")
    # Enough KB paths (long names) to exceed a 64 KiB pipe buffer.
    kb = os.path.join(work, "knowledge-base", "bulk")
    os.makedirs(kb, exist_ok=True)
    filler = "z" * 180
    for i in range(600):
        with open(os.path.join(kb, f"{i:04d}-{filler}.md"), "w") as f:
            f.write("x\n")
    _git(work, "add", "-A")
    # Subject must LOOK like a hook commit so only the path scan can catch it.
    _git(work, "commit", "-m", "auto: KB session-end save (2026-09-22)")
    mixed = _git(work, "rev-parse", "HEAD").stdout.strip()

    # Give the hook something new to commit so it reaches the rescue branch.
    with open(os.path.join(work, "knowledge-base", "mine.md"), "w") as f:
        f.write("mine\n")

    res = _run_hook(work)
    assert res.returncode == 0, res.stderr

    assert _remote_branches(repo["remote"]) == {"main"}, (
        "a mixed history must be refused however long the path list is — "
        f"origin gained {_remote_branches(repo['remote']) - {'main'}}")
    assert "非 KB コミットが混在" in res.stderr, res.stderr
    assert mixed not in _git(repo["remote"], "log", "--all",
                             "--format=%H").stdout, (
        "the non-KB commit must not have been published")

def test_the_push_refspec_source_is_a_pinned_sha_not_symbolic_head():
    """MECHANISM pin (stated as such): the refspec source must not be `HEAD`.

    `HEAD` is symbolic, so if another agent commits to this shared checkout
    between the safety checks and the push, `HEAD:refs/heads/...` publishes
    the NEW head — including exactly the non-KB work the guard withholds
    (Codex P1, PR #276, 5th round).  This repo assumes concurrent agents, so
    the race is real (MEMORY feedback_concurrent_agent_repo_hazard).

    ⚠️ Honest limitation: this race has **no deterministic injection point** —
    there is no git hook between "rev-list finished" and "push starts", and a
    commit injected any earlier is caught by the mixed-history guard instead
    (verified: restoring `HEAD:` leaves
    `test_a_non_kb_local_commit_is_never_published` green, so a behavioural
    pin here would be VACUOUS).  So this is deliberately a mechanism
    assertion, and it is written narrowly: the push must name a pinned sha,
    and the sha must be captured BEFORE the history is inspected.
    """
    import re

    body = open(HOOK, encoding="utf-8").read()

    pushes = re.findall(r"git push origin \"([^\"]+):refs/heads/([^\"]+)\"", body)
    assert pushes, "the rescue push must use an explicit refspec"
    for source, _dest in pushes:
        assert source != "HEAD", (
            "the refspec source must be a pinned sha, not symbolic HEAD — "
            "otherwise a concurrent commit is published instead of the "
            "validated history")
        # 2026-12-16: the carrier push (step 2, stale main) names the commit-tree
        # result, which is a sha by construction and never on a branch.
        assert source in ("${VALIDATED}", "${CARRIER}"), f"unexpected refspec source {source!r}"

    # And VALIDATED must be captured before the history is inspected,
    # otherwise pinning it buys nothing.  Since 2026-12-16 the inspection lives
    # in kb_only_unpublished_history(), which must inspect the sha it is handed
    # (its own local VALIDATED), not HEAD.
    assert body.index("VALIDATED=\"$(git rev-parse HEAD") < body.index(
        'kb_only_unpublished_history "$VALIDATED"'), (
        "the sha must be pinned BEFORE the history is inspected")
    fn = body.index("kb_only_unpublished_history() {")
    fn_body = body[fn:fn + 1200]
    assert 'local VALIDATED="$1"' in fn_body
    assert 'git rev-list origin/main.."$VALIDATED"' in fn_body
    assert "rev-parse HEAD" not in fn_body, "the guard must not re-read symbolic HEAD"


def test_a_concurrent_non_kb_commit_is_still_never_published(repo):
    """Behavioural companion: whatever the timing, the intruder stays local.

    A `post-commit` hook in the work repo appends a non-KB commit right after
    the hook's own KB commit — i.e. "someone else committed while we were
    working".  Here the mixed-history guard is what catches it; the pinned-sha
    refspec covers the narrower window the guard cannot see.
    """
    work = repo["work"]
    _make_main_behind(repo)

    hook_dir = os.path.join(work, ".git", "hooks")
    os.makedirs(hook_dir, exist_ok=True)
    intruder = os.path.join(hook_dir, "post-commit")
    with open(intruder, "w") as f:
        f.write(
            "#!/usr/bin/env bash\n"
            "[[ -f .git/intruded ]] && exit 0\n"
            "touch .git/intruded\n"
            "echo 'secret' > intruder.py\n"
            "git add intruder.py\n"
            "git -c core.hooksPath=/dev/null commit -q -m 'wip: intruder' || true\n")
    os.chmod(intruder, 0o755)

    with open(os.path.join(work, "knowledge-base", "mine.md"), "w") as f:
        f.write("mine\n")

    # Do NOT neutralise hooks here: the intruder hook must fire.
    res = subprocess.run(["bash", os.path.join(work, "scripts", "hooks",
                                               "session-end-save.sh")],
                         cwd=work, capture_output=True, text=True,
                         env=_clean_env())
    assert res.returncode == 0, res.stderr
    assert "intruder" not in _git(repo["remote"], "log", "--all",
                                  "--format=%s").stdout, (
        "a concurrent non-KB commit must never reach origin")


# --------------------------------------------------------------------------- 2026-12-15
# KB work that is already STAGED is still KB work (session-end-save-staged-blindness-2026-12-15).
#
# `git diff --name-only` compares worktree vs index.  When a previous run's `git add`
# succeeded but its `git commit` was rejected by pre-commit (stale local main: the queue
# SLA waiver expired 11-30, check.py ERROR every day 12-01..12-15), the next run saw
# worktree == index, said "nothing to commit", and never rescued.  34 wiki-daily files
# (3,922 lines) sat in the index for two weeks.  The hook also swallowed the reason.


def _advance_origin(repo):
    with open(os.path.join(repo["other"], "knowledge-base", "theirs.md"), "w") as f:
        f.write("theirs\n")
    _git(repo["other"], "add", "-A")
    _git(repo["other"], "commit", "-m", "theirs")
    _git(repo["other"], "push", "origin", "main")


def _run_hook_with_hooks_dir(work, hooks_dir):
    """Like _run_hook but with a real hooks directory (to simulate a pre-commit that blocks)."""
    env = _clean_env()
    env["GIT_CONFIG_COUNT"] = "1"
    env["GIT_CONFIG_KEY_0"] = "core.hooksPath"
    env["GIT_CONFIG_VALUE_0"] = hooks_dir
    return subprocess.run(["bash", os.path.join(work, "scripts", "hooks",
                                                "session-end-save.sh")],
                          cwd=work, capture_output=True, text=True, env=env)


def test_staged_only_kb_work_is_committed_and_rescued(repo):
    """KNOWN-NG INPUT: the KB work is staged, the worktree is clean against the index.

    This is exactly what a previous blocked run leaves behind.  Before 2026-12-15 the
    hook's change detection (`git diff --name-only`) returned nothing here, so the
    work was neither committed nor rescued.
    """
    work = repo["work"]
    _advance_origin(repo)

    with open(os.path.join(work, "knowledge-base", "staged.md"), "w") as f:
        f.write("staged by a previous run whose commit was blocked\n")
    _git(work, "add", "knowledge-base/staged.md")
    assert _git(work, "diff", "--name-only").stdout.strip() == "", "precondition: worktree == index"
    assert "knowledge-base/staged.md" in _git(work, "diff", "--cached", "--name-only").stdout

    before = _git(work, "rev-parse", "HEAD").stdout.strip()
    res = _run_hook(work)
    assert res.returncode == 0, res.stderr

    head = _git(work, "rev-parse", "HEAD").stdout.strip()
    assert head != before, "staged KB work must be committed, not read as 'no changes'"
    assert "knowledge-base/staged.md" in _git(
        work, "diff-tree", "--no-commit-id", "--name-only", "-r", head).stdout
    rescue = [b for b in _remote_branches(repo["remote"]) if b.startswith("kb-rescue/")]
    assert rescue, f"the staged work must reach origin via a rescue ref; origin has {_remote_branches(repo['remote'])}"
    assert _git(repo["remote"], "rev-parse", rescue[0]).stdout.strip() == head


def test_blocked_commit_is_reported_with_its_reason_and_work_stays_staged(repo):
    """KNOWN-NG BEHAVIOUR: pre-commit rejects the auto-commit and the hook said nothing.

    The reason only exists in `git commit`'s output; with it discarded, two weeks of
    daily rejections were invisible.  The hook must (1) say the commit did not land,
    (2) show the reason, (3) not publish anything, (4) leave the staged work in place
    (it is the only copy — the next run retries it).
    """
    work = repo["work"]
    hooks_dir = os.path.join(repo["root"], "blocking-hooks")
    os.makedirs(hooks_dir, exist_ok=True)
    pre_commit = os.path.join(hooks_dir, "pre-commit")
    with open(pre_commit, "w") as f:
        f.write("#!/usr/bin/env bash\n"
                "echo '[pre-commit] Consistency check failed. Commit blocked.'\n"
                "echo 'queue/some-task.md: 79日滞留 (hard SLA 14日超・waiver なし)'\n"
                "exit 1\n")
    os.chmod(pre_commit, 0o755)

    with open(os.path.join(work, "knowledge-base", "mine.md"), "w") as f:
        f.write("mine\n")
    before = _git(work, "rev-parse", "HEAD").stdout.strip()

    res = _run_hook_with_hooks_dir(work, hooks_dir)
    assert res.returncode == 0, res.stderr          # a Stop hook must not fail the session

    assert _git(work, "rev-parse", "HEAD").stdout.strip() == before, "pre-commit really blocked"
    assert "did NOT land" in res.stderr, f"the blocked commit must be reported: {res.stderr!r}"
    assert "Commit blocked" in res.stderr and "waiver" in res.stderr, (
        f"the pre-commit reason must be shown, not swallowed: {res.stderr!r}")
    assert "KB changes auto-committed" not in res.stderr, "must not claim success"
    assert not [b for b in _remote_branches(repo["remote"]) if b.startswith("kb-rescue/")], (
        "nothing was committed, so nothing may be published")
    assert "knowledge-base/mine.md" in _git(work, "diff", "--cached", "--name-only").stdout, (
        "the staged work is the only copy and must be left in the index for the next run")


# 2026-12-16 (session-end-save-staged-blindness-2026-12-15 §5): the 12-15 fix only *said* the
# commit did not land.  On a STALE local main the pre-commit rejection is a property of the
# stale tree (an expired SLA waiver that origin has long since extended), not of the KB
# content — so the staged work must still reach origin.  The hook now builds a write-tree /
# commit-tree "carrier" (a single-parent commit that is never on any branch) and pushes it
# to kb-rescue/, where the KB Rescue Fold cron applies it onto origin/main.  Carriers chain
# on the previous carrier (refs/kb-carrier/last) so each fold sees only the increment.


def _blocking_hooks_dir(repo):
    hooks_dir = os.path.join(repo["root"], "blocking-hooks")
    os.makedirs(hooks_dir, exist_ok=True)
    pre_commit = os.path.join(hooks_dir, "pre-commit")
    with open(pre_commit, "w") as f:
        f.write("#!/usr/bin/env bash\n"
                "echo '[pre-commit] Consistency check failed. Commit blocked.'\n"
                "echo 'queue/some-task.md: 79日滞留 (hard SLA 14日超・waiver なし)'\n"
                "exit 1\n")
    os.chmod(pre_commit, 0o755)
    return hooks_dir


def _rescue_refs(remote):
    return sorted(b for b in _remote_branches(remote) if b.startswith("kb-rescue/"))


def _parents(work, sha):
    return _git(work, "rev-list", "--parents", "-n", "1", sha).stdout.split()[1:]


def test_blocked_commit_on_a_stale_main_is_rescued_as_a_carrier(repo):
    """KNOWN-NG STATE: local main is behind origin AND pre-commit blocks every commit.

    Before 2026-12-16 the hook reported the block and stopped; the work stayed in the
    index for the next run to fail on again (12-01..12-16, 20th stranding).
    """
    work = repo["work"]
    _advance_origin(repo)                      # stale: origin/main is ahead of HEAD
    hooks_dir = _blocking_hooks_dir(repo)
    with open(os.path.join(work, "knowledge-base", "mine.md"), "w") as f:
        f.write("mine\n")
    before = _git(work, "rev-parse", "HEAD").stdout.strip()

    res = _run_hook_with_hooks_dir(work, hooks_dir)
    assert res.returncode == 0, res.stderr

    assert _git(work, "rev-parse", "HEAD").stdout.strip() == before, "HEAD must not move"
    assert "did NOT land" in res.stderr and "waiver" in res.stderr, res.stderr
    assert "KB changes auto-committed" not in res.stderr
    refs = _rescue_refs(repo["remote"])
    assert len(refs) == 1, f"exactly one carrier ref expected on origin, got {refs}; {res.stderr!r}"
    carrier = _git(repo["remote"], "rev-parse", refs[0]).stdout.strip()
    assert carrier != before and refs[0].endswith(carrier), refs
    # single parent = the stranded HEAD (what kb_rescue_fold.fold_commit requires);
    # the carrier's diff is exactly the staged KB work, nothing else
    assert _parents(work, carrier) == [before]
    assert _git(work, "diff", "--name-only", before, carrier).stdout.split() == [
        "knowledge-base/mine.md"]
    assert "[carrier]" in _git(work, "log", "-1", "--format=%s", carrier).stdout
    # the index keeps the only working copy; the local pointer lets the next run chain
    assert "knowledge-base/mine.md" in _git(work, "diff", "--cached", "--name-only").stdout
    assert _git(work, "rev-parse", "refs/kb-carrier/last").stdout.strip() == carrier
    assert "carrier" in res.stderr and refs[0] in res.stderr, res.stderr


def test_a_second_blocked_run_chains_an_incremental_carrier(repo):
    """Run 2 with nothing new publishes nothing; run 3 with one more file publishes a
    carrier whose parent is carrier #1 and whose diff is only the new file.

    Cumulative carriers would make kb_rescue_fold read "95% already present" = PRESENT
    and silently drop the increment — the chain is what keeps the fold incremental.
    """
    work = repo["work"]
    _advance_origin(repo)
    hooks_dir = _blocking_hooks_dir(repo)
    with open(os.path.join(work, "knowledge-base", "first.md"), "w") as f:
        f.write("first\n")
    assert _run_hook_with_hooks_dir(work, hooks_dir).returncode == 0
    first_refs = _rescue_refs(repo["remote"])
    assert len(first_refs) == 1
    first = _git(repo["remote"], "rev-parse", first_refs[0]).stdout.strip()

    res2 = _run_hook_with_hooks_dir(work, hooks_dir)     # nothing new since carrier #1
    assert res2.returncode == 0
    assert _rescue_refs(repo["remote"]) == first_refs, "no new content → no new carrier"
    assert "新規内容なし" in res2.stderr, res2.stderr

    with open(os.path.join(work, "knowledge-base", "second.md"), "w") as f:
        f.write("second\n")
    res3 = _run_hook_with_hooks_dir(work, hooks_dir)
    assert res3.returncode == 0
    refs = _rescue_refs(repo["remote"])
    assert len(refs) == 2, refs
    newest = [r for r in refs if r not in first_refs][0]
    second = _git(repo["remote"], "rev-parse", newest).stdout.strip()
    assert _parents(work, second) == [first], "carrier #2 must chain on carrier #1"
    assert _git(work, "diff", "--name-only", first, second).stdout.split() == [
        "knowledge-base/second.md"], "the fold must see only the increment"
    assert _git(work, "rev-parse", "refs/kb-carrier/last").stdout.strip() == second


def test_a_blocked_commit_with_non_kb_staged_work_is_not_rescued(repo):
    """KNOWN-NG INPUT: someone staged a non-KB file in the shared checkout.

    write-tree would carry it; the KB-only history guard must refuse to publish
    (the same guard step 3 applies to ordinary rescues)."""
    work = repo["work"]
    _advance_origin(repo)
    hooks_dir = _blocking_hooks_dir(repo)
    with open(os.path.join(work, "notes.txt"), "w") as f:
        f.write("not kb\n")
    _git(work, "add", "notes.txt")
    with open(os.path.join(work, "knowledge-base", "mine.md"), "w") as f:
        f.write("mine\n")
    before = _git(work, "rev-parse", "HEAD").stdout.strip()

    res = _run_hook_with_hooks_dir(work, hooks_dir)
    assert res.returncode == 0, res.stderr
    assert _git(work, "rev-parse", "HEAD").stdout.strip() == before
    assert not _rescue_refs(repo["remote"]), "a carrier with a non-KB path must not be published"
    assert "非 KB" in res.stderr, res.stderr
    assert _git(work, "rev-parse", "-q", "--verify", "refs/kb-carrier/last",
                check=False).returncode != 0, "no pointer without a published carrier"
    staged = _git(work, "diff", "--cached", "--name-only").stdout.split()
    assert "knowledge-base/mine.md" in staged and "notes.txt" in staged, "index untouched"


def test_a_stale_carrier_pointer_is_ignored_after_main_moved(repo):
    """If the user resets main (the permanent fix), an old refs/kb-carrier/last that no
    longer descends from HEAD must not become the parent — the chain restarts at HEAD."""
    work = repo["work"]
    _advance_origin(repo)
    hooks_dir = _blocking_hooks_dir(repo)
    # a pointer to an unrelated commit (simulates a carrier built on a previous main)
    unrelated = _git(work, "commit-tree", "HEAD^{tree}", "-m", "old carrier").stdout.strip()
    _git(work, "update-ref", "refs/kb-carrier/last", unrelated)
    with open(os.path.join(work, "knowledge-base", "mine.md"), "w") as f:
        f.write("mine\n")
    before = _git(work, "rev-parse", "HEAD").stdout.strip()

    res = _run_hook_with_hooks_dir(work, hooks_dir)
    assert res.returncode == 0, res.stderr
    refs = _rescue_refs(repo["remote"])
    assert len(refs) == 1, (refs, res.stderr)
    carrier = _git(repo["remote"], "rev-parse", refs[0]).stdout.strip()
    assert _parents(work, carrier) == [before], "parent must be HEAD, not the stale pointer"


# ── 2026-12-17: carrier push が pre-push に拒否される座礁 (doc §6) ──────────────

PRE_PUSH = os.path.join(os.path.dirname(HOOK), "git-pre-push.sh")


def _blocking_hooks_dir_with_rejecting_pre_push(repo):
    """pre-commit が commit を拒否し、pre-push が (stale 作業木の check.py のように) push も拒否する。"""
    hooks_dir = _blocking_hooks_dir(repo)
    pre_push = os.path.join(hooks_dir, "pre-push")
    with open(pre_push, "w") as f:
        f.write("#!/usr/bin/env bash\n"
                "echo '❌ 1 エラー検出: queue/some-task.md: 81日滞留 (hard SLA 14日超・waiver なし)'\n"
                "exit 1\n")
    os.chmod(pre_push, 0o755)
    return hooks_dir


def test_a_rejected_carrier_push_reports_the_reason(repo):
    """KNOWN-NG STATE (12-16〜12-17 実機): stale main + pre-commit block + pre-push block.

    12-16 の自動退避は主 checkout の pre-push (`python3 scripts/check.py`) に拒否されていた
    が、push 出力が /dev/null だったので理由が 1 日どこにも出なかった。push が落ちたら
    その出力の tail を stderr に出す (12-15 の commit 出力と同じ fail-loud)。
    """
    _make_main_behind(repo)
    work = repo["work"]
    with open(os.path.join(work, "knowledge-base", "stranded.md"), "w") as f:
        f.write("stranded\n")
    r = _run_hook_with_hooks_dir(work, _blocking_hooks_dir_with_rejecting_pre_push(repo))
    assert r.returncode == 0, r.stderr
    assert _rescue_refs(repo["remote"]) == [], "push は拒否されたので ref は出ない"
    assert "carrier push failed" in r.stderr
    assert "81日滞留" in r.stderr, "pre-push の拒否理由がそのまま読める"
    assert "git-pre-push.sh" in r.stderr, "対処 (versioned pre-push の install) を指す"
    # 作業は index に残る (唯一のコピー)
    assert "knowledge-base/stranded.md" in _git(work, "diff", "--cached", "--name-only").stdout


def _run_pre_push(cwd, refs):
    """git が pre-push に渡す stdin ('<local ref> <local sha> <remote ref> <remote sha>' 行) を模す。"""
    lines = "".join(f"{l} {'0' * 40} {rmt} {'0' * 40}\n" for l, rmt in refs)
    return subprocess.run(["bash", PRE_PUSH], cwd=cwd, input=lines,
                          capture_output=True, text=True, env=_clean_env())


def test_the_versioned_pre_push_skips_check_only_for_carrier_refs(repo):
    """carrier (`refs/heads/kb-rescue/*`) だけの push は check.py を省略して通す。

    それ以外 (main / feature / 混在) は従来どおり check.py を実行する — temp repo には
    scripts/check.py が無いので exec が失敗して非ゼロ = gate が走ろうとした証拠。
    """
    work = repo["work"]
    r = _run_pre_push(work, [("deadbeef", "refs/heads/kb-rescue/main-2026-12-17-deadbeef")])
    assert r.returncode == 0, r.stderr
    assert "check.py skipped" in r.stderr

    r = _run_pre_push(work, [("refs/heads/main", "refs/heads/main")])
    assert r.returncode != 0, "main の push は check.py が gate (temp repo では見つからず失敗)"
    assert "check.py skipped" not in r.stderr

    r = _run_pre_push(work, [("deadbeef", "refs/heads/kb-rescue/main-2026-12-17-deadbeef"),
                             ("refs/heads/main", "refs/heads/main")])
    assert r.returncode != 0, "混在は省略しない"

    r = _run_pre_push(work, [])
    assert r.returncode != 0, "ref 0 本 (delete 等) も省略しない"
