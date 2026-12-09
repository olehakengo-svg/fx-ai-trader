# R2 shadow demote batch 3 — 2026-12-05 (持続 CRITICAL 4 セル執行 / 符号 flip 型 1 セル保留、rule:R2)

> **rule:R2 (Fast & Reactive — Shadow 降格)**。live 転送・tier・Kelly・env は不変更。変更 = `modules/shadow_demote_registry.py` の per-cell 追加 (emission 停止) + test pin 同期のみ。
> 起点: `raw/audits/shadow-promote-r2-alert-2026-12-05-0601.md` (CRITICAL 5) ← 11-18 00:31 → 12-05 06:01 の **37 alert 系列** (約 3 本/日) との突合。
> 判定規則 = [[r2-shadow-demote-2026-08-05]] §1 で**凍結済みの機械規則**をそのまま適用 (新しい閾値・セグメントは一切持ち込まない)。batch 2 ([[r2-shadow-demote-2026-08-10]]、autopilot 執行) と同形式。執行者 = autopilot 2026-12-05 (土曜、open live 0 / shadow 0 の窓)。

## 0. なぜ 4 ヶ月空いたか (開示)

08-10 batch 2 以降、R2 alert 系列は毎日 CRITICAL 3〜7 セルを出し続けていたが (index 行の「R2 CRITICAL 7 / WARN 16」等)、batch 3 は起票されなかった。MEMORY `project_r2_shadow_demote_batch_2026_08_05` の How-to-apply (「次に R2 alert を見るセッションは機械規則で判定し同形式 PR」) が registry 監視外 = cron の催促なしで、autopilot は期日到来 entry のみを消化していた。本 batch で保留セルを registry entry にし、次 cycle が機械催促されるようにする (§3)。11 月に CRITICAL を経て EV 正へ復帰したセルがある (§4) = 4 ヶ月の空白は「止めるべきセルを止めなかった」と「止めなくてよかったセルを止めなかった」の両方を含む。前者の shadow 出血は統計計算に使わない (P-10 非抵触) が、`dt_sr_channel_reversal × GBP_JPY` は 11-05 alert で既に N 36 / EV −8.30 ([[dt-sr-channel-reversal]] 11-06 節) = 1 ヶ月放置。

## 1. 判定規則 (08-05 §1 不改変)

- **執行**: alert gate (30d、N≥30 ∧ EV<0 = CRITICAL) を **24h 以上離れた複数 alert で持続**して満たすセル。N 到達型 (WARN→CRITICAL が N 閾値横断のみで、EV が全 alert で ≤ −1.0) も持続と見なす。
- **保留**: 直近 alert のみで CRITICAL 化し、かつ直前まで EV 正だった符号 flip 型。次 cycle で 24h+ 持続なら執行、EV 正復帰なら保留解除。
- **形態**: セル単位 registry (code)。戦略単位 env var 除去は不採用 (健全セル巻き添え / env トグルは pin にならない)。
- **根拠は `pnl_pips` 由来の N/EV/WR/PF/Wilson のみ**。`close_reason` 不使用 (MEMORY `project_sl_hit_label_collision_2026_08_07`)。

## 2. 執行 4 セル (12-05 06:01 alert の値 / 系列内の軌跡)

| セル | 型 | N | EV | WR | Wilson_lo | PF | 軌跡 (11-18 → 12-05、37 alert) |
|---|---|---:|---:|---:|---:|---:|---|
| bb_squeeze_breakout × EUR_USD | N 到達型 | 33 | −1.033 | 33.3% | 19.8% | 0.50 | WARN 11-18〜11-25 (N 23-27、EV −1.33〜−1.93 全て ≤ −1.0) → **CRITICAL 19 alert 連続** 11-25 16:47 → 12-05 06:01 (9.6 d)。EV −1.03〜−1.76、一度も正なし。Wilson_lo 19.8% ≪ EUR_USD BEV_WR 39.7% |
| dt_sr_channel_reversal × EUR_JPY | 持続型 | 30 | −2.887 | 36.7% | 21.9% | 0.58 | CRITICAL 11-19 15:16 → 11-22 05:05 (8 alert、62h) / 11-24 16:57 → 11-28 15:01 (10 alert、94h) / 12-02 / 12-04 07:31 → 12-05 06:01。WARN の切れ目は N が 27-29 に落ちた窓ロール (EV −0.8〜−3.6 で不変〜悪化)。最後の非負 print = 11-18 15:05 の +0.000 (15/15) で、以後 EV −0.60 → −2.89 単調悪化。Wilson_lo 21.9% < EUR_JPY BEV_WR 33.7% |
| dt_sr_channel_reversal × GBP_JPY | 持続型 | 35 | −9.043 | 20.0% | 10.0% | 0.19 | CRITICAL 11-18 00:31 → 11-20 23:40 (8 alert、71h) → WARN 11-21〜12-01 (N 26-29、EV −6.9〜−9.0) → **CRITICAL 12-02 01:12 → 12-05 06:01 (5 alert、77h)**。Wilson_hi 35.9% でも BEV に届かない。11-05 alert で既に N 36 / −8.30 ([[dt-sr-channel-reversal]] 11-06 節) = 系列最深 |
| wick_imbalance_reversion × AUD_JPY | 持続型 | 34 | −3.029 | 41.2% | 26.4% | 0.58 | CRITICAL 11-18〜11-20 00:17 (6 alert) / 11-24 16:57 → 11-26 01:33 (4 alert) / **11-27 16:08 → 12-05 06:01 (17 alert 連続、7.6 d)**。EV −2.39〜−6.11、一度も正なし。AUD_JPY は friction 表未掲載 (BEV 不明) だが EV 負は friction 控除前の gross ではなく alert の net 定義 |

値凍結の注意 (08-10 doc §2 と同じ): 11-28 → 12-01 / 12-04 → 12-05 の値固定は週末 (11-28 土 / 11-29 日、12-05 土) で feed 断ではない。独立観測を伴う持続は各セルとも平日区間で 24h+ 確保 (bb_squeeze 11-25 → 11-27 N 30→32→31、wick 11-30 → 12-03 N 31→33→35→39、dt_sr GBP_JPY 12-02 → 12-04 N 31→32→34→38)。

## 3. 保留 1 セル (符号 flip 型、次 cycle 規則)

| セル | 軌跡 | 理由 |
|---|---|---|
| london_breakout × EUR_USD | CRITICAL 11-18 → 11-26 01:33 (EV −0.83 → −0.015 へ縮小) → **OK 13 alert** 11-26 16:23 → 12-04 07:31 (EV +0.010 / +0.434 / +0.068) → CRITICAL 12-04 20:18 / 12-05 06:01 (N 50、EV −0.198、PF 0.91、WR 44.0% > BEV 39.7%) | 8 日間 EV 正の直後 ~10h で CRITICAL 化 = 08-05 §3 の保留型そのもの。CRITICAL 2 回の間隔 ~10h < 24h |

**次 cycle 規則 (凍結、08-05 §3 と同文)**: 2026-12-04 20:18 UTC から 24h 以上後の alert (= 12-05 20:18Z 以降) で当該セルが CRITICAL を維持していれば追加バッチで registry へ執行。EV が正へ復帰していれば保留解除。registry `r2-shadow-demote-batch3-deferred-london-eurusd` (deadline 12-06 → Tier A cron 12-07 00:20Z に TRIGGERED) が催促する。判定は alert 値のみ (本セルの outcome 行を直接読まない)。

### 3.1 次 cycle 判定 (2026-12-06、autopilot、rule:R2) = **(a) CRITICAL 維持 → batch 4 執行**

| alert (UTC) | 12-04 20:18 からの経過 | severity | N | EV | WR | Wilson_lo | PF |
|---|---|---|---:|---:|---:|---:|---:|
| 12-05 06:01 | 9.7h | CRITICAL | 50 | −0.198 | 44.0% | 31.2% | 0.91 |
| 12-05 19:52 | 23.6h (24h 未達) | CRITICAL | 50 | −0.198 | 44.0% | 31.2% | 0.91 |
| **12-06 05:50** (cron) | **33.5h** | **CRITICAL** | 50 | −0.198 | 44.0% | 31.2% | 0.91 |
| 12-06 05:56 (workflow_dispatch、読み手修理の確認用) | 33.6h | CRITICAL | 50 | −0.198 | 44.0% | 31.2% | 0.91 |

- 凍結規則 (上記、08-05 §3 と同文) の判定入力 = 12-04 20:18Z から 24h 以上後の alert = **12-06 05:50Z cron alert** (`raw/audits/shadow-promote-r2-alert-2026-12-06-0550.md`)。CRITICAL 維持 → **(a) 執行**。05:56Z の dispatch alert は同値 (判定には使わない、読み手修理 [[r2-alert-apply-demote-reader-vacuous-2026-12-06]] の確認用)。
- **開示**: 4 alert の値は 22W / 28L まで bit-identical = 週末 (市場 closed) で新規決済 0。「24h 持続」は時間の経過であって新しい outcome による持続確認ではない。08-05 §3 の規則も新規トレードを要求していない (xs_momentum 2 セルの判定 08-06 も同様) ので規則どおり執行し、事後に規則を変えない。月曜以降に EV 正へ復帰しても再 shadow 化は R1 のみ (§5 と同じ)。
- **非接触確認**: `_PAIR_PROMOTED` / `_ELITE_LIVE` に london_breakout なし (PR #401 Codex P2 の教訓どおり全文 grep)、`SQUEEZE_V2_LIVE_HOLD` 型の hold 経路なし (`strategies/scalp/__init__.py` `split_shadow_always` のみ) = live 送信ゼロ、primary 経路も gate で止まる。ECG #22 primary 非該当。判定は alert 集計値のみ (outcome 行の直接読み出しなし、P-10 遵守)。
- 変更: `modules/shadow_demote_registry.py` 33 → **34 セル** + `tests/test_shadow_demote_registry.py` pin (執行 / 同戦略 USD_JPY 非漏れ / §4 非執行セルの非 demote)。registry `r2-shadow-demote-batch3-deferred-london-eurusd` resolve (a)。執行記録: [[2026-12-06-session]]。

## 4. 系列内で CRITICAL を経たが現在 CRITICAL でないセル (記録のみ、非執行)

| セル | 軌跡 | 扱い |
|---|---|---|
| sr_break_retest × AUD_JPY | CRITICAL 11-18 → 11-27 16:08 (EV −3.74 → −0.06 へ単調縮小) → OK 11-28 (+0.353) → CRITICAL 11-29〜11-30 (−0.137) → **OK 12-01 → 12-05 (+0.75 / +1.26 / +0.29)**、N 54 | 08-05 §3 の「EV 正復帰 = 保留解除」側。4 ヶ月空白の間に執行していれば 11-18〜11-27 の持続で demote されていたセル = 空白が結果的に正しかった例 (ただし事後の正当化であり、規則は変えない) |
| sr_break_retest × USD_JPY | CRITICAL 11-18 → 12-02 (15 日、EV −0.05〜−0.91、PF 0.80-0.99) → WARN 12-03〜 (N 25-28、EV −0.8〜−1.2) | 現在 N<30 で gate 外。EV は負のまま = 次に N≥30 へ戻れば 24h 持続で執行候補。WR 48-50% は USD_JPY BEV 34.4% を大きく上回る高WR×負EV 型 (payoff 署名) |
| three_bar_reversal × USD_JPY | CRITICAL 11-18 → 11-21 14:12 (EV −0.17〜−0.43) → WARN (−0.018) → **OK 11-24 → 12-05 (+0.04〜+1.03)**、N 26 | 保留解除側 |
| lin_reg_channel × EUR_USD | OK (EV +1.5、N 29) 11-18〜11-25 → CRITICAL 11-26 16:23 の 1 回 (−0.470、N 30) → WARN (N 26-29、−0.48〜−1.30) | 1 回のみ = 非持続。N<30 |

## 5. 統計的性格の分離 (誤読防止)

- **dt_sr_channel_reversal × GBP_JPY / bb_squeeze_breakout × EUR_USD は素直な劣化型** (WR 20% / 33%、Wilson_hi が BEV_WR に届かない)。
- **dt_sr_channel_reversal × EUR_JPY / wick_imbalance_reversion × AUD_JPY は中間型** (WR 37-41%、Wilson_lo は BEV 未満、Wilson_hi は超える) — payoff 非対称 (PF 0.58) が主因で、v2.3 WS-Diag の「高WR×負EV」群には入らない。
- R2 は shadow 出血を止めるだけで entry の可能性を否定しない。再 shadow 化 / live 化は R1 のみ。
- 本 batch で `dt_sr_channel_reversal` は AUD_JPY (08-05) + EUR_JPY + GBP_JPY の 3 セルが demote 済み。EUR_GBP / EUR_USD / GBP_USD / USD_JPY は WARN/OK で emission 継続 = 戦略停止ではない。`SHADOW_RETIRED_STRATEGIES` には入れない (08-10 §4 と同じ根拠強度の理由)。

## 6. LOCK / pre-reg との相互作用 (開示)

- 執行 4 セルはいずれも **live セルではない** (`_PAIR_PROMOTED` / `_ELITE_LIVE` に該当なし、dt_sr_channel_reversal は 07-02 LIVE demote 済み、wick_imbalance_reversion × GBP_USD は 07-07 `_PAIR_DEMOTED`)。live 転送に変化なし。
- ECG #22 (`ecg-forward-second-look` 2027-01-31) の primary は session_time_bias ×2 (残存) で、本 batch の 4 セルは非 primary。ただし `shadow_demote_registry.py` の変更は epoch 境界として ECG の層化 permutation に自動的に取り込まれる (v2 §4、08-05 §4 と同じ)。
- registry の active entry で本 4 セルを entry_type に持つものはなし (`alpha-scan-b7-b8-livecell-recheck` / `hourblock-class-exempt-r2-rollback` の message にも非該当を確認)。E1 / E12 / MoF / rnb / sr_anti_hunt の LOCK 母集団に非接触。
- **判定に outcome の joint 計算は一切していない** (alert の集計値のみ、P-10 型凍結遵守)。

## 7. 実効と検証

- 経路: `modules/demo_trader.py` `is_shadow_demoted(entry_type, instrument)` gate (shadow_emit 経路 + pre-block 経路) → 該当セルの shadow emit を skip / block + `[R2_SHADOW_DEMOTE]` ログ。
- **PR #401 Codex P2 (4809560730) で経路の穴を修理**: `bb_squeeze_breakout × EUR_USD` は `_PAIR_PROMOTED` 在籍 (2026-05-07、根拠 shadow N 14 / EV +0.01) のため pre-block gate の live-tier 免除 (`_is_live_tier_exempt`) を受け、後段 `SQUEEZE_V2_LIVE_HOLD` (09-10 rule:R3) で winner → shadow 強制される = **shadow-only primary 経路**が demote をすり抜け、止まるのは displaced `shadow_emit_signals` 側だけだった (§6 の「live セルでない」は live 送信ゼロの意味で正しいが、tier 在籍の確認が甘かった — `_PAIR_PROMOTED` との交差は本セル 1 件のみ、`_ELITE_LIVE` 0 件)。修理 = 免除を「live に行く行」に限定: `_r2_demote_exempt = _is_live_tier_exempt ∧ ¬_squeeze_v2_live_hold_active(entry_type)` (hold ブロックと同じ述語を module 関数に共有)。hold 解除 (`SQUEEZE_V2_LIVE_HOLD=0`、R1 決裁後) では従来どおり免除 = live 送信挙動は不変。PRIME A/B lock は bb_squeeze に候補なし (`modules/prime_gate.py`) で gate 側では参照しない。pin: `tests/test_bb_squeeze_v2_live_hold.py` に `test_hold_plus_r2_demote_blocks_primary_shadow_path` (row なし / 送信なし / `scalp_eur:r2_shadow_demoted_cell` 1) + `test_hold_disabled_keeps_live_exempt_for_demoted_cell` (hold=0 で live 到達、block なし)、既存 hold pin は registry を外して読む。
- test: `tests/test_shadow_demote_registry.py` — expected set 29 → **33 セル**、`test_r2_batch_2026_12_05_persistent_critical_cells_demoted` (執行 4 / 保留 1 の非 demote / 同戦略健全セル 9 の非漏れ / 保留解除側 3 セルの非 demote)。`tests/test_shadow_promote_r2_alert.py` の `missing_cells` 検査は synthetic cell で registry 非依存のため不変。
- 実効の読み手: 次 alert (12-05 20:18Z 以降) の「Apply Demote Suggestion / Missing CRITICAL cells」が 5 → 1 (london_breakout のみ) になること、`[R2_SHADOW_DEMOTE] skipped shadow_emit` ログが 4 セルで出ること (Render app log)。
  - ⚠️ **2026-12-06 訂正 (autopilot、rule:R3)**: 「Missing CRITICAL cells 5 → 1」は**到達不能な読み手**だった — alert tool は cron 起動 (`python3 tools/...`) で registry を import できず、2026-05-08 以来 762/762 報告で Missing = CRITICAL 全件 (merge 後の 12-05 19:52Z alert も demote 済み 3 セルを Missing に列挙)。上の「`missing_cells` 検査は registry 非依存」も誤り (pytest 下でだけ registry が読めていた)。修理 + 有効な読み手 = [[r2-alert-apply-demote-reader-vacuous-2026-12-06]] §6 (修理 PR merge 後の最初の alert で `Registry cells: 33` ∧ `Already registered CRITICAL cells` に本 batch の 3 セル、registry `r2-alert-apply-demote-reader-postfix-readout` 期日 12-07)。`[R2_SHADOW_DEMOTE]` ログと 30d N 減衰の読み手は不変。
- **2026-12-07 実効 readout (autopilot、rule:R2 記録、月曜 Asia 00:00〜01:30Z = batch 3 (live 12-05 06:56Z) / batch 4 (live 12-06 12:15Z) 後の最初の市場時間)**: (i) R2 alert 12-06 23:55Z (`raw/audits/shadow-promote-r2-alert-2026-12-06-2355.md`) の Apply 節 = `Registry cells: 34` / `Already registered CRITICAL cells: 3` / **`Missing CRITICAL cells: 0`** ✅ (CRITICAL 3 = bb_squeeze×EUR_USD N 30 / london_breakout×EUR_USD N 50 / wick×AUD_JPY N 30 — `dt_sr`×GBP_JPY は N 29 で WARN に落ち、`dt_sr`×EUR_JPY N 26 WARN = 30d N の減衰が始まった)。12-06 Phase 6 の予測「Already registered 4」は CRITICAL 構成が変わったため 3 — 不一致ではなく構成変化。(ii) Render app log `[R2_SHADOW_DEMOTE]` (12-05 06:50Z〜12-07 01:30Z): **`blocked shadow-tracking cell bb_squeeze_breakout x EUR_USD` 12-07 00:52:43Z** = PR #401 Codex P2 で修理した pre-block 経路 (`_PAIR_PROMOTED` 在籍 + `SQUEEZE_V2_LIVE_HOLD` の shadow-only primary) が初めて実弾で止めた ✅。残り 4 セル (dt_sr×EUR_JPY / dt_sr×GBP_JPY / wick×AUD_JPY / london_breakout×EUR_USD) は窓内に signal 自体がなく (`london_breakout` は London 時間帯、`wick` は EUR_JPY で発火 = 非 demote セル → 正しく shadow 行生成) 未検証 = 読み手は開いたまま (次 run 以降の app log)。(iii) 30d N 減衰: 上記 (i) のとおり開始。
- deploy: `modules/` 変更 = Render auto-deploy 1 回。merge 窓 = 土曜 (open live 0 / shadow 0 / OANDA open 0、市場 closed) = market-safe。`storm_guard` 状態消失 25 例目になる (deploy 由来、material 0 = open live 0)。
- **2026-12-08 実効 readout #2 (autopilot、rule:R2 記録、Render app log `[R2_SHADOW_DEMOTE] blocked shadow-tracking cell` を phrase filter で前方検索、窓 = 各 batch の deploy live 以降)**: 執行 5 セル中 **4 セルで初実弾を確認** — `bb_squeeze_breakout x EUR_USD` 12-07 00:52:43Z (12-07 既報) / **`dt_sr_channel_reversal x EUR_JPY` 12-07 01:31:12Z** / **`dt_sr_channel_reversal x GBP_JPY` 12-07 01:56:39Z** / **`london_breakout x EUR_USD` 12-07 08:05:36Z** (batch 4、London 開始後 1h、以後 11:02Z まで毎 tick 継続 = 同 bar の再評価)。**`wick_imbalance_reversion x AUD_JPY` は 12-05 06:56Z〜12-08 02:45Z に signal 自体がなく未検証** (同戦略は GBP_JPY / EUR_USD で発火し `SCORE_GATE` / `session_pair` で止まる = 非 demote セルの正常経路)。R2 alert 12-08 01:15Z: `Registry cells 34 / Already registered 3 / Missing 0` 継続、CRITICAL 3 = bb_squeeze×EUR_USD (N 30 / −0.713) / london_breakout×EUR_USD (N 50 / −0.198) / wick×AUD_JPY (N 30 / −1.577)、dt_sr×GBP_JPY N 29 / EUR_JPY N 26 で WARN (30d N 減衰継続)。副作用の開示: demote gate は signal が続く限り **毎 tick** `_block("r2_shadow_demoted_cell")` を加算するため `block_counts` が 1 日で `scalp` 1,310 / `scalp_eur` 1,008 に達し、`scripts/trade_monitor.py` の絶対閾値検出器を毎 run 鳴らしていた → 検出器側を R3 で再定義 ([[trade-monitor-block-counts-vacuous-2026-12-08]])。gate の挙動は設計どおりで不変。
- **2026-12-09 実効 readout #3 (autopilot、rule:R2 記録)**: Render app log phrase filter `wick_imbalance_reversion x AUD_JPY` (12-08 02:45Z〜12-09 08:20Z、forward) — **`[R2_SHADOW_DEMOTE] blocked shadow-tracking cell wick_imbalance_reversion x AUD_JPY` 初出 12-08 12:46:42Z** (以後 12:51:49Z まで ~30 s 毎 = 同 bar の再評価、hasMore)。これで **執行 5 セル全てで初実弾を確認 ✅** (bb_squeeze×EUR_USD 12-07 00:52Z / dt_sr×EUR_JPY 01:31Z / dt_sr×GBP_JPY 01:56Z / london_breakout×EUR_USD 08:05Z / wick×AUD_JPY 12-08 12:46Z)。R2 alert 12-09 03:13Z: `Registry cells 34 / Already registered 3 / Missing 0` 継続、CRITICAL 3 = bb_squeeze×EUR_USD (N 30 / −0.713) / london_breakout×EUR_USD (N 50 / −0.198) / wick×AUD_JPY (N 30 / −1.577)、dt_sr×GBP_JPY N 29 / EUR_JPY N 26 WARN、sr_break_retest×USD_JPY N 22 / −0.791 WARN (N≥30 未達)。batch 3+4 の実効読み手はこれでクローズ、以後は 30d N 減衰 (alert 系列) だけを見る。

## 8. 関連

- [[r2-shadow-demote-2026-08-05]] (batch 1、判定規則の出典) / [[r2-shadow-demote-2026-08-10]] (batch 2、autopilot 執行の前例)
- `raw/audits/shadow-promote-r2-alert-2026-11-18-0031.md` 〜 `-2026-12-05-0601.md` (一次証拠 37 本)
- [[dt-sr-channel-reversal]] / [[bb-squeeze-breakout]] / [[wick-imbalance-reversion]] / [[london-breakout]]
- [[payoff-asymmetry-diagnosis-2026-07-07]] / [[friction-analysis]] (BEV_WR)
- [[2026-12-05-session]]
