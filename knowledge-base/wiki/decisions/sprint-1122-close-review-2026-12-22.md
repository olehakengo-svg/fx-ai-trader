# 30 日スプリント (2026-11-22〜12-21) 終了レビュー + 次 30 日 triage — 2026-12-22 (autopilot、rule:R3 文書のみ)

作成規律: 文書のみ (R3、code 変更なし、価格データ・DB 計算ゼロ、凍結 look の outcome 非接触)。registry `sprint-1122-triage-close` (期日 12-21 = 催促日、前日規則どおり **12-22 run で執行**、超過 1 日) の条件 = (1) [[sprint-1022-close-review-2026-11-24]] §4 の 8 項目の done / in-flight / parked、(2) 巡目実測 (両窓 TOOL 値 + connector 到達率)、(3) 繰延 P2、(4) market-safe 窓違反、(5) deploy 直後 fill 再発、(6) 稼働日数 (`list_task_runs`)、(7) live 経路 PR の本数 / P1 率 (1022 窓との母集団差を明示)、(8) 次 30 日 triage (REASSESS §3 形式、両レンズ反証つき)。数字は出所併記、新しい数字は作らない。Live = `oanda_trade_id != ''` のみ。

略号: PREV = [[sprint-1022-close-review-2026-11-24]]、SPRINT = [[sprint-triage-pr-discipline-2026-09-22]]、REASSESS = [[path-to-win-reassessment-2026-09-22]]、REG = `knowledge-base/wiki/decisions/prereg-trigger-registry.json`、TOOL = `tools/pr_round_stats.py` (計数定義 = [[sprint-0922-close-review-2026-10-21]] §2.1 凍結、PR #374)。集計 = merged 2026-11-22〜12-21 の PR **#384〜#432 (49 本 = code 30 / docs 19)**、TOOL 出力 `raw/analysis/pr-round-stats-sprint1122-close-2026-12-22.json` (2026-12-22 03:5xZ 取得)。比較窓 (1022 窓) = `raw/analysis/pr-round-stats-sprint1022-close-2026-11-24.json` (PREV §2.2、両窓とも TOOL の値)。

---

## 0. TL;DR

- **8 項目 = done 6 / user 側 open 2 / parked 0 (Claude 側は 8/8 完了)**。#5 storm_guard 状態永続化 / #6 deploy 直後 LIVE 送信抑止は「user 上程のまま無回答」= Claude 側の作業 (上程) は済み、採否が user に残る (§1)。
- **巡目 (TOOL 字義) 中央値: code PR 0 (n=30) / docs 0 (n=19) / 全体 0** — 1022 窓 (code 0 / n=23) と同水準。上限 (≤6) 超過は **1 / 30 = 3.3%** (#391 = kb_rescue_fold 修理、7 巡、8 巡目は review-ack) ⇐ 1022 窓 1 / 23 = 4.3% ⇐ 0922 窓 27.7% ⇒ **§3.1 の上限 (≤6) は据え置き** (SPRINT §6 の見直し条件 = 中央値が下がらない、は不成立: 0 のまま)。
- **inline P1 0 / P2 16 / P3 0 (全件 26)** ⇐ 1022 窓 P1 7 / P2 18 / 全件 40 ⇐ 0922 窓 P1 75 / P2 271。**connector 到達率 100% (summary comment 49/49)、inline findings あり 8/49** (§2.3) ⇒ 減少は「不到達」ではない。ただし **live 経路 (`modules/` / `app.py`) に触った PR は 3 本** (#385 / #401 / #404、P1 0 / P2 1) = 1022 窓 4 本 / 0922 窓多数よりさらに軽い母集団 — **「規律が効いた」とは主張しない** (§2.4、PREV と同じ読み)。
- **繰延 P2 = 新規 0 件** (REG に窓内の `review-backlog-*` 新規 entry なし、`git log -p` で確認) ⇒ 消化率は分母 0 で未定義 (§2.2)。
- **market-safe 窓違反 0 件** (code PR 30 本のマージ時刻 × live 建玉 **2 件** の open 区間に交差なし、日曜 20:00–22:30Z のマージ 0、§3)。
- **deploy 直後 (≤2 分) fill の再発 0 件 / live deploy 29 本** (fill 2 件の最寄り先行 deploy は 4.9 d / 3.6 d 前、§3) ⇐ 1022 窓 1 / 22。
- **読み手の固定費 (改善)**: autopilot の run 日 **23 / 30 日** (1022 窓 16 / 31)、`ENOTFOUND` 失敗 **0** (1022 窓 2)、未発火 7 日 (週末 6 + 11-30 `start_failed`)。wiki-daily は平日 21 枠中 succeeded **13 日** (+ 土曜 12-13 の 1 run)、failed 3、未発火 6、`start_failed` 1 (§5)。
- **窓の実体**: live fill は 11-24 / 11-30 の 2 件で止まり (12-01 00:17Z 決済以降 **0**)、12-12 15:26Z から **OANDA REST 401 (10 日目、228.3 h、user 専権)** で LIVE 送信口が物理停止。窓後半の PR 18 本 (#408〜#432) は全て監視 relay の盲点修理 (block_counts 恒真 / 鮮度 SSOT / perf 窓 / heartbeat / engine SSOT 4 本 / Actions cron 脱落) + 座礁 KB carrier = **time-to-M2 の分子を動かす施策は本窓も 0** (構造不変、PREV §0 最終行と同じ)。

---

## 1. 8 項目の判定 (証拠付き)

判定基準 = PREV §1 と同じ (done = PREV §4 の文言どおり main にマージ済み / in-flight = 主目的は着地したが sub-item 未着手 / parked = 着手せず / user 側 open = Claude の作業は上程まで済み、採否が user)。証拠は REG `resolved` 日 / note 日 + PR 番号 (worktree origin/main bb81de8e6、2026-12-22 読み)。

| # | 施策 (PREV §4) | 判定 | 証拠 | user 側に残るもの |
|---|---|---|---|---|
| 1 | user 決裁の期日 4 本を既定で閉じる (記録のみ) | **done** | `daily-market-review-abolition-user-decision` resolved **11-26** (既定 (b) 縮退継続、反証読み手 `daily-market-review-exec-qa-yield-120d` 2027-01-12 起票、PR #389) / `integrated-decision-packet-d1-d12-user-response` + `kalman-d7-live-exit-disposition-user-decision` resolved **12-01** (TRIGGERED → 既定 = 何も変えない / (b′) 停止継続、PR #393) / U3 (11-30) = 同 PR で未返答のまま記録 | D1〜D12 / U3 の実返答 (期限経過、既定適用済み) |
| 2 | 固定日 readout 6 本 (11-30 ×4 / 12-01 / 12-03 / 12-17) | **done** | 11-30 ×4 + 12-01 = PR #393 (12-01 一括消化 7 entry: `weekend-gap-live-g1-slippage` N=0 roll → 12-31 / `e12-volume-prereg-staleness-review` 継続 → 2027-02-28 / `carry-dip-v3-revival-watch` → 12-31 / `alpha-scan-b7-b8-livecell-recheck` fresh 窓 B7 19 / B8 19 < 30 → 2027-02-28 (PR #395 で count-only 読み手) / `hourblock-class-exempt-r2-rollback` → 2027-03-01) / 12-03 `edge-supply-active-line-idle-r5` = 能動ライン空白 30 日成立を F1 に入力 (PR #397) / 12-17 第 8 次スキャン = **12-18 執行** (前日規則、PR #425: 新規採用 0 が 5 周連続、#29 (b) 2 周目 + 第 9 次 (c) 既定化上程、deadline → 2027-01-14) | #29 (a)/(c) の裁定 (`adhoc-scan-29-dense-pass-r1-disposition-r2` 2027-01-14) |
| 3 | DD 台帳 readout の estimand 再定義 (12-04) | **done** | `dd-ledger-broker-close-first-booking-readout` resolved **12-04**: `OANDA_SL_TP` 0 件のまま → engine 経路 6/6 一致 + CF pin (9+8) 担保で resolve (PR #399、[[dd-ledger-broker-close-booking-r3-2026-11-04]] §5.1) | なし |
| 4 | プロセス固定費: 案 C 再上程 + 案 A 不採用 + kb-rescue 再 push ループ観測 | **done** (Claude 側) | 案 A 不採用 = PREV §1 #8 で記録済 / 案 C 再上程 = PREV §4 #4 (無回答) / 再 push ループ = 12-15 に**別の根** (local waiver 失効 + staged 盲点) が判明し R3 修理 ×3 (PR #419 staged 検出 + fail-loud / #421 自動 carrier → `kb-rescue/` / #424 versioned pre-push)。自動経路は主 checkout の hook install (classifier 拒否 2 回) で止まったまま = **座礁 25 例目** (§6、`local-main-staged-kb-carrier-rescue` readout #7) | (b-1) `cp scripts/hooks/git-pre-push.sh .git/hooks/pre-push` または (b-2) `reset --hard origin/main` / 案 C |
| 5 | storm_guard 状態永続化の再上程 | **user 側 open** | PREV §4 #5 で上程 (11-29 packet と同時)。窓内に user 返答なし、Claude は起案しない (11-05 §(iii) 既定)。enforce ON 後の喪失は引き続き 0 (readout 対象の live trail は窓内 0 件 = 判定材料も増えていない) | 採否 |
| 6 | deploy 直後 LIVE 送信抑止 (a) の再上程 | **user 側 open** | PREV §4 #6 で上程。窓内の再発 **0 / 29 deploy** (§3) = 需要側の実測は減ったが、構造 ((c) 文言は deploy 後の新プロセス初 signal を止めない) は不変 | 採否 (原則 1 と衝突するため Claude は提示のみ) |
| 7 | live_fill_stagnation 閾値の再較正 (12-03) | **done** | `live-fill-stagnation` 12-03 readout = 誤発火 0 で **120 h 据え置き** (PR #397、上げる方向のみの規律どおり)。以降の stale alert (11-30 → 12-21 で 361.1 市場 h) は 401 + 供給 0 (carry_dip CEILING 159.5、[[2026-12-17-session]]) の実態で、誤発火ではない (`live-fill-threshold-recalibration` 2027-01-21 は 401 中の空白を計数に入れない規律、REG) | なし |
| 8 | 容量規律 ≤6 据え置き判定 (12-21) | **done** | 本文書 §2: 超過 1 / 30 = 3.3%、code 中央値 0 ⇒ 据え置き。estimand 宣言見出しは継続 | なし |

**90 日側 parking の再浮上**: なし。**窓内に新規で起きたこと (PREV §4 に無い)**: OANDA REST 401 (12-12〜、[[trade-monitor-oanda-heartbeat-blindness-2026-12-14]]) / 監視 relay 盲点 6 件の R3 修理 (§4 #2 で列挙) / Actions schedule 脱落 16.9% ([[actions-cron-liveness-2026-12-21]])。いずれも「読み手の固定費」側で、time-to-M2 の分子には触れていない。

---

## 2. 巡目実測 (PR #384〜#432、49 本、TOOL)

### 2.1 計数定義 (PREV §2.1 凍結、TOOL 実装、不変)
- 巡目 = issue comment に `@codex review` を含む件数 (connector 自身の投稿を除く)。
- inline P1/P2/P3 = `pulls/{n}/comments` 本文先頭 40 文字の Codex バッジ。
- code PR = title 接頭辞が `docs(` / `kb:` / `research(` でない、または docs 接頭辞でも非 `.md` / 非 `knowledge-base/` ファイルを含むもの (registry JSON を含む docs PR は code 側、PREV §2.4 で「切らない」確定)。

### 2.2 結果 (両窓とも TOOL)

| 指標 | 1122 窓 code (n=30) | 1122 窓 docs (n=19) | 1122 窓 全体 (n=49) | 1022 窓 code (n=23) | 1022 窓 全体 (n=36) |
|---|---|---|---|---|---|
| 巡目 中央値 / 平均 / 範囲 | **0** / 0.47 / 0〜7 | 0 / 0.0 / 0 | **0** / 0.29 / 0〜7 | 0 / 1.09 / 0〜9 | 0 / 0.69 / 0〜9 |
| 巡目 >6 (上限超過) | **1 (3.3%)** (#391) | 0 | 1 (2.0%) | 1 (4.3%) (#376) | 1 (2.8%) |
| 分布 (巡目: 本数) | 0×23, 1×5, 2×1, 7×1 | 0×19 | 0×42, 1×5, 2×1, 7×1 | 0×12, 1×7, 2, 3, 4, 9 | 0×25, 1×7, 2, 3, 4, 9 |
| inline P1 合計 | **0** | 0 | **0** | 7 (全て #376) | 7 |
| inline P2 合計 (P3) | 16 (0) | 0 (0) | **16 (0)** | 15 (0) | 18 (0) |
| inline 全件 (返信含む) | 26 | 0 | 26 | 37 | 40 |
| 最多巡目 | #391 7 / #408 2 / #395 1 | — | — | #376 9 / #364 4 / #348 3 | — |

**判定**: SPRINT §6「巡目中央値が下がらなければ §3.1 の上限 (≤6) を見直す」— code 中央値は 0 → 0 (下限) で見直し条件は不成立 ⇒ 上限値は据え置き。上限超過 1 件 (#391、kb_rescue_fold の生成見出し CONFLICT 修理) は 12-04 §4.5 で既に計上済み、後半 (12-05〜12-21、code 22 本) の超過は **0**。

**繰延 P2 の消化率**: 窓内に新規の `review-backlog-*` entry は REG に **0 件** (`git log --since=2026-11-22 -p -- prereg-trigger-registry.json` で `"id": "review-backlog` の追加行 0)。P2 16 件は全て PR 内で修正 commit or 理由付き ack (`pr_review_gate.py` exit 0 がマージ条件; #391 の 8 巡目は上限超過で review-ack = [[2026-11-27-session]]) ⇒ 繰延 0 / 消化率は**分母 0 で未定義** (記録のみ)。P1 の繰延 0 (発生 0)。

### 2.3 connector の到達率 (TOOL の外、`issues/{n}/comments` 2026-12-22 03:5xZ 取得)
- connector summary comment (`<!-- codex-pull-request-review-summary -->`) = **49 / 49 (100%)**。
- inline findings あり (TOOL records `inline_total > 0`、12-04 §4.5 と同じ読み) = **8 / 49** (#389 / #391 / #395 / #399 / #401 / #408 / #410 / #414)、全て P2 のみ。
- ⇒ P1 7 → 0 / P2 18 → 16 は**到達の欠落ではない**。

### 2.4 母集団の注意 (「規律が効いた」と読まない理由、PREV §2.4 の継続)
- live 経路 (`modules/` / `app.py`) に触った PR (`gh pr view --json files`、predicate = path が `modules/` 配下 or `app.py`) = **3 本 / code 30**: #385 (`app.py` + `modules/sentry_boot.py`、sentry 初期化 fail-open、巡目 0 / P1 0 / P2 0) / #401 (`modules/demo_trader.py` + `modules/shadow_demote_registry.py`、R2 shadow demote batch 3、巡目 1 / P2 1) / #404 (`modules/shadow_demote_registry.py`、batch 4、巡目 0 / P2 0)。**live 経路 P1 率 = 0 / 3**。残り 27 本 = scripts (trade_monitor / anomaly_watcher / hooks) 11 / tools 4 / deps 1 / workflow 1 / docs+registry 10。
- 1022 窓 (live 経路 4 本 / code 23) → 1122 窓 (3 本 / code 30) で母集団はさらに軽く、0922 窓 (live 経路・verdict・凍結 export 多数、P1 75) とは比較にならない。PREV §4 #7 (ii) estimand 宣言見出しの効果は依然この母集団差と分離できない ⇒ **因果は主張しない**。次窓も両窓 TOOL 集計 + 到達率併記 + live 経路本数の別掲を続ける。
- 12-04 §4.5 の中間値 (15 本 / code 8 / 超過 1 / P2 10 / live 経路 1 本) は本終了値に整合 (差分 = 後半 34 本 / code 22 / 超過 0 / P2 6 / live 経路 2 本)。

---

## 3. market-safe 窓 (SPRINT §3.2) と deploy 直後 fill (未決 17)

**判定方法 (機械)**: code PR 30 本の `mergedAt` (GitHub API、TOOL records) と、窓内 live 建玉 **2 件** の open 区間 (`/api/demo/trades?limit=3000` 2026-12-22 03:5xZ、`oanda_trade_id != ''`、3000 行中 live 16 / shadow 2,984) の交差。

| live 建玉 (carry_dip USD_JPY BUY) | open 区間 (UTC) | 区間内の code マージ | 最寄り先行 deploy (live 時刻) |
|---|---|---|---|
| #1347157 (−18.2p) | 11-24 (火) 01:03:12 → 02:04:06 | なし (#384 10:20Z / #385 10:39Z は決済の 8 時間後) | 11-19 03:15:42Z (PR #382) = **4.9 d 前** |
| #1347164 (+2.0p) | 11-30 (月) 20:02:41 → 12-01 00:17:43 | なし (#393 12-01 03:53Z は決済の 3 時間 36 分後) | 11-27 05:39:08Z (PR #391) = **3.6 d 前** |

- **違反 0 件**。日曜のマージは 12-06 (#403 04:58Z / #404 12:13Z / #405 12:16Z) と 12-20 (#429 02:41Z / #430 03:27Z) の 5 本 = いずれも 20:00–22:30Z の外 (市場閉鎖中)。
- (a) 改定後の追加条件「直近 1 H1 bar に live-eligible signal なし」(10-23) は session log の記載でしか検証できない = 記録上の違反 0。12-01 以降は live fill 0 (401 + 供給 0) で窓は常時開いていた (= 窓判定が効く機会自体が無かった、「守られた」とは読まない)。
- **deploy 直後 (≤2 分) fill の再発 = 0 件 / live deploy 29 本** (Render `list_deploys` srv-d6va1of5r7bs73en10vg、11-24 10:41:23Z (#385) 〜 12-21 02:35:53Z (#431)、`new_commit` trigger の live 到達 29 + `update_failed` 1 (#384 10:22Z、sentry-sdk 3.0.0、同日 #385 で修理)) ⇐ 1022 窓 1 / 22。fill 2 件とも最寄り deploy から 3.6 d 以上。候補 (a) 送信抑止は user 上程のまま (§1 #6) — 需要側の実測は 0 だが、12-01 以降は fill 自体が 0 なので「再発しなかった」ことの証拠力は弱い (観測機会 2 件)。
- 関連する観測: 窓内の live fill 2 件は **どちらも deploy 窓の外側で、11-24 fill は 12-04 §4.5 の中間値と同一** (終了時に数字が増えていない = 12-01 以降の供給 0 が確定)。

---

## 4. 次 30 日 (2026-12-22〜2027-01-21) triage — REASSESS §3 形式、両レンズ反証つき

レンズ: L1 = time-to-M2 / kill-condition 順 (∞→有限の可能化 / 有限化後に動かす / 効かない) / L2 = 容量・前提条件。反証 = 「やらない」側から読んで keep / reclassify / drop。autopilot 禁止 (SPRINT §5) は不変。**time-to-M2 の分子を Claude 単独で動かす施策は本窓も 0** — 窓の中身は固定日の読み手 + R3 (監視系) + user 決裁待ちの再上程。12-01 以降 LIVE 送信口が 401 で物理停止している間は、live 側の readout (G1 / G2 / F2 / drought / fill 閾値) は**全て「N 増えず」で roll か既定** になる見込み = 本窓の L1 は 401 復旧 (user) に支配される。

| # | 施策 | Rule / owner | 期限 | L1 効果 | L2 反証 → 判定 |
|---|---|---|---|---|---|
| 1 | **OANDA 401 復旧 (user 専権) と、復旧後の初動 readout**: 復旧 = `heartbeat.status == ok ∧ nav_at > 12-12 15:38:29Z`。復旧後に Claude が読む: (i) NAV 実測で F4 資金時計の凍結解除 (ii) SVK 2027-01 の RT 計数 (12 月は `target_reached` 済、1 月初営業日から `open_failed` が第 3 の読み手) (iii) U4-(c) 追加ペア RT 実測 (pricing endpoint、第 8 次 §4-(iv)) (iv) 送信口復旧 ≠ fill 再開 (agg_kelly / carry_dip CEILING は別、[[live-silence-decomposition-agg-kelly-gate-2026-12-10]]) | user / Claude (readout) | 即時 (期日超過 7 日) | **(a) ∞→有限の可能化** — 401 中は clean live N が 1 件も増えない (M1 判定の分母が止まる) | 「autopilot が OANDA 画面を読めないなら毎 run の記録は無駄」 → **refuted**: 毎 run の 1 行記録が「user 未対応」の検知 (registry TRIGGERED と同じ役) で、復旧時刻の推定精度 (次 run 冒頭 = 最大 24 h) も担保する ⇒ keep (記録のみ、非接触) |
| 2 | **固定日 readout 13 本** (Claude、record-only、期日順): 12-29 `trade-monitor-cron-minute-shift-readout` (hit ≥ 50% で他 cron へ展開 / < 50% で Render 移設上程) ・ 12-30 `e1-second-look-freeze-due` (凍結 export、品質 gate 6 本) ・ 12-31 ×6 (`weekend-gap-live-g1-slippage` / `-g2-cumloss` / `volstate-split-weekend-gap-recheck` / `carry-dip-v3-revival-watch` / `carry-dip-supply-drought-watch` / `project-falsification-f2-wg-live-conversion` = **wg clean live N=0 なら「PASS→live 変換は未実証」認定**) + `registry-lint-declaration-generation` ・ 2027-01-02 `edge-supply-active-line-idle-r5` 2 区間目 ・ 01-05 `e1-prereg-second-look` verdict ・ 01-12 `daily-market-review-exec-qa-yield-120d` ・ 01-14 第 9 次スキャン + `adhoc-scan-29-…-r2` (#29 (c) 既定化) ・ 01-15 `rnb-support-bounce-shadow-forward` ・ 01-21 `live-fill-threshold-recalibration` (401 中の空白は計数外) | R3 record-only | 各期日 | 効かない (読み手)。E1 second look だけが「供給ライン」側 (UNDERPOWERED 再判定) | 「12-31 の 6 本は全部 N=0 で roll になるから 1 月にまとめて読めばよい」 → **refuted**: F2 は「N=0 なら認定」という**既定が発火する**期日で、roll ではない。cron が翌日 00:20Z に個別に TRIGGERED を出す構造 (PREV §4 #2 と同じ) ⇒ keep (期日順)。12-25 は autopilot 定時 run に祝日規則は無い (前日規則のみ) |
| 3 | **座礁 main の自動 carrier 経路 (R3 修理済み、user 操作 1 行待ち)**: 主 checkout の pre-push が 04-09 手置き版のまま → carrier push 拒否 → 座礁 25 例目 (§6)。Claude 側の残作業なし。readout は毎 run (count のみ、index / hooks 非接触) | user | 即時 (期日超過 4 日) | 効かない (供給の記録面) | 「fold cron が畳むなら損失ではない」 → **true だが不十分**: carrier が origin に届かない限り fold cron は 0 件を畳み続ける (12-16 以降 wiki-daily 成果物 5 run 分が origin 未到達 = index.md / strategy カードの時変行が origin で 1 週間古い) ⇒ keep (上程 + 毎 run readout) |
| 4 | **R3 候補 (監視系、Claude 単独で可)**: (i) `actions/*@v4` mutable tag の SHA pin (semgrep WARNING、全 workflow、12-21 §5) (ii) 12-29 readout の結果次第で daily-report / r2-alert / kb-rescue-fold の分シフト (同型、可逆) (iii) 遡及再アンカー (KV 移行、lever への影響 = 過去分のみ、別 PR) | R3 / Claude | (i) 本窓内 (ii) 12-29 後 (iii) T5 R1 packet 同梱 | 効かない | 「(i) は semgrep の一般勧告で本 repo の脅威モデルに無い」 → **partially refuted**: workflow は secrets (Discord webhook / Render) を持ち、tag 乗っ取りは supply chain 側のリスク。ただし優先度は固定日 readout より下 ⇒ keep (空き run で実施、固定日に割り込ませない) |
| 5 | **容量規律**: 上限 ≤6 据え置き (超過 1/30)。estimand 宣言見出し継続。次窓も TOOL 両窓集計 + 到達率 + live 経路本数の別掲 | 文書 | 2027-01-21 | 効かない | 「P1 が 0 になったので規律を緩めてよい」 → **refuted**: live 経路 PR 3 本 (§2.4)、母集団が軽いだけ ⇒ keep |
| 6 | **プロセス固定費の記録 (案 C 再上程の継続)**: autopilot 23/30 日 (改善)、`ENOTFOUND` 0、`start_failed` 2 (11-27 wiki-daily / 11-30 autopilot) = ホスト可用性は 11 月より良いが週末・祝日の cron は依然ローカル依存 (12-25 / 2027-01-01 の run は保証なし) | R3 記録 / user | 2027-01-21 | 効かない (供給の回復) | 「改善したので案 C は不要」 → **refuted**: 改善はホストが起きていた日数の問題で、構造 (ローカル常駐) は不変。年末年始の 2 回の固定日 (12-30 / 12-31 / 01-02 / 01-05) が未発火なら前日規則で遅延する ⇒ keep (上程のみ、起案しない) |
| 7 | **user 専権の再上程 (期日超過、不変)**: W1 (10-04) / sr-anti-hunt EUR_JPY ×2 / OANDA Gold 10 月 / T5 lot 1.0x 復帰 (R1) / rnb 判定 (R1) / storm_guard 永続化 / 送信抑止 / 案 C / `reset --hard` / carry_dip CEILING 159.5 vs 市場 162.1 (thesis レンジ失効 2 回目、12-31) / #29 (a)/(c) / `MASSIVE_API_KEY` secret | user | — | (a) は U3 ∧ D1 の返答 + 401 復旧でしか有限化しない | 「毎回同じ一覧を貼るのは固定費」 → **true**: 本窓から session log の「未解決事項」は本表 #7 への参照 1 行に縮め、変化があった項目だけ書く ⇒ reclassify (記録の縮約) |

**採用しなかった / 90 日側のまま**: 部分約定 `currentUnits` (T5 R1 packet 同梱) / `ws3-round4-fx-leg-coverage` (`MASSIVE_API_KEY` = user、WATCHING) / 執行窓条件 (a) の機械検証器 (違反 0 のうちは起票しない、かつ 401 中は検証機会 0) / 案 A (PREV で不採用確定) / 高頻度監視の Render cron 移設 (12-29 readout が < 50% のときだけ上程)。

**固定日 (triage 対象外、登録済み)**: 2027-01-31 `ecg-forward-second-look` / `ws3-stage2-underpowered-recheck` / `ws3-t11-anti-hunt-usdjpy-recheck` / `volstate-split-htf-fb-recheck` / 02-05 `e12-volume-first-look-deadline` / `project-falsification-f1-supply-space` / 02-28 `e12-volume-prereg-staleness-review` / `alpha-scan-b7-b8-livecell-recheck` / `sr-anti-hunt-eurjpy-buy-forward-confirm` / 03-01 `hourblock-class-exempt-r2-rollback`。

**次回終了レビュー**: registry 🆕 `sprint-1222-triage-close` (期日 2027-01-21、中間チェック 2027-01-05 = E1 verdict と同日)。

---

## 5. 読み手の固定費 (稼働、`list_task_runs` 2026-12-22 03:5xZ)

| 系統 | 窓 | succeeded | failed | 未発火 / skipped | 備考 |
|---|---|---|---|---|---|
| autopilot (`fx-roadmap-autopilot`、毎日) | 11-22〜12-21 (30 日) | **23 日** (11-24 / 25 / 26 / 27 / 12-01〜11 ×11 / 12-14〜21 ×8; 12-14 は `needs_input` 終了だが PR #416〜#418 マージ済 = 成果あり) | **0** (`ENOTFOUND` 0 ⇐ 1022 窓 2) | 7 (11-22 / 23 / 28 / 29 / 12-12 / 13 = 週末または週明け未発火、11-30 = `start_failed` [12-04 §4.5]) | 期日超過は本レビュー 1 日 (12-21 → 12-22、前日規則) のみ。1022 窓 16/31 → **23/30** |
| wiki-daily (`wiki-daily-update`、平日) | 11-23〜12-21 (平日 21 枠) | **13 日** (11-24 ×2 / 26 ×2 / 30 / 12-02 / 04 ×2 / 07 / 08 / 09 / 14 / 15 / 17 / 18 / 21) + 土曜 12-13 ×1 | 3 (12-02 12:56Z sleep 中断 / 12-10 12:00Z `ENOTFOUND` / 12-17 14:04Z `ENOTFOUND` = 同日 2 本目) | 6 (11-23 / 25 / 12-01 / 03 / 11 / 16) + `start_failed` 1 (11-27) | succeeded 分も **12-16 以降は origin 未到達** (座礁、§6)。skill 側の不履行 0 (失敗は全件ホスト / API 到達性) |

出所: `list_task_runs` (limit 40、2026-12-22 03:5xZ)。`skipped` 行 (7 日分) は窓の大半で既に消えているため 11-27 / 11-30 の `start_failed` は 12-04 §4.5 の記録を引用。分類は 11-05 §(i) と同じ。

---

## 6. 本 run の運用 readout (registry に転記)

- **`oanda-api-401-token-restore`**: 復旧未確認 — `/api/demo/status` 03:45:55Z: `oanda.heartbeat.status = error` / 401 同文 / `nav_at` null / open 0、初出 12-12 15:26:28Z から **228.3 h (10 日目、火曜 Tokyo 午後)**。trade-monitor 12-21 11:55Z / 21:07Z (新 cron 分 23 の初 2 run) が 🔴 を relay 継続。本 run 非接触 (user 専権)。
- **`local-main-staged-kb-carrier-rescue`** readout #7: origin `kb-rescue/*` **0 本**、fold cron 12-21 06:34Z / 21:20Z success (全 0)、`refs/kb-carrier/last` b55743b2b 不変、主 checkout staged 46 → **48** (12-21 wiki-daily 12:07Z succeeded 成果物 + 12-22 session stub = **座礁 25 例目確定**)。hook install / reset は user 操作のまま、本 run は index / hooks 非接触。
- **`trade-monitor-engine-ssot-readers-postfix-readout`**: resolve ✅ (本 PR、[[trade-monitor-engine-ssot-readers-2026-12-20]] §4)。

---

## 7. 出所索引

| 主張 | 出所 |
|---|---|
| 8 項目の文言 | PREV §4 |
| REG resolved 日 / note 本文 | `prereg-trigger-registry.json` (origin/main bb81de8e6、2026-12-22) |
| 巡目・P1/P2 (両窓) | `raw/analysis/pr-round-stats-sprint1122-close-2026-12-22.json` / `raw/analysis/pr-round-stats-sprint1022-close-2026-11-24.json` (TOOL) |
| 到達率 / inline findings あり | GitHub API `issues/{n}/comments` (#384〜#432、2026-12-22 03:5xZ) + TOOL records |
| code PR の merge 時刻 / live 経路 3 本 | TOOL records `merged_at` / `gh pr view --json files` |
| live 建玉 2 件の open 区間 | `/api/demo/trades?limit=3000` (2026-12-22 03:5xZ) |
| deploy 29 本の live 時刻 | Render `list_deploys` srv-d6va1of5r7bs73en10vg (limit 60、2026-12-22) |
| scheduled task の run 一覧 | `list_task_runs` fx-roadmap-autopilot / wiki-daily-update (limit 40、2026-12-22 03:5xZ) |
| OANDA 401 経過 | `/api/demo/status.oanda.heartbeat.last_check` 2026-12-22T03:45:55Z − 初出 2026-12-12T15:26:28Z |
| 座礁 staged 件数 | 主 checkout `git diff --cached --name-only -- knowledge-base/ \| wc -l` = 48、`git ls-remote origin 'refs/heads/kb-rescue/*'` = 0、`gh run list --workflow kb-rescue-fold.yml --limit 4` |
