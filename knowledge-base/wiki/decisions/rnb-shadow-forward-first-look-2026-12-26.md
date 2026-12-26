# rnb_support_bounce × USD_JPY × BUY — stage-1 shadow forward LOCK **first look** (rule:R1、2026-12-26)

**起案**: 2026-12-26 autopilot (土曜、閉場、固定日ゼロの run)。**Status**: §1 事前宣言 (verdict 実行前に固定、時刻は §3 執行記録) → §3 verdict。
**pre-reg (不変)**: [[rnb-support-bounce-r1-packet-2026-09-10]] §9.1 (user 承認「進めて」2026-09-10) — estimand = 登録デプロイ後の forward shadow rows (USD_JPY × BUY, closed, dedup_violation=0, 厳格 shadow) の WR / net EV (friction 2.14p)。first look = shadow N≥41 到達時 or 2027-01-15 の早い方。採用境界 = Wilson_lo(WR) > 49.0% ∧ net EV > 0 → stage-2 R1 起案。棄却境界 = Wilson_hi(WR) < 42.9% → クローズ + auto_start=False 提案。どちらでもない → N≥82 まで継続し 1 回限り再判定。amendment 2026-09-23 (層別既定、marker `[SHADOW_RELAX]` 一次 / 修理デプロイ 2026-09-22T20:06:42Z 二次、境界帯 20:04:56Z〜20:06:42Z は両側併記) は registry message / [[rnb-shadow-lane-health-precheck-2026-09-22]] §11。
**registry**: `rnb-support-bounce-shadow-forward` (shadow_count_decision、since 2026-09-10、n_decide 41、deadline 2027-01-15)。棄却側の継続監視 = `tools/rnb_shadow_demote_gate.py` (r2-alert-scheduled 6h、12-26 09:34Z: `PASS_WATCH` N=73 wins=40 Wilson_hi 0.657)。
**関連**: [[rnb-support-bounce]] / [[rnb-usdjpy]] / [[ws3-t11-anti-hunt-usdjpy-oos-verdict-2026-12-25]] (前日の同型執行 = TRIGGERED を執行主体別に読む) / [[sprint-1122-close-review-2026-12-22]] §4 #2 (01-15 固定日として登録されていた本 look) / [[roadmap-v2.3-payoff-friction-repair]] M3 行 (rnb 供給ライン)。

## 0. なぜ今日か (動機の記録)

- registry の監視器は **shadow N≥41 で TRIGGERED** を出し続けていた (12-23 / 12-25 session は「rnb (01-15 固定)」「packet §6 の判定が user 決裁」として不執行)。しかし entry の `reachability` 自身が **「first look の判定は Claude、採否 (stage-2 起案 / クローズ) は user 決裁」** と明記し、LOCK は「N≥41 到達時 **or** 2027-01-15 の早い方」で、到達は先に来ている。= 12-25 の T11 と同じ「TRIGGERED を user 決裁点に束ねた誤読」の 2 例目。
- 凍結 (§2) で判明した到達時刻: **宣言 N=41 到達 = 2026-11-06T17:40Z** (最早の自動判定 = 11-07 00:20Z Tier A cron)。本日まで **49 日 / +32 行** の optional-stopping 露出。放置を延ばすほど乖離が増えるため、固定日ゼロの本 run で執行する (データ駆動、感情的動機なし)。
- 本 look は **shadow / live / tier / lot / Kelly / env 構成を変えない** (4 原則 #3)。採用側・棄却側のどちらに触れても執行は user 決裁 (§1.5)。

## 1. 事前宣言 (verdict 実行前に固定 — 以後変更禁止)

### 1.1 標本
- **母集団** = 本番 `/api/demo/trades` (`prereg_trigger_watch.fetch_trades_window(since=2026-09-10, mode=rnb_usdjpy)`、監視器と同じ経路) を **棄却側監視 `rnb_shadow_demote_gate.filter_gate_population` と同一関数**で絞った行 = `rnb_support_bounce ∧ USD_JPY ∧ BUY ∧ CLOSED ∧ dedup_violation≠1 ∧ is_shadow=1 ∧ oanda_trade_id 空 ∧ pnl_pips 非 null` (LOCK §9.1 の「厳格 shadow」をそのまま)。除外は理由別に計数。
- **凍結**: `tools/rnb_shadow_forward_first_look.py --freeze` が行を `raw/audits/rnb_shadow_forward_first_look_entries.json` に保存 (sha256 付き)。freeze は **件数のみ** 出力し outcome 統計を計算しない (pin: `tests/test_rnb_shadow_forward_first_look.py::test_freeze_writes_counts_only_no_outcome_statistics`)。verdict は凍結ファイルだけを読み、sha 不一致なら判定しない。
- **主判定の標本 = 凍結時点の総数 (N=73)**。宣言 N (41) を超えた分を捨てる分岐は LOCK に無く、T11 (12-25) と同じく「look が実行された時点の母集団」を主とする。**副次 (必ず併記、判定不使用)**: (i) entry_time 昇順の**先頭 41 行** = 宣言 N 到達時に見えていたはずの標本 (optional-stopping 露出の開示)、(ii) amendment の層別 = marker 有/無 × デプロイ前/境界帯/後 の全組合せ、(iii) **marker 無し副次表** (= stage-2 live 化でも到達可能な母集団の代理) とその境界読み。主判定と副次が食い違う場合は主判定が立ち、食い違いを §4 に記録して user 決裁に添える。

### 1.2 統計量 (LOCK の定義をそのまま)
- **WR** = wins / N (win = pnl_pips > 0、棄却側監視と同じ)。**Wilson** = score interval z=1.96 (hi は `rnb_shadow_demote_gate.wilson_hi` と同式、lo は対称。pin あり)。
- **net EV** = mean(pnl_pips) − **2.14** (shadow の `pnl_pips` は mid-to-mid の gross: 凍結行で exit−entry = pnl_pips を確認)。
- 記述 (判定不使用): gross EV の per-trade bootstrap 95% CI (B=10,000、seed 20260910)、P(net ≤ 0)、t_net、lag-1 ρ、PF、avg win/loss、close_reason 分布、月別符号。

### 1.3 判定 (LOCK §9.1 の写像、順序 = 棄却 → 採用 → CONTINUE)
- **REJECT_BOUNDARY**: Wilson_hi(WR) **< 0.429** → 「クローズ + auto_start=False 提案」を **user 決裁に上程** (amendment: marker 無し副次表を併記し、marker 無し行だけでは棄却境界を満たさないなら提案は user 決裁事項として明示)。
- **ADOPT_BOUNDARY**: N≥41 ∧ Wilson_lo(WR) **> 0.490** ∧ net EV **> 0** → 「stage-2 R1 起案」を **user 決裁に上程** (autopilot は起案 packet の DRAFT まで、LOCK は user)。総数と marker 無し副次表の両方を提示。
- **CONTINUE_TO_82**: どちらでもない → LOCK の既定どおり **N≥82 まで継続し 1 回限り再判定**。registry `n_decide` 41 → **82** (Claude 執行 = LOCK 本文の機械的適用、新しい境界や期日を発明しない)。P-10 (中間再計算禁止) は second look まで継続。
- いずれの分岐でも shadow / live / tier 構成は変えない。

### 1.4 INVALID 条件 (fail-loud)
- 凍結 sha 不一致 / `filter_gate_population` の `ambiguous_shadow_with_fill` > 0 (shadow_only 構造保証の破れ) / `pnl_missing` > 0 → 判定しない (統計を計算しない早期 return、修理後 1 回だけ再判定可 — 統計は見ていないので optional stopping に当たらない)。

### 1.5 分岐の執行主体 (registry `reachability` のとおり)
- 判定 = Claude (本 tool、機械)。ADOPT / REJECT の**採否** = user。CONTINUE = Claude (n_decide 更新のみ)。

## 2. 凍結記録 (--freeze、outcome 統計ゼロ)

- 実行: 2026-12-26 autopilot、worktree `.worktrees/ap1226`。fetch 73 行 (mode 絞り込み、open 0) → 厳格 shadow **N = 73** (除外: 全理由 0 = 監視器 `PASS_WATCH` の N=73 と一致)。
- entry_time 2026-09-11T10:42Z 〜 2026-12-22T15:40Z。**宣言 N=41 到達 = 2026-11-06T17:40:28Z**。
- 層別 count: marker 有 **37** (全て post_deploy; gate 内訳 `1h_rr_low` 23 / `mtf_strong_bias` 18 / `velocity_down` 5、重複あり) / marker 無 **36** (post_deploy 34 / pre_deploy 2 = 09-11 の 2 行、amendment の「変更前 N=2」と一致) / 境界帯 **0**。
- rows sha256 `632e6acd43d958b45c996378a426408713fae013359235ee240ba974161d6cdb`。

## 3. VERDICT (2026-12-26 09:55:34Z、機械判定): ⏸ **CONTINUE_TO_82 — 採用・棄却のどちらの境界でもない**

**執行記録**: claude 直接実行 (`--verdict`)、凍結 09:52:50Z → 宣言 §1 (本ファイル保存 09:53:57Z) → verdict 09:55:34Z (md 整形修正後の再生成で数値は bit-identical、seed 固定)。rows sha256 一致、`ambiguous_shadow_with_fill` 0 / `pnl_missing` 0 (INVALID 条件に非該当)。⚠️ 事故記録: verdict 後に走らせた pin テスト 2 本が `FROZEN` を monkeypatch せず `run_freeze(trades=…)` を呼び、実凍結ファイルを合成 3 行で上書きしていた (commit 前に `wc -c` で発見、commit 取消)。autouse fixture で全テストの出力先を tmp に固定 → 本番から**再凍結 (11:49:22Z) で rows sha256 が初回と完全一致** (`632e6acd…`、N=73、閉場中で行の増減なし) → verdict 再生成 (数値 bit-identical)。統計の再計算は同一標本に対する再現であり look の追加消費ではない。Codex P2 (PR #441): §1.4 の INVALID 条件 (`ambiguous_shadow_with_fill` / `pnl_missing` > 0) を `analyze()` が強制していなかった → 統計を「計算もしない」早期 return を追加 (pin +1、T11 の P2 と同型)。本凍結は両計数 0 なので判定経路は不変、verdict 再生成で数値 bit-identical。生値: `raw/audits/rnb_shadow_forward_first_look_2026_12.{json,md}`。

| 標本 | N | wins | WR | Wilson_lo | Wilson_hi | gross EV | **net EV (f2.14)** | PF | 境界読み |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| **総数 (主判定)** | **73** | 40 | 54.8% | **43.4%** | **65.7%** | −1.24 | **−3.38** | 0.73 | **CONTINUE** (lo ≤ 49.0% / net ≤ 0; hi ≥ 42.9%) |
| 先頭 41 行 (宣言 N 到達時標本) | 41 | 21 | 51.2% | 36.5% | 65.7% | −3.20 | −5.34 | 0.42 | CONTINUE |
| marker 無し副次表 | 36 | 18 | 50.0% | 34.5% | 65.5% | −1.07 | −3.21 | 0.76 | CONTINUE |

- 記述: gross EV bootstrap 95% CI [−3.65, +1.19] / **P(net ≤ 0) = 0.997** / t_net **−2.72** / lag-1 ρ −0.09 / sd 10.6 p。avg win **+6.24** / avg loss **−10.62** (payoff 0.59) / median +0.50 / sum net **−246.5 p**。
- 層別 (amendment): marker 有 37 (全 post_deploy) WR 59.5% / net −3.54 ・ marker 無 post_deploy 34 WR 52.9% / net −2.43 ・ pre_deploy 2 (09-11) 0 勝 −16.44。relax gate 内訳 `1h_rr_low` 23 / `mtf_strong_bias` 18 / `velocity_down` 5 (重複あり)。**relax 経由行と非経由行で符号は同じ** (両方 net 負、WR 差 6.6pp は N≈35 同士で n.s.)。
- close_reason: `SL_HIT` 48 (うち **正 30 件 avg +3.29** = BE/trail 後の stop、負 18 件 avg **−14.32** ≈ 宣言 SL 15p) / `TIME_DECAY_EXIT` 15 (全負 avg −5.47) / `TP_HIT` **5** (avg +20.64) / `MAX_HOLD_TIME` 4 (全正) / `WEEKEND_CLOSE` 1。
- 月別 net: 09 −68.1 (11) / 10 −147.3 (27) / 11 −49.3 (18) / **12 +18.2 (17)**。宣言 N 以降の 32 行は gross +1.28 (19 勝) = 先頭 41 行より良いが、分割は事後で検定対象ではない (記述のみ)。

## 4. 解釈 (クオンツ判断)

- **LOCK の境界に対する位置**: 採用境界 (Wilson_lo > 49.0%) には WR 点推定 54.8% でも N=73 では届かず、かつ **net EV は有意に負** (t −2.72) なので採用側は二重に不成立。棄却境界は **WR のみ** (gross BEV 42.9%) で設計されており、WR 54.8% のレーンには構造的に当たらない。= 「どちらでもない」は LOCK の設計どおりの帰結で、N≥82 の second look が LOCK 上の最終判定点。
- **負 EV の主因は WR ではなく payoff**: TP 20p に到達したのは 5/73 (6.8%)、勝ちの 30/40 は trail 後の stop (+3.3p 平均) で、負けは宣言 SL 15p 近傍 (−14.3p)。= [[roadmap-v2.3-payoff-friction-repair]] コンセプトの「高WR×負EV」群そのもの (shadow 側)。BT evidence (packet §3: 365d WR 55.6% / net +0.04p、BE/Trail ablated) との差は **shadow の exit スタック (BE/trail/time-decay) が BT の ablated 条件と異なる** 点にあり、forward WR はほぼ BT 通り (54.8 vs 55.6) だが payoff が BT より悪い。これは [[shadow-exit-regime-break-2026-06-03]] 系の estimand 差で、本 look の母集団定義 (LOCK) の外。
- **second look の見通し (記述)**: post-deploy 発火率 5.65/週 (09-25〜12-22、71 行) → N=82 到達 ETA 2027-01 上旬 (年末薄商いで遅れうる)。残り 9 行で Wilson_lo が 49% を超えるには 9 連勝でも lo = 46.8% (49/82) で届かない ⇒ **採用境界は second look でも数学的に到達不能**。棄却境界 (hi < 42.9%) も 9 連敗で hi = 59.6% で不可。= **second look は LOCK の 2 境界では確実に「どちらでもない」で終わる** (既定なし = user 決裁点)。これは事後分析であって LOCK の変更提案ではない — 境界は変えない (事後裁量禁止)。user には「second look を待つか、ここで判断するか」の決裁材料として添える。
- **4 原則との整合**: shadow 蓄積は削らない (#3)。本レーンは live 送信ゼロ (shadow_only) で clean-N を汚染しない。棄却側の継続監視 (`rnb_shadow_demote_gate`、WR 境界) と既存 shadow-promote R2 alert (30d EV<0 WARN/CRITICAL、packet §5 行 2) は従来どおり走る。

## 5. 処分 (§1.3 の固定分岐 = CONTINUE_TO_82)

- registry `rnb-support-bounce-shadow-forward`: **n_decide 41 → 82** (LOCK §9.1 の既定の機械適用、1 回限り)、note 2026-12-26。deadline 2027-01-15 は first look 用で消費済み (N≥41 到達が先) のため変更しない (N<41 の retire 条件は到達済みで moot)。P-10 (gate×outcome joint / 中間再計算禁止) は second look まで継続 — `tests/test_cell_deepdive_lock_redaction.py` の active outcome LOCK 一覧に本 entry は残る。
- shadow / live / tier / lot / Kelly / env / `MODE_CONFIG` 不変。`modules/` `app.py` 非接触。
- **user 決裁に上程 (期日なし、情報)**: (a) second look (N≥82) は LOCK の 2 境界では到達不能 (§4) — 到達後に「既定なし」で user 決裁点になる。(b) 棄却境界が WR のみで payoff 型の負 EV を捉えない設計上の盲点 — LOCK 改定は user 専権 (本 look では触らない)。
- 本 look は 1 回限り。N の追加蓄積を待っての再判定は second look (N≥82) のみ。

## 6. estimand 宣言

- 「N」「wins」「WR」「Wilson_lo/hi」「net EV」は §1.1 の母集団 (厳格 shadow、凍結ファイル) に対する §1.2 の定義。監視器 count (`prereg_trigger_watch` の shadow_count_decision = mode×type×pair×BUY×closed×dedup) は本件では厳格 shadow と一致 (差 0)。
- 「宣言 N 到達時刻」= 凍結行を entry_time 昇順に並べた 41 行目の entry_time。「optional-stopping 露出」= 到達時刻から凍結時刻までの日数と、その間の行数。
- 「marker 無し」= reasons に `[SHADOW_RELAX]` を 1 つも持たない行 (= 09-23 relax 無しでも生まれた行)。「pre/post_deploy」= entry_time vs 2026-09-22T20:06:42Z (境界帯 = build 開始 20:04:56Z 以降 live 前)。
- net EV の摩擦 2.14p は USD_JPY RT の a priori 値 (packet §3 の BT と同値)。shadow に slippage は無い (mid-to-mid) ので実 live の摩擦はこれより大きい側にしかずれない。

## 7. 再現

```
python3 tools/rnb_shadow_forward_first_look.py --freeze      # 本番 API → raw/audits/rnb_shadow_forward_first_look_entries.json (件数のみ)
python3 tools/rnb_shadow_forward_first_look.py --verdict     # 凍結ファイル → raw/audits/rnb_shadow_forward_first_look_2026_12.{json,md}
python3 -m pytest tests/test_rnb_shadow_forward_first_look.py -q
```
