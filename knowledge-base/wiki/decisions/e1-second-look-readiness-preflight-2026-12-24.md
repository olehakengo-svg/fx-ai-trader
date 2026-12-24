# E1 second look (cutoff 2026-12-30T06:33:31Z) 凍結の事前点検 + OANDA 401 contingency の事前宣言 (2026-12-24、rule:R3)

> autopilot 12-24 (木曜 Tokyo 午後、固定日ゼロの空き run)。対象 = registry `e1-second-look-freeze-due` (12-30) / `e1-prereg-second-look` (2027-01-05)。**snapshots の値・統計には一切触れていない** (手順書 §6-2)。本稿は手順の点検と contingency の **cutoff 前の固定** であり、pre-reg の定義・look 日付・対象 combo (S1×24h のみ) は不変。

## §1 なぜ今やるか (R3、記録 + 手順)

- 12-30 は年末窓の中 (autopilot 定時 run に祝日規則なし、ただし 12-25 / 01-01 のホスト可用性は保証なし = [[sprint-1122-close-review-2026-12-22]] §4 #6)。凍結は **1 回だけ** (attempt 台帳 + marker) なので、当日に手順書 §3 の前提が欠けていると「試行が台帳に残る失敗」か「postpone 不可の遅延」になる。
- first look の経験: (a) 10-06 の preflight で vendor 欠落 1,125 本が判明し補填 tool を当日起案 ([[e1-first-look-runbook-2026-09-22]] §3)、(b) 11-06 は元凍結 artifact 本体 (gitignored) が worktree に無く REFUSED (無害だが手戻り)。同じ形の手戻りを 12-30 に起こさないための点検。
- **新事実**: 手順書 §3 (a″) の補填元 OANDA v20 candles が **ローカル token でも 401** (api-fxtrade / api-fxpractice とも candles・account 401、12-24 05:3xZ 実測、status のみ記録) = 本番 heartbeat の 401 (12-12 15:26Z〜、12 日目) と同じ token 失効。401 が 12-30 まで続くと (a″) が走れず、既定の手順では凍結が止まる。

## §2 点検結果 (全て 12-24 05:1x〜05:4xZ、値は件数・時刻・sha256 のみ)

| # | 手順書 §3 の前提 | 結果 | 出所 |
|---|---|---|---|
| 1 | 元凍結 2 本の `--verify` (look 2 起動時に tool が内部要求) | **両方 OK (各 15 files)**: 10-08 版 roundtrip OK (snapshots 48,582 / health 76,499)、11-05 postponed 版 roundtrip OK (snapshots 65,854 / health 103,561)、marker OK、attempts after freeze 0 / head OK | `e1_positioning_frozen_export.py --look 1 [--postponed] --verify <sha256>` (本 worktree、artifact 本体は worktree `autopilot-1009` / `autopilot-1106` から同パスへ複製、`data/cache/e1_frozen_look1_2026-11-05/artifact_backup/` にも 41.9 MB 保持) |
| 2 | ingest 鮮度 (E1 13 キー) | fresh 13/13 (`verified:*:outlook` 0.1 h、`last_cycle_at` 2026-12-24T05:12:07Z、`consecutive_cycle_failures` 0) | `prereg_trigger_watch.py` + `/api/positioning/status` |
| 3 | `--dry-run-health` (GET のみ、limit 5) | 5 行 (id 1..5、2026-07-17T08:40:27Z)、書込みなし | tool |
| 4 | (a) refresh 15m 13 pair (共有 cache `data/cache/massive/`、末尾 11-06 03:15Z で 7 週停滞) | **13/13 末尾 2026-12-24 05:15Z** (delta +3,664〜3,670 本/pair、失敗 0、exit 0) | `bt_data_cache.py refresh 15m <13 pair>` (主 checkout から) |
| 5 | 窓 [t0, 12-24 05:15Z] の vendor 内部欠落 (`--dry-run --look 2`) | **1,985 本** (EUR_JPY 859 / AUD_USD 484 / GBP_JPY 445 / EUR_AUD 98 / EUR_GBP 41 / USD_CHF 20 / GBP_USD 14 / USD_JPY 13 / EUR_USD 3 / AUD_JPY・NZD_USD・USD_CAD・NZD_JPY 各 2)、extra_in_window は NZD_JPY 1 (他 0) | `e1_ohlcv_gap_backfill.py --dry-run --look 2` |
| 6 | 11-05 postponed 補填 (1,864 本) との差分 = **11-05 以降の新規欠落** | **+121 本** = GBP_JPY 51 (max run 26、first 11-20T00:00Z) / AUD_USD 48 (max run 26、first 11-20T00:00Z) / EUR_JPY 7 (max run 6、11-20) / USD_CHF 6 / GBP_USD 5 / USD_JPY 4 (いずれも max run 1、11-08 / 11-15 22:15Z) / 他 7 pair 0。形状は first look と同じ (平日 00:00Z 起点のアジア時間帯、11-20 は GBP_JPY・AUD_USD 同時) | §2 #5 − `raw/bt-results/e1-ohlcv-gap-backfill-first-look-postponed-2026-11-05.json` |
| 7 | (a') preflight `--look 2 --ohlcv-src <共有 cache>` | 0/13 OK = `stale_tail` (lag 580 本、cutoff が未来なので当然) + `interior_gaps` (13/13、#5 の本数) | tool (API・lock・台帳に非接触) |
| 8 | (a″) の補填元 OANDA candles | **401** (ローカル `.env` の `OANDA_TOKEN`、fxtrade / fxpractice とも、candles と account summary 両方) | curl、HTTP status のみ |

primary 6 ペア (USD_JPY / EUR_USD / GBP_USD / EUR_JPY / GBP_JPY / AUD_JPY) のうち新規欠落を持つのは USD_JPY 4 / GBP_USD 5 / EUR_JPY 7 / **GBP_JPY 51**。AUD_USD 48 は confirmatory。

## §3 処置 (rule:R3、code = tool の経路追加のみ、estimand の値に不変)

`tools/e1_ohlcv_gap_backfill.py` に 2 つの経路を追加 (`tests/test_e1_ohlcv_gap_backfill.py` +5 本、既存 pin は全て維持):

- **`--prior-fill DIR`**: 前回 look の複製 (`data/cache/e1_ohlcv_postponed/`、出所 = 同じ OANDA v20 mid、取得日 11-06) に既にある欠落スロットは**そこから先に埋め**、残り (前回 window_end 以降の新規欠落) だけ OANDA へ要求する。使う行は「src に無い ∧ 窓内の欠落スロット ∧ prior にある」のみ、既存行不改変の assert は従来どおり。件数は `filled_from_prior_bars` / `filled_from_fetch_bars` に分けて audit に残し、`provenance_prior` を併記。pair 不在 / index 不正の prior は `prior_status` に記録して無視 (fetch へ)。
- **`--no-fetch`**: OANDA client を作らない。prior で埋まらない欠落は `unfilled_bars` (+ `unfilled_first` / `unfilled_max_run_bars`) として残す = 黙って受容しない原則は不変で、凍結側 `--ohlcv-max-gap-bars N` (pair 毎の**合計**欠落本数 ≤ N、末尾 lag は別計上) の明示受容と verdict 併記を要求する。
- 11-06 の postponed 補填は OANDA を 1 回だけ使っており、同じ bar を再要求する理由はない (出所の同一性は sha256 と audit で辿れる)。401 の有無にかかわらず 12-30 は `--prior-fill` を使う (OANDA 要求を 121 本 + α に減らす = 手順の一部を 401 非依存にする)。

**リハーサル (本 run、dst は scratch、共有 cache・`e1_ohlcv_look2` は未作成)**: `--look 2 --no-fetch --prior-fill data/cache/e1_ohlcv_postponed` → gap 1,985 / filled **1,864 (prior 1,864 / fetch 0)** / unfilled **121** (= §2 #6 と一致)。その dst で preflight (`--ohlcv-max-gap-bars 26 --ohlcv-drop-extra-bars`) → 11/13 が `stale_tail` のみ、GBP_JPY / AUD_USD は `interior_gaps` 残 (合計 51 / 48 > 26 = N は合計基準なので **N ≥ 51** が要る)。audit (値なし) = `raw/bt-results/e1-ohlcv-gap-backfill-second-look-readiness-2026-12-24.json`。

## §4 12-30 の手順 (手順書 §3 の look 2 版、cutoff 到達 06:33:31Z 後、絶対パス、worktree から)

```
M=/Users/jg-n-012/test/fx-ai-trader                    # 共有 cache を持つ主 checkout
(0) 元凍結 artifact 本体 2 本を worktree の同パスへ複製 → --look 1 --verify / --look 1 --postponed --verify が OK
(a)  cd $M && python3 tools/bt_data_cache.py refresh 15m USD_JPY,EUR_USD,GBP_USD,EUR_JPY,GBP_JPY,AUD_JPY,AUD_USD,NZD_USD,USD_CAD,USD_CHF,NZD_JPY,EUR_AUD,EUR_GBP   # 13/13 末尾 12-30 06:15Z を確認
(a″) python3 tools/e1_ohlcv_gap_backfill.py --look 2 --src $M/data/cache/massive --dst $M/data/cache/e1_ohlcv_look2 \
       --prior-fill $M/data/cache/e1_ohlcv_postponed [--no-fetch] \
       --audit-out knowledge-base/raw/bt-results/e1-ohlcv-gap-backfill-second-look-2026-12-30.json
(a') python3 tools/e1_positioning_frozen_export.py --look 2 --preflight-only --ohlcv-src $M/data/cache/e1_ohlcv_look2 --ohlcv-drop-extra-bars [--ohlcv-max-gap-bars N]   # 13/13 OK
(b)  同 --look 2 --slice-ohlcv --ohlcv-src $M/data/cache/e1_ohlcv_look2 --ohlcv-dst $M/data/cache/e1_frozen_look2_2026-12-30 --ohlcv-drop-extra-bars [--ohlcv-max-gap-bars N]   # 1 回だけ
(c)  同 --look 2 --verify knowledge-base/raw/bt-results/e1-second-look-freeze-2026-12-30.sha256
```

**分岐 (今固定、当日に選ばない)**:
- **F0: 401 復旧済み** (`/api/demo/status.oanda.heartbeat.status == ok` または curl candles 200): (a″) は `--prior-fill` あり・`--no-fetch` なし → 残り欠落を OANDA で埋める → unfilled 0 なら N 不要。unfilled > 0 (OANDA にも無い bar) は first look と同じく N 明示 + verdict 併記。
- **F1: 401 継続**: (a″) に `--no-fetch` → unfilled = 11-05 以降の新規 vendor 欠落 (12-24 時点 121 本、12-30 までの増分込み) → **N = 当日の pair 別 unfilled 合計の最大値** (12-24 時点なら 51) を (a') (b) に渡し、manifest `ohlcv_coverage.gap_bars` と verdict §8-3 に「MASSIVE 同一ソース + OANDA 補填 (11-05 まで) + 未補填 N 本 (pair 別内訳、max run)」を**既知 debit として併記**。判定器は horizon を配列位置で進めるため未補填は forward return / ATR を伸ばす側 (first look 10-06 の開示と同じ向き)。**postpone はしない** (§2.5-3 の postpone は family gate 不成立のためのもので、価格データの欠落は対象外。look 1 で 1 回限りの postpone を既に消費)。
- F1 で 401 が verdict 期日 (01-06) までに復旧しても、凍結後の再補填・再凍結はしない (1 回だけの原則)。

## §5 やらなかったこと

- `e1_ohlcv_look2` の実体作成 / 凍結 export / 判定器の試走 — cutoff 前 (§6-2、価格データ以外に触れない)。
- MASSIVE 1m からの代替補填 — 10-06 probe で 1m / 15m / 1h とも 0 本 (vendor 本体の穴) のため経路として採用しない。
- OANDA token の再発行 — user 専権 (registry `oanda-api-401-token-restore`)。本稿は復旧の有無に依存しない手順にした。

## §6 同 run の運用 readout (記録のみ、非接触)

- `oanda-api-401-token-restore`: heartbeat `status error` / 401 同文 / `nav_at null` / open 1 (shadow)、`last_check` 2026-12-24T05:16:48Z → 初出 12-12 15:26:28Z から **277.8 h (12 日目、木曜 Tokyo 午後)**。**ローカル `.env` token も 401** (§2 #8) = token 側の失効で Render env 固有の問題ではない。trade-monitor 新 cron (分 23) schedule run 12-23 06:09Z / 13:56Z / 19:59Z、12-24 00:27Z 全 success (relay 継続)。
- `local-main-staged-kb-carrier-rescue` readout #9: origin `kb-rescue/*` 0 本、fold cron 12-23 06:41Z / 19:22Z success (全 0)、`refs/kb-carrier/last` b55743b2b 不変、`.git/hooks/pre-push` 197 byte 旧版、主 checkout staged 49 → **51** (増分 = 12-23 wiki-daily 成果物 + 12-24 session stub) = 座礁 26 例目確定 (12-23 成果物 origin ABSENT)、本 run 成果物 = 27 例目候補。index / hooks 非接触 (refresh は working tree の gitignored parquet のみ。EUR_GBP / EUR_JPY の tracked parquet は既に 12-21 から `M`)。

## §7 出所索引

| 主張 | 出所 |
|---|---|
| `--verify` OK ×2 | tool stdout (本 run 05:2xZ) |
| refresh 13/13 / delta | `bt_data_cache.py refresh` stdout (scratch log) |
| gap 1,985 / 内訳 / +121 | `--dry-run --look 2` stdout + 11-05 audit JSON `pairs.*.filled_bars` |
| 401 (ローカル token) | curl HTTP status (token / 口座 ID は出力しない) |
| リハーサル unfilled 121 / preflight 残 2 pair | `raw/bt-results/e1-ohlcv-gap-backfill-second-look-readiness-2026-12-24.json` + preflight stdout |
| `--ohlcv-max-gap-bars` = 合計基準 | `tools/e1_positioning_frozen_export.py` `check_ohlcv_coverage` (`len(missing) > max_gap_bars`) |
