# GitHub Actions 監視 cron の脱落率と dead-man's switch (2026-12-21、rule:R3、autopilot)

**結論**: 監視 relay (`trade-monitor.yml`、OANDA 401 / LIVE stale / engine SSOT の Discord 到達経路) は GitHub の `schedule` event で走るが、**2026-12-01〜12-18 の平日計画 tick 154 本のうち走ったのは 26 本 (16.9%)**、最長で**丸 1 営業日 (11 tick) 不発**。走らなかった cron は何も書かないので、これを読む検知器が無かった (write-only の裏返し)。処置 2 本 (いずれも live 非接触):

1. `trade-monitor.yml` の cron 分を `0` → `23` (GitHub docs の明示勧告。効果は 12-29 readout で判定、仮説が落ちれば Render cron への移設を上程)
2. `scripts/anomaly_watcher.py::check_actions_cron_liveness` — **GitHub と独立なホスト (Render cron、15 分)** から GitHub 公開 API を読み、計画 tick の連続不発が **12 本以上** (baseline max 11 + 1) で `actions_cron_silent` を Discord へ (6h バケット)。読めないときは `actions_cron_liveness_unreadable` (沈黙に折り畳まない)。

## §1 発見の経緯 (訂正込み)

- 本 run 冒頭 (月曜 02:03Z) に `gh run list --workflow trade-monitor.yml` の最新が 12-18 21:21Z で、本日 00Z / 02Z の tick が未発火だった。当初「12-19 (金) 0/11」と読んだが **12-19 は土曜** (cron 対象外) で誤読 — 検知器の陽性対照テストが `[]` を返して発覚した。現在の不発は本日の 2 tick で baseline 内 (GitHub 遅延 median 74 分)。
- 誤読を除いても構造は残る: 12 月の平日で trade-monitor は 1〜4 run/日 (計画 11)。12-20 session が「12-18 4 run success」と書いて異常視しなかったのは、**計画 cadence との比較を誰もしていなかった**から。

## §2 実測 (artifact: `raw/analysis/actions-cron-hit-rate-2026-12-21.json`)

窓 2026-12-01〜12-18 (UTC)、`GET /repos/…/actions/runs?event=schedule`。hit = `[tick, 次 tick)` に run が created。

| workflow | cron 分 | 計画 tick | run | hit rate |
|---|---:|---:|---:|---:|
| trade-monitor.yml (11/平日) | 0 | 154 | 29 | **18.8%** (2h 窓帰属 16.9%) |
| r2-alert-scheduled.yml (4/日) | 0 | 72 | 32 | 44.4% |
| intervention-watch.yml (2/日) | 20, 50 | 28 | 26 | 57.1% (遅延で次 slot へ流入) |
| daily-report.yml (4/平日) | 0 | 56 | 55 | 62.5% (同上、run 数は 98%) |
| kb-rescue-fold.yml (2/日) | 0 | 36 | 24 | 66.7% |
| mof-statements-daily.yml (1/日) | 30 | 18 | 18 | 88.9% |
| rate-anchor-daily.yml (1/平日) | 15 | 14 | 14 | 92.9% |
| alpha-scan.yml (1/平日) | 3 | 14 | 14 | 92.9% |
| cc-g0-rt.yml (1/日) | 15 | 18 | 17 | 94.4% |
| weekly-audit / zn-cache / bug-check (週 1) | 0 / 40 / 0 | 2 | 2 | 100% |

trade-monitor の tick 別 (2h 窓): 00Z 1/14、02Z 3/14、04Z 5/14、06Z 3/14、08Z 1/14、10Z 3/14、**12Z 0/14、14Z 0/14**、16Z 8/14、**18Z 0/14**、20Z 2/14。tick → run の遅延 median 74 分 / max 778 分。最長連続不発 = 11 tick (12-03 05:44Z run → 12-04 06:27Z run)。

GitHub docs ([events-that-trigger-workflows#schedule](https://docs.github.com/en/actions/writing-workflows/choosing-when-your-workflow-runs/events-that-trigger-workflows#schedule)): schedule は高負荷時に遅延、高負荷時間帯は**毎時 0 分**、別の分にすると遅延確率が下がる、**十分に高負荷なら queued job は drop される**。

**交絡**: 分 (0 / 非 0) と頻度 (11/日 / 1/日) が交絡している (週 1 の分 0 は 2/2)。表は「分 0 かつ高頻度」が最悪であることしか言えない。分シフトはコスト最小・可逆な介入で、効果判定は §4 の readout に委ねる (hit rate が上がらなければ分仮説は棄却し、頻度側 = GitHub 以外のホストへ)。

## §3 dead-man's switch の設計

- **estimand**: 当該 workflow の最新 `event=schedule` run が属する計画 tick (= created_at 以下で最大の tick) より後、now 以下の計画 tick 本数 = 連続不発 tick 数。計画 tick は **workflow file の cron 式を実行時に読んで列挙** (検知器に写しを持たない → yml を変えれば cadence が追従。pin `test_detector_follows_the_workflow_file_not_a_copy`)。週末は cron に曜日が無いので自然に数えない。
- **閾値 12**: baseline max 11 + 1 = 「平日 1 日分の計画 tick 全滅 + 1」。較正法は `live_fill_stagnation` (観測 max + 余裕) と同じ。誤発火が出たら上げる。遡り上限 14 日で missed は頭打ち。
- **ホスト**: `render.yaml` の `fx-ai-tier-c-anomaly` (Render cron `*/15`)。GitHub Actions が drop しても Render 側は動く (独立)。repo は public なので無認証 (60 req/h に対し 4 req/h)、`GITHUB_TOKEN` があれば付ける。
- **読めない**: API 失敗 / run 0 件 / cron 式が非対応 (`dom`・`month` が `*` 以外など) / yml 不在 → `actions_cron_liveness_unreadable` を記録 + 6h バケットで通知。「取りに行けなかった」を「静かだった」に折り畳まない (`FetchOutcome` の規律)。
- **通知**: `actions_cron_silent` 6h バケット (日スケールの継続性イベント)。文面に「この間 OANDA 401 / LIVE stale / engine SSOT の relay は出ない」を明記 (盲目の範囲を読む側に伝える)。
- **非目標**: daily-report / r2-alert の生存は本 entry では読まない (watched は dict なので追加は 1 行だが、閾値較正は workflow ごとに別)。GitHub 側の drop 理由の特定 (画面が要る)。

pin: `tests/test_anomaly_watcher_actions_cron.py` 25 本 (cron パーサ 6 / 計画 tick 3 / 検知器 13 — 実 baseline max gap で quiet・+1 tick で fire・週末跨ぎ・月曜朝 2 tick quiet・lookback 上限・unreadable 4 形・yml 追従・実 yml / 通知バケット・文面・既定 fetch の URL と無認証ヘッダ)。本番陽性対照: 12-21 02:20Z 実 API で `[]` (最新 run 12-18 21:21Z、月曜 00Z/02Z 未発火 = 2 tick、設計どおり quiet)。

## §4 readout (registry)

- 🆕 `trade-monitor-cron-minute-shift-readout` (2026-12-29): マージ後の平日 5 日 (12-22〜12-26、12-25 は GitHub 側の負荷が平常でない可能性があるので除外可) で `gh api …/actions/runs?event=schedule&created=…` を取り、計画 tick hit rate を §2 と同じ定義で再計測。**事前宣言**: hit rate ≥ 50% なら分仮説を採用 (daily-report / r2-alert も同じ分シフトを起案)、< 50% なら分仮説を棄却し「高頻度監視は GitHub schedule に乗せない」= Render cron (`render.yaml`、要 secrets 同期 = user 決裁) を上程。併せて `actions_cron_silent` / `_unreadable` の発火記録 (Render cron ログ `[event]` 行) = 誤発火 0 の確認。
- `trade-monitor-engine-ssot-readers-postfix-readout` (12-22) の条件文「12-21 / 12-22 の run 2 本」は hit rate 16.9% 下では成立しない可能性がある → 本 doc を note に追記、12-22 run は「マージ後に走った run 2 本 (日付不問)」で読む。

## §5 やらなかったこと

- `actions/checkout@v4` 等の mutable tag → SHA pin (semgrep WARNING、全 workflow 共通の既存事項、本件と独立) — 別 R3 候補。
- daily-report / r2-alert / kb-rescue-fold の分シフト — 12-29 readout の結果で一括起案。
- Render cron への移設 — secrets (DISCORD / ANTHROPIC / PAT) の Render 同期が要り user 決裁。

関連: [[trade-monitor-engine-ssot-readers-2026-12-20]] / [[trade-monitor-oanda-heartbeat-blindness-2026-12-14]] / [[2026-12-21-session]]
