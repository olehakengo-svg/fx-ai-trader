# 外部仮説スキャン第8次 — 新規採用 0 (5 周連続) / #29 2 周目無回答 = (b) 継続 + 第9次で (c) 既定化を上程 / ECG forward 参加条件 2 セル到達 (look は 2027-01-31 固定) / 入手性 新規実欠陥 0 (2026-12-18)

**位置づけ**: [[../syntheses/edge-development-pipeline-2026-07-18|edge パイプライン]] §4 月次 cadence の第8回 (registry `edge-supply-scan-monthly`、deadline 2026-12-17 = 意図実行日 12-18 の前日規則、12-17 run は carry_dip 構造点検を優先し本次を 12-18 run へ繰り延べ、遅延 0 日)。
**前回**: [[external-hypothesis-scan-round7-2026-11-18]] (新規採用 0 が 4 周連続、#29 既定 (b)、ws3-round4 ZN 脚 TRIGGERED → FX 脚後継 entry、R5 先行列挙)。R5 判定: [[../sessions/2026-12-03-session]] = 連続空白 30 日 (11-03 → 12-03) 成立、F1 入力 1 区間目、次期日 2027-01-02。
**四半期モダリティ棚卸し**: 第6次 (10-20) で実施、**次回 = 第9次 (2027-01、本次の次)**。本次は同乗しない。
**実施方法**: 第7次と同じ 4 面 (入手性 / WIP 会計 + R5 先行列挙 / 文献・データ 18 ヶ月 / 期日到来の裁定) + 3 レンズ反証 (§5)。文献面は WebSearch 4 クエリ (abstract 級: intraday order flow / carry・momentum anomaly / 中銀 text・MoF / 新規データ源)。精読を要する採用候補は 0 本。

**live への影響: ゼロ。** live/tier/lot/Kelly/shadow 構成・凍結 pre-reg 本文を一切変更しない。E1 / ECG / E12 / LOCK 中 shadow セルの outcome は一切計算していない (ECG は件数のみ)。

**本スキャンの成果 (先出し)**:
1. **新規採用 (能動 explore LOCK) = 0 本 (5 周連続、第4〜8次)**。新規候補 E37〜E41 + データ源 4 件は全て既存 ban 分類 (C1 2 / C2 3 / C4 3 / C5 1、重複あり) で棄却。**C3 (in-sample R² 家系) は 5 周連続で新規出現なし**。
2. **#29 dense PASS の後段裁定 — 2 周目も user の (a)/(c) 明示なし → 既定 (b) 診断枠保留を記録** (autopilot 権限内)。ただし無期限の (b) 繰り返しは WIP 会計に「診断 1」を残し続ける write-only の催促なので、**第9次 (2027-01、四半期棚卸し同乗) で 3 周目無回答なら既定を (c) 候補なしクローズへ切り替える案を user 決裁点として上程** (本次では切り替えない — 既定の変更は autopilot 権限外、§4-(i))。
3. **ECG #22 forward 窓の参加条件 N≥150/セル に session_time_bias 2 セルが到達** (EUR_USD 191 / GBP_USD 194、件数のみ)。**look は pre-reg §5 の cutoff 2027-01-31 固定で前倒ししない** (P-10)。前提の tool 変更 (look 2 分岐、R3、estimand 不変) は期日前に要マージ — autopilot の R3 候補に登録 (§4-(iii))。
4. **E1 second look 凍結 (cutoff 12-30T06:33:31Z) の前提は健全** — Myfxbook logged_in / streak 0 / 13 ペア verified 01:11Z、12-17 07:19Z の再起動 1 回 (PR #424 deploy) は ingest 停止 >3h に該当しない (coverage 非毀損)。
5. **(a-1) FX オプション面 probe / U4-3 vendor は議題外のまま** — D4 (11-30) は無回答で既定「上限不定、有償 probe 自動 NO」が 12-01 に確定済 ([[../decisions/integrated-decision-packet-d1-d12-2026-09-22]] §8-13)。起案条件 (U4-2 円 1 数字) 不成立 = 第6・7次と不変。
6. **データ入手性 re-check: 新規実欠陥 0 件 (2 周連続)**。既知の未処置 1 件 (MASSIVE 1h 05-15 停滞、`MASSIVE_API_KEY` secret 不在) は継続。ff_calendar 429 (12-17 18:37Z) は単発で 19:10Z verified に回復。
7. **R5 (次期日 2027-01-02) の先行列挙**: 12-03 以降の registry 追加 id・台帳 commit に起草/LOCK/新 family 行 **0 件** (§2.1)。

---

## 1. データ入手性 re-check (2026-12-18 01:07〜01:15Z 本番 GET / worktree 実読 / gh run list)

| 系統 | 状態 | 出所 |
|---|---|---|
| E1 positioning ingest (13 ペア) | ✅ 13/13 `verified:*:outlook` 01:11:47Z、rows 6,892〜7,774、Myfxbook `logged_in` true / `auth_failure_streak` 0 / `last_login_at` 12-17 22:23Z / `restarts` 1 (12-17 07:19Z = PR #424 deploy、停止 <3h)、`last_error` 空。second look cutoff **12-30T06:33:31Z** (registry `e1-second-look-freeze-due`、12-31 run で執行) / verdict 2027-01-05 | `/api/positioning/status` |
| E12 CME bars (7 契約) | ✅ 7/7 `latest_bar` 2026-12-17T07:00Z (stale 65,562 s < 72 h)、rows 16,118〜16,125 (第7次 15,647〜15,650 から +470)。`ff_calendar` 12-17 18:37Z に 429 ×1 → 19:10Z verified で回復 (第7次と同型の単発)。first look 2027-02-05 / 陳腐化 review 2027-02-28 | `/api/marketdata/status` |
| ECG #22 forward 窓 (件数のみ、outcome 非計算) | shadow closed (entry ≥ 2026-08-04、`is_shadow=1 ∧ exit_time 非空`): session_time_bias EUR_USD **191** / GBP_USD **194**、xs_momentum USD_JPY 33 / GBP_USD 13 / EUR_USD 3、vol_momentum_scalp USD_JPY 10。第7次 (11-18) の 155 / 140 / 33 / 13 / 3 / 10 から **+36 / +54 / 0 / 0 / 0 / 0** (30 日)。**session_time_bias 2 セルが参加条件 N≥150 に到達** (他 4 セルは不変 = 2027-01-31 でも <150 の見込み → セル単位の正直クローズ)。look は cutoff 固定 (§4-(iii)) | `/api/demo/trades?limit=20000` (20,002 行、04-21 まで届く) |
| MASSIVE 1h cache (origin) | 🔴 **不変** — 13 ペア全て end 2026-05-15T13:00/14:00Z (audit.json)。`gh secret list` = ANTHROPIC_API_KEY / DISCORD ×2 / PAT_TOKEN のみ、`MASSIVE_API_KEY` **不在** (user 操作)。`ws3-round4-fx-leg-coverage` は WATCHING 05-15 のまま | `data/cache/massive/*_1h.audit.json`、`gh secret list` |
| ZN 脚 (ws3-round4、resolve 済) | ✅ `ZN_F_1h.parquet` 16,216 行 (第7次 15,563 から +653)、zn-cache-refresh 11-23 / 11-30 / 12-07 / 12-15 = 4/4 success | 実読 + `gh run list` |
| mof-statements daily (family 残置材料) | ✅ 12-15 / 12-16 / 12-17 / 12-18 = 4/4 success | `gh run list --workflow mof-statements-daily.yml` |
| intervention-watch (E-A 凍結検知器) | ✅ 直近 4/4 success (12-16 ×2 / 12-17 ×2) | 同上 |
| rate-anchor-daily (family C 残置 / ws3-round4 到達経路) | ✅ 直近 4/4 success (12-15 / 12-16 / 12-17 / 12-18 00:28Z) | 同上 |
| OANDA REST (第8次の対象外、環境として記録) | 🔴 **401 継続 129.7 h (12-12 15:26:28Z 初出、6 日目)**、`heartbeat.status` error / `nav_at` null / open live 0。user 専権 (registry `oanda-api-401-token-restore`)。**本スキャンの供給ラインには影響しない** (E1 = Myfxbook、E12 = yfinance、ECG = shadow、ws3 = MASSIVE/ZN) が、採用候補が出ても live 化経路は閉じている | `/api/demo/status` 01:09:50Z |
| OANDA 口座銘柄 | 68 CURRENCY / METAL 0 (10-22 凍結、不変)。U4-(c) 残余 RT 実測は未着手 (§4-(iv)、OANDA 401 中は pricing endpoint が読めず**物理的に実行不能**) | [[../analyses/oanda-instrument-universe-2026-10-22]] |

**新規実欠陥 = 0 件 (2 周連続、第7〜8次)**。第4〜6次の「月次 re-check が毎回実欠陥を検出する」観測は 2 周途切れた。cadence 月次維持 (11-03 user 決裁) の反対材料としては依然 1〜2 周の観測で結論を変えない (§5)。

## 2. 供給ライン会計 (WIP、2026-12-18 現在) + R5 先行列挙

| 区分 | 本数 | 内訳 (第7次 → 第8次) |
|---|---|---|
| 着手可能 (能動 explore family) | **0** | — (第4〜8次、**5 周連続**新規採用 0)。R5 判定 12-03 = 連続空白 30 日 成立 (F1 入力 1 区間目) |
| 診断枠 (供給ライン非算入、F1 分子分母外、explore 枠非消費) | 1 | #29 step 1 census 完了 (11-05、DENSE_PASS knife-edge) → 後段 (b) 保留 **2 周目** (§4-(i)) |
| 時限ロック | 3 | E1 second look (cutoff 12-30 / verdict 2027-01-05) / ECG #22 second look (2027-01-31、参加条件 2 セル到達済) / E12 (first look 2027-02-05、staleness review 2027-02-28) |
| 条件付き | 1 | ws3-round4 EUR divergence FX 脚 (`ws3-round4-fx-leg-coverage` WATCHING 05-15、secret 待ち) |
| park | 1〜2 | E23 #25 (UNDERPOWERED) / family B (番号非付与、再入条件 (α)(β) 不変、§4-(v)) |
| research-only 予約 (枠非消費) | 3 | #30 idx 19 / #31 catalog[55] / #32 catalog[70] (変更なし) |

**WIP 下限「着手可能 ≥1」は本次後も未充足** (第5次訂正どおり診断枠・予約・受動 LOCK は数えない)。pipeline §3 の臨時スキャン発動規則は本次 (月次定例) で消費される形になる。

### 2.1 R5 `edge-supply-active-line-idle-r5` (次期日 2027-01-02) の先行列挙 — entry 手順 (1) の列挙方法どおり、判定は 2027-01-02

- **registry**: `git log --since=2026-11-18 -p -- prereg-trigger-registry.json` で追加された `"id"` = 13 件: `carry-dip-supply-drought-watch` (readout) / `daily-market-review-exec-qa-yield-120d` (readout) / `local-main-staged-kb-carrier-rescue` (process) / `oanda-api-401-token-restore` (user 専権) / `r2-alert-apply-demote-reader-postfix-readout` (readout) / `r2-shadow-demote-batch3-deferred-london-eurusd` (R2 demote 保留) / `runtime-dep-upper-bound-audit` (process) / `sprint-1122-triage-close` (process) / `trade-monitor-*-postfix-readout` ×4 (readout) / `ws3-round4-fx-leg-coverage` (条件付き、本次 §2 既出)。**pre-reg DRAFT 起草 / explore LOCK / 新 family 登録 = 0 件**。
- **台帳** (`hypothesis-catalog-2026-07-24.md` の 11-18 以降 commit): bf6cfee0a (第7次 triage 節) の 1 件のみ — 起草・LOCK 行なし。
- **期日時点 (2027-01-02) の能動ライン本数の見込み**: 本稿 §2 = 0 本。12-18〜01-02 に起草/LOCK が入らなければ、01-02 run は手順 (3)「供給ライン空白 30 日 (連続)」を **2 区間目**として記録し F1 (2027-02-05) に積む。本稿は列挙のみ。
- ⚠️ 第7次 §2.1 の宣言 (凍結期日を持てない DRAFT は能動ラインに数えない、空白回避のための起草 = 読み手のいない write) は本次も不改変。

## 3. 文献・データスキャン (18 ヶ月 = 2025-06〜2026-12、E37〜E41 + データ源 4 件)

| id | 候補 (出所) | モダリティ / ホライズン | ban・分類 | 裁定 |
|---|---|---|---|---|
| **E37** | Petrova, Vilhelmsson & Nordén (2026), *Cross-currency predictability with limit order book data*, International Journal of Forecasting 42(3) 937–953 (DOI 10.1016/j.ijforecast.2025.12.007) — 複数通貨ペアの LOB データで cross-currency 予測を多モデル比較、**予測力は総じて低く EMH 支持** | microstructure (LOB) / intraday | **C1 (LOB データは venue proprietary、無料経路なし) + C2 (OHLCV 内部・microstructure モダリティは第3次で閉鎖)**。内容は**負証拠** (cross-currency LOB 情報で予測力なし) = 閉鎖判定の外部支持 | ❌ 棄却 (記録のみ)。第9次 四半期棚卸しで「microstructure 閉鎖」の前提確認材料に引用 |
| **E38** | Hassan, Mertens & Wang (2026-08), *A Currency Premium Puzzle*, NBER WP 35572 — 開放経済の定量資産価格モデルは観測される大きく持続的な金利差を再現できない (理論) | 理論 / 長期 | **C4 (帳簿外: 執行可能シグナルなし、長期)** | ❌ 棄却 |
| **E39** | BIS Bulletin 124 (2026-05), *Monetary policy transmission to exchange rates: the role of currency carry trades* — 調達通貨の carry trader ショートが大きいほど引き締めの為替インパクトが増幅 | positioning (集計 carry ポジション) / 月次〜四半期 | **C4 (月次以上の保有 = 帳簿外) + positioning は E1 (🔒 LOCKED) と同一 estimand 域 (P-10)**。carry_dip (USD_JPY キャリー thesis) の記述的背景にはなるが、壁 159.5 の再設定 (Rule 1、user 決裁点) の根拠にしない | ❌ 棄却 (記録のみ) |
| **E40** | MUFG Research, *FX Quant: reading between the lines with AI* (2026-12-04) — 中銀コミュニケーションの LLM 採点を FX シグナル化 (sell-side) | text (中銀) × LLM / 日次 | **C5 恒久除外** (LLM zero/few-shot 採点・frozen-LLM 表現回帰、pipeline §3 C5-(2)) + sell-side で再現不能 | ❌ 棄却 |
| **E41** | Zeng (2025), *Currency Carry, Momentum, and Global Interest Rate Volatility*, JFQA 60(2) 839–873 — global 金利 vol への risk exposure が carry/momentum の cross-sectional 収益分散の 92% を説明 (窓端: 2025-03〜04 刊、18 ヶ月窓の下限近傍) | cross-sectional / 月次 | **C4** + #31 同型 (cross-sectional daily+、research-only 予約) | ❌ 棄却。#31 差分節に参照追記のみ (E34 / Kılıç と同列) |
| データ-1 | FXCM MarketData (GitHub `fxcm/MarketData`) — SSI (retail sentiment) 無料 1 ヶ月サンプル、tick は email 申請、EULA 個人利用限定、2018 公開 | positioning (retail) | **C2 (E1 LOCK 同モダリティ、P-10) + サンプルのみ (蓄積不可) + 個人利用 EULA** | ❌ 不採用 |
| データ-2 | ForexSentimentData.com — retail sentiment 5 分更新 (日付・出所未確認) | positioning (retail) | **C2 (同上) + 出所・ライセンス未検証** | ❌ 不採用 |
| データ-3 | TraderMade order flow / sentiment / volume (REST・WS、履歴 2021-08〜、有償) | order flow | **C1** | ❌ 不採用 |
| データ-4 | itick.org forex tick API (DEV Community 2026 の宣伝記事、未検証) | 価格 tick | **C2 (OHLCV/価格内部モダリティ閉鎖) + 未検証** | ❌ 不採用 (評価対象外) |

**分類集計**: C1 2 (E37 / データ-3)、C2 3 (E37 / データ-1 / データ-2 / データ-4、重複)、C4 3 (E38 / E39 / E41)、C5 1 (E40) — **C3 新規出現なし (5 周連続)**。第5次「棄却理由は C1 / C2 / C4 に収束」は C5 (text) を加えた 4 分類で 5 周目も成立。
**環境の副次観測 (採用判断に非接触)**: 検索結果に 2026-07 の日米協調介入 (USD/JPY 163 → 155 付近) の報道が含まれるが、MoF family は 11-11 クローズ済みで、介入日の認定は `mof-monthly-disclosure-new-window` (機械検知、外部一次情報のみ) が担う — 本稿は報道を根拠に何も動かさない (`t5-jpy-cap-restore-price` の第 2 要件も同じ規律)。
**限界 (正直に)**: WebSearch 4 クエリの abstract 級。E37 の対象ペア・標本期間、E39 のデータ (CFTC か BIS 独自か) は未精読 — いずれも分類を変えない (C1/C4 は入手経路と保有期間で決まる)。精読を要する採用候補は 0 本。

## 4. 裁定 6 件

| # | 裁定 | 結論 | Rule | user |
|---|---|---|---|---|
| (i) | #29 dense PASS 後段 (第7次 §4-(i) で第8次議題に繰り延べ) | user の (a)/(c) 明示なし (11-18〜12-18 の KB / PR / origin コミットに記録なし) → **既定 (b) 診断枠のまま保留を記録 (2 周目)**。枠 0/3 → 0/3。**上程 (user 決裁点)**: 第9次 (2027-01、四半期棚卸し同乗) で 3 周目も無回答なら既定を **(c) 候補なしクローズ** に切り替える案 — 理由 = (1) 無期限 (b) は WIP 会計「診断 1」と registry 催促を write-only に再生産する (2) knife-edge (Wilson 下限 0.492 < 0.5) で (a) の起案根拠は時間で強くならない (census は凍結、追加データなし) (3) F1 (2027-02-05) の前に診断枠の state を確定したい。**本次では既定を変えない** (既定の変更は autopilot 権限外)。registry 後継 `adhoc-scan-29-dense-pass-r1-disposition-r2` (deadline 2027-01-14 = 第9次前日、無回答 = (b) 継続 + 上記提案の再上程) | R3 (記録) / R1 (既定変更は user) | (a) / (c) の明示、または第9次 (c) 既定化の可否 |
| (ii) | (a-1) FX オプション面 probe / U4-3 vendor | D4 (11-30) 無回答 → 12-01 に既定「上限不定、有償 probe 自動 NO」確定済 (packet §8-13)。U4-2 未提示のまま → **起案なし** (第6〜8次 不変)。U4-3 は議題外 | R1 (起案は user 決裁後) | U4-2 (円 1 数字) |
| (iii) | ECG #22 forward 参加条件 N≥150 に session_time_bias 2 セル到達 (191 / 194) | **look は cutoff 2027-01-31 固定、前倒ししない** (pre-reg §5「1 回限り」+ P-10: 期日前 gate×outcome ジョイント計算は全面禁止)。他 4 セル (33 / 13 / 3 / 10) は +0/30 日で <150 確定的 → look 2 で**セル単位の正直クローズ**になる見込み (family verdict は参加 2 セルで)。**R3 前提作業**: `tools/equity_curve_gating_explore.py` の look 2 分岐 (FORWARD_CUTOFF 2027-01-31、date gate、unit pin) を期日前にマージ — autopilot の R3 候補に登録 (本次では着手しない: 本 PR は docs+registry のみに保つ、第7次 §5 と同じ分離) | R3 (記録) | — |
| (iv) | U4-(c) 残余 = 追加 FX ペア 55 本の RT 実測 (R3) | **未着手を記録 + 現在は物理的に実行不能** (OANDA pricing endpoint 401 中は spread p75 が読めない)。OANDA 復旧後の残余 R3 候補として据え置き | R3 | OANDA 401 復旧 (user 専権) |
| (v) | family B 再入条件 (α)(β) | 変化なし ((α) は #29 (a) に従属 — 第9次で (c) 既定化なら (α) も消滅、(β) は制度変化待ち)。park 継続 | R3 (記録) | — |
| (vi) | cadence / 次期日 | 月次維持 (11-03 決裁済み)。**第9次 = 意図実行日 2027-01-15 (四半期モダリティ棚卸し同乗 = 第6次以来 3 回目)、registry deadline 2027-01-14** (前日規則)。§1 新規実欠陥 0 は 2 周の観測で、月次維持の反対材料 (第4〜6次 3 周連続検出) を覆す根拠にはしない — 棚卸しで cadence 再審の材料に数える | R3 | — |

## 5. 反証記録 (3 レンズ)

| レンズ | 崩れた点 → 訂正 (本文反映済み) |
|---|---|
| ban・estimand・P-10 | ECG「参加条件到達」を書く際に outcome / pnl / gate 列を一切読んでいない (`is_shadow=1 ∧ entry_time ≥ 08-04 ∧ exit_time 非空` の件数のみ) ことを確認 / 「2 セル到達 = look 前倒し可」と書きかけた → pre-reg §5 cutoff 固定 + P-10 で否定 / E37 の負証拠を「microstructure 閉鎖の確証」と書かない (abstract 級 1 本、棚卸しの材料止まり) / E39 を carry_dip 壁再設定の根拠に使わない (Rule 1 user 決裁点に外部文献を autopilot が足さない) / E40 は C5 恒久除外 = cutoff を置いても解除されない (pipeline §3) |
| 費用・feasibility・決裁 | #29 の (c) 既定化を本次で実施しかけた → 既定の変更は user 決裁 (entry の既定は autopilot が書き換えない) に留め、後継 entry は (b) 継続を既定にして提案を併記 / U4-(c) RT 実測を「未着手 (容量)」と書きかけた → OANDA 401 で**実行不能**が正しい理由 / E1 second look の前提確認で snapshots の値を読んでいない (status の verified / logged_in のみ、§6-2) |
| 手続き・規則 | 前日規則: 第9次 deadline = 2027-01-14 (意図 01-15) / 四半期棚卸しは第9次に同乗 (第6次 + 3 回) / registry JSON は Render ignoredPaths 外で deploy を起こす → merge は open live 0 の窓で (12-18 01:10Z: OANDA open 0、DB open 2 件は shadow donchian AUD_USD) / 本 PR は docs + registry のみ (look 2 分岐の tool 変更は別 PR、第7次 §5 と同じ分離) / 第7次の (vii) 型「運用 readout の同梱」は本次も踏襲 (§6: carrier readout #3 / OANDA 401 / carry_dip QUALBAR 1 行化) |

## 6. registry / KB 変更一覧 (本 PR)

| 対象 | 変更 |
|---|---|
| `edge-supply-scan-monthly` | deadline 12-17 → **2027-01-14**、message に第8次実績追記、note 2026-12-18 |
| 🆕 `adhoc-scan-29-dense-pass-r1-disposition-r2` | deadline_info 2027-01-14、無回答 = (b) 継続 + 第9次 (c) 既定化の上程 (§4-(i)) |
| `local-main-staged-kb-carrier-rescue` (運用 readout #3、第8次の対象外) | note 2026-12-18: `kb-rescue/*` **0 本**、fold cron 12-17 06:44Z / 18:07Z とも success 全 0、主 checkout staged 39 → **40** (12-18 session stub +1)、`refs/kb-carrier/last` b55743b2b 不変 → **user 操作待ち** ((b-1) `cp scripts/hooks/git-pre-push.sh .git/hooks/pre-push` が未実施)。期日 12-18 据え置き (TRIGGERED = user 未対応の検知、12-09 規則) |
| `oanda-api-401-token-restore` | note 2026-12-18: 401 継続 129.7 h (6 日目)、nav_at null、open 0、trade-monitor 12-17 10:38Z / 17:22Z / 21:33Z 全 success (relay 継続) |
| `carry-dip-supply-drought-watch` | note 2026-12-18: PR #423 の QUALBAR 1 行化を本番で確認 (12-17 09:00Z bar の `[usdjpy_carry_dip_accumulator] QUALBAR` 行 = 10:02:36Z の **1 行のみ**、修理前は同一 bar 42 行; rsi 42.2 / close 161.957 / `ceiling_pass=False` = 壁上継続 (b) 側) |
| 台帳 [[../syntheses/hypothesis-catalog-2026-07-24]] | #29 行に第8次 (b) 2 周目 + 第9次 (c) 既定化上程 / 「scan 第8次 triage」節 (E37〜E41 棄却、ECG 参加条件、R5 先行列挙) |
| tests | `test_prereg_trigger_watch.py`: 第8次 pin (scan entry の deadline が 2027-01-14 以降、#29 後継 entry が deadline_info で存在) |
| changelog / session log | 2026-12-18 |

## 7. 次アクション (Claude、執行は本 PR 外)

1. **ECG look 2 分岐 (R3、2027-01-31 前)**: `tools/equity_curve_gating_explore.py` に FORWARD_CUTOFF 2027-01-31 / date gate / unit pin を追加する別 PR (outcome 非接触、estimand 不変)。autopilot 残余 R3 候補の先頭。
2. **E1 second look 凍結 (12-31 run)**: registry `e1-second-look-freeze-due` の手順 (a)〜(c)。元凍結 artifact 2 本の複製が前提。
3. **R5 (2027-01-02)**: 手順 (1)〜(3) を registry 側で実行 (本稿 §2.1 の列挙を延長)。
4. **第9次 (2027-01-15、deadline 01-14)**: 四半期モダリティ棚卸し同乗 (E37 = microstructure 閉鎖の前提確認材料) + #29 3 周目裁定 + cadence 再審材料 (新規実欠陥 0 が 2 周)。
5. **user 操作依存**: `MASSIVE_API_KEY` secret (ws3-round4 FX 脚) / OANDA 401 復旧 (U4-(c) RT 実測の前提) / #29 (a)/(c) 明示 / U4-2。

## 関連
- [[external-hypothesis-scan-round7-2026-11-18]] / [[external-hypothesis-scan-round6-2026-10-20]] / [[adhoc-scan-29-step1-census-2026-11-05]]
- [[../syntheses/hypothesis-catalog-2026-07-24]] (台帳: #29 行、scan 第8次 triage) / [[../syntheses/edge-development-pipeline-2026-07-18]] §3-§4
- [[../decisions/equity-curve-shadow-gating-explore-prereg-2026-08-03]] §5 (second look 参加条件) / [[../decisions/e1-positioning-contrarian-prereg-2026-07-16]] §7 (second look cutoff) / [[../decisions/integrated-decision-packet-d1-d12-2026-09-22]] §8-13 (D4 既定)
- [[../analyses/session-end-save-staged-blindness-2026-12-15]] §6 (carrier readout) / [[../decisions/trade-monitor-oanda-heartbeat-blindness-2026-12-14]] (OANDA 401) / [[../strategies/usdjpy_carry_dip_accumulator]] 12-17 節 (QUALBAR)
