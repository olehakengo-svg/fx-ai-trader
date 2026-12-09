# trade_monitor の「block_counts異常」検出器は恒真だった — 通算 693 alert 中 453 本が設計 gate だけで鳴り、LLM 診断を捏造して KB に commit (2026-12-08、autopilot、rule:R3)

## 0. 要約

- `scripts/trade_monitor.py` (GitHub Actions `trade-monitor.yml`、平日 2h 毎) の `check_block_counts` は **`status.block_counts[k] > 200` で異常**と判定していた。
- `block_counts` は **再起動以来の per-tick 累積計数器** (`app.py` `/api/demo/block-counts` docstring: ~30s poll、最大 ~52x per-bar inflation、deploy でリセット)。設計どおり毎 tick 再評価される gate (R2 demote registry / 同一 bar dedup / rnb の WAIT tick 計数 …) は数時間で必ず 200 を超える → **検出器は稼働時間の関数で、異常の関数ではない**。
- 一次証拠 (`raw/trade-logs/2026-*-monitor.md` 173 ファイル、本 run で集計): alert **693 本中 453 本 (65%)** が `block_counts異常` のみ。**11〜12 月は 65 本中 61 本 (94%)**。alert 行 569 本に現れた reason の tally = `r2_shadow_demoted_cell` 637 / `direction_filter` 333 / `hedge_block` 328 / `no_signal` 219 / `order_bar_dedup` 208 / `max_open` 55 / `score_gate` 21 / その他 15 — **全て設計 gate**。実際の異常を 1 件も拾っていない。
- 二次被害: alert ごとに `diagnose_with_llm` が Claude API を呼び、「R2モデルの予測値とリアル結果の乖離」「`ihs_neckbreak` のデプロイ不整合」(12-07 17:41Z / 04:51Z) のような**存在しない原因を捏造**し、その本文が `raw/trade-logs/*-monitor.md` として main に commit され続けた (KB 汚染 + API 費 + Discord 通知の S/N 0)。
- 修理 (本 PR、tools/scripts のみ、live 経路不変): estimand を「**設計 gate 以外の reason の block events が mode の完了 tick 数の ≥ 0.8 倍 (events/tick、distinct-tick 割合の上限値) に再起動以来達している (= gate stuck 疑い)**」に再定義、分母 = `status.tick_counts[mode]`、設計 gate は `STRUCTURAL_BLOCK_REASONS` に宣言して **本文 (stdout) に件数を残す** (黙って捨てない)、入力は status の top-30 切り詰めでなく `/api/demo/block-counts` の全 key (不読込時は status に fallback し notes に明記)。

## 1. 検出器の構造 (なぜ恒真か)

| 要素 | 事実 | 出典 |
|---|---|---|
| 計数器の性質 | `_block_counts[mode:reason] += 1` を **tick ごと** に実行。block 条件が続く限り ~30s 毎に加算。再起動でリセット | `modules/demo_trader.py` `_block` (L1499-1561)、`app.py` L13765 docstring |
| 入力面 | `/api/demo/status` の `block_counts` は **上位 30 key に切り詰め** (`demo_trader.py` L2488) | 08-28 wiki-daily で既出 (index.md 2026-09-02 節) |
| 判定 | `v > 200` (絶対値、2026-04 v8.x 由来、以後不変) | `scripts/trade_monitor.py` 旧 L36 / L268-276 |
| 設計 gate の典型値 | 12-08 02:35Z (pid 96、deploy 12-07 01:27Z から 25h): `rnb_usdjpy:no_signal` 2723 / 2726 ticks、`scalp:r2_shadow_demoted_cell` 1310、`daytrade:order_bar_dedup` 639 … **>200 が 17 key、全て設計 gate** | `/api/demo/block-counts` 本 run 実測 (tests の SNAPSHOT) |

⇒ 判定式の真偽が「deploy からの経過時間」で決まる。08-28 の wiki-daily が「**block 絶対値を pull 間で diff するな**」と書いた事実と同根だが、monitor 側の検出器は見直されていなかった。

## 2. 一次証拠 (集計、本 run)

```
alerts total 693 / only-block_counts 453
2026-04  65 / 20    2026-05 114 / 31    2026-06  76 / 61    2026-07  85 / 67
2026-08 111 / 65    2026-09  88 / 75    2026-10  89 / 73    2026-11  58 / 54    2026-12 7 / 7
block_counts 以外の issue 種: 直近4時間トレード0件 34 / STATUS API 取得失敗 10 / 含み益・Shadow含み益 通知 多数
```

- 6 月以降は alert の 80〜94% が `block_counts異常` 単独。
- 12-07 の 2 本 (04:51Z / 17:41Z) の「診断」は上記のとおり捏造 (`ihs_neckbreak` は app.py L2519 が emit し `unknown_type` で block される**廃止 type** = 設計どおり、deploy 不整合ではない; 「R2 モデルの予測値」は存在しない)。

## 3. 設計 gate の宣言 (`STRUCTURAL_BLOCK_REASONS`)

| reason | なぜ大きくて当然か | 出典 |
|---|---|---|
| `r2_shadow_demoted_cell` | R2 registry のセルは signal が出る限り毎 tick block | `modules/shadow_demote_registry.py`、[[r2-shadow-demote-2026-12-05]] |
| `order_bar_dedup` | 同一 bar の 2 回目以降の signal を bar 終了まで毎 tick block | `[ORDER_BAR_DEDUP]` |
| `no_signal` | rnb lane の WAIT tick 計数 (block ではない) | [[rnb-shadow-lane-health-precheck-2026-09-22]] |
| `direction_filter` | rnb WAIT path = 100% WAIT | MEMORY `project_rnb_block_counter_estimand_2026_09_05` |
| `hedge_block` | shadow 建玉も数える R2/H2 設計 (user 決裁待ち、本修理の対象外) | index.md 2026-08-28 節 |
| `score_gate` / `conf<30` | 方向 misalign / confidence floor の毎 tick 再評価 | `[SCORE_GATE]` |
| `max_open` | 建玉が閉じるまで毎 tick | PR #363 (MEMORY `project_autopilot_2026_11_03_max_open_live_cap_r3`) |

宣言は「大きくて当然」の宣言であり、gate の是非を決めない。**宣言外の reason が mode の tick の 80% 以上を占める**ときだけ鳴る (例: `spread_gate` が stuck して全 tick を block)。

## 4. 修理と pin

- `scripts/trade_monitor.py`: `analyze_block_counts(status, block_payload)` (issues / structural / source / notes) + `format_block_summary` (stdout 1 行) + `check_block_counts` wrapper。`main` は `BLOCK_COUNTS_URL` を fetch して渡す。
- `tests/test_trade_monitor_block_counts.py` 9 本: (1) 旧規則が 12-08 実 snapshot の 17 key を鳴らしたことの記録、(2) 陽性対照 = 同 snapshot で issues 0 ∧ structural 17 を本文に残す、(3) counterfactual = 宣言を空にすると同 snapshot が鳴る (宣言が load-bearing)、(4) 非設計 gate 6000/6596 (91%) は鳴り比率を印字、(5) 旧規則なら鳴った 300 (4.5%) は鳴らない、(6) `unknown_type:ihs_neckbreak` 24/2725 は異常でない、(7) 入力の優先順位 (endpoint > status) と fallback の明記、(8) `tick_counts` 不在は閾値を発明せず notes に書く、(9) wrapper が summary を print。
- PR #408 Codex P2 (4835307646) 反映: 計数器は `unknown_type:<entry_type>` / `spread_gate(4.2>3.0)` のように suffix 付きで key を分けるため、key 単位の比率では同一 reason の block が薄まる (500+500 / 1000 ticks が 50%+50%) → **(mode, reason) で集約してから比率判定**し、alert 本文に構成 key を列挙。pin 10 本目 (`test_same_reason_split_across_suffixed_keys_is_aggregated`)。
- PR #408 Codex P2 2 巡目 (4835379664) 反映: 分子は block **events** で distinct tick ではない — `DemoTrader._tick` は primary + `live_promote_emit_signals` の各項目で `_tick_entry` を呼び同 reason を複数回加算し得る一方 `_record_tick` は 1 回。status に評価回数の分母が無く、distinct-tick 計数は engine 側 (`_record_entry_block`) の計装 = live 経路なので本 PR の外。対応 = estimand を「events/tick ≥ 0.8」と正直にラベル付けし (「tick の N%」と言わない)、alert 本文に「上限値 — 1 tick で複数 signal を評価すると複数回加算」を明記。誤発火率は registry readout で観測し、出たら engine 側 distinct-tick 計装を別 R3 で起案。pin 11 本目。
- 本 run の live 陽性対照: 本番 status + block-counts (02:35Z) → `stuck=0 structural(>200, not alerted)=17`、旧規則なら 17 key で alert。

## 5. 読み手 (実効確認) と残課題

- registry `trade-monitor-block-counts-postfix-readout` (期日 12-10): merge 後の `trade-monitor.yml` run で (a) `raw/trade-logs/*-monitor.md` に設計 gate だけの `block_counts異常` が**追加されない**、(b) Actions log に `block_counts: source=block-counts stuck=0 structural(...)=N` が出る、(c) 異常なし run は Discord 無送信のまま。
- 残課題 (本 PR の外): `diagnose_with_llm` の品質 (raw status を LLM に流す型、[[lesson-raw-json-to-llm]]) は検出器を直しても alert が出れば再発する — 次に鳴る alert の診断本文で再評価。`check_trade_activity` の「直近 4h トレード 0 件」(34 本) は shadow 行も含む `/api/demo/trades` を見るため live 無発火の検出器ではない (別件、未修理)。
- 同族 (恒真/空振り検出器): [[pr-review-gate-inline-blindness-2026-09-18]] (findings 軸恒真、MEMORY `project_review_gate_vacuous_2026_09_11`) / [[r2-alert-apply-demote-reader-vacuous-2026-12-06]] (import 黙殺) / 本件 (絶対閾値 × 累積計数器)。共通則: **検出器の estimand を「何が起きたら鳴るか」で書けないなら、その検出器は鳴った実績で評価する (鳴った回数 ≠ 捕捉した異常数)**。
- **2026-12-09 readout (autopilot) → registry resolve ✅**: merge 10fe6b18f (12-08 03:48Z) 後の run 3 本 (12-08 05:50Z / 17:17Z / 12-09 02:57Z) で (a) `*-monitor.md` は 12-07 が最終 = 設計 gate だけの `block_counts異常` 追加 0、(b) 3 run とも `block_counts: source=block-counts stuck=0 structural(>200, not alerted)=N` (N = 1 / 11 / 17、`source=status` なし)、(c) 3 run とも `✅ 異常なし` (alert 経路不実行)。副作用: `異常なし ∧ perf_notes` 経路 (`📊 16件の戦略通知`) が毎 run 走る (修理前も異常なし run 4 本で同内容を送っていた = 新規経路ではないが常態化) → 同日 UTC 日 1 回上限を追加。副次観測: 直近 40 run の実起動 2.35 run/平日 (宣言 11 の 21%、schedule 間引き)。**同時に、静かになった 3 run は `freshness_ui.live_fill_row` = stale (156h > 120h) の最中だった** = 本 tool が鮮度 SSOT を読まない構造欠陥 → [[trade-monitor-live-fill-blindness-2026-12-09]] (R3、同日修理)。

## 6. 関連

- [[2026-12-08-session]] / [[r2-shadow-demote-2026-12-05]] §7 (同 run の batch 3+4 実効 readout) / [[lesson-validity-check-pins-proxy-2026-09-02]]
