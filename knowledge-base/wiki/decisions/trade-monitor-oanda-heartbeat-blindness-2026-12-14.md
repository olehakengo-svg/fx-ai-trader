# OANDA REST 401 (トークン失効型) を 37 時間誰も鳴らさなかった — trade_monitor が `status.oanda` を読んでいない (2026-12-14、rule:R3)

**種別**: 本番インシデント (OANDA API 認可失効、復旧は user 専権) + 監視の構造盲点 (scripts のみ、live 経路・engine 非接触) ／ **同族**: [[trade-monitor-block-counts-vacuous-2026-12-08]] (恒真 detector) → [[trade-monitor-live-fill-blindness-2026-12-09]] (鮮度 SSOT 未読) → [[trade-monitor-perf-window-2026-12-11]] (全期間累積) → 本件 (接続 SSOT 未読)。前提: [[live-frequency-and-oanda-status-survival-2026-09-01]] (OANDA JP API 存続条件 = Gold + 残高 25 万円、割れると API 停止 + トークン再発行 FAQ 1730)

## 0. 要約

- 2026-12-12 **15:26:28Z** (土曜、市場閉場中) に OANDA REST が `GET /v3/accounts/{id}/openTrades` で **HTTP 401 `{"errorMessage":"Insufficient authorization to perform request."}`** を返し始めた。15:27〜15:38Z は断続 (heartbeat ERROR 15:27:16 / 15:30:22 / 15:35:27Z、最終 OK **15:38:29Z** = `nav_at`)、以降は **全 endpoint** (account / summary / openTrades / pricing / candles) が 401 で恒常化。12-14 04:39Z 時点で 37.0h 継続、heartbeat は 60 秒毎に ERROR を刻み続けている (`recent_errors` 5 件 = 直近 10 分)。
- 影響: LIVE 送信口 (OandaBridge)、SL/TP broker 同期 (`_sync_oanda_closures`)、SVK (status volume keeper)、OANDA 価格/candles が物理停止。shadow 行は Massive/yfinance fallback で流れ続ける (12-13 22:00Z 開場以降 shadow 10 行、live 0)。**open live 0 / OANDA open 0** なので資金リスクは 0 (material 0)。
- 誰も鳴らさなかった理由 = **`scripts/trade_monitor.py` は `status.oanda` を一度も読んでいなかった**。接続系の検出器は `main_loop_alive / watchdog_alive / emergency_killed / main_loop_restarts` だけ。12-09 に入れた鮮度 SSOT relay は `live_fill_row stale` を鳴らすが、その文面は「fill が無い」であって「送信口が死んだ」ではない (12-10 分解で stale の原因 = agg_kelly gate + carry_dip 供給 0 と確定済み → 読み手は「既知の原因」と読む)。daily_report は heartbeat の NAV/latency を表にするだけで `status` を読まない。12-12 08:58Z の monitor run は発生前、12-13 (土日) は cron 対象外、12-14 06:00Z 以降の run も修理前なら heartbeat を見ない。
- 訂正 (12-14 05:1xZ 判明): **wiki-daily の 12-13 20:20Z run (12-11 定時の 2.2 d 遅延発火) は `oanda/transactions` 401 と NAV キャッシュ凍結を観測し index.md に「未決 60: heartbeat `error` の読み手不在」として初記録していた** — ただしその run はローカル main (11-27 で座礁、staged 33 ファイル 3,897 行) で走り、origin 未到達・kb-rescue ref なし・Discord alert なし。つまり「人間に届く経路で鳴った」のは本 PR 後の 04:58Z run が最初 (発生から 37.5h)。観測はあったが到達しなかった = 座礁 KB 問題 ([[main-checkout-stranded-phase1b-rescue-2026-08-12]] 型、`reset --hard` は user 専権) と検出器不在の二重欠陥。
- 復旧は **user 専権** (OANDA トークン再発行 → Render env `OANDA_API_TOKEN` 更新)。autopilot は env 値を読めず・発行できない。
- R3 修理 (本 PR): `check_oanda_heartbeat` = heartbeat SSOT の relay (ok 以外は鳴らす、閾値を発明しない、401 は文字列一致で「トークン/entitlement 失効 = user 専権」と決定論的注記)、`[SSOT:oanda.heartbeat]` タグで LLM 診断から除外 (`split_llm_issues` を `[SSOT:` 接頭辞一般化)。本番陽性対照 = 修理後 1 run で 🔴 1 件 (最終 OK 12-12 15:38:29Z / 壁時計 37.0h / 401 本文 / recent_errors 5)、LLM 入力 0 件。pin `tests/test_trade_monitor_oanda_heartbeat.py` 10 本。

## 1. 時系列 (Render app log、srv-d6va1of5r7bs73en10vg、instance nl6lq = 12-11 07:50Z deploy の pid 97)

| 時刻 (UTC) | 事象 | 出典 |
|---|---|---|
| 12-11 22:32:22 | heartbeat ERROR = ReadTimeout (`/summary`) — 一過性、401 ではない | Render log (陰性対照: 401 以前の最後の ERROR) |
| 12-12 08:58:03 | trade-monitor run 48955078488 = 3 件 (live stale 等)、OANDA は見ていない | `gh run view` |
| **12-12 15:26:28** | **初 401** `GET …/openTrades → 401 Insufficient authorization` | Render log forward 検索 (15:00Z〜、`401`) |
| 15:27:16 / 15:30:22 / 15:35:27 | heartbeat ERROR ×3 (断続) | Render log `Heartbeat ERROR` |
| **15:38:29** | **最終 OK** (`nav_at`、NAV ¥269,739.40 / open 0) | `/api/demo/status.oanda.heartbeat.nav_at` |
| 15:39〜 | 全 endpoint 401 恒常化 (account / summary / openTrades / pricing / candles) | Render log 12-13 21:00Z〜 backward 40 行 全て 401 |
| 12-13 22:00 | 市場開場。shadow 10 行 (12-14 04:21Z まで)、live 0 | `/api/demo/trades?date_from=2026-12-13` |
| 12-14 04:33:54 | autopilot 発見。engine tick ok / pid 97 / open live 0 / shadow 1 | `/api/demo/status` |

発生時刻は **PR deploy と無関係** (最終 deploy 12-11 07:50:17Z、再起動なし、pid 不変)。土曜 15:26Z = JST 日曜 00:26 — OANDA 側の処理 (トークン失効 / 口座ステータス処理 / メンテナンス) の時刻帯。

## 2. 原因候補 (autopilot は識別できない — user 画面が要る)

| 候補 | 整合する事実 | 不整合 / 未確認 |
|---|---|---|
| (a) OANDA 側トークン失効 (FAQ 1730 型: ステータス条件割れ → API 停止 + 再発行) | 401 が全 endpoint・恒常、週末深夜 JST の発生 | **12 月は Gold のはず**: 11 月 SVK −¥2,070 ≈ 26 RT (目標 $520k 到達)、12 月も 12-11 に 26 RT で $520k 到達 (`status_volume_keeper.volume_usd = target`)。NAV ¥269,739 > 床 ¥250,000。存続条件は満たしている = 条件割れ型ではない可能性 |
| (b) user がトークンを再発行/失効させた (画面操作) | 週末 JST 深夜 | 対話記録なし (12-11 以降 user セッション無し) |
| (c) OANDA 側の口座/トークン運用変更 (有効期限、規約同意、本人確認再要求 等) | 週末一括処理の時刻帯 | 画面でしか判らない |

**判定は user の OANDA 画面 (API トークン管理 / ステータス / お知らせ) で行う。** autopilot は (a)〜(c) のどれにも賭けない (lesson: 原因を捏造して KB に commit しない、[[trade-monitor-block-counts-vacuous-2026-12-08]])。

## 3. 影響の棚卸し (code 読み)

| 経路 | 401 下の挙動 | material |
|---|---|---|
| LIVE 送信 (`OandaBridge.open_trade` → `_do`) | `market_order` が 401 = 非 retryable → `OPEN … FAILED` log + `pending_op_mark_failed`、demo 行は `is_shadow=0 ∧ oanda_trade_id=''` のまま残る (clean live 定義 `oanda_trade_id != ''` から自動的に外れる = clean N は汚れない) | 12-13 開場以降 live-eligible 候補 0 (agg_kelly gate + carry_dip 供給 0、[[live-silence-decomposition-agg-kelly-gate-2026-12-10]]) → 送信試行 0 |
| SL/TP broker 同期 (`_sync_oanda_closures` / `_sync_demo_to_oanda`) | openTrades 401 → 同期不能。open live 0 なので突合対象なし | 0 |
| SVK (`modules/status_volume_keeper.py`) | 12 月 target 到達済み (`last_skip_reason = target_reached`)、RT 試行なし。**1 月 1 営業日から RT が `open_failed` で全滅** → 2 月 Gold 条件 ($500k) 未達 = 復旧が 1 月中に無ければ存続条件も二次的に割れる | 2027-01 以降 |
| 価格 (`pricing` / `candles`) | OANDA 401 → Massive/yfinance fallback で shadow 継続 (12-13 開場後 shadow 10 行) | shadow の価格ソース混在 (regime 注記のみ) |
| E1 positioning ingest | `verified:*:outlook` fresh 0.1h (registry watch) = 別経路、影響なし | 0 |
| NAV 監視 / F4 資金時計 | `nav_at` 12-12 15:38Z で凍結 (nav_floor_projection は nav_at を読む設計 = 障害中の窓ずれなし、PR #295) | 読み手は「NAV 更新停止」を 37h 気付かず |

## 4. 盲点の構造 (なぜ 3 run 分の検出器が黙ったか)

`trade_monitor.main()` の検出器と「送信口が死んだ」への感度:

| 検出器 | 読む SSOT | 本件への感度 |
|---|---|---|
| `check_system_health` | main_loop / watchdog / emergency / restarts | 0 (engine は健全) |
| `check_row_freshness` (12-09) | `freshness_ui` 4 系列 | `live_fill_row stale` は鳴るが原因不問 (12-10 以降「既知 = gate + 供給」と読まれる) |
| `check_trade_activity` | `/api/demo/trades` 4h 窓 (shadow 込) | 0 (shadow が流れる) |
| `check_open_positions` (12-10) | open live 行 | 0 (open live 0) |
| `check_block_counts` (12-08) | block_counts / tick_counts | 0 (送信失敗は block ではない) |
| `check_logs` | `/api/demo/logs` の `ERROR` / `Exception` / `Traceback` 文字列 | **部分感度・偶然依存** — `💓 OANDA Heartbeat ERROR: …` は `_add_log` 経由で logs に入り文字列一致する。ただし要求 `limit=200` に対し本番は **30 行**しか返さず (12-14 04:3xZ 実測: 30 行中 heartbeat 3 行)、他ログが混むと窓から落ちる。鳴っても文面は「ログにエラー検出 (N件)」+ 先頭 3 行で、LLM 診断に raw で渡る (原因推測の余地)。修理後は SSOT を決定論的に読む経路が主、`check_logs` は従 |
| **`check_oanda_heartbeat` (本 PR)** | `status.oanda.heartbeat` | status ≠ ok で鳴る。401 は決定論的注記 |

同族 4 件 (12-08 / 12-09 / 12-11 / 本件) の共通形 = **engine 側に SSOT があるのに monitor が読まない / 読む窓が偶然依存**。12-09 の lesson「SSOT を作ったら既存消費者を grep で棚卸し」の棚卸し対象に `status.oanda` が入っていなかった (当時は `freshness_ui` だけを棚卸し)。本 PR で `/api/demo/status` の top-level キー全てを monitor の読み手表 (§4) に載せ、未読キーを明示した: `block_counts` (12-08) / `freshness_ui` (12-09) / `open_trades` (12-10) / `oanda` (本件) が読み済み、**未読 = `strategy_status` / `status_volume_keeper` / `price_shock_rev_auto_demotions` / `sltp_checker_active` / `storm_guard` (oanda 配下)** — これらは別 R3 候補 (読み手が無い SSOT は write-only、MEMORY `project_c1_candidate_readout_hull_funnel_2026_08_24` 型)。

> **訂正 (2026-12-20、[[trade-monitor-engine-ssot-readers-2026-12-20]] §1)**: `storm_guard` は 10-19 (PR #337) から `scripts/anomaly_watcher.py::check_storm_guard` + `scripts/daily_report.py::_build_storm_guard_table` が読んでいた = 「未読」は trade_monitor 限定の話で alert 経路は既存。`status_volume_keeper` は `tools/nav_floor_projection.py` が telemetry として読むが alert 経路は無かった。残り 3 本 (`strategy_status` / `price_shock_rev_auto_demotions` / `sltp_checker_active`) は読み手ゼロ。12-20 に `check_engine_ssots` で 4 本 (storm_guard を除く) に読み手を付けた。

## 5. 修理 (rule:R3、scripts + tests のみ、engine 非接触)

- `scripts/trade_monitor.py`: `OANDA_SSOT_TAG = "[SSOT:oanda.heartbeat]"`、`SSOT_TAG_PREFIX = "[SSOT:"`、`OANDA_AUTH_ERROR_MARKER = "Insufficient authorization"`、`_hours_since`、`check_oanda_heartbeat(status, now)`。main では `check_system_health` の直後に呼ぶ。`split_llm_issues` は `[SSOT:` 接頭辞で一般化 (freshness / oanda / 今後)。
- 鳴る条件 = SSOT の `status` ∈ {error, inactive, unknown} または `status.oanda` / `heartbeat` 不在・空・壊れ。**ok 以外は 1 回でも鳴らす** (何回連続なら本物かは発明しない — 一過性 timeout は 12-11 22:32Z の 1 件/日程度で、鳴っても本文に「Max retries exceeded」と理由が出る = 誤発火ではなく事実の relay)。
- 本文 = 最終 OK (`nav_at`) + 壁時計経過 (「壁時計」と明示、市場オープン換算は SSOT に無い) + `last_check` + error 先頭 160 字 + `recent_errors` 件数 + (401 のみ) 「トークン/entitlement 失効 = user 専権」注記。
- 陽性対照 (本番 12-14 04:39Z): `🔴 **OANDA heartbeat ERROR** [SSOT:oanda.heartbeat] — 最終 OK 2026-12-12T15:38:29.742963+00:00 (壁時計 37.0h 前)、last_check 2026-12-14T04:39:32…、error: {"errorMessage":"Insufficient authorization to perform request."}、recent_errors 5 件 — HTTP 401 型 = …` / 他検出器 = live stale のみ / LLM 入力 0 件。
- pin: `tests/test_trade_monitor_oanda_heartbeat.py` 10 本 — (1) 実 snapshot 陽性対照 (SSOT 値 + 401 注記) (2) 同 snapshot で既存検出器が黙る盲点記録 (3) ok 静か / unknown・inactive 鳴る / 不在・空・壊れ を state 名付きで鳴らす (4) 両 SSOT タグが LLM 入力から落ちる (5) timeout 型に 401 注記が付かない / fetch 失敗は [] / ISO 両形式。monitor 系 5 ファイル 48 passed。

### 5.1 同日 2 件目 — `check_logs` の二重計数 (PR #416 merge 後 1 run 目で露見)

04:58Z run (workflow_dispatch) は relay を SSOT 値付きで鳴らし Discord に届いた (§6 (a) ✅) が、`check_logs` が `/api/demo/logs` の `💓 OANDA Heartbeat ERROR` 行 2 本を「🚨 ログにエラー検出 (2件)」として拾い、この issue は SSOT タグが無いので `diagnose_with_llm` に raw で渡った → 診断節に「practice/live トークン混在」「IP 制限」「環境変数が古い」等の推測が `raw/trade-logs/2026-12-14-monitor.md` (commit a5f8f3290) に commit された。§4 で「`check_logs` は部分感度の従」と書いた直後に、その従が主の分離を迂回した形 = [[trade-monitor-block-counts-vacuous-2026-12-08]] の「LLM 診断が原因を捏造して KB に commit」の再演。修理 = `check_logs(logs, ssot_covered_markers=…)`: relay が鳴った run では `OANDA Heartbeat` を含む行を error 計数から外す (relay が無音の run では空 tuple で従来どおり = fallback 維持)。pin 3 本追加 (鳴った run で除外 / 無音 run で保持 / 無関係 Traceback は除外後も数える)。本番陽性対照 05:01Z (deploy 直後、pid 132): relay 1 件 / covered check_logs [] / fallback [] (この瞬間の 30 行窓に heartbeat 行なし = 偶然依存の実例)。

## 6. 決裁点と読み手 (registry)

- **`oanda-api-401-token-restore` (user 専権、期日 12-15 = 即 TRIGGERED)**: OANDA 画面で原因 (§2) を確認 → トークン再発行 → Render env 更新。復旧の読み手 = `/api/demo/status.oanda.heartbeat.status == ok ∧ nav_at > 2026-12-12T15:38:29Z`。autopilot は毎 run 冒頭で読み、復旧していれば resolve + 復旧時刻を本 doc §1 に追記。**復旧まで**: LIVE 転送 0 (fill 到着なし = `live-fill-threshold-recalibration` の誤発火計数には「fill 到着中」でないので入れない)、SVK 1 月 RT 全滅見込み、F4 NAV 更新停止。
- **`trade-monitor-oanda-heartbeat-postfix-readout` (12-16)**: merge 後 2 run の Actions log に `🔴 **OANDA heartbeat ERROR** [SSOT:oanda.heartbeat]` (復旧前) または alert 不在 ∧ status ok (復旧後) が出る、`### 診断` 節に OANDA 原因の捏造が無い (SSOT タグ分離の実効)。
- 本件は Rule 2/3 の降格・停止判断を**伴わない** (gate / lot / セル不変)。「fill ゼロ」の帰属は 12-10 分解 (gate + 供給) に **12-12 15:38Z 以降は送信口死亡が重畳** と注記して読む。

## 7. 関連

- [[2026-12-14-session]] / [[live-frequency-and-oanda-status-survival-2026-09-01]] / [[integrated-decision-packet-d1-d12-2026-09-22]] (UD1 Gold 画面、`oanda-gold-monthly-status-record-2026-10` 未回答) / [[trade-monitor-live-fill-blindness-2026-12-09]] / [[trade-monitor-perf-window-2026-12-11]] / [[nav-floor-f4-estimator-decomposition-2026-09-22]]
- `modules/oanda_bridge.py` (`run_heartbeat` / `get_heartbeat`) / `modules/oanda_client.py` (`_request`: HTTP ≥400 → `{"error": code, "message": text}`) / `modules/status_volume_keeper.py` / `scripts/trade_monitor.py` / `.github/workflows/trade-monitor.yml`
