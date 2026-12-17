#!/usr/bin/env bash
# Stop Hook — セッション終了時のKB書込
# 1. session logのコミット自動追記を確認
# 2. 未コミットのKB変更があればauto-commit
# 3. git push（KB変更の永続化）
set -uo pipefail

ROOT="$(git rev-parse --show-toplevel 2>/dev/null || echo ".")"
KB="$ROOT/knowledge-base"
TODAY=$(date +%Y-%m-%d)

# 1. pre-compact.sh を実行（session log生成/更新）
# v8.9: stdout も抑制（JSON出力を汚染しないように）
bash "$ROOT/scripts/hooks/pre-compact.sh" >/dev/null 2>/dev/null || true

# 1.5 Stub detection (2026-05-26): 当日 session が placeholder + ≤1 commit のままなら警告
# 詳細: knowledge-base/wiki/sessions/_index.md の 3-tier 分類
TODAY_SESSION="$KB/wiki/sessions/${TODAY}-session.md"
if [[ -f "$TODAY_SESSION" ]]; then
    if grep -q "Claudeが記入" "$TODAY_SESSION" 2>/dev/null; then
        # grep -c は不一致時に "0" を出力して exit 1 する — || echo だと "0\n0" になり [[ が壊れる
        SESSION_COMMITS=$(grep -cE "^[0-9]+\. " "$TODAY_SESSION" 2>/dev/null || true)
        if [[ "${SESSION_COMMITS:-0}" -le 1 ]]; then
            echo "⚠️  STUB WARNING: ${TODAY}-session.md は placeholder のまま + commit≤1。Tier 3 stub になります (KB graph noise)。" >&2
            echo "   → narrative を書くか、commit を増やすか、削除候補として _index.md に追加してください" >&2
            echo "   詳細: knowledge-base/wiki/sessions/_index.md" >&2
        fi
    fi
fi

# --- helper (2026-12-16): sha の origin/main 未公開履歴が「hook が作った KB-only コミットだけ」か。
# 結果は変数 MIXED (0 = KB-only、1 = 混在 or 検査不能 ⇒ 公開しない、fail-closed)。
# step 3 の退避と step 2 の carrier (下記) の両方が同じ検査を通る。
#
# 🔴 **パイプで書いてはいけない** (Codex P1, PR #276)。
# `git diff-tree ... | grep -qv '^knowledge-base/'` は、非 KB パスが早い位置にあり後続 KB
# パスがパイプバッファを埋めるほど多いとき、`grep -q` が先に exit して `git` が
# **SIGPIPE (141)** を受ける。このスクリプトは `pipefail` なのでパイプライン status が
# 141 = 非ゼロになり、**`if` は偽** ⇒ **混在履歴を「KB だけ」と判定して publish する** =
# ガードが存在意義そのものの場面で反転する (PR #276 当時に実際に作ってしまった 3,568 files
# の混在コミットがまさにこの形)。⇒ パイプを使わず変数に取ってシェルで走査する。
# 検査する sha は呼び出し側が **固定** して渡す (`HEAD` は symbolic、TOCTOU — PR #276)。
kb_only_unpublished_history() {
    local VALIDATED="$1"
    local UNPUBLISHED C SUBJ PATHS F
    MIXED=0
    UNPUBLISHED="$(git rev-list origin/main.."$VALIDATED" 2>/dev/null || echo FAIL)"
    [[ -z "$VALIDATED" ]] && UNPUBLISHED=FAIL
    if [[ "$UNPUBLISHED" == "FAIL" ]]; then
        MIXED=1                     # 比較できない = 検査不能 ⇒ 公開しない
        return 0
    fi
    for C in $UNPUBLISHED; do
        SUBJ="$(git log -1 --format=%s "$C" 2>/dev/null || echo '')"
        case "$SUBJ" in
            "auto: KB session-end save"*) ;;
            *) MIXED=1; return 0 ;;
        esac
        # KB 以外のパスに触っていないことも確認する (subject は自称)。
        PATHS="$(git diff-tree --no-commit-id --name-only -r "$C" 2>/dev/null || echo '')"
        if [[ -z "$PATHS" ]]; then
            MIXED=1; return 0           # 検査不能 ⇒ 公開しない
        fi
        while IFS= read -r F; do
            [[ -z "$F" ]] && continue
            case "$F" in
                knowledge-base/*) ;;
                *) MIXED=1 ;;
            esac
        done <<< "$PATHS"
        [[ "$MIXED" == "1" ]] && return 0
    done
    return 0
}
CARRIER_PUSHED=0

# 2. 未コミットのKB変更をauto-commit
#
# 🔴 2026-12-15: **index に staged のまま残った KB work を「変更なし」と読んでいた**
# ([[session-end-save-staged-blindness-2026-12-15]])。`git diff --name-only` は
# worktree vs index なので、前 run の `git add` 後に `git commit` が pre-commit で
# 拒否される (座礁 main の失効 waiver → check.py ERROR、12-01〜12-15 毎日) と、
# 次 run 以降は worktree == index = 「KB 変更なし」→ 退避もしない。wiki-daily の
# 成果物 34 ファイル 3,922 行が 2 週間 index に座礁した。index vs HEAD も数える。
KB_CHANGES=$(git diff --name-only -- "$KB/" 2>/dev/null || true)
KB_STAGED=$(git diff --cached --name-only -- "$KB/" 2>/dev/null || true)
KB_UNTRACKED=$(git ls-files --others --exclude-standard -- "$KB/" 2>/dev/null || true)

KB_COMMIT_SUBJECT="auto: KB session-end save (${TODAY})"
COMMITTED_THIS_RUN=0
if [[ -n "$KB_CHANGES" ]] || [[ -n "$KB_STAGED" ]] || [[ -n "$KB_UNTRACKED" ]]; then
    HEAD_BEFORE="$(git rev-parse HEAD 2>/dev/null || echo none)"
    git add "$KB/" >/dev/null 2>/dev/null || true
    # commit の出力は捨てない — pre-commit が拒否した理由 (check.py ERROR 等) が
    # ここにしか出ない。拒否は exit 0 でも起きる (下の HEAD 比較が真の判定)。
    COMMIT_OUTPUT="$(git commit -m "${KB_COMMIT_SUBJECT}

Co-Authored-By: Claude Opus 4.6 (1M context) <noreply@anthropic.com>" 2>&1 || true)"
    # "exit 0" は commit 成功を意味しない (pre-commit の Commit blocked も 0)
    [[ "$(git rev-parse HEAD 2>/dev/null || echo none)" != "$HEAD_BEFORE" ]] \
        && COMMITTED_THIS_RUN=1

    if [[ "$COMMITTED_THIS_RUN" == "1" ]]; then
        echo "KB changes auto-committed" >&2
    else
        # 🔴 commit が着地しなかった = KB work は **index に staged のまま座礁** する
        # (worktree には差分が無いので、理由を出さないと次に誰も気づかない)。
        STRANDED_N=0
        while IFS= read -r F; do
            [[ -n "$F" ]] && STRANDED_N=$((STRANDED_N + 1))
        done <<< "$(git diff --cached --name-only -- "$KB/" 2>/dev/null || true)"
        echo "🔴 KB auto-commit did NOT land — ${STRANDED_N} KB file(s) stay staged in the index (pre-commit blocked? HEAD=${HEAD_BEFORE:0:9}). Reason (tail):" >&2
        printf '%s\n' "$COMMIT_OUTPUT" | tail -n 8 >&2
        echo "   → 次 run は staged を KB work として再試行する (docs: [[session-end-save-staged-blindness-2026-12-15]])" >&2

        # 🔴 2026-12-16 (doc §5): 「言う」だけでは座礁は解けない — 12-15 の修理後も 12-14/12-15
        # の成果物が同じ index に積まれた (しかも座礁 checkout の hook ファイル自体が stale で
        # 修理が走っていなかった)。**座礁 main** (origin/main が HEAD の祖先でない = step 3 の
        # push が落ちる状態) では、pre-commit の拒否は stale な作業木の **時変 ERROR** (失効
        # waiver / queue SLA) であって KB 内容の拒否ではない。index の内容を `write-tree` →
        # `commit-tree` で **patch 運搬体 (carrier)** にし、step 3 と同じ公開面 (`kb-rescue/`
        # ref、同じ KB-only 履歴検査) へ退避する。畳むのは cron の tools/kb_rescue_fold.py
        # (fresh clone の origin/main 上で `git apply --3way`、行頭 marker 検査、CI が検証 =
        # 検証は carrier ではなく fold 側で行われる)。carrier は **前回の carrier に鎖で繋ぐ**
        # (ローカル ref refs/kb-carrier/last) — fold が見る diff が増分だけになり、累積 patch が
        # 「追加行の 95% は既に target にある」= PRESENT と誤読されて増分を落とすのを防ぐ。
        # 非 stale な main での拒否 (= 内容そのものの問題) は従来どおり何も公開しない。
        BRANCH_NOW="$(git rev-parse --abbrev-ref HEAD 2>/dev/null || echo HEAD)"
        git fetch --quiet origin main >/dev/null 2>/dev/null || true
        if [[ "$BRANCH_NOW" == "main" ]] && ! git merge-base --is-ancestor origin/main "$HEAD_BEFORE" 2>/dev/null; then
            CARRIER_PARENT="$HEAD_BEFORE"
            LAST_CARRIER="$(git rev-parse -q --verify refs/kb-carrier/last 2>/dev/null || echo '')"
            # 前回 carrier が今の HEAD の子孫のときだけ鎖にする (user が main を reset したら HEAD から)
            if [[ -n "$LAST_CARRIER" ]] && git merge-base --is-ancestor "$HEAD_BEFORE" "$LAST_CARRIER" 2>/dev/null; then
                CARRIER_PARENT="$LAST_CARRIER"
            fi
            TREE="$(git write-tree 2>/dev/null || echo '')"
            if [[ -z "$TREE" ]]; then
                echo "   carrier: write-tree failed (unmerged index?) — 退避しない" >&2
            elif git diff --quiet "$CARRIER_PARENT" "$TREE" 2>/dev/null; then
                echo "   carrier: 前回 carrier ${CARRIER_PARENT:0:9} から新規内容なし — 退避しない" >&2
            else
                CARRIER="$(git commit-tree "$TREE" -p "$CARRIER_PARENT" -m "${KB_COMMIT_SUBJECT} [carrier]

KB work stranded in the stale local main index (pre-commit blocked on HEAD ${HEAD_BEFORE:0:9}).
Patch carrier built with write-tree/commit-tree for tools/kb_rescue_fold.py; never a commit on main.

Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>" 2>/dev/null || echo '')"
                kb_only_unpublished_history "$CARRIER"
                if [[ -z "$CARRIER" ]] || [[ "$MIXED" == "1" ]]; then
                    echo "   carrier: 非 KB パスが混在 (index に非 KB の staged がある: git diff --cached --name-only) か検査不能 — 退避しない" >&2
                else
                    RESCUE="kb-rescue/main-${TODAY}-${CARRIER}"
                    # 🔴 2026-12-17 (doc §6): push の出力を捨てない。12-16 の自動退避は
                    # 主 checkout の pre-push (`python3 scripts/check.py`、stale 作業木の
                    # 時変 ERROR) に拒否されていたが、ここが /dev/null だったので
                    # 「push failed」の理由が 1 日どこにも出なかった (12-15 の commit 出力と同型)。
                    # 対処は scripts/hooks/git-pre-push.sh (carrier ref のみ check.py 省略)。
                    if PUSH_OUTPUT="$(git push origin "${CARRIER}:refs/heads/${RESCUE}" 2>&1)"; then
                        git update-ref refs/kb-carrier/last "$CARRIER" >/dev/null 2>/dev/null || true
                        CARRIER_PUSHED=1
                        echo "   carrier ${CARRIER:0:9} (parent ${CARRIER_PARENT:0:9}) → origin/${RESCUE} へ退避した (KB Rescue Fold cron が畳む; index は staged のまま = 唯一のコピー)" >&2
                    else
                        echo "   carrier push failed — staged のまま (次 run が再試行). Reason (tail):" >&2
                        printf '%s\n' "$PUSH_OUTPUT" | tail -n 6 >&2
                        echo "   → 主 checkout の pre-push が check.py で拒否しているなら scripts/hooks/git-pre-push.sh を .git/hooks/pre-push へ install (doc §6)" >&2
                    fi
                fi
            fi
        fi
    fi
fi

# 3. push（リモートにKB永続化）— 失敗しても work をローカルに取り残さない
#
# 🔴 2026-09-22: ここが main 乖離の発生源だった。step 2 は HEAD (= 主 checkout では
# main) に直接コミットし、この push は local main が origin より behind だと必ず失敗
# する。失敗を stderr に出すだけだったので、**コミットは main に積まれ push は落ちる**
# が毎日繰り返され、乖離が再生産されていた (実測 ahead 8 / behind 112)。
# 「commit した」≠「永続化した」— origin に届くまでが保存
# (MEMORY project_main_checkout_stranded_phase1b_rescue_2026_08_12)。
#
# ⇒ main への push が失敗したら、**その commit を日付つき rescue ブランチとして
# origin へ退避する**。成功時の挙動は一切変えない。これで「ローカルにしか無い KB
# コミット」が原理的に残らなくなる (次セッションが PR にして畳める)。
if git push origin main >/dev/null 2>/dev/null; then
    :
else
    BRANCH="$(git rev-parse --abbrev-ref HEAD 2>/dev/null || echo HEAD)"
    if [[ "$BRANCH" != "main" ]]; then
        # 🔴 feature ブランチ / worktree から退避してはいけない (Codex P1, PR #276)。
        # `git push origin main` は **ローカルの main ref** を押すので、HEAD が
        # feature の時も (main が behind なら) 失敗しうる。そこで HEAD を退避すると
        # **その feature の未公開 WIP コミットまで origin に publish** してしまう —
        # 誰も頼んでいない公開になる。HEAD が main でない場合、step 2 の KB コミットは
        # その feature ブランチ上にあり、当人の PR で push されるので座礁しない。
        echo "⚠️  KB push to main failed (HEAD=${BRANCH}) — この commit は ${BRANCH} 上にあるので退避しない (PR で push される)" >&2
    elif [[ "$COMMITTED_THIS_RUN" != "1" ]]; then
        # このランは何もコミットしていない ⇒ 退避すべき新規 KB work は無い。
        # 既存の local-only 履歴を勝手に publish しない (Codex P1, PR #276)。
        if [[ "$CARRIER_PUSHED" == "1" ]]; then
            echo "⚠️  KB push to main failed — 本ランの KB work は carrier として退避済み (上記)" >&2
        else
            echo "⚠️  KB push to main failed — 本ランの新規 KB コミットは無いので退避しない" >&2
        fi
    else
        # 🔴 **退避 ref に載るのが「hook が作った KB コミットだけ」であることを
        # 確認する** (Codex P1, PR #276)。`HEAD:refs/heads/...` は HEAD の履歴を
        # まるごと publish するので、local-only な**非 KB コミット** (誰かが main に
        # 直接コミットした作業) が混じっていると、**それも頼まれずに公開**される。
        # 混在していたら publish せず、理由を出して止まる (公開は不可逆なので
        # fail-closed が正しい向き)。
        # 検査対象の sha を**固定**する (Codex P1, PR #276)。`HEAD` は symbolic
        # なので、収集〜検査の間に**別エージェントがこの共有 checkout へコミット**
        # すると、検査は旧履歴に対して行われたのに `HEAD:refs/heads/...` は**新しい
        # HEAD を publish** する = ガードが留め置くはずの非 KB work がすり抜ける。
        # この repo は並行エージェント前提なので実在のリスク
        # (MEMORY feedback_concurrent_agent_repo_hazard)。以後 VALIDATED のみを使う。
        VALIDATED="$(git rev-parse HEAD 2>/dev/null || echo '')"
        kb_only_unpublished_history "$VALIDATED"
        if [[ "$MIXED" == "1" ]]; then
            echo "⚠️  KB push to main failed — local-only 履歴に非 KB コミットが混在するため退避しない (公開は手動判断: git log origin/main..HEAD)" >&2
        else
            # ref 名に **完全な sha** を入れる (Codex P2, PR #276、2 巡)。同日に
            # 2 つの stale な main checkout が走ると `kb-rescue/main-<date>` が衝突し、
            # 2 本目は non-fast-forward で拒否されて**ローカルに座礁したまま**になる。
            # `-f` は使わない (他人の退避を壊すため) ので、名前を一意にする方で解く。
            # ⚠️ `--short` は **`core.abbrev` に従う**ので 4 桁まで縮みうる = 前置が
            # 衝突して同じ問題が再発する。一意性が目的なら省略形を使ってはいけない。
            RESCUE="kb-rescue/main-${TODAY}-${VALIDATED}"
            # **検査した sha を明示的に**押す。`HEAD` を渡すと上記 TOCTOU が開く。
            if git push origin "${VALIDATED}:refs/heads/${RESCUE}" >/dev/null 2>/dev/null; then
                echo "⚠️  KB push to main failed — origin/${RESCUE} へ退避した (要 PR 化)" >&2
            else
                echo "⚠️  KB push failed — session log はローカル commit のみ (要手動 push)" >&2
            fi
        fi
    fi
fi

echo '{"systemMessage":"Session log saved to KB."}'
