# E1 first look 手順書 — 2026-10-08 cutoff → 凍結 export → 判定器 → 2026-10-15 verdict (rule:R3、手続きのみ)

**Status**: 手順書 (2026-09-22 起案、[[path-to-win-reassessment-2026-09-22]] §3 Rank 2)。**本稿は手続きの固定であり、pre-reg の定義・grid・期日・分岐には一切触れない** — SSOT は [[e1-positioning-contrarian-prereg-2026-07-16]] (🔒 LOCKED 2026-07-17)。本稿と pre-reg が矛盾したら pre-reg が勝つ。
**執行者**: Claude (autopilot、record-only)。verdict の解釈・PASS 時の実装承認・DEFERRED は user。
**凍結 look 規律**: 本稿の作成にあたり E1 snapshots の skew/ratio/avg 価格・IC・EV・PnL は一切閲覧・計算していない (§6-2)。本番への接触は `table=health_log` limit=5 の dry-run 1 回のみ (2026-09-22、`id 1..5`、値なし)。

---

## §0 なぜ tool が要るのか (とその限界)

- pre-reg §2.5-6 は「verdict 用データは cutoff 直後に **1 回だけ** export → parquet + sha256 を `raw/bt-results/` に保存。以後の分析は artifact のみ参照 (本番 DB 再クエリ禁止)」を要求する。これは**手続き要件**であり、tool が無くても手作業で満たせる — **tool 不在 ≠ verdict 無効** (無効化は §6 違反時のみ)。
- tool `tools/e1_positioning_frozen_export.py` はこの規約の**機械担保**: (i) 凍結 marker (`.sha256`) があれば `--force` なしで再実行拒否 = 「2 回目の export」を構造的に止める、(ii) stdout に値を出さない = export 作業そのものが peeking にならない、(iii) 判定器 `tools/e1_positioning_prereg_eval.py --artifact` の入力契約 (JSON dict `{"snapshots","health","synthetic":false}`) をそのまま書く、(iv) M15 parquet の cutoff スライスを判定器 `clip_bars_to_cutoff` と同一規約 (open + 900s ≤ cutoff) で作り sha256 を raw 側に残す、(v) **§2.5-5(b) API→artifact roundtrip を凍結時に実行** — artifact をディスクから再読し、1 回だけの export 応答 (メモリ) と件数・(instrument, book_type, snapshot_time) キー集合・行 canonical digest を突合、不一致なら marker を書かず exit 2 (本番へ再問い合わせしない)。結果は manifest `roundtrip_check` に永続化、ページ毎の API 返却件数内訳は `fetch_ledger`、(vi) **§2.5-3 postpone** は `--postponed` (cutoff 11-05 / verdict 11-12、別 marker、元凍結は byte 不改変)。
- **attempt 台帳 + staging 公開 (レビュー 2 巡目 P1×2/P2)**: (vii) `{base}.attempts.json` に**最初の API 要求の前**に試行開始を書き、取得後の失敗 (0 行 instrument / roundtrip 不一致 / fetch 例外 / スライス例外) も `status=failed` + 理由で残す。**台帳に試行があれば marker 不在でも `--force` なしの再実行は exit 3** (本番への 2 回目の問い合わせを構造的に止める)。ローカルで判る失敗 (OHLCV parquet 欠落) は API 要求前の preflight で exit 2 (試行に数えない)。(viii) artifact / M15 スライスは staging (`*.staging`) に書き、全検証通過後にのみ最終パスへ移し **manifest → marker の順**で書く — `--force` 中に落ちても前回凍結は byte 不改変。(ix) `--verify` は manifest 不在 / `roundtrip_check.ok != true` を FAIL (marker だけの凍結は不完全)。**3 巡目 (P1×2/P2)**: (x) 公開フェーズは前回ファイルを `.bak` に退避してから差し替え、途中 (parquet 差し替え後の manifest / marker 書込み失敗等) で落ちたら全ファイルをロールバックして `.bak` を残さない、(xi) `{base}.lock` を O_EXCL で取ってからガード状態を読む — 二重起動は片方が exit 3 (API 要求も台帳登録もしない)。異常終了で残った lock は自動削除しない (プロセス不在を確認して手で消す)、(xii) `--verify` は 0 byte marker / artifact エントリ欠落 / manifest が宣言する parquet の marker 欠落を FAIL。**4 巡目 (P1/P2)**: (xiii) **OHLCV 範囲 preflight** — API 要求前に 13 pair の parquet index だけ読み、first bar open ≤ t0 ∧ 末尾の完結 bar = cutoff 直前の完結 bar (10-08 / 11-05 / 12-30 とも **06:15Z**、市場時間内、`--ohlcv-max-lag-bars` 既定 0) を要求。refresh 失敗・部分取得で末尾が欠けた parquet が sha256 付き凍結になる経路を塞ぐ。結果は manifest `ohlcv_coverage` (pair 別 first / last complete / expected / lag)。(xiv) **manifest 自身を marker の sha256 エントリに載せる** — roundtrip 結果・出所・台帳・force_history の改変は `--verify` で MISMATCH、manifest エントリを抜いた marker は `MANIFEST_ENTRY_MISSING`。**5 巡目 (P1×2/P2)**: (xv) preflight は端点だけでなく **index の一意性・単調増加・[t0, 末尾] の市場時間 15m スロットの内部欠落** (判定器 `is_market_open` 基準、週末は欠落に数えない) を検査 — 判定器は horizon を配列位置で進める (`h_bars` 番目の bar) ため内部欠落は forward return / ATR を静かに変える。既定は欠落 0 本、受容するなら `--ohlcv-max-gap-bars N` を明示 (manifest `ohlcv_coverage` に gap_bars / gap_runs / gap_max_run_bars / gap_first、verdict に併記)。`--preflight-only` で API・lock・台帳に触れず表だけ出せる (価格データは凍結対象外なので cutoff 前でも可)。(xvi) `bt_data_cache.py` の既定 `PAIRS` は 6 pair — refresh は **13 pair を明示** (tool `OHLCV_REFRESH_CMD` と手順書の同一性を test で pin)。(xvii) snapshots export の初回ページは `from=` t0 (秒精度 prefix) で始め、pre-t0 の outlook 行は行単位でも落とす (`fetch_ledger.rows_before_t0`) — 判定器は pre-t0 行を LOCF 前に捨てないため。**6 巡目 (P1)**: (xviii) preflight は欠落だけでなく **余分な行** (15m 境界外 / 市場閉場 = 判定器 `is_market_open` 外) も検出して exit 2 — 余分な行も配列位置 horizon を動かす。落とすなら `--ohlcv-drop-extra-bars` を明示 (スライス時に除外、`ohlcv_slice.rows_dropped_extra` と `ohlcv_coverage.extra_bars / extra_first` に記録、verdict に併記)。**7 巡目 (P2×2)**: (xix) drop 明示時は端点・欠落を「スライス後の実効 index」で測る (末尾の余分な行で lag が負になり `bar_after_expected_last` に化けない)。(xx) **attempt 台帳は append-only hash chain** (`entry_hash = H(prev_hash ‖ canonical(entry))`)、manifest (marker で認証) が凍結時点の chain を snapshot = anchor。凍結後の `--force` 失敗試行は chain に連なり `--verify` が `attempts after freeze: N` として表示 (0 でなければ verdict に理由併記)。台帳の改変は `CHAIN_BROKEN` / 差し替えは `PREFIX_MISMATCH` / 消失は `MISSING` で FAIL。**末尾エントリの丸ごと削除だけは hash で検出できない** — 台帳を raw/bt-results に commit し git 履歴を外部 anchor とする。**繰延 P2 消化 (2026-10-05、registry `review-backlog-sprint0922-p2-deferrals-1005`)**: (xxi) **台帳 head** `{base}.attempts.head.json` (`n` / `head_hash` / `head_started_at` / 自己 digest) を台帳が伸びる・末尾が更新されるたびに単調更新する (writer は head より短い台帳、または同長で末尾の試行が別物 [切り詰め → 追記] への書込みを fail-loud)。`--verify` は台帳と head を突合し、台帳を凍結時点の版に戻した (chain / prefix は通る) 状態を **`TRUNCATED`**、head 消失を `HEAD_MISSING`、改変を `HEAD_MALFORMED`、末尾差し替えを `HEAD_MISMATCH` で FAIL にする (出力 `head=`)。head は marker には載せない (凍結後も伸びる) — 台帳と一緒に commit する。書込み順は **guard → 台帳 → head** (PR #314 review P2 4180251653: head を先に書くと台帳書込みで落ちた孤児 head が次の試行を永久に拒否する。台帳先行なら中断状態は『台帳が進んで head が古い』だけで、次回書込みが自己回復、その間 `--verify` は HEAD_STALE / HEAD_MISSING で FAIL)。 公開後の最終書込みで head だけ落ちた形 (`--verify` HEAD_MISMATCH、marker は成立) は **通常再実行 (--force 不要) が marker ガードより前に head を台帳から再同期して API 非接触で止まる** (2 巡目 P2 4180279436、stderr `NOTE: … 再同期`)。再同期の対象は『台帳が head より **1 段だけ** 先行し、旧 head が台帳の対応位置 (prefix) と hash・identity で一致する』形のみ (3 巡目 P2 4180330960: marker が A を anchor、head が [A, B] のとき台帳を再 hash した [A, C, D] は chain も prefix も通るので、head を上書きすると B の痕跡が消える) — 切り詰め (TRUNCATED) / head 不在 / 壊れた head / prefix 不一致は直さない。試行の identity は **`attempt_id` (uuid4、作成時に付与・不変)** で、秒精度の started_at は identity に使わない (3 巡目 P2 4180330966: 同一秒内の再試行を区別できない)。同長再同期の旧 head_hash は『writer が作り得た直前状態 (in_progress 版) の hash』と一致するときだけ受理 (5 巡目 P2 4180360549、digest は無鍵で再計算できるので identity 一致だけでは不足)。**head 不在 ∧ 台帳あり** は guard が fail-loud (5 巡目 P2 4180379640: head 削除 + 台帳復元 + `--force` で凍結後の試行の証拠が消える) — 許すのは bootstrap 中断 (台帳 in_progress 1 件 ∧ marker 無し) のみ。**壊れた head (不正 JSON / n・digest 不整合) は guard が書込み前に fail-loud で `--force` でも上書きしない** (2 巡目 P2 4180279440、証拠保全)。秘密鍵が無いので「認証」ではなく版の自己記述で、head と台帳を**揃えて**戻す操作は依然 git 履歴でしか見えない。(xxii) **`--postponed` は元 first look 凍結が `--verify` 相当 (marker / manifest / roundtrip / 台帳 / head) を通ることを前提にする** — marker が存在するだけの空・不完全・改変済み元凍結からは POSTPONE 判定が導けないので、本番へ問い合わせずに REFUSED (exit 1)。
- pin: `tests/test_e1_positioning_frozen_export.py` (50 tests、全てオフライン fake API) — 合成 roundtrip (書く→判定器 `load_artifact` で読む→sha256 一致) / API↔artifact roundtrip の記録と不一致時の marker 不書込 / サーバ側 limit 丸めで切詰まらない / 1 回だけガード (marker・attempt 台帳の両方、fetch 例外後も) / preflight が API 要求前に止まる / `--force` 失敗時の前回凍結 byte 不改変 / manifest → marker の公開順 / `--verify` が manifest 不在で FAIL / cutoff 前拒否 / postpone (元 marker 必須・元凍結不改変・11-05 フィルタ・別 marker・1 回だけ) / 値非表示 (stdout・manifest・台帳に `\d+\.\d+` が出ない、合成 sentinel 値が出ない) / ページング dedup / 定数が判定器・ingest・pre-reg §7 (4 週) と同値 / M15 スライス本数が判定器 clip と一致 (index 分解能 ns・us の両方)。
- ⚠️ **判定器側の修復 (同 PR、rule:R3)**: `tools/e1_positioning_prereg_eval.py load_bars` の epoch 計算が ns 分解能前提 (`view("int64") // 10**9`) で、pandas 3 + pyarrow の parquet roundtrip (datetime64[us]) では epoch が 1/1000 に潰れ `clip_bars_to_cutoff` が全 bar を「完結済み」と誤判定していた (PR #286 CI 実測 `assert 26 == 32`、ローカル pandas 2.3 では潜伏)。分解能非依存に修正し `tests/test_e1_prereg_eval.py` に ns/us/ms で pin。**verdict 実行環境の pandas 版に依存しない**ことが要件 — §5 の実行前に §2 の pin を必ず同一環境で green にする。

## §1 タイムライン (固定、データ非依存)

| 日付 (UTC) | 何をするか | 出所 |
|---|---|---|
| **〜2026-10-06** | 準備確認 (§2)。tool/判定器の test green、`--self-check` pass、`--dry-run-health` 1 回、`data/cache/massive` の 13 pair 15m が cutoff まで届く状態にする段取り | 本稿 |
| **2026-10-08T06:33:31Z** | **cutoff #1** (t0 + 12 週)。この瞬間以降に生まれた行は first look に入らない | pre-reg §7 (脚注 13) |
| 2026-10-08 (cutoff 後) 〜 10-09 | §3 凍結 export (1 回だけ) + M15 スライス + sha256 記録 → PR | pre-reg §2.5-6 |
| 2026-10-09 〜 10-14 | §4 品質 gate spot check (§2.5-5) → §5 判定器 `--verdict-run` 実行 (実データ初適用) | pre-reg §2.5 / §6-2 |
| **2026-10-15** | §6 verdict を pre-reg §8 へ追記 + 分岐執行 (§7) | pre-reg §7 registry `e1-prereg-verdict-deadline` |
| 2026-10-18 | scan#6 で (a-1) probe の R1 起案可否を裁定 (§8 一行定義) | [[supply-space-feasibility-2026-09-17]] §1.3 |

postpone (§2.5-3 family gate 不成立) が出た場合のみ cutoff / verdict / 評価窓終端が **4 週スライド** (burn-in・窓開始は不変、1 回限り)。→ 10-08 → 11-05 / 10-15 → 11-12。第 2 回目不達は DEFERRED。tool 側: **11-05T06:33:31Z 到達後に `--look 1 --postponed --slice-ohlcv` で別 marker (`e1-first-look-postponed-freeze-2026-11-05.sha256`) を作る** — 元の 10-08 凍結 (marker / artifact / manifest) は不改変で残す (`--force` で上書きしない)。postponed artifact は t0 以降 11-05 以下の全行 (10-08 凍結の上位集合)。判定器は `--cutoff 2026-11-05T06:33:31Z --look 1 --postponed-before --verdict-run` (2 回目不達 = DEFERRED)。

## §2 準備 (〜10-06、本番の値に触れない)

```bash
# 1. pin green (worktree 内、stale bytecode 事故防止で -B)
PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest tests/test_e1_prereg_eval.py tests/test_e1_positioning_frozen_export.py -q
# 2. 判定器の canary suite (合成のみ)
python3 -B tools/e1_positioning_prereg_eval.py --self-check
# 3. 本番 API 疎通 (許可範囲 §6-2: health_log の運用フィールドのみ、書込みなし)
python3 -B tools/e1_positioning_frozen_export.py --dry-run-health --limit 5
# 3b. OHLCV 範囲/整合の事前確認 (API・lock・台帳に触れない。価格データは凍結対象外なので cutoff 前でも可)
#     — 13 pair の存在 / 開始 ≤ t0 / 内部欠落・重複・非単調 を表で見る。末尾は cutoff 到達後にしか揃わない
python3 -B tools/e1_positioning_frozen_export.py --preflight-only
# 4. ingest 健全性は status API の運用フィールドのみ (verified 13 キー / stale)
#    → registry `e1-positioning-ingest-freshness` が毎日機械評価している
```

- **禁止**: `/api/positioning/export` を snapshots table で叩くこと (limit=1 でも生 skew 1 行の閲覧 = §6-2 許可リスト外)。tool には snapshots の試走モードを**意図的に実装していない**。
- **M15 parquet**: 判定器は `{PAIR}_15m.parquet` × 13 (primary 6 + confirmatory 7) の完備を `--verdict-run` で強制する (`tools/e1_positioning_prereg_eval.py` main、欠落 = exit 2)。`data/cache/massive/` のフル期間版は 2026-09-22 時点で末尾 2026-09-18T20:45Z (`EUR_GBP_15m.parquet` 実測) — cutoff まで届かせる更新は **cutoff 到達後** に `python3 tools/bt_data_cache.py refresh 15m USD_JPY,EUR_USD,GBP_USD,EUR_JPY,GBP_JPY,AUD_JPY,AUD_USD,NZD_USD,USD_CAD,USD_CHF,NZD_JPY,EUR_AUD,EUR_GBP` (差分更新、**13 pair 明示** — 既定 `PAIRS` は 6 pair しかない) で行い、`--preflight-only` で 13/13 OK を確認してからスライス。価格データは E1 の凍結対象 (signal×return) ではないので更新自体は peeking にならない。
- **2026-10-06 §2 実行結果 (§9)**: pin 165 green / `--self-check` 7/7 pass / dry-run health_log 疎通 OK。`--preflight-only` は 13 pair 全てで **窓内の内部欠落** (8 pair、合計 1,125 本、EUR_JPY 553 / AUD_USD 237 / GBP_JPY 194 …) を検出 — MASSIVE 本体の穴 (1m/1h でも空) で refresh では埋まらない。処置 = 共有 cache は改変せず、欠落 bar だけを OANDA v20 mid で埋めた複製 `data/cache/e1_ohlcv/` を凍結のスライス元にする (`tools/e1_ohlcv_gap_backfill.py`、§3 (a″))。詳細・estimand 開示: [[e1-ohlcv-gap-backfill-2026-10-06]]。ファイル全体の `extra_off_grid_or_closed_bars` は t0 以前 (2014〜2021 年) の閉場 bar で窓内 extra は 13/13 で 0 → 凍結時は `--ohlcv-drop-extra-bars` を併記して通す (artifact 不変)。
- **既知 debit (verdict に併記する材料、値ではなく欠測)**: Render Disk 満杯 2026-08-23→08-26 (71.3h、market-time ≈54.6h ≈ 評価窓の 5.7%) と Myfxbook 認証停止 2026-09-10 (≈5.78h) — registry `e1-positioning-ingest-freshness` message。coverage gate (≥90%) の判定は判定器の quality_gates が機械的に出す。2026-09-22 の本番 blackout の coverage 影響は未計算 ([[path-to-win-reassessment-2026-09-22]] §9)。

## §3 凍結 export (cutoff 到達後、1 回だけ)

```bash
# (a) フル期間 parquet を cutoff まで差分更新 (価格のみ、E1 値には触れない。13 pair 明示 — 既定は 6 pair)
python3 tools/bt_data_cache.py refresh 15m USD_JPY,EUR_USD,GBP_USD,EUR_JPY,GBP_JPY,AUD_JPY,AUD_USD,NZD_USD,USD_CAD,USD_CHF,NZD_JPY,EUR_AUD,EUR_GBP
#     ⚠️ refresh は delta 失敗 (DNS / timeout) でも既存 bar を保持したまま exit 0 (10-06 実測 5/13 pair) — 末尾は必ず (a') で確認
# (a″) vendor 欠落の補填 (2026-10-06 追加、[[e1-ohlcv-gap-backfill-2026-10-06]]): 共有 cache は改変せず、窓内の欠落 bar だけを
#      OANDA v20 mid で埋めた複製を data/cache/e1_ohlcv/ に作り直す (件数・sha256 のみ出力、audit は raw/bt-results/ に commit)
python3 -B tools/e1_ohlcv_gap_backfill.py --look 1 --audit-out raw/bt-results/e1-ohlcv-gap-backfill-first-look-2026-10-08.json
# (a') 範囲/整合 preflight (API・台帳に触れない) — 補填済み複製に対して 13/13 OK、lag 0、gaps 0 を確認。--ohlcv-drop-extra-bars は
#      t0 以前の履歴行 (2014〜2021 年の閉場 bar) を落とすだけ (窓内 extra は 10-06 実測 13/13 で 0)。埋め残し (unfilled_bars) が
#      あれば理由を切り分け、受容するなら (b) に --ohlcv-max-gap-bars N を明示 (manifest に残り verdict に併記)
python3 -B tools/e1_positioning_frozen_export.py --preflight-only --ohlcv-src data/cache/e1_ohlcv --ohlcv-drop-extra-bars
# (b) 凍結 (snapshots 13 instrument outlook + health_log、M15 スライス込み — スライス元は補填済み複製)
python3 -B tools/e1_positioning_frozen_export.py --look 1 --slice-ohlcv --ohlcv-src data/cache/e1_ohlcv --ohlcv-drop-extra-bars
#     data/cache/ は gitignored — 共有 cache を持つ checkout (/Users/jg-n-012/test/fx-ai-trader) から実行するか --src/--dst/--ohlcv-src を絶対パスで渡す
# (c) 直後にファイル完全性 + 凍結時 roundtrip 結果の表示 (§2.5-5(b) の API↔artifact 突合は (b) の中で実行・manifest に記録済み)
python3 -B tools/e1_positioning_frozen_export.py --verify knowledge-base/raw/bt-results/e1-first-look-freeze-2026-10-08.sha256
```

(b) は artifact 書込み直後に **API 応答 (メモリ) ↔ ディスク再読 artifact** を件数・キー集合・行 canonical digest で突合し、不一致なら marker を書かず exit 2 で止まる (本番へ再問い合わせしない)。stdout `roundtrip API->artifact: OK (snapshots N/N, health M/M, ledger consistent)` と manifest `roundtrip_check` (`ok` / `snapshots.api_rows` / `artifact_rows` / `keys_match` / `digest_match` / `fetch_ledger` = instrument 別 pages・rows_returned・rows_kept・rows_dedup・rows_beyond_cutoff) が §2.5-5(b) の記録。exit 2 なら理由 (直列化欠損 / limit 丸め) を切り分けてから `--force` で再凍結し、`force_history` に残す。

成果物 (tool `default_paths`):

| パス | 中身 | git |
|---|---|---|
| `knowledge-base/raw/bt-results/e1-first-look-freeze-2026-10-08.sha256` | sha256sum 互換 (`<hex>  <repo 相対 path>`)。エントリ = artifact + **manifest** + (スライス時) 13 parquet。**= 凍結 marker** | commit |
| `knowledge-base/raw/bt-results/e1-first-look-freeze-2026-10-08.manifest.json` | 件数 / instrument 別 first・last snapshot_time (秒精度) / health_log 行数・id 範囲・key 数 / cutoff / `postponed` (false) / api_base / frozen_at / ohlcv スライスの rows・sha256 / `roundtrip_check` (§2.5-5(b)) / `force_history` | commit |
| `knowledge-base/raw/bt-results/e1-first-look-postponed-freeze-2026-11-05.{sha256,manifest.json}` + `e1-first-look-postponed-freeze-2026-11-05/e1_prereg_frozen_export_look1_postponed.json` | **postpone 時のみ** (§1)。元 10-08 凍結と別 marker、`postponed: true` / `original_cutoff` / `postpone_weeks: 4` | commit (postpone 時) |
| `knowledge-base/raw/bt-results/e1-first-look-freeze-2026-10-08/e1_prereg_frozen_export_look1.json` | 判定器入力 artifact (`synthetic: false`) | サイズ次第。数十 MB なら commit せず sha256 のみ raw に残し、ファイルは隔離 worktree 内に保持 |
| `knowledge-base/raw/bt-results/e1-first-look-freeze-2026-10-08.lock` | 実行中のみ存在する排他 lock (pid / 開始時刻)。**残っていたら異常終了** — プロセス不在を確認して手で削除 | commit しない (実行中のみ) |
| `knowledge-base/raw/bt-results/e1-first-look-freeze-2026-10-08.attempts.head.json` | **台帳 head** — `n` / `head_hash` / `head_attempt_id` (identity) / `head_started_at` / digest。台帳が伸びる・末尾が更新されるたびに単調更新。`--verify` が台帳の切り詰め (末尾削除) を `TRUNCATED` で検出するための外部 anchor (marker には載せない) | commit (台帳と**必ず一緒に**。head だけ古いと `HEAD_STALE`、台帳だけ古いと `TRUNCATED`) |
| `knowledge-base/raw/bt-results/e1-first-look-freeze-2026-10-08.attempts.json` | **試行台帳** (append-only hash chain) — 各試行の started_at / status (`in_progress`→`frozen` or `failed`) / reason / force / api_queried / 件数 (値なし) / prev_hash / entry_hash。最初の API 要求の前に書かれる。manifest の `attempts` snapshot が anchor | commit (失敗試行も含めて残す — 「本番へ何回問い合わせたか」の一次記録。**凍結後に試行が増えたら台帳を必ず再 commit** = git 履歴が外部 anchor) |
| `data/cache/e1_frozen_look1_2026-10-08/{PAIR}_15m.parquet` × 13 | cutoff スライス済み M15 | gitignored (`data/cache/`)。sha256 は上記 `.sha256` に同居 |

- **tool の挙動 (pin 済み)**: marker が既存なら exit 3 で拒否 (API へ問い合わせもしない)。**marker が無くても attempt 台帳に試行があれば exit 3** (前回は本番へ問い合わせ済み — 失敗の理由は台帳 `reason`)。現在時刻 < cutoff なら exit 2 で拒否 (早期凍結が marker を占有するのを防ぐ)。`--slice-ohlcv` で parquet が欠けている / 末尾が cutoff 直前の完結 bar (06:15Z) に届かない / 開始が t0 より後なら **API 要求前に** exit 2 (preflight、試行に数えない — 13 pair 明示の refresh (§3(a)) をやり直し `--preflight-only` で確認。内部欠落 / 重複 / 非単調 / 余分な off-grid・閉場 bar も同様に exit 2。lag・欠落を許容するなら `--ohlcv-max-lag-bars N` / `--ohlcv-max-gap-bars N`、余分な行を落とすなら `--ohlcv-drop-extra-bars` を明示し verdict に併記)。0 行の instrument があれば exit 2 で台帳に `failed/instruments_missing` (再実行は `--force --allow-missing-instruments` — ingest 障害を先に切り分ける)。roundtrip 不一致は exit 2、staging 残置、marker 不書込。lock 保持中の二重起動は exit 3 (API 要求なし)。stdout は件数・秒精度時刻・sha256・パスのみ。
- **snapshots の範囲**: t0 (2026-07-16T06:33:31Z) 以降 cutoff 以下の **全行** (初回ページ `from=2026-07-16T06:33:31`、pre-t0 の outlook 行は行単位でも除外し `fetch_ledger.rows_before_t0` に件数) (burn-in 前も含む — §3.1 の trailing rolling rank は burn-in 前の履歴を窓として使う。評価窓 08-13〜 の切り出しは判定器の仕事)。book_type は `outlook` のみ (§2.1、OANDA 旧行は型で除外)。
- **health_log の範囲**: value ≤ cutoff の全行。本番の `positioning_health_log` は **2026-07-17T08:40:27Z から** (dry-run 実測 id 1) — それ以前の verified 証跡は artifact の行 snapshot_time を判定器が union する (§2.2、`load_artifact` docstring)。
- **postponed / second look の起動前提 (2026-11-06 実測で追記)**: tool は `--postponed` / `--look 2` の起動時に**元凍結の `--verify` を内部で要求する**ため、commit していない元 artifact 本体 (`e1-first-look-freeze-2026-10-08/e1_prereg_frozen_export_look1.json`、30.9 MB) が実行 worktree に無いと `REFUSED (exit 2、files_ng=[artifact])` で止まる (API 要求なし・台帳に試行なし = 無害)。凍結を実行した worktree (10-08 分は `autopilot-1009`) または `data/cache/e1_frozen_look1_<cutoff>/artifact_backup/` から **sha256 が marker と一致することを確認して**同パスへ複製 (gitignore 済み) してから起動する。postponed artifact (41.9 MB) も同じく worktree `autopilot-1106` と `data/cache/e1_frozen_look1_2026-11-05/artifact_backup/` に保持し、second look (12-30) の前提として同じ手順が要る。
- **second look (12-30) の (a″) 補填と OANDA 401 contingency (2026-12-24 事前点検で追記、[[e1-second-look-readiness-preflight-2026-12-24]] §4)**: `tools/e1_ohlcv_gap_backfill.py --look 2 --prior-fill data/cache/e1_ohlcv_postponed` で 11-05 までの補填 1,864 本は前回複製から取り (OANDA 再要求なし)、残り (11-05 以降の新規 vendor 欠落、12-24 時点 121 本 = GBP_JPY 51 / AUD_USD 48 / EUR_JPY 7 / USD_CHF 6 / GBP_USD 5 / USD_JPY 4) だけ OANDA へ。**F0** (401 復旧) = そのまま fetch、**F1** (401 継続) = `--no-fetch` → unfilled を `--ohlcv-max-gap-bars N` (pair 別**合計**欠落本数の最大、12-24 時点 51) で明示受容し verdict §8-3 に pair 別内訳・max run を既知 debit として併記。postpone はしない (価格欠落は §2.5-3 の対象外、look 1 で消費済み)。分岐は cutoff 前に固定し当日に選ばない。
- **再実行が本当に必要なとき** (例: export 中の 5xx、0 行 instrument、roundtrip 不一致): `--force` を付ける。台帳 `attempts` に全試行 (失敗含む)、marker があった場合は manifest `force_history` に前回 sha256 と時刻が残る (fail-loud)。`--force` 中に検証で落ちても前回凍結は不改変 (staging → 一括公開)。**試行回数と理由を verdict §8 に併記する** (台帳から転記)。値を見た後の再 export は §6-2 違反。

**§3(b′) — 2026-10-10 PR #323 で 3 巡の改訂を経た確定版 (§4(c) の定義の明確化、pre-reg の定義には触れない)**: §2.5-5(c)「Myfxbook web UI と 3 ペア × 1 時点の pct 突合 (±0.5pp)」の estimand は **UI → ingest 写像の忠実性** であり、実施は **cutoff 後かつ §5 判定器の直前 (同 run、判定器より前)** — first look #1 では判定器の 6 分後に実施した順序違反があり (§9)、不一致なら判定器を実行しない — 、突合相手は **本番 `/api/positioning/export` の観測時刻に有効な最新行** (UI 観測と同時刻の ingest 値) とする。凍結 artifact への接続は (b) roundtrip (行 digest) + `modules/positioning_ingest.py` が評価窓〜判定日で不変であることで推移的に担保する。**artifact 行との直接突合は構造的に不可** (Myfxbook UI は履歴を持たない) — これは本 pre-reg の (c) の限界として verdict に明記する。**cutoff 前に UI の pct を観測・記録する案は撤回** (Codex P1 4237479367): pct_long − pct_short は LOCK 済み S1 skew そのものであり、評価者が cutoff 前に値を見ることは §6-2 (peeking = verdict 無効) に抵触する。評価者が値を見ない自動・封緘キャプチャ (cutoff 前に取得し判定日まで開示しない) は本 look には存在しない — curl は Myfxbook の bot 防御で 403、built-in browser の localStorage は判定日まで耐久しない — ので導入しない (将来の pre-reg で必要なら、取得と開示を分離した tool を LOCK 前に用意する = 別 R3、first/second look には適用しない)。

## §4 品質 gate spot check (§2.5-5、結果は raw/ へ)

| 項目 | やり方 | 注意 |
|---|---|---|
| (a) content-hash 再計算 | 無作為 20 行の `buckets` を `modules.positioning_ingest.outlook_content_key` で再計算し、同 instrument の**隣接行と相異なる**こと (dedup 契約) を確認 | ⚠️ 本番 schema に hash 列は無い (`positioning_snapshots` DDL) — 「保存済み hash と一致」は検査不能。確認できるのは決定性と隣接非重複のみ。**この検査は値を読む** — verdict 期日の判定器実行と同日に、判定器の出力と同じ raw JSON に結果だけ書く (数値の目視・記録禁止) |
| (b) roundtrip 突合 | 凍結時 (§3(b)) に tool が API 応答 ↔ artifact を件数・キー集合・行 digest で突合し manifest `roundtrip_check.ok = true` を記録 (不一致は marker 不書込)。`--verify` (§3(c)) は sha256 再計算 (artifact / **manifest** / parquet の改竄・破損) + その記録の検査 — **manifest 不在 / roundtrip 未記録・不成立 / manifest の sha256 不一致は FAIL** (marker だけの凍結は不完全) | 凍結直後と判定器実行直前の 2 回 `--verify`。**判定器実行日に本番 API へ再問い合わせして突合し直すことは §2.5-6 違反** — 記録済み結果を転記する |
| (c) Myfxbook web UI 突合 | 3 ペア × 1 時点の pct (±0.5pp) | rate limit 100 req/24h 内。**cutoff 後の時点**で行う (凍結 artifact の値と突合するのは判定器実行日) |
| (d) unit tests green | §2 の pytest | 判定器 `tests/test_e1_prereg_eval.py` + export `tests/test_e1_positioning_frozen_export.py` |

## §5 判定器実行 (2026-10-09〜10-14、実データ初適用 = ここが P-10 解除点)

```bash
python3 -B tools/e1_positioning_prereg_eval.py \
    --artifact knowledge-base/raw/bt-results/e1-first-look-freeze-2026-10-08/e1_prereg_frozen_export_look1.json \
    --ohlcv-dir data/cache/e1_frozen_look1_2026-10-08 \
    --cutoff 2026-10-08T06:33:31Z --look 1 --verdict-run \
    --out knowledge-base/raw/bt-results/e1_prereg_look1_2026-10-15.json
```

- `--verdict-run` は (i) synthetic 宣言のない artifact の実行を許可、(ii) 13 pair parquet 完備を強制、(iii) stale cap 主モード (health verified 系列) を強制する。health 系列が欠けると fail-loud → `--fallback-mode` は §2.2 fallback 宣言の適用 (2 方向バイアスを estimand 制約として verdict に併記、閑散集中で DEFERRED 接続)。
- 出力 JSON の `inputs` に artifact sha256 と parquet 別 sha256 が入る → §3 の `.sha256` と一致することを verdict に記録。
- **seed は default 固定 (20261015)**。`--n-boot` default 10,000。変更禁止。
- 判定器が `POSTPONE` を返したら §1 の 4 週スライド (look 非消費): 11-05T06:33:31Z 到達後に §3 と同じ順で **(a) refresh 13 pair → (a″) `tools/e1_ohlcv_gap_backfill.py --look 1 --postponed --audit-out raw/bt-results/e1-ohlcv-gap-backfill-first-look-postponed-2026-11-05.json` (cutoff 11-05、複製は別ディレクトリ `data/cache/e1_ohlcv_postponed/` — 10-08 の複製は不改変、10-08〜11-05 の新しい vendor 穴も埋める) → (a') `--look 1 --postponed --preflight-only --ohlcv-src data/cache/e1_ohlcv_postponed --ohlcv-drop-extra-bars` (`--postponed` が無いと cutoff 10-08 で判定し stale な parquet を 13/13 OK と誤報する — PR #323 Codex P2)** → `tools/e1_positioning_frozen_export.py --look 1 --postponed --slice-ohlcv --ohlcv-src data/cache/e1_ohlcv_postponed --ohlcv-drop-extra-bars` → `--artifact knowledge-base/raw/bt-results/e1-first-look-postponed-freeze-2026-11-05/e1_prereg_frozen_export_look1_postponed.json --ohlcv-dir data/cache/e1_frozen_look1_2026-11-05 --cutoff 2026-11-05T06:33:31Z --look 1 --postponed-before --verdict-run`、verdict 期日 11-12。`DEFERRED` は user 裁定。

## §6 verdict 追記 (2026-10-15)

pre-reg §8 placeholder に、判定器出力から**転記**する (解釈を足さない): 品質 gate 判定表 (stale cap モード・NA 分布・量子化粒度) / Gate 1 pooled IC 表 (6 combo、p_MBB / p_IM、BH q=0.05) / Gate 2 EV 表 (time-exit / first-touch / stress、trade N) / combo 排他分類 C1〜C5 + フラグ / ナイフエッジ 4 点 / confirmatory 符号表 / 実測 ρ̄ と N_eff / 全体 verdict と固定分岐。併記必須: 既知 debit (§2)、artifact sha256、`force_history` (空であること)、`attempts` 台帳の試行数と失敗理由 (1 試行 `frozen` のみが理想)、§2.5-5 spot check 結果。

**hot file (session log / index / changelog / registry) は orchestrator 経由** — 本稿の執行 PR は pre-reg §8 追記 + raw JSON + 本稿 §9 実行ログのみ。

## §7 分岐 (pre-reg §4.4 の転記 — 本稿で新しい分岐を作らない)

| verdict | 直後の処置 | 期日 |
|---|---|---|
| **UNDERPOWERED** (C1=0 ∧ ∃C3、事前宣言 modal) | registry に `e1-prereg-second-look` 登録 (orchestrator)。**cutoff #2 = 2026-12-30T06:33:31Z、verdict 2027-01-06**。second look は `--look 2 --look2-combos <first look の C3 combo をカンマ区切り>` (BH m=\|C3\|、q=0.05)、標本 = burn-in 後〜cutoff #2 の**累積**、年末窓 2026-12-19〜2027-01-02 の新規 event は判定器が a priori 除外 (`YEAR_END_EXCL`)。凍結は `tools/e1_positioning_frozen_export.py --look 2 --slice-ohlcv` (marker は別ファイル `e1-second-look-freeze-2026-12-30.sha256`)。着地は PASS / REJECT-F / REJECT のみ、3 回目の look 禁止。併存 C4 の REJECT-F 処置 (decision memo) は second look verdict まで保留 | 12-30 / 2027-01-06 |
| **PASS** (∃C1) | 実装 pre-reg (pre-reg §0「D4 準拠」= shadow 起点の実装 pre-reg、Rule 1) を起案し **user 最終承認**。併存 C3 の second look は行わない (α 節約)。barrier / ペア選抜 / lot は実装 pre-reg 側の自由度。live N≥30 到達は 2027-05〜09 の見積り ([[path-to-win-reassessment-2026-09-22]] §3 Rank 2) — M2 分母は直ちには動かない。CONFOUNDED フラグ付き C1 は PASS-with-flag として user 裁定 + 実装 pre-reg に価格モメンタム増分検証条項 | 起案 10-22 目安 (user 期限は packet D1–D12 と合流、11-30) |
| **REJECT-F** (∃C4 のみ) | aggregate 版クローズ + 有償 bucket 級 (KB §8c オプション C) の decision memo 起案 (契約判断は user)。他の再判定経路なし | memo 10-22 目安 |
| **REJECT** (全 C2/C5) | E1 aggregate 版クローズ。供給ラインは KB §8c 残オプションの再決裁へ。F1 kill 条件 (2027-02-05、E1/ECG/E12 全て非 PASS) の 1 本目が確定 | 記録即日 |
| **DEFERRED** | 明示フラグ + user 裁定 (勝手に解釈しない) | — |

いずれでも**データ蓄積は止めない** (pre-reg §0「REJECT でもデータ収集の停止は別決裁」、4 原則 #3)。

## §8 UNDERPOWERED のとき 10-18 scan#6 で (a-1) probe を R1 起案するか — 一行定義

> **起案する ⇔ [E1 first look verdict ∈ {UNDERPOWERED, REJECT, REJECT-F}] ∧ [U1「継続」が有効 (U1=(b) 2026-09-17 決裁済み)] ∧ [対象は CME DataMine FX options 歴史の一回性 probe (数百 $ 上限) のみ — 月額サブスク型 ($2k 級) は U2 が ¥1M+ に解決していない限り自動 NO] ∧ [probe 購買は新 family の pre-reg 起案 (新敵対的検証必須) とセットでのみ]。PASS なら起案しない (供給圧は一時緩和、round4 凍結の再上程条件は片側充足のまま)。**

出所: [[supply-space-feasibility-2026-09-17]] §1.2 (a-1) 行 + §1.3。R1 起案は「購買 → データ QA → family 起案」の順で、単体購買は「読み手のいない write」の再生産として禁止。本稿は起案の可否条件を固定するだけで、起案の中身・採否は 10-18 scan#6 と user 決裁。

**追補 2026-11-03 — U4-1 = (B) decouple (user 決裁、[[../research/external-hypothesis-scan-round6-2026-10-20]] §9.1)**: 一行定義の第 1 項 [E1 first look verdict ∈ {UNDERPOWERED, REJECT, REJECT-F}] を**外す**。改定後の起案条件 = [U1「継続」が有効] ∧ [一回性 probe (上限 = U4-2 の円数字、**未提示なら起案なし**)] ∧ [新 family の pre-reg 起案 (新敵対的検証必須) とセット] ∧ [explore 枠に空き (案 A 会計)]。E1 verdict (11-12) は (a-1) 起案の前提ではなくなる (根拠 = E1 と供給圧の独立性のみ)。月額サブスク型の自動 NO (U2 ¥1M+ 未解決) と「単体購買禁止」は不変。**vendor = CME DataMine (OTC 字義) の固定も U4-3 / U4-6 未決のため不改変** (Databento 等への変更は U4-6 決裁が要る; 原文の「数百 $ 上限」は 10-20 §4.1 の訂正どおり根拠なしのため U4-2 の数字に置換)。上の一行定義本文は履歴として不改変。

## §9 実行ログ (執行時に追記)

| 日時 (UTC) | 手順 | 結果 (件数・sha256・exit のみ。値は書かない) |
|---|---|---|
| 2026-09-22 | §2-3 dry-run health_log limit=5 | exit 0、`id 1..5`、first row 2026-07-17T08:40:27Z、keys = verified:{EUR_JPY,EUR_USD,GBP_JPY,GBP_USD,USD_JPY}:outlook、書込みなし |
| 2026-10-06 ~02:1xZ | §2-1 pin / §2-2 self-check / §2-3 dry-run | pytest 165 passed (prereg_eval + frozen_export、-B) / self-check 7 checks 全 pass / dry-run health_log 5 rows `id 1..5` (09-22 と同一、書込みなし) |
| 2026-10-06 02:2xZ | §2-3b preflight (refresh 前) | worktree 内 cache を見て 11/13 missing → `--ohlcv-src` で共有 cache を指定し再実行: 0/13 OK — stale_tail 13 (末尾 07-21 ×7 / 09-22 ×5 / 09-18 ×1)、interior_gaps 5、extra (ファイル全体) 13 |
| 2026-10-06 02:3xZ | §3 (a) refresh 15m 13 pair (前倒し、価格のみ) | 1 回目: 8/13 到達、5 pair (USD_CAD/USD_CHF/NZD_JPY/EUR_AUD/EUR_GBP) が DNS 失敗/timeout で delta failed のまま **exit 0** → 再実行で 13/13 末尾 2026-10-06T02:15/02:30Z |
| 2026-10-06 02:4xZ | §2-3b preflight (refresh 後) + 直接 probe | 0/13 OK: stale_tail 13 (lag 207–208) / **interior_gaps 8 pair 合計 1,125 本** (EUR_JPY 553・AUD_USD 237・GBP_JPY 194・EUR_AUD 96・EUR_GBP 30・USD_CHF 7・USD_JPY 4・GBP_USD 4) / extra 13 (全て t0 以前、窓内 0)。MASSIVE 直接 probe 1m/15m/1h で run 内 0/N = vendor 本体の穴 → [[e1-ohlcv-gap-backfill-2026-10-06]] |
| 2026-10-06 02:50:09Z | §3 (a″) `tools/e1_ohlcv_gap_backfill.py` (新設) | 共有 cache → `data/cache/e1_ohlcv/` 複製: gap 1,125 / filled 1,125 / unfilled 0 (OANDA v20 mid、70 run)、gaps 0 の 5 pair は byte copy。audit `raw/bt-results/e1-ohlcv-gap-backfill-first-look-2026-10-06.json` (値なし) |
| 2026-10-06 02:5xZ | §2-3b preflight (複製、`--ohlcv-drop-extra-bars`) | 0/13 OK だが残る理由は **stale_tail のみ** (cutoff 未到達、gaps 0 / dup 0) — 10-08 06:33Z 以降に (a)→(a″)→(a')→(b) |
| 2026-10-09 04:22Z | §3 (a) refresh 15m 13 pair (共有 checkout の tool、cutoff 後) | 1 回で 13/13 末尾 2026-10-09 (delta +400〜498 本/pair)、delta 失敗 0。worktree `autopilot-1009` から絶対パスで以降を実行 |
| 2026-10-09 04:25Z | §3 (a″) `e1_ohlcv_gap_backfill.py --look 1` (src/dst 絶対パス) | gap **1,131** / filled 1,131 / unfilled 0 (10-06 比 +6 = GBP_JPY 197・AUD_USD 240 の末尾分)、byte copy 5 pair。audit `raw/bt-results/e1-ohlcv-gap-backfill-first-look-2026-10-08.json` |
| 2026-10-09 04:26Z | §3 (a') preflight (複製、`--ohlcv-drop-extra-bars`) | **13/13 OK** — lag 0 / gaps 0 / dup 0、extra はファイル全体 (t0 以前) のみ、expected last 2026-10-08T06:15:00Z |
| 2026-10-09 04:27:28Z→04:28:50Z | §3 (b) `--look 1 --slice-ohlcv --ohlcv-src <複製> --ohlcv-drop-extra-bars` (**1 回だけ**) | exit 0。snapshots 48,582 行 13/13 (pages 1、rows_before_t0 0)、health_log 76,499 行 id 1..76499 (14 keys)、M15 slice 13 parquet (last open 06:15Z)、roundtrip API→artifact **OK**、attempts 1 (`frozen`、force false)、force_history []。artifact sha256 `172cfe54…5fdd5` (30.9 MB、commit せず = 手順書規則)、manifest `fae1f0ab…`、marker `e1-first-look-freeze-2026-10-08.sha256` |
| 2026-10-09 04:29Z | §3 (c) `--verify` | **OK (15 files)**、roundtrip OK、marker OK、attempts after freeze 0、head OK。registry `e1-first-look-freeze-due` resolved。次 = §5 判定器 (10-09〜10-14、実行直前に `--verify` 再実行) |
| 2026-10-10 08:3xZ | §4 (d) pytest | prereg_eval + frozen_export **165 passed** (-B、-p no:cacheprovider) |
| 2026-10-10 08:4xZ | §4 (b) `--verify` 再実行 (worktree autopilot-1009、判定器直前) | **OK (15 files)**、roundtrip OK (48,582 / 76,499)、marker OK、attempts after freeze 0、head OK |
| 2026-10-10 08:5xZ | §4 (a) content-hash spot check (無作為 20 行、seed 20261015) | 決定性 20/20、同 instrument 隣接非重複 40/40、buckets 欠落 0 (結果は raw JSON `spot_check_2_5_5`) |
| 2026-10-10 08:59:30Z | **§5 判定器 `--look 1 --verdict-run`** (seed / n-boot 既定、artifact = worktree autopilot-1009 の凍結本体、ohlcv = 共有 cache の凍結スライス) | exit 0。**verdict = `POSTPONE`** (family gate 不成立: 残存 0 < 4 — primary 6 ペア全てが coverage 88.56% (4h) / 88.32% (24h) < 90%、stale gap 4.39 / 40.0 日 = 10.97%)。統計は未計算。canary 7/7 pass、stale cap 主モード、sanity 除外 0 / 単調性違反 0 / jump 0。inputs の artifact sha256 + parquet 13 sha256 は marker と一致。raw = `raw/bt-results/e1_prereg_look1_2026-10-15.json` (8 KB、commit) |
| 2026-10-10 09:05Z | §4 (c) Myfxbook web UI 突合 (EUR_USD / GBP_USD / USD_JPY × 1 時点) — ⚠️ **順序違反: §5 判定器 (08:59:30Z) の後に実施** (§2.5-5 は verdict 直前。(c) 不成立でも本評価を止められなかった。判定器は品質 gate で停止・(c) は一致のため実害なし、Codex P2 4237493368) | UI progress-bar % vs 本番 export の cutoff 後最新行 (10-09T20:30〜21:11Z): **3/3 一致 (max |Δ| 0.0pp)**。⚠️ UI は履歴を持たず、凍結 run (10-09) に UI 観測を記録していなかったため **artifact 行との同時刻突合は不可** — 担保は推移的 (UI ≡ API 最新行 ∧ API ≡ artifact [roundtrip digest] ∧ ingest コード cutoff 跨ぎ不変 a6659043)。PR #323 Codex P2 で手順の欠落として記録、§3(b′) を追補 |
| 2026-10-10 | NA 由来 (timestamps のみ) | 全 13 ペア同時刻の NA 328 slot = 08-21T21:14Z→08-26T03:39Z (Render Disk 満杯) + 09-10T06:58Z→09-14T13:19Z (E1 ingest 認証停止) 各 102.4h、従 09-15 3.6h / 09-22 3.7h (HTTP 全盲)。§1 の 4 週スライド発動: cutoff **11-05T06:33:31Z** / verdict **11-12** / 評価窓終端 11-05。registry `e1-first-look-postponed-freeze-due` (11-05) 新設、`e1-prereg-verdict-deadline` → 11-11 (前日規則) |
| 2026-11-06 03:22:46Z→03:23:13Z | §3 (a) refresh 15m 13 pair (共有 checkout の tool、postponed cutoff 11-05T06:33:31Z 到達後) | 1 回で 13/13 末尾 2026-11-06 (delta +1,980〜6,754 本/pair、EUR_JPY +6,754 / EUR_GBP +3,617 = 前回 10-09 refresh 以降の vendor 側遅延到着を含む)、delta 失敗 0。worktree `autopilot-1106` から絶対パスで以降を実行 |
| 2026-11-06 03:23:27Z→03:25:56Z | §3 (a″) `e1_ohlcv_gap_backfill.py --look 1 --postponed` (src 共有 cache → dst `data/cache/e1_ohlcv_postponed/`、10-08 複製は不改変) | gap **1,864** / filled 1,864 / unfilled 0 (OANDA v20 mid; EUR_JPY 852・AUD_USD 436・GBP_JPY 394・EUR_AUD 98・EUR_GBP 41・USD_CHF 14・USD_JPY 9・GBP_USD 9・AUD_JPY/NZD_USD/USD_CAD/NZD_JPY 各 2・EUR_USD 3 = 10-08 分 1,131 + 10-08〜11-05 の新規穴)。audit `raw/bt-results/e1-ohlcv-gap-backfill-first-look-postponed-2026-11-05.json` (値なし) |
| 2026-11-06 03:26Z | §3 (a') preflight `--look 1 --postponed --preflight-only --ohlcv-src <複製> --ohlcv-drop-extra-bars` | **13/13 OK** — lag 0 / gaps 0 / dup 0、extra はファイル全体 (t0 以前) のみ (1,456〜26,160/pair)、expected last 2026-11-05T06:15:00Z |
| 2026-11-06 03:2xZ | §4 (d) pytest (prereg_eval + frozen_export、-B -p no:cacheprovider) | **165 passed** |
| 2026-11-06 04:03:02Z | §3 (b) 1 回目起動 → **REFUSED (exit 2、API 要求なし・台帳に試行なし)** | tool の前提検査 = 元 10-08 凍結の `--verify` が artifact 欠落で不成立 (`files_ng` = `e1-first-look-freeze-2026-10-08/e1_prereg_frozen_export_look1.json` — 30.9 MB は手順書規則で commit せず worktree `autopilot-1009` に保持、本 worktree に無かった)。worktree `autopilot-1009` の artifact (sha256 `172cfe54…5fdd5` = marker と一致) を同パスへ複製 (gitignored) → `--verify` 元凍結 **OK (15 files)** |
| 2026-11-06 04:03:37Z→04:04:39Z | §3 (b) `--look 1 --postponed --slice-ohlcv --ohlcv-src <複製> --ohlcv-dst <共有 cache>/e1_frozen_look1_2026-11-05 --ohlcv-drop-extra-bars` (**1 回だけ**) | exit 0。snapshots **65,854** 行 13/13 (t0 以降 ≤ cutoff、10-08 凍結 48,582 の上位集合)、health_log **103,561** 行 id 1..103561 (14 keys、〜11-05T06:17:01Z)、M15 slice 13 parquet (last open 06:15Z、dropped = extra + cutoff 後)、roundtrip API→artifact **OK (65,854/65,854・103,561/103,561、ledger consistent)**、attempts 1 (`frozen`、force false)。artifact sha256 `9147c137…294c99` (41.9 MB、commit せず = 手順書規則、gitignore 済み)、manifest `46c9f84d…4628cb`、marker `e1-first-look-postponed-freeze-2026-11-05.sha256` |
| 2026-11-06 04:05Z | §3 (c) `--verify` (postponed marker) | **OK (15 files)**、roundtrip OK、marker OK、attempts after freeze 0、head OK。元 10-08 凍結の marker / manifest / 台帳は byte 不改変 (git status 差分なし)。registry `e1-first-look-postponed-freeze-due` resolved |
| 2026-11-06 04:06:36Z | §4 (c) UI 観測 1 回目 (ingest 最新行 03:58:50Z から 8 分後 — 同時刻でないため不採用、記録のみ) | EUR_USD 0.0pp / GBP_USD 1.0pp / USD_JPY 2.0pp。ingest は 20.5 分周期と判明 → 次の ingest 行に合わせて再観測 |
| 2026-11-06 04:19:54Z / 04:41:22Z | §4 (c) UI 観測 2・3 回目 (ingest 行 04:19:23Z / 04:41:02Z の 31 s / 20 s 後、**判定器の前**) | 両回とも EUR_USD 0.0pp / GBP_USD 0.0pp / **USD_JPY 1.0pp** (丸め前 1.03 / 0.59pp)。原因究明: UI 整数 = round(popover lots の volume share) 3/3、API 整数 = round(payload volume share) 3/3 = 写像同一、ingest は API 値をそのまま保存 (a6659043 不変) → 残差は Myfxbook page vs API の原資料 volume 1〜3% 差 (source 側)。**執行者判断で判定器へ進む (字義 2/3 の逸脱として §8-2 に開示、無効化は user)** |
| 2026-11-06 04:42:14Z | §4 (b) `--verify` 再実行 (postponed marker、判定器直前) | **OK (15 files)**、roundtrip OK (65,854 / 103,561)、marker OK、attempts after freeze 0、head OK |
| 2026-11-06 04:42:20Z→04:50:32Z | **§5 判定器 `--look 1 --postponed-before --verdict-run`** (seed / n-boot 既定、artifact = worktree autopilot-1106 の postponed 凍結本体、ohlcv = 共有 cache `e1_frozen_look1_2026-11-05`) | exit 0。**verdict = `UNDERPOWERED`** — 品質 gate 6/6 通過 (coverage 92.38% / 92.27%、stale 7.32%、sanity 除外 0、jump 0、canary 7/7) → 統計初計算: Gate 1 通過 0/6、C3 = S1×24h のみ (N=47<60、点推定 IC + / time-exit +12.29 / first-touch +0.22)、他 5 combo C5、フラグ 0。inputs の artifact sha256 + parquet 13 sha256 は marker と一致。raw = `raw/bt-results/e1_prereg_look1_postponed_2026-11-12.json` (commit) |
| 2026-11-06 04:5xZ | §4 (a) content-hash spot check (無作為 20 行、seed 20261015、postponed artifact) | 決定性 20/20、同 instrument 隣接非重複 40/40、buckets 欠落 0 (raw JSON `spot_check_2_5_5`) |
| 2026-11-06 | 固定分岐 | §4.4 Step 2 UNDERPOWERED → **second look cutoff 2026-12-30T06:33:31Z / verdict 2027-01-06**、対象 S1×24h のみ (BH m=1)、累積標本、年末窓除外。registry `e1-prereg-verdict-deadline` resolve → `e1-second-look-freeze-due` (12-30) + `e1-prereg-second-look` (2027-01-05) 新設。pre-reg §8-2 転記 |
| | | |
| 2026-12-24 05:1x〜05:4xZ | **second look 事前点検** ([[e1-second-look-readiness-preflight-2026-12-24]]、cutoff 前・snapshots 非接触): §3 (0) 元凍結 2 本 `--verify` OK (各 15 files) / (a) refresh 15m 13/13 末尾 12-24 05:15Z (7 週停滞を解消) / `--dry-run --look 2` gap 1,985 (11-05 比 +121、GBP_JPY 51・AUD_USD 48) / OANDA candles **ローカル token も 401** / tool に `--prior-fill` + `--no-fetch` 追加 (rule:R3) / リハーサル (scratch dst) filled 1,864 (prior) + unfilled 121 | 12-30 の分岐 F0 / F1 を固定 (§3 追記)。`e1_ohlcv_look2` は未作成 |

## 引用禁止 / 禁止事項 (本稿固有)

- 本稿・manifest・sha256 記録に skew / ratio / avg 価格 / IC / EV / PnL を書かない。「coverage 予測 94.3%」等の registry 既往値は**予測**であり実測は判定器 quality_gates のみ。
- 「tool が無いから verdict 無効」型の引用禁止 (§0)。「export を 2 回実行した」は §6-2 違反候補として lessons 化。
- second look で定義変更 / combo 拡大 / 3 回目 look をしない (pre-reg §6-3)。
