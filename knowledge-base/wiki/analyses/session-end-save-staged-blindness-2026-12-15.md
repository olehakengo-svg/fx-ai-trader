# session-end-save hook が index に staged の KB work を「変更なし」と読み 2 週間座礁させた (2026-12-15、rule:R3)

> 分類: 座礁 KB 救出の欠陥族 (hook 側)。同族 = [[kb-rescue-fold-automation-2026-11-14]] (後半自動化) / [[2026-11-12-session]] (移植法) / MEMORY `project_main_checkout_stranded_phase1b_rescue_2026_08_12`。本件は **前半 (hook の退避) が staged 状態で盲目** だった。

## §0 事実 (12-15 autopilot、ローカル main `2d9b0e14a` 11-27 座礁中)

| 観測 | 値 |
|---|---|
| ローカル main HEAD | `2d9b0e14a` (2026-11-27 14:47 JST、reflog もここで停止 = 以降 commit ゼロ) |
| index (staged、未 commit) | **34 ファイル / +3,922 −3** = wiki-daily 11-30 / 12-02 / 12-04 / 12-07 / 12-08 / 12-09 / 12-13 の全成果物 (trade-logs 7 / cell_deepdive 12-06・12-13 / daily-observations-2026-12.md 118 行 / index.md / log.md 121 行 / strategies 4 / storm-guard-design 追記) + sessions stub 14 本 |
| origin の `kb-rescue/*` ref | **0 本** (12-01 以降 退避ゼロ) |
| origin/main の index.md「現在:」行 | 11-26 12:33Z のまま (= wiki-daily の観測は 11-27 以降 **1 本も origin に届いていない**、OANDA 401 初記録「未決 60」12-13 20:20Z を含む) |

## §1 根因 (2 段、どちらも hook 側)

1. **pre-commit の壁 (stale main 固有)**: `scripts/check.py --quiet` が ERROR (`queue/20260927-0300-kalman-d7-v17-canon-tv-harness.md: 79日滞留 (hard SLA 14日超・waiver なし)`)。origin は 12-01 (PR #39x、autopilot) で `.ai/tasks/sla_waivers.json` の `until` を 2026-11-30 → **2027-02-28** に更新済みだが、ローカル main は 11-27 で止まっているので旧 waiver (11-30 失効) のまま。**12-01 以降、座礁 main 上の全 commit が pre-commit で拒否される**。再現: 座礁 main で `python3 scripts/check.py --quiet` → rc 1 / 行頭 conflict marker 検査は rc 0。
2. **hook の盲点 (本修理)**: `session-end-save.sh` step 2 は `git diff --name-only -- knowledge-base/` (worktree vs **index**) と untracked だけを「KB 変更」と数えていた。前 run の `git add` は成功し `git commit` が拒否されると、worktree == index = 次 run 以降「KB 変更なし」→ commit も退避もしない。さらに `git commit` の出力を `>/dev/null 2>/dev/null` で捨てていたので **拒否理由が 2 週間どこにも出なかった** (`COMMITTED_THIS_RUN=0` → 「本ランの新規 KB コミットは無いので退避しない」と**正しい文言で間違った判断**)。

欠陥族の型: 12-06 (R2 読み手 except 黙殺) / 12-08 (検出器 恒真) / 12-09・12-14 (SSOT 未読) と同じ **「読み手が見ていない状態を『正常』と印字する」** 型の hook 版。

## §2 修理 (`scripts/hooks/session-end-save.sh`、挙動変更は step 2 のみ)

- `KB_STAGED=$(git diff --cached --name-only -- "$KB/")` を変更検出に加える (index vs HEAD)。staged work は KB work。
- `git commit` の出力を変数に取り、HEAD 不変なら `🔴 KB auto-commit did NOT land — N KB file(s) stay staged in the index … Reason (tail):` + 出力末尾 8 行を stderr へ。成功時の `KB changes auto-committed` は着地時のみ印字 (従来は拒否でも印字していた)。
- 退避ロジック (step 3) は不変 — commit が着地しない限り退避すべき commit は存在しない (fail-closed のまま)。staged work は index に残す (唯一のコピー、次 run が再試行)。
- pin `tests/test_session_end_save_rescue.py` +2 (12 passed): (i) staged-only の KB work が commit + `kb-rescue/` 退避される (旧 hook で FAIL 確認) (ii) pre-commit が拒否した run は `did NOT land` + 拒否理由 (`Commit blocked` / `waiver`) を stderr に出し、成功を主張せず、何も publish せず、staged を index に残す (旧 hook で FAIL 確認)。

## §3 救出手順 (本 run 実施、再利用可 — 座礁 main の index を `write-tree` で carrier にして fold tool に食わせる)

pre-commit の壁がある限り座礁 main 上では commit できないので、hook の退避経路は使えない。index の内容を **commit 対象にせず patch 運搬体として**取り出し、origin/main ベースの worktree で `tools/kb_rescue_fold.py` に畳ませる (fold commit は worktree の pre-commit を通る = hook 迂回ではない)。

```bash
# 1. 座礁 main (主 checkout) で: index → tree (index は変更しない、ref も動かさない)
TREE=$(git write-tree); CARRIER=$(git commit-tree "$TREE" -p "$(git rev-parse HEAD)" -m "auto: KB session-end save (<date>) — carrier for KB work stranded in the stale local main index")
git diff --name-only "$CARRIER^" "$CARRIER" | grep -v '^knowledge-base/'   # 空であること (KB-only 検査)
# 2. origin には押さず、ローカルの remote-tracking ref として fold tool に見せる
git update-ref "refs/remotes/origin/kb-rescue/main-<date>-$CARRIER" "$CARRIER"
# 3. origin/main ベースの worktree で畳む (sessions/ は既定で除外 = stub は捨てる)
cd .worktrees/<name> && python3 tools/kb_rescue_fold.py --in-place --limit 1 --json fold.json
# 4. 偽 ref を消し、PR に載せる
git update-ref -d "refs/remotes/origin/kb-rescue/main-<date>-$CARRIER"
```

本 run 結果: `FOLDED` 1 ref (carrier `e4bd521ba`、union-resolved 2 block = index.md 生成見出し + log.md 純追記) → commit `a540dbae7` **20 ファイル / +3,595 −2** (sessions stub 14 本 + 11-27 session の自動行は除外)、行頭マーカー 0。index.md「現在:」行は 12-13 20:20Z 版に更新 (「未決 60」= OANDA 401 初記録が origin に到達)。座礁 main の index / HEAD は不変 (`reset --hard` は引き続き user 専権)。

## §4 残る穴 (本修理で閉じないもの、開示)

- 座礁 main の pre-commit の壁は **waiver が origin 側で延長されても local には届かない** 構造 (local main が stale である限り、`check.py` の時変 ERROR = queue SLA / 期限切れ waiver で毎 run 拒否される)。修理後の hook は「拒否された」と**言う**が **commit はできない** → 次の wiki-daily 成果物も index に積まれる。読み手 = registry `local-main-staged-kb-carrier-rescue` (12-17: 座礁 main で `git diff --cached --name-only -- knowledge-base/ | wc -l` > 0 なら §3 手順を再実行)。恒久解は user の `reset --hard origin/main` (座礁 main 解消) — それまで §3 が運用。
- Stop hook の stderr は autopilot には見えない (Claude Code が transcript に出す場合のみ user が読める)。「言う」だけでは読み手不在 = 12-14 型の懸念は残る。index に staged が溜まる事象そのものの読み手は上記 registry entry の count (cron ではなく autopilot 冒頭)。
- `wiki-daily` が hook の退避に頼らず **origin/main ベースの worktree で直接 commit/push する**経路 (根治) は本 run の範囲外 (SKILL.md 改修 = 別 R3 候補、12-14 session「案 A (SKILL.md pull-first)」と同じ系)。
