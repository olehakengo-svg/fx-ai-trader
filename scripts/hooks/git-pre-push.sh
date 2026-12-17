#!/usr/bin/env bash
# pre-push (versioned source; installed copy = .git/hooks/pre-push, worktree 共有)
#
# 従来 (2026-04-09 手置き、未管理): `python3 scripts/check.py` を無条件に実行。
#
# 🔴 2026-12-17 (rule:R3、[[session-end-save-staged-blindness-2026-12-15]] §6):
#   座礁した主 checkout (stale main) では check.py が **作業木の時変 ERROR** (失効 SLA
#   waiver / queue 滞留) で落ちるため、session-end-save.sh が作る carrier
#   (`refs/heads/kb-rescue/*`、index の KB-only patch 運搬体) の push まで拒否され、
#   12-16 の自動退避 (PR #421) は一度も origin に届かなかった。「stale には届かない」
#   構造の 3 例目 (waiver → pre-commit / hook ファイル / pre-push)。
#   carrier の検証は設計上 fold 側 (kb-rescue-fold.yml: fresh clone の origin/main で
#   `git apply --3way` + 行頭 marker 検査 + CI) で行うので、push される ref が **全て**
#   `refs/heads/kb-rescue/*` のときだけ check.py を省略する。それ以外 (main / feature
#   branch / 混在) は従来どおり check.py が gate。
set -uo pipefail
cd "$(git rev-parse --show-toplevel)" || exit 1

ANY=0
ONLY_CARRIER=1
while read -r _local_ref _local_sha remote_ref _remote_sha; do
    [[ -z "${remote_ref:-}" ]] && continue
    ANY=1
    case "$remote_ref" in
        refs/heads/kb-rescue/*) ;;
        *) ONLY_CARRIER=0 ;;
    esac
done

if [[ "$ANY" == "1" ]] && [[ "$ONLY_CARRIER" == "1" ]]; then
    echo "[pre-push] kb-rescue/* carrier ref only — scripts/check.py skipped (検証は fold 側: kb-rescue-fold.yml が fresh clone で apply + marker + CI)" >&2
    exit 0
fi

exec python3 scripts/check.py
