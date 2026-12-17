# usdjpy_carry_dip_accumulator

- **Status**: **LIVE 稼働中** (1000u MIN lot、Rule-1 意図的例外) — **初 LIVE fill #549260 = 2026-08-05T04:17:52Z、以降 14 本 (08-05〜09-11)** (直近の**決済済み** = **#893161 / 2026-09-11T12:30:04Z 決済、N=14**)。⚠️ **2026-09-11 以降 live fill 0 本 (09-22T08:47Z 時点で 10.9 日)**。fill 0 の第一候補は `_tick_entry` 下流の **velocity_down ガード** (永続 block 台帳 11d: `velocity_down` 4 / `same_price_3pip` 1 / **AGG_KELLY 0**、価格キャッシュ再現で qualifying H1 bar 2 本とも 38–57p 急落中 — 帰属確定ではない)。OANDA `openTradeCount` **0**。2026-06-08 登録。⬛ **2026-09-22 訂正、旧記述は誤り**: 旧「2026-08-14 以降 fill 実績あり」は #549260 (08-05) / #573986 (08-09) / #677396 (08-12) の 3 本を落としていた。旧「`agg_kelly=-0.327<0` でゲート block」は誤帰属 — 本セルは `_AGG_KELLY_GATE_MINLOT_BYPASS_TYPES` (`modules/demo_trader.py:10560–10586`) 所属で 1000u では gate を bypass し、台帳に AGG_KELLY block は 0 件。broker 14/14 突合 (demo +103.0p / broker +¥793 = +79.3p、両方正、R2 不成立) は [[carry-dip-broker-reconcile-2026-09-22]]。
- **Mode**: hourly (H1) / **Pair**: USD_JPY only / **Direction**: LONG only

> ✅ **2026-08-20 更新 — zero-fire 解消 (外生要因)**: 07-02 診断の dormancy は **市場が thesis レンジに戻ったことで自然解消**。USD_JPY が ~159.47-159.62 まで下げ、`close < 159.50` ゲートが再武装 (`raw/trade-logs/2026-08-19-monitor.md`)。ceiling の再設定・retire は**不要になった** — 159.5 は結果的に妥当な壁位置だった。**本戦略は現在システム唯一の live 発火セル**。
> 詳細: [[2026-08-20]]

> ⚠️ **2026-07-02 zero-fire 診断 (解消済み、記録として保持)**: 06-12 LIVE enable 以降 fill 0 の根本原因は **CEILING=159.5 が市場 (161-162.8) に取り残されたこと**。06-03 以降の RSI dip cross 22 回が全て ceiling block、emit 自体ゼロ。thesis の「155-160.7 レンジ」仮定が (一時) 失効。QUALBAR logging (T7) 実装済み。
> 詳細: [[zero-fire-diagnosis-carrydip-vix-2026-07-02]] / [[carry-dip-ceiling-reeval-2026-07-02]] (当時の推奨 "hold" が結果的に正解 — 壁を動かさなかったので市場復帰と同時に再武装した)

## ⚪ 2026-12-10 更新 (autopilot 07:0xZ): **11-30 20:02Z fill (+2.0p、N 22 live 行 / window 09-17〜) 以降 demo 行 0 本 = 9.4 日 — 1000u min-lot bypass セルとして唯一 cadence を持つ本セルの供給ゼロが LIVE 無約定 179h の供給側成分。cadence 2.0 本/週 (10-01〜、20 本 / 10 週) に対し Poisson P(0) ≈ 0.07〜0.15 でまだ異常でない。registry `carry-dip-supply-drought-watch` (12-17) が供給生存だけを読む (outcome 非読込)。gate 側 (5000u セル 27 件 agg_kelly 遮断) は [[live-silence-decomposition-agg-kelly-gate-2026-12-10]]**

## 🔴 2026-12-17 更新 (autopilot 06:4xZ、registry `carry-dip-supply-drought-watch` 期日 readout、rule:R3): **供給 0 (11-30 20:02Z 以降 16.4 d) の全量 = CEILING 159.5 静的壁 (設計)、構造バグ無し = 07-02 dormancy の再来**

- **signal 経路の点検結果** (registry condition の 6 項目): `daytrade_1h` mode tick 継続 (同 mode の donchian 行 12-16 08:12Z) / Render app log に `[usdjpy_carry_dip_accumulator] QUALBAR` 行あり = RSI(14) 45 下抜けトリガーは**起きている** (12-15 17:00Z bar `rsi=42.0 close=161.683` / 12-16 01:00Z bar `rsi=44.1 close=161.720`) が **全て `ceiling_pass=False`**、blackout / dedup / cooldown は True。env / `_usdjpy_carry_dip_live_eligible` は不変 (LIVE 送信は別途 OANDA 401 で物理停止中だが、本件は shadow 行も 0 なので 401 では説明できない = 12-16 の読みどおり)。
- **価格側**: yfinance H1 で USD_JPY の最終 close < 159.5 = **11-30 19:00Z** (= 最終 fill 20:02Z の直前 bar)。12-01 以降は日次 min 159.59 → 12-17 162.08 で壁の上に連続滞在。11-30 21Z 以降の RSI45 下抜けは **9 回** (12-02 23Z / 12-03 08Z / 12-04 13Z・18Z / 12-07 07Z / 12-10 01Z / 12-11 07Z / 12-15 17Z / 12-16 01Z) で close 160.50〜161.72 = **9/9 が壁超** ⇒ 壁が無ければ 9 候補 (cooldown 12h で 12-04 の 2 本は 1 本に畳まれ 8)。
- **統計の訂正**: 12-10 の Poisson P(0) 評価 (cadence 2.0 本/週) は「dip-in-range が起きる」前提の推定量で、壁上滞在中は無効 (estimand 不一致)。「異常か否か」ではなく「設計どおり dormant」。
- **副次発見 → R3 修理 (本 PR)**: QUALBAR 行が同一 closed bar に ~65 s 毎に再記録されていた (12-15 17:00Z bar: 18:15〜19:01Z に **42 行**)。原因 = per-bar dedup `_last_qualbar_logged` が instance 属性で、HourlyEngine が poll 毎に再構築されるため毎 tick 消える ([[t8-week1-gate-breach-2026-07-06]] (engine-reconstruction 2026-07-06) 2026-07-06 の既知族、kalman_d7 は `_qualbar_logged` class 属性で既に対処済)。class 属性化 (上限 64、pin 2: fresh instance ×3 で 1 行 / 上限) = telemetry のみ、emit / SL / TP / cooldown 非接触。**cooldown は意図的に instance のまま** = BT ハーネスも bar 毎再構築で対称 (live だけ効かせると BT/Live 非対称)。
- 🔴 **user 決裁点 (Rule 1、autopilot は上程のみ)**: thesis「155〜160.7 レンジ + 159.5 壁」は 12-01 以降 **2 回目の失効** (1 回目 06-03〜08-19、市場 161〜162.8)。07-02 の『hold』は 08-20 の市場復帰で結果的に正解だったが、今回も同じ経路を仮定する根拠は無い。選択肢: (a) hold (現状、壁下復帰まで dormant、clean live N=30 到達済みの D11 判定材料は不変) (b) 壁の再設定 (= パラメータ変更、365d BT + Bonferroni + pre-reg 改定が必要、カーブフィッティング禁止に抵触しやすい) (c) retire。registry 期日 12-17 → **12-31** (壁上滞在日数を記録して +14 日 roll、再点検は `ceiling_pass=True ∧ emit=False` が出た時のみ)。

## Live 実績 (post-cutoff 2026-04-08〜, is_shadow=0) — **2026-09-16 更新 (demo 側は 09-14 と bit-flat、broker 側を 11 fill 全数で掘り直した) / 2026-09-22 更新 (broker 実測行を 14/14 突合値に置換、[[carry-dip-broker-reconcile-2026-09-22]])** / **2026-09-25 更新 (N 14→16、#893195 / #893201 の 2 本 SL_HIT、[[2026-09-25]] 発見 1)**

| 基準 | N | W/L/BE | WR (as reported) | decided WR | PnL | EV/trade |
|---|---|---|---|---|---|---|
| **demo book (API as reported, 2026-09-25)** | **16** | 8W/7L/**1BE** | **50.0%** | **53.3%** | **+69.7 pip** | **+4.36** |
| ⬛ demo book 2026-09-22 時点 (歴史記録) | 14 | 8W/5L/1BE | 57.1% | 61.5% | +103.0 pip | +7.36 |
| **⬛ broker-corrected demo 集計 (推定 / broker N ではない — 2026-09-22 に下行 broker 実測 14/14 で superseded、歴史記録として残置)** | **14 (demo 行数)** | **7W/6L/1BE** | **50.0%** | **53.8%** | **+78.4 pip** | **+5.60** |
| **broker 実測 (閉じ ORDER_FILL `pl`、16/16 突合 2026-09-25、financing 非含)** | **16** | 8 正/8 負 (符号; \|pl\|≤¥10 の scratch 4 本を除くと 4 正/8 負) | **50.0%** (符号) | **33.3%** (decided 12 本) | **+¥461 = +46.1 pip** | **+¥28.8 = +2.88** |
| ⬛ broker 実測 2026-09-22 時点 (14/14、歴史記録) | 14 | 8 正/6 負 | 57.1% | 40.0% | +¥793 = +79.3 pip | +¥56.6 = +5.66 |

> ⬛ **2026-09-19 (rule:R3)**: 上表の行ラベル自体を訂正した — 注記を下に置いても
> **表だけを読む読み手には `N=14` の broker サンプルが存在するように見える** (本頁 §(1) と同型)。
> broker 実測 N=7 を**独立の行**として併記し、demo 集計行は「broker N ではない」と行名に入れた。

> ⬛ **2026-09-22 (rule:R3、PR #282 レビュー P2 対応)**: broker 実測行を **N=7 / 未集計 → 14/14 (+¥793 = +79.3p、EV +¥56.6 = +5.66p/trade)** に置換した。符号一致 13/14 (不一致は #709598 の halted-exit 1 本のみ)、両 estimand (demo +103.0p / broker +79.3p) とも正で REG `carry-dip-v3-revival-watch` の R2 (N≥10 ∧ EV<0) は不成立。decided WR 40.0% は \|pl\|≤¥10 の 4 本 (#677402 / #677931 / #837978 / #847578) を scratch 扱いした 10 本の比で、demo 行の decided WR 61.5% (BE 1 本除外) とは scratch 定義が異なる — 行間で直接比較しない。突合表・tx ID は [[carry-dip-broker-reconcile-2026-09-22]] §2–3。

> ⬛ **superseded 2026-09-22** — 下記は 09-17 時点の記録。「7/11 のみ突合・demo 3 行は broker 未観測」は [[carry-dip-broker-reconcile-2026-09-22]] §2 で **14/14 全数を broker tx (open / 閉じ ORDER_FILL) で確認**し解消した (#549260 / #573986 / #677396 も実在)。現行の broker 実測は上表の N=14 行を読むこと。
> 📌 **救済時訂正 (2026-09-17、PR #264 レビュー指摘)**: broker-corrected 行の **N=14 は broker サンプルサイズではない**。実体は「demo 14 行の集計に、broker ledger で符号反転が確認された **#709598 の 1 本分だけ**補正を当てたもの」。broker fill として列挙されているのは **11 本**、ledger で決済まで突合できたのは **7/11** のみで、残る demo 3 行は broker 観測に一度もなっていない。この行の WR/EV を N≥30 live 判定の入力に使う場合は「broker 実測 N=7」として扱うこと。

- vs 2026-09-24: **N 14→16 (+2)**、PnL **+103.0→+69.7 (−33.3)**、as-reported WR 57.1→**50.0%**、decided WR 61.5→**53.3%**、EV/trade +7.36→**+4.36**。broker 実測は **+¥793→+¥461 (+79.3→+46.1p)**、tx 893195/893198 (−¥161) と 893201/893204 (−¥171)。**#893195** (09-25T04:02:39Z @158.368、TP 159.047 / SL 158.207) は 71m11s 後に SL、**#893201** (06:03:15Z @158.240、TP 158.858 / SL 158.071) は **11m06s** 後に SL @158.069。demo −16.3 / −17.0 vs broker −16.1 / −17.1 = 丸め差のみ、REPLACEMENT 0 本 (storm なし)。→ 詳細: [[2026-09-25]]
- vs 2026-09-09: **N 12→13 (+1)**、PnL **+71.3→+71.9 (+0.6)**、as-reported WR 50.0→**53.8%**（増えた 1 本が **win** として記録されたため）、decided WR 54.5→**58.3%**、EV/trade +5.94→**+5.53**。broker 基準は **+45.6→+46.3**。→ 詳細: [[2026-09-10]]
- vs 2026-09-10: **すべて flat** — N **13**、PnL **+71.9**、as-reported WR **53.8%**、decided WR **58.3%**、EV/trade **+5.53**、broker 基準 **+46.3**。🆕 09-11T11:02:36Z に **#893161** (USD_JPY BUY 1,000u @**153.927**、TP **154.642** / SL **153.750**) が fill したが **建玉中で未決済**ゆえ実績に未反映。→ 詳細: [[2026-09-11]]
- vs 2026-09-14: **demo 側は全項目 flat** — N **14**、PnL **+103.0**、as-reported WR **57.1%**、decided WR **61.5%**、EV/trade **+7.36**。2 日間 fill 0 本、`lastTransactionID` **893,179 不変**。🔴 **`risk/dashboard` の `strategy_kelly` は `insufficient: true` へ退行** (n **10→8**、09-14 の edge +0.1523 / half_kelly 0.0827 は**消えた** = 窓依存で持続しなかった)。`strategy_dsr` は n=8 / dsr 0.3416 / Sharpe 0.2768 vs 閾値 0.4339 ⇒ **`is_significant: false` 不変**。→ 詳細: [[2026-09-16]]
- vs 2026-09-11: **N 13→14 (+1)**、PnL **+71.9→+103.0 (+31.1)**、as-reported WR 53.8→**57.1%**、decided WR 58.3→**61.5%**、EV/trade +5.53→**+7.36**。broker 基準は **+46.3→+78.4** (broker 補正が **−25.6 → −24.6 に縮小** — 新規 1 本は broker 値が demo を **+1.0p 上回った**ため)。→ 詳細: [[2026-09-14]]
  - 🔑 **#893161 決済の全数トレース (tx 893160–893171)**: entry 09-11T11:02:36Z @**153.927**、ON_FILL TP **154.642** / SL **153.750** → **12:30:03–12:30:04 の約 1 秒間に SL replacement 3 回** (154.243 → 154.260 → **154.248**) → **3 回目の SL がその場で約定** @154.248、realized **+¥321.00** (halfSpreadCost ¥12.50)。demo **+31.1p** vs broker **+32.1p** ⇒ **差 1.0p = spread スケールと整合**、符号反転なし ⇒ **5 本目の demo↔broker 突合は clean**。⚠️ ただし clean 既報 3 本 (0.0–0.2p) の 5 倍であり、「clean = 差ゼロ」の前提は緩める必要がある
  - 🔴 **この +¥321 を「trail が機能した証拠」として読んではいけない。** 3 回目の replacement は SL を **154.260 → 154.248 = BUY 建玉に対し 1.2 pip 下げる**もので、**trailing の単調性違反**。そしてその SL は市場を追い越した側に置かれたため**同一秒で自己約定**した。結果が利益だったのは SL が entry+31.6 pip まで trail していた偶然による ⇒ **不利側で同じ追い越しが起きれば契約より悪い価格で約定する**。storm 4 (#859468) の最終 replacement → SL 約定が **1 秒差**だったのと**完全に同型** ⇒ storm の停止機構は「ガード」でも「目標の凍結」でもなく **振動が価格を追い越して自分を撃ち抜くこと**と確定。詳細: [[2026-09-14]]
  - 🔑 **SL 契約の 5 本目の実測は過去最小の −17.7 pip** (宣言 150 pip)。TP は +71.5 pip ⇒ as-placed **R:R = 4.04**。実測 R:R が **0.53 / ~2.3 / 4.04** と建玉ごとに散ることで **「固定倍率で置換されている」説は 3 本目の反証**を受け、**ボラ由来ブラケット混入説**を支持する
- vs 2026-09-07: **N 11→12 (+1)**、PnL **+70.8→+71.3 (+0.5)**、as-reported WR 54.5→**50.0%** (増えた 1 本が **breakeven** で分母のみ増えたため)、decided WR **54.5%** は不変、EV/trade +6.44→**+5.94**。broker 基準は **+45.1→+45.6**。
  - ⚠️ **DSR 0.3305 は 09-07 時点の値で、本 run では再取得していない** (risk dashboard の per-strategy DSR は 30 日窓 n=10 で `0.0 / haircut 100% / is_significant: false`、`edge −0.1462` / `odds 0.7077` / `recommended_fraction 0.0`)。いずれの DSR も **符号未補正の系列**上で計算されており構造的に楽観。
- 🆕 **2026-09-09 の fill #837978 は「宣言セルなら勝ちになるはずの場面」を +0.5 pip の scratch に変えた。** entry 09-08T10:02:11Z @153.961、TP 154.631 / SL 153.702 で発注 → 35 分後 (10:36:56) に **trail が SL を 153.969 = entry+0.8 pip へ引き上げ** → 12:27:24 にその SL で約定 (153.966、broker `pl` **+¥5.00**)。宣言セルは *80 pip の勝ち*で成り立つ高 WR accumulator だが、**breakeven trail は 80p TP に到達する経路そのものを閉じる** ⇒ truncated SL (R:R 反転) と breakeven trail は **同一戦略上の別々の欠陥**で、両方が BT WR 90.9% / PF 4.35 を到達不能にする。
- 🔴🔴 **2026-09-07: demo book と broker が 1 本の符号で不一致 — 上表の 2 段は同じ 11 本を別基準で数えている。** **#709598** (entry 2026-09-04T17:01:45Z @156.122) は demo book で **+11.6 pip の勝ち**として記録されているが、broker ledger では **tx 837943 @155.981 / `pl` −¥141.00 = −14.1 pip の負け** ⇒ **25.7 pip の符号反転**。同僚 fill **#837947** は demo −24.8 / broker −¥246.00 = −24.6 で **0.2 pip 一致**するため、これは pip 換算の一般誤差ではなく **halted-exit 経路固有**の欠陥 (週末 `MARKET_HALTED` リトライ storm で、demo は 09-04T21:45Z の *意図した* 価格 ~156.238 を、broker は 47 時間後の再開値 155.981 を記録した)。**`feedback_shadow_first_quant_architecture` の下では demo book が推定器そのもの**であり、`reference_oanda_transactions_endpoint` の下では broker ledger が realized PnL の唯一の一次ソース ⇒ **本セルの live 実績は broker 基準で読むべき**。⚠️ **検証したのは 1 本のみ。** halt 中に決済された fill は全て疑わしく、**11 本全ての ledger 突合が未実施** — 上表の broker-corrected 行は**監査済みではない**。詳細: [[2026-09-07]] ⬛ *superseded 2026-09-22: ledger 突合は 14/14 完了、符号反転は #709598 の 1 本のみで確定 ([[carry-dip-broker-reconcile-2026-09-22]] §2)。現行 broker 実測は上表 N=14 行。*
- 確認済み OANDA fill (⬛ **2026-09-22 補完**: 下記 11 本は #677402 以降の部分列挙だった。**#549260** (08-05 04:17:52) / **#573986** (08-09 22:03:56) / **#677396** (08-12 10:50:10) も broker tx で fill・閉じとも実在を確認 = **LIVE 全 14 本**、[[carry-dip-broker-reconcile-2026-09-22]] §2): **#677402** (08-14 06:02 UTC) / **#677910** (08-16 23:02) / **#677917** (08-17 06:52) / **#677924** (08-19 01:05) / **#677931** (08-20 07:03) / **#681149** (08-20 10:19) / 🆕 **#709598** (09-04 17:01:45) / 🆕 **#837947** (09-06 22:03:39) / 🆕 **#837978** (09-08 10:02:11) / 🆕 **#847578** (09-09 23:28:13) / 🆕 **#893161** (09-11 11:02:36 → **12:30:04 決済 +¥321.00**) — いずれも USD_JPY BUY 1000u、real trade id 付き = false-sent ではない。`sent` 行は戦略名 `usdjpy_carry_dip_accumulator`、`filled` 行は mode 名 `daytrade_1h` (twin-meaning、`reference_oanda_audit_twin_meaning`)。
- **判定保留**: pre-reg の評価 N≥30 に対し **N=14/30**。🆕 **直近 1 本 (#893161) は勝ち**で、それ以前の 2 本連続 SL 負けの流れは途切れた。broker 基準 WR は 45.5→**50.0%** で BT 90.9% との乖離は **−45.4pp → −40.9pp**。 ⬛ *superseded 2026-09-22: この「broker 基準」は推定行の値。broker 実測 14/14 では WR **57.1% (符号) / 40.0% (decided、\|pl\|≤¥10 の scratch 4 本除外)**、BT 90.9% との乖離は **−33.8pp / −50.9pp** (定義依存) — [[carry-dip-broker-reconcile-2026-09-22]] §3。*⚠️ ただし #893161 の勝ちは **trail の自己約定によるもの**で宣言セルの勝ち筋ではない (下記 2026-09-14 節) ⇒ **WR 改善を設計の妥当性の証拠として数えてはいけない**。N≥30 まで promote/demote いずれも判断しないが、下の SL 契約破棄が未決のまま N を積むことは **設計と異なる戦略の N を積むこと**である点に注意。
- ⚠️ **本セルは依然「システム唯一の継続的な正の live セル」**だが、その正値は broker 基準で +84.0→+45.1 に半減したのち 🆕 **+78.4 へ回復**しているが、**回復分 +32.1 の全額が #893161 の trail 自己約定 1 本**であり、book 全体の見かけを 1 セルの draw に依存させている状態は変わらない。 ⬛ *superseded 2026-09-22: 「+78.4」は推定行の値で、broker 実測 14/14 = **+¥793 = +79.3p** ([[carry-dip-broker-reconcile-2026-09-22]] §3)。1 本依存の指摘は broker 実測でも成立 — 正値は #573986 +¥637 / #681149 +¥384 / #893161 +¥321 / #549260 +¥291 の 4 本 (+¥1,633) が担い、残 10 本は −¥840。*

> 🔴 **未解決 — SL/TP 契約の不一致 (2026-09-09: 実測値で確定、3 本連続)**。戦略宣言は **TP = entry+0.8円 (80 pip) / SL = entry−1.5円 (150 pip)**、SL は介入ギャップ前提のテールキャップで、根拠 BT (WR 90.9% / PF 4.35) は **−2.0円ハードキャップ**を仮定している。実測 (`stopLossOnFill`/`takeProfitOnFill` は **`MARKET_ORDER` 自体に載っている** ⇒ 置換は **OANDA より上流の order construction** で起きている):
>
> | Trade | Entry | SL 実発注 | SL 距離 | vs 150p | TP 実発注 | TP 距離 | vs 80p | live R:R |
> |---|---|---|---|---|---|---|---|---|
> | **#709598** (09-04) | 156.122 | 155.837 | **28.5 p** | **0.19×** | 156.771 | **64.9 p** | 0.81× | **2.28** |
> | **#837947** (09-06) | 156.274 | 156.028 | **24.6 p** | **0.16×** | 156.862 | **58.8 p** | 0.74× | **2.39** |
> | 🆕 **#837978** (09-08) | 153.961 | 153.702 | **25.9 p** | **0.17×** | 154.631 | **67.0 p** | 0.84× | **2.59** |
> | 🆕 **#847578** (09-09) | **153.383** | **153.165** | **21.8 p** | **0.145×** | **154.043** | **66.0 p** | 0.83× | **3.03** |
> | *宣言* | — | — | *150 p* | 1.00× | — | *80 p* | 1.00× | **0.53** |
>
> 🔑 **これは「SL が狭い」問題ではなく、ペイオフ幾何の反転である。** 宣言セルは **高WR・テールキャップ型 accumulator** (80p を取り 150p を賭け ~91% 勝つ、R:R 0.53)。実装されているのは **R:R ~2.3 の breakout 型ブラケット**で、損益分岐 WR が ~65% → ~30% に移動し、**BT の 90.9% WR は構造的に到達不能**になる。USD_JPY の **ATR(14) = 1.126 = 112.6 pip** に対し実発注 SL は **0.22 × 日次 ATR** = 通常のイントラデイノイズの内側。
>
> 🔴 **#837947 は置換ブラケットが realized loss を実際に生んだ初の事例**: entry 2h19m 後に `STOP_LOSS_ORDER` (tx 837950) が 156.028 で約定し **−¥246**。宣言 150p SL は **154.774** で、そこに価格は一度も近づいていない。執筆時 USD_JPY は **156.254 = entry の 2.0 pip 下**、かつ宣言 hold ≤24 H1 の窓内 ⇒ **切り詰められた SL が「ほぼフラットな建玉」を「確定 −24.6 pip」に変換した**。
>
> 🔴🆕 **2026-09-09: 3 本目 #837978 で置換が決定論的だと確定し、さらに 9,582 transaction の runaway loop を引き起こした。** SL は 3 本すべて宣言の **0.16–0.19×**、live R:R **2.28 / 2.39 / 2.59** — ばらつきでは説明できない狭さ ⇒ **置換は決定論的**。加えて #837978 では trail が SL を 153.969 に移した後、**同一価格への SL replacement を 4,791 回** (tx 837981→847562、主 burst 1h17m、~1.03 cycle/s) 繰り返し、`lastTransactionID` を **837,964→847,576 (+9,612)** 押し上げた。🔑 **09-07 の週末 storm とは別クラス**: 市場は開いており **4,791 回すべて成功、broker エラーは 1 件も無い** ⇒ 原因は「現行 SL が既に目標値にある」ことを認識できない **冪等性/収束の欠陥**で、**backoff-on-error 型の修正では防げない**。broker 側リスク (Gold status → REST access) は 09-07 と同一で、**09-04→09-08 の 5 日で計 137,922 tx**。⇒ 本戦略の未決事項は「SL 距離」だけでなく **(a) bracket 置換 / (b) breakeven trail による勝ち側の切り捨て / (c) trail の冪等性** の 3 点に増えた。詳細: [[2026-09-09]]
>
> 🔴🔴🔴🆕 **2026-09-10: 4 本目 #847578 で (a) の「固定倍率」説が壊れ、(c) の trail storm が 3 度目として再発した。**
>
> **(a) bracket 置換 — 仮説を更新**: SL 倍率は 0.19× / 0.16× / 0.17× / **0.145×** となり、前 log が主張した **0.16–0.19× の帯を 4 本目が外れた** ⇒ **決定論的な固定倍率ではない**。SL 絶対距離 28.5 / 24.6 / 25.9 / **21.8** p、TP 64.9 / 58.8 / 67.0 / **66.0** p はどちらも変動する ⇒ 実測に最も合う仮説は「宣言契約 (80p/150p) を無視して **ボラティリティ由来 (ATR 等) のブラケットが上流で生成されている**」。live R:R は 2.28→2.39→2.59→**3.03** と単調に悪化しており、**宣言セルからの乖離は縮まるどころか拡大している**。
>
> **(b) breakeven trail — 2 本目で再現**: #837978 が entry+0.8p、#847578 が entry+**0.9p** へ trail ⇒ 今回も **+0.7p の scratch** で終了（broker `pl` +¥7.00）。宣言セルは 80p の勝ちで成立する高 WR accumulator なので、**trail は 80p TP への経路を毎回閉じている**。
>
> **(c) trail 冪等性 — 3 度目、規模 +23.9%**: #847578 は 23:57:49 に SL を 153.392 へ移した後、**同一価格への SL replacement を 5,936 回**（tx **847581→859452 = 11,872 tx**、6,974 s、**1.70 tx/s ≈ 0.85 cycle/s**、broker エラー **0 件**）繰り返し、`lastTransactionID` を **847,576→859,466 (+11,890)** 押し上げた。🔑 **直近 2 本の live fill (#837978, #847578) が 2/2 で storm** ⇒ 決定論的再現であり、**次の live fill も storm になると予測される**（反証可能な予測）。🔑 **累計 149,794 tx / 6 日**。
>
> 🆕 **終息機構についての訂正**: 前 log の「建玉が閉じたから止まった」は誤り。loop の最終 replacement は SL 約定の **7m25s 前**（storm 2 は **10m47s 前**）に停止しており、**終了条件は建玉の消滅ではない** ⇒ trail 駆動側に別の停止条件（bar クローズ / hold ≤24 H1 / 再評価周期）が存在する。**次の fill を待たずにコードで確認できる唯一の項目。**
>
> 🔴 **修正は source にも入っていない**: `git fetch` 後、**origin/main の 09-06 以降に trail / 冪等性 / stop-loss / replacement / rate-breaker 該当 commit は 0 件**。既存 breaker はすべて pip/PnL 建てで、**storm の直接 PnL は ¥0 ゆえ原理的に発火しない** ⇒ 必要なのは **冪等ガード + tx レート建て breaker**。詳細: [[2026-09-10]]
>
> ⚪✅ **2026-09-09: demo↔broker の符号問題に positive control が付いた。** #837978 は demo **+0.5 pip** / broker **+¥5.00 = +0.5 pip** で **差 0.0 pip**。3 本を並べると **halt 経由 exit の #709598 のみ 25.7 pip 反転**、通常 SL 決済の #837947 (0.2 p) と #837978 (0.0 p) は一致 — **3 本すべて同一戦略なので判別軸は戦略ではなく halt** ⇒ 09-07 の「halted-exit 経路固有」という scope 限定は**強化された**。⚠️ ただし **11 本 (現 12 本) 全件の ledger 突合は依然未実施**で、上表 broker-corrected 行は**監査済みではない**。 ⬛ *superseded 2026-09-22: ledger 突合は 14/14 完了、符号反転は #709598 のみで「halted-exit 経路固有」の scope 限定は 14/14 でも維持 ([[carry-dip-broker-reconcile-2026-09-22]] §2)。broker 実測は上表 N=14 行。*
>
> 📌 **仮説のスコープ修正**: 08-05 memo と 09-04 entry は本件を `daytrade_1h_*` 共有経路のファミリー横断リスクと整理していたが、**それは広すぎる**。同一口座の `weekend_gap_fade` 発注 (tx 837792、#837947 の約 1 時間前) は `stopLossOnFill` **154.452** = 市場 ~156.0 に対し **~155 pip** の、設計通り広い SL を載せていた ⇒ **切り詰めは共有ブリッジ普遍の現象ではなく、本戦略 (またはその mode) のブラケット計算に固有**。コード読解箇所が絞れた。**R3 決裁待ち** (`project_carrydip_sl_contract_and_slhit_label_2026_08_05`、08-05 から未変化)。
>
> ⚠️ 併発リスク: この建玉の週末クローズ試行が **47 時間 / 64,170 回の `MARKET_HALTED` リトライ storm** (128,340 transactions) を引き起こし、OANDA Gold status = API アクセスを脅かした。hold ≤24 H1 は金曜クローズを日常的に跨ぐため **再発する**。詳細: [[2026-09-07]]

## 🔴🔴🟢 2026-10-13 更新 (wiki-daily 12:01Z、10-08〜10-13 を一括): **fill #21〜#23 — #1062664 が単一建玉として史上最大の storm (57,311 回 / 13.8h) の末に trail SL で +¥416、#1178008 も storm (16,621 回) の末 +¥223、#1062653 は SL_HIT −¥123。N=23**

| fill | entry (UTC) | entry | ON_FILL SL / TP | exit | broker | demo | hold |
|---|---|---|---|---|---|---|---|
| **#1062653** | 10-07 22:01:32 | 158.053 (signal 158.018、drift **3.5p**) | 157.932 (**−12.1p**) / 158.698 (+64.5p) | 10-08 00:02:46 `STOP_LOSS_ORDER` @157.930 | **−¥123** | −12.1 `SL_HIT` | 2h01m |
| **#1062664** | 10-08 01:03:30 | 157.832 (signal 157.802、drift 3.3p) | 157.661 (**−17.1p**) / 158.482 (+65.0p) | 10-08 16:17:11 trail `STOP_LOSS_ORDER` @158.248 | **+¥416** | +41.3 `OANDA_SL_TP` | 15h14m |
| **#1178008** | 10-09 02:04:05 | 157.902 (drift 0.5p) | 157.752 (**−15.0p**) / 158.578 (+67.6p) | 10-09 08:56:40 trail `STOP_LOSS_ORDER` @158.125 | **+¥223** | +22.2 `OANDA_SL_TP` | 6h52m |

- 🔴🔴 **storm**: #1062664 は 01:03→16:17Z に `REPLACEMENT` **57,311 回 (114,622 tx)**、4,163/h、median 0.81 s — 単一建玉として #893207 (55,424) を超える過去最大。同値 35,423 / 上 11,070 / 下 10,817 (反転 6,601)、最長同値 run 1,004 (157.843 = BE+1.1)、価格 317 種で trail は 158.33 まで追従 = 混合族 (A ループ + B 往復)。#1178008 は 02:04→08:56Z に **16,621 回**、157.911 (BE+0.9) の同値 run 3,584 のあと trail 往復。#1062653 は REPLACEMENT 0 (trail が動く前に SL)
- 🔑 **「storm 下で trail が勝ちを確保」が 3 例に** (#1022861 +¥290 / #1062664 +¥416 / #1178008 +¥223) — MAFE favorable 57.9 / 53.0 / 50.3p のうち 28.9 / 41.3 / 22.2 を確保、宣言 TP (76.6 / 76.5 / 79.6p) は 3 本とも未達、broker TP (demo × 0.85) も未達。storm は PnL を直接壊していないが、同時に #1062664 の往復 6,601 回は SL 2-writer 競合 (trail vs BE) の最大例
- 🔴 `storm_guard` は totals 全 0 / `trades` {} — 窓内の deploy 2 回 (10-10 / 10-13) で状態消失、storm 当日の捕捉率は観測不能 (3 例目)。cloud 監査文書は本 storm に言及ゼロ ([[2026-10-13]] 発見 1)
- ✅ SL 契約破棄 **23/23** (−12.1 / −17.1 / −15.0p、帯 9.8–28.5p 内)。demo↔broker 3/3 符号一致、差 ≤0.3p
- 🔴 DD ledger は `OANDA_SL_TP` +41.3 / +22.2 を**未計上** (欠落 8・9 例目)、`SL_HIT` −12.1 は計上
- 🆕 `strategy_status.promotion` は **`pending` に戻った** (10-05〜10-07 の `demoted` 表示は 3 run で解消、経路は未特定のまま)
- **累計**: demo **N 23 / 13W / WR 56.5% / +140.3 / EV +6.10** (wf_h1 +6.44 / wf_h2 +5.79、Wilson 36.8 / BF 26.3)、broker **+¥1,181 = +118.1p / 23 = +5.13p/trade** (23/23 突合)、risk DSR 0.2666 (n 9、`is_significant` false)。registry `carry-dip-v3-revival-watch` R2 (N≥10 ∧ EV<0) 不成立、D11 `live_count_decision` **23/30** (期日 11-10)。pre-reg N≥30 まで 7 fill
- 詳細 [[2026-10-13]] 発見 1 / 発見 2

## 🟢🔴 2026-10-05 更新 (wiki-daily 12:05Z): **fill #20 #1022861 — 混合族 storm (14,676 回 / 3h40m、BE への reset 22 回) の末に trail SL で +¥290 = storm 下で trail が勝ちを確保した初例、N=20**

| fill | entry (UTC) | entry | ON_FILL SL / TP | exit | broker | demo | hold |
|---|---|---|---|---|---|---|---|
| **#1022861** | 10-05 02:01:28 | 157.592 (signal 157.559、entry drift **3.4p**) | 157.397 (**−19.5p**) / 158.239 (+64.7p) | 05:56:56 `STOP_LOSS_ORDER` @157.882 (直前 trail SL 157.885) | **+¥290** | +28.9 `OANDA_SL_TP` | 3h56m |

- 🔴 **storm**: 02:17:02〜05:56:56Z に `REPLACEMENT` **14,676 本 (29,352 tx)**、median 0.798 s。02:17→02:55 は 157.601 (= entry+0.9 = BE) の族 A ループ (最長同値 run 2,007)、02:55 以降は trail が **158.137** まで追従しながら **BE 157.601 へ 22 回リセット** (価格変化点 5,009 / 293 価格 / up 2,601 / down 2,408)。終端は市場が trail SL に到達した通常約定 — 自己約定 (族 B) でも自然停止 (族 A) でもない **3 つ目の終わり方「trail が機能したまま storm が続き、trail SL で利確」**
- 🔑 `storm_guard` に `a65e02d9-289` として**初めて登録・計上** (`sent_total` 6,740 / breaker 6,690 / deadband 10 / idempotent 33 / monotonic 6 / `failed_total` 10 / `confirmed_sl` 157.885 / `tripped: true`) — ただし broker 実測 14,676 に対し **45.9%**。09-30 節の「deploy で guard 状態が消える」説は撤回 (`engine_pid` 130 不変のまま `evaluated` 0 → 10,041)。捕捉率 ~半分は **2-writer 構造** (guard 経路の writer + 外の writer) で説明され、同時刻の kalman #1027829 (63.5%) と合わせて 2 建玉の **trail 上限が 158.137 で一致** = trail 目標は USD_JPY の共有価格系列
- ✅ SL 契約破棄 **20/20** (`[SLTP_CONSTRUCT] sl=atr_nosr clamp=none lowliq=0 … decl_sl_p=150.0 sl_p=19.6 entry_drift_p=3.4`、`[BROKER_TP] basis=qh mult=0.85 tp_p=64.6`)。MAFE favorable **57.9p** (本戦略 LIVE 最大) のうち trail が 28.9 を確保 — 宣言 TP 76.6 / broker TP 64.7 はどちらも未達。10-02 #950042 (19.8p 伸びて BE 返上) との差は、本件で trail writer が BE writer に 22 回負けても最終的に 157.885 に留まれた点
- 🔴 DD ledger は +28.9 を**未計上** (`OANDA_SL_TP` 欠落 5 例目)
- 🆕 `strategy_status.promotion` = **`demoted`** (`promo_n` 20 / `promo_ev` +4.45 / `promo_wr` 55.0)。R2 (N≥10 ∧ EV<0) は不成立なので経路不明 (pair_demoted / auto_demoted / watchdog のいずれか)。audit は本 fill を `sent`→`filled` で通しており Tier 2 LIVE 送信は続いている ⇒ **表示と送信の不整合**として観測のみ、次 run で追う
- **累計**: demo **N 20 / 11W / WR 55.0% / +88.9 / EV +4.45** (wf_h1 +9.56 / wf_h2 −0.67)、broker **+¥665 = +66.5p / 20 = +3.33p/trade** (20/20 突合)、risk Kelly n=10 edge **−0.0343** (−0.1229 から、窓ロール込み)。pre-reg N≥30 に対し 20/30
- 詳細 [[2026-10-05]] 発見 2

## 🔴 2026-09-30 更新 (wiki-daily 12:01Z): **fill #19 #948647 — 純族 A storm (672 回同値再送 / 16 分で自然停止) の後 BE+1 で SL 約定 +¥10 — N=19**

| fill | entry (UTC) | entry | ON_FILL SL / TP | exit | broker | demo | hold |
|---|---|---|---|---|---|---|---|
| **#948647** | 09-29 19:03:09 | 157.224 | 156.957 (**−26.7p**) / 157.857 (+63.3p) | 09-30 00:55:02 `STOP_LOSS_ORDER` @157.234 (BE+1.0p) | **+¥10** | +0.8 `OANDA_SL_TP` | 5h52m |

- 🔴 **storm**: 23:45:06〜00:01:12Z に `REPLACEMENT` **672 本 (計 1,344 tx)**、価格は **672/672 が 157.234** ⇒ **純族 A** (6 例目)。ループは自然停止し、54 分後に市場が SL に到達 = 自己約定ではない。停止が UTC 日付境界直後である点は 1 例のため主張しない
- 🔴 **storm_guard は 0 計上** (totals 全 0、`main_loop_restarts` 1 不変) ⇒ guard 状態は process 内のみで **deploy でリセット**される可能性が高い (09-28 の「計上 ~40%」の有力説明、未確定)
- ✅ SL 契約破棄 **19/19** (−26.7p、帯 9.8–28.5p 内)。broker TP = demo TP 157.970 × 0.851 ⇒ `_QUICK_HARVEST_MULT` 0.85 と整合。demo↔broker 0.2p 差 (entry 丸め)、符号一致
- 🔴 DD ledger は `OANDA_SL_TP` の +0.8 を**未計上** (3 例目の非 SL_HIT 経路欠落)
- **累計**: demo **N 19 / 10W / WR 52.6% / +60.0** (wf_h1 +9.33 / wf_h2 **−2.40**)、broker **+¥375 = +37.5p / 19 = +1.97p/trade**。R2 (N≥10 ∧ EV<0) 不成立。pre-reg N≥30 に対し 19/30
- 詳細 [[2026-09-30]]

## 🔴🔴 2026-09-28 更新 (wiki-daily 15:19Z): **fill #17 #893207 の決着 = 5h46m / 55,424 tx の storm を経て +¥95 自己約定、fill #18 #948637 は再エントリーで SL_HIT −¥191 — N=18**

| fill | entry (UTC) | entry | ON_FILL SL / TP | exit | broker | demo | hold |
|---|---|---|---|---|---|---|---|
| **#893207** | 09-28 00:01:35 | 157.567 | 157.309 (−25.8p) / 158.207 (+64.0p) | 06:07:35 SL fill @157.662 (storm で trail 後) | **+¥95** | +9.5 `OANDA_SL_TP` | 6h06m |
| **#948637** | 09-28 07:01:49 | 157.556 | 157.369 (**−18.7p**) / 158.381 (+82.5p) | 07:55:34 `STOP_LOSS_ORDER` @157.365 | **−¥191** | −20.0 `SL_HIT` | 53m45s |

- 🔴 **#893207 の storm**: 893210〜948633 = **55,424 tx (≈27,712 REPLACEMENT)**。00:19〜≈01:55Z は **族 A** (157.575 = BE への同値再送ループ)、以後は価格追随 trail だが **BE 157.575 への巻き戻し (単調性違反) が 04:35 / 05:37 / 05:59Z に発生** = trail 目標と BE 目標の 2 writer 競合の形、06:07Z に **族 B** 型の振動で価格を追い越し自己約定。**族 A → 族 B の相転移を 1 trade 内で観測したのは初** ([[project_weekend_market_halted_retry_storm_2026_09_07]])。storm 累計 tx 下限 ≈238,893
- 🔑 **storm_guard 初観測**: evaluated 11,180 / `tripped: true` / breaker 検知 11,130 — **`enforce: false` (detect-only) のため 0 件 block**。guard 計上は broker replacement の ~40% のみ (restart リセット or バイパス経路、未決) ⇒ enforce 決裁の前提確認事項
- 🔴 **#948637 は 09-25 と同型の再エントリー損失 2 例目** (前決済 54 分後、11.1p 下)。SL 契約破棄 **18/18**
- **累計**: demo **N 18 / 9W / WR 50.0% / +59.2 / EV +3.29** (Wilson 29.0 / BF 19.4、wf_h1 +9.33 → **wf_h2 −2.76**)。broker **+¥365 = +36.5p / 18 = +2.0p/trade**。NAV −¥96 残差 0。R2 (N≥10 ∧ EV<0) 不成立だが両 estimand で逓減
- ledger: SL_HIT の −20.0 のみ計上、`OANDA_SL_TP` +9.5 は未計上。詳細 [[2026-09-28]]

## 🔑 2026-09-28 更新: **`[SLTP_CONSTRUCT]` marker 付き初 LIVE fill #893207 — 宣言 SL 150p → 実発注 25.8p の機構を fill 行で確定 (`atr_nosr` + lowliq +0.2×ATR、SR 不採用・clamp なし)**

- **fill**: #893207 (09-28 **00:01:34Z**、USD_JPY BUY 1000u、signal 157.527 → entry **157.567** (entry drift +4.0p、spread 0.8p)、demo id 18540、`[EMIT_PROC] forked:statusheal`)。転記時点 OPEN (outcome は書かない)。oanda_audit 17932 `sent` → 17933 `filled` (0.1s)
- **marker**: `sl=atr_nosr clamp=none lowliq=1 fastsl=0 ct=0 rn=0 mtf_tp=1.0 range_tp=0 decl_sl_p=150.0 sl_p=25.8 decl_tp_p=80.0 tp_p=76.0 entry_drift_p=4.0` / `[BROKER_TP] basis=qh mult=0.85 tp_p=64.0` ⇒ 09-26 code reading の予測どおり: (i) 宣言 150p は捨てられ **ATR fallback (SR 候補なし = `atr_nosr`)**、(ii) 0.8×ATR + C0c lowliq (00Z) 0.2×ATR = 1.0×ATR = 25.8p ⇒ **1h ATR ≈ 25.8p (含意、marker に ATR 値は無い)**、(iii) clamp 3–50p 非発動、fast-SL / CT / round-number nudge 非発動、(iv) TP: demo は宣言 80p が entry drift 4.0p で 76.0p (sig.entry 基準 → current_price 基準)、broker TP は `_tp_oanda = signal + (tp − signal) × 0.85` = **signal 基準 80p × 0.85 = 68p − drift 4.0p = 64.0p** (76.0 × 0.85 = 64.6 ではない — Codex P2 4118128978。drift が違う fill では両式の差が出るので式で書く)。live as-placed R:R = 64.0 / 25.8 = **2.48** (宣言 80/150 = 0.53) — 09-16 表の帯 (2.28–4.04) 内
- **意味**: SL 契約破棄の機構は **16/16 復元不能 → 17 本目で fill 単位に確定**。「ボラ由来ブラケット混入説」は marker で直接確認された (仮説 → 観測)。**処置 (a) SL 契約の復元 / (b) breakeven trail は user 決裁事項 (08-07) のまま — 本更新は記録のみ、値は変えていない**。readout: `python3 tools/sltp_construct_readout.py --since 2026-09-26` (窓 7 行 / marker 7 行、live 1 = 本 fill)
- 対照: 同窓の `weekend_gap_fade` shadow row 18538 は `sl=preserve` decl 150.0 → 155.4p (preserve 型は契約どおり広い SL — 09-07 の対照群観測を marker で再確認)

## 🔴 2026-09-25/26 更新: **LIVE fill #15・#16 (2 本とも SL_HIT、13.7 日ぶり) — N=16 で R2 不成立、SL 契約破棄の機構を code reading で特定し、fill 毎に確認できる計装を入れた**

- **fill**: #893195 (09-25 04:02:39Z、entry 158.368、ON_FILL SL 158.207 = **−16.1p** / TP 159.047 = +67.9p) → 05:13:50 `STOP_LOSS_ORDER` **−¥161** (demo id 18464 −16.3 `SL_HIT`、hold 71m) ／ #893201 (06:03:15Z、entry 158.240、SL 158.071 = **−16.9p** / TP 158.858 = +61.8p) → 06:14:21 `STOP_LOSS_ORDER` **−¥171** (demo id 18467 −17.0、hold **11m**)。demo↔broker 差 +0.2 / −0.1p、REPLACEMENT tx 0 (storm なし)。詳細表: [[2026-09-25]] 発見 1
- **累計**: demo **N 14→16 / 8W-7L-1BE / WR 50.0% / PnL +103.0→+69.7 / EV +4.36**、broker 実測 **+¥793→+¥461 = +46.1p / EV +2.9p**。REG `carry-dip-v3-revival-watch` の R2 (N≥10 ∧ EV<0、両 estimand) は**不成立**。正値 4 本依存 (+¥1,633) は不変、負け側が 2 本増
- 🔴 **#16 は #15 の SL 約定 49 分後に 12.8p 下で再エントリーし 11 分で SL** — 宣言セル (150p テールキャップ) なら #15 が生きている場面。切り詰め SL × 再エントリーが 1 回の下落を 2 敗に変換 (#837947 09-06 と同型、今回は 2 本重ね)
- 🔑 **機構 (code reading、`modules/demo_trader.py` 2026-09-26 origin/main)**: 本戦略は `_1H_PRESERVE_SLTP` に無いので宣言 SL は捨てられ、共有経路 (C0a) で **SR ベース (nearest_support − 0.3×ATR、RR≥1.0 のとき) か ATR fallback** に置換される。mode `daytrade_1h` は `_get_base_mode` で接尾辞が剥がれない (`_1h` は剥離リストに無い) ため ATR 倍率は `{scalp 0.8, daytrade 1.0, swing 1.5}.get("daytrade_1h", 0.8)` = **0.8**、MIN_SL_DIST = **3p** (`.get(…, 0.030)`)、MAX_SL_DIST = **50p** (`"daytrade_1h": 0.500`)。その後 C0c (UTC 0/1/18-21 で +0.2×ATR、直近 5 分の同ペア fast-SL で +0.3×ATR、.000/.500 ±2p でラウンドナンバー 2.5p 外側 nudge) が乗る。観測帯 9.8–28.5p・「ボラ連動」・「TP は demo × 0.85」(C0b `_QUICK_HARVEST_MULT`) はこの経路の出力として整合する — ただし **どの fill が SR / ATR / clamp / バッファのどれを通ったかは 16/16 とも復元不能** (row に分岐が無い)
- ✅ **計装 (branch `feat/sltp-construct-marker-r3-2026-09-26`、rule:R3 record-only)**: 以降の fill 行 reasons に `[SLTP_CONSTRUCT] sl=<preserve|sr|atr_nosr|atr_rrlow> clamp=… lowliq fastsl ct rn mtf_tp range_tp decl_sl_p sl_p decl_tp_p tp_p` と `[BROKER_TP] basis=qh mult=0.85 tp_p=…` が永続する。`decl_sl_p` (宣言 150p 相当) と `sl_p` (実発注) を同一行で読めるので、機構の確認は次 fill で閉じる。読み手 `tools/sltp_construct_readout.py`。**SL 契約の復元 (a) / breakeven trail (b) は user 決裁事項 (08-07) で autopilot 禁止 — 本計装は値を変えない**

## 概要
現レジーム固有の順張りロング dip-buy。USD_JPY H1 で RSI(14) が 45 を**下抜けた瞬間**（押し目入口）に、close が天井 159.5 未満なら LONG。SL = entry-1.5円（介入ギャップ前提の per-trade テールキャップ）、TP = entry+0.8円、hold ≤ 24 H1。同一押し目クラスタは 12h cooldown で1エントリーに畳む。

## 思想（因果）
現レジーム = 155-160.7 高位レンジ。160 = MOF/BOJ 介入の政策壁（2024 介入水準）。
ドリフトは**上**:
1. **金利差キャリー**: 米 10Y 4.47 / 2Y 4.05 高止まり、BOJ 0.75%（正常化緩慢）。
2. **コストプッシュ**: 2026 イラン戦争/ホルムズ封鎖オイルショック → 資源輸入の日本は貿易赤字拡大 → 実需の円売り。円は逃避通貨の地位喪失。

介入は方向転換でなく「天井で撃ち落とす単発」（4月 160.7→155.5 は回復基調）。→ **ドリフト順張りロング + 押し目拾い、160壁に張り付かない**。
ショートフェードは誤り（TV H4 BT で負け8/9=ドリフトに轢かれた）。

## BT 結果（2026-06-08, Claude 直接実装・一次データ）
- **オフライン BT (TV H4 500本, 2026-02-11〜06-08, 4月介入クラッシュ込み, MtM DD)**:
  tail-cap v3 = **N=10 cycles, WR 90.9%, PF 4.35**, 最悪テール **-2.0円ハードキャップ**。
  （制御なし v2 は 100%WR だが構造テール -14円=満載災害 → 棄却）
- **H1 (2026-05-08〜06-08) 再検証**: max 同時トランシェ=1 → 現レジームでは単発に縮退。
- **発火検証 (E2E, 2026-06-08)**: H1 500本で 7 emits/月（cooldown 後）、runaway なし。
  level→edge トリガ修正 + cooldown で 49→19→7 に是正。

## エントリー
- closed bar (Live: iloc[-2], BT: iloc[-1], rule:R3) で RSI(14) が 45 を下抜け AND close < 159.5
- BOJ/Fed 窓 (2026-06-15..18 UTC) は新規停止
- per-bar dedup + 12h re-entry cooldown

## Exit
- TP = entry + 0.8円 / SL = entry - 1.5円 / hold ≤ 24 H1 bars
- 🔑 **2026-10-21 (rule:R3、推定量の明示変更)**: LIVE 行の engine 側 SL/TP ループが、broker 確認済みの trail / BE SL を DB に persist するようになった ([[storm-guard-design-2026-09-22]] §8 — SL storm family A/B の根の修復)。それまで LIVE 行の DB `sl` は ON_FILL 値のまま (#1254773 は 46k 送信後も 157.583) で、engine 側 `price <= sl` 判定は原 SL だけを見ていた。修復 deploy 以降は (i) **broker の resting SL 水準は不変** (既に trail 済み) だが (ii) engine 側 `SL_HIT` 判定が persist 済み trail / BE 水準で毎 tick 走るため、trail 決済の一部が `OANDA_SL_TP` (broker averageClosePrice、`_sync_oanda_closures`) ではなく `SL_HIT` (engine bid) として記録される。**demo 列の close_reason / exit_price 分布は deploy 境界で regime が変わる — 両基準併記 (D11) は broker 列を一次に読む**。`pnl_r` は新設 `sl_initial` (ON_FILL SL) で割る (旧行は従来どおり)。storm 自体は caller で消える (同値再送 0 / BE 引き戻し 0、残余 = 新高値ごとの 0.001 刻み trail)。回帰確認 = registry `sl-persist-root-fix-first-live-trail-readout` (11-04)

## ⚠️ Rule-1 意図的 LIVE 例外（pending）
本戦略は **N<30・単一4ヶ月レジーム・非Bonferroni** で Rule-1（365日BT or Live N≥30 + Bonferroni + Pre-reg LOCK）を**未充足**。
User 判断: 低頻度（~月2-7発火）ゆえ shadow でも蓄積速度は同じ → 小ロット LIVE で実 fill を貯める。
Kalman D7 / vix_carry / ZZ v60 と同系の意図的例外。**LIVE flip は別途 user 承認 + lot 確定 + この card 更新が条件**。

## Pre-registration（LIVE flip 時に LOCK）
- 評価 N: Live closed trades（is_shadow=0）N≥30 まで観測。
- KPI: Live WR, EV/trade, PF, max DD, qualifying-bar 数。
- retreat（どれか → kill / shadow 降格）:
  1. BOJ ガチ利上げ/タカ派転換でドリフト反転
  2. オイル完全沈静化で円高転換（ホルムズ再開）
  3. Live 累積 DD が閾値超（watchdog）/ Live EV<0 N≥10

## 関連
- 戦略コード: `strategies/hourly/usdjpy_carry_dip_accumulator.py`
- 登録: `strategies/hourly/__init__.py` (_shadow_always), `modules/demo_trader.py` QUALIFIED_TYPES
- オフライン BT: `/Users/jg-n-012/test/bt_v2.py`（TV H4/H1 生データ）
- TV Pine: 「USDJPY Carry Dip-Accumulator v3」(TradingView)
- MEMORY: `project_usdjpy_carry_dip_accumulator_2026_06_08`

---

## 🔑 2026-09-11 更新: storm のスコープが本戦略から**外れた** — および予測の判定保留

**storm 4 は本戦略ではなく [[kalman-d7-po-dn-flip]] #859468 で発生した** (USD_JPY BUY 1,000u、entry 09-10T17:00:51Z、**33,675 tx / 2h51m / 3.28 tx/s**、過去最大)。

🔑 **これにより「trail storm は `carry_dip` 固有」という storm 1–3 分の絞り込みは破棄される。** 欠陥は本戦略の実装ではなく、**戦略間で共有される trail / bracket 管理層**にある ⇒ 本戦略頁の (c) 項は「本戦略の欠陥」ではなく「本戦略が最も頻繁に踏む共有欠陥」と読み替えること。

🔑 **機構の仕様も更新された**: storm 4 の SL 価格は**一定でなく** `154.349⇄154.350` と **1/10 pip 単位で秒間数回振動**していた ⇒ 09-09/09-10 に本頁が要求した「**同一価格なら発行しない冪等ガード**」は storm 4 型を**防げない**。正しい要求は **dead-band ガード** (`|目標 − 現行| < 1 pip` で発行しない)。加えて storm 4 では SL が `154.350 → 154.270` と **BUY 建玉で 8 pip 下へ** 動いており、**trailing 単調性違反 = storm とは独立した risk-increasing 欠陥**が新たに判明した。

✅ **2026-09-14 決着 — 「次の live fill も storm になる」という 09-10 の予測は反証された。** #893161 の全数トレース (tx 893160–893171) で **replacement は 3 回のみ**、storm には至らず 09-11T12:30:04 に決済。3 日後の `lastTransactionID` は **893,179 = +16 tx / 3 日**で **storm 5 は発生していない**。⇒ 「carry_dip の次の fill は storm る」は**成立しない**。

## 🔑 2026-09-14 更新: storm の停止機構を #893161 が実測で特定 — および**ガード優先順位の訂正**

#893161 の 3 回の replacement は **12:30:03→12:30:04 の約 1 秒に収まり** (154.243 → 154.260 → **154.248**)、**3 回目がその場で自己約定**した。

🔑 **(1) storm の瞬間レートは平常 trail と同じ。** ~1.5–3 cycle/s は storm 4 の 3.28 tx/s (≈1.64 cycle/s) と同じ帯 ⇒ **storm と平常を分けるのはレートではなく継続時間**。⇒ **tx breaker は瞬間レート閾値ではなく「窓あたり累積 tx」で設計すること**。

🔑 **(2) 停止機構は存在しない。** 3 回目の SL (154.248) は BUY 建玉に対し市場を**追い越した側**に置かれ、同一秒で約定した。storm 4 も最終 replacement → SL 約定が **1 秒差**で同型 ⇒ **storm は「振動が価格を追い越して自分を撃ち抜いた時」に終わる**。09-10 の「別の停止条件」説と 09-11 の「目標が凍った」説は**どちらもこの機構で置換される**。

🔴 **(3) ガード優先順位の訂正 — dead-band では本件を止められない。** 段差は **1.7 pip** と **1.2 pip** ⇒ **1 pip dead-band を 3 回すべて通過する**。一方 3 回目 (154.260→154.248) は**下げ方向 = 単調性違反**であり、**単調性アサートならその 1 件を正確に止める。そしてその 1 件が建玉を閉じた replacement である。**
⇒ **正しい順は (1) 累積 tx breaker → (2) 単調性アサート → (3) dead-band。** dead-band は storm 4 の 0.001 単位振動に効き、単調性アサートは本件に効く ⇒ **2 つは代替ではなく直交し、両方必要**。

🔴 **(4) 単調性違反は 2/2 で戦略非依存。** 本戦略 #893161 (−1.2 pip) と [[kalman-d7-po-dn-flip]] #859468 (−8 pip) の**両方**で BUY の SL が緩む方向へ動いた ⇒ **共有 trail 層の欠陥**であることが確定。

詳細: [[2026-09-14]]

⚠️ **SL/TP 契約破棄 (a) と breakeven trail (b) は R3 決裁待ちのまま不変** (08-05 から)。本戦略 **13 本全件の ledger 突合は 5 run 連続で未実施**、broker 補正 **+46.3 は未監査**。 ⬛ *superseded 2026-09-22: ledger 突合は 14/14 完了 (broker realized +¥793 = +79.3p、[[carry-dip-broker-reconcile-2026-09-22]] §2–3)。(a)(b) の R3 決裁待ちは不変。*

詳細: [[2026-09-11]]


---

## 🔑🔑 2026-09-16 更新: **11 fill 全数の broker tx を掘った — storm 像・SL 契約・ガード優先順位がまとめて書き換わった**

### (1) storm は「4 回」ではなく、**確認済みだけで 11 fill 中 5 fill (45%)**

> ⬛ **2026-09-19 (rule:R3)**: 見出しを訂正後の主張に差し替えた。旧見出しは
> 「**初 fill (2026-08-14) から毎回起きている**」で、直下に訂正を置いていたにもかかわらず
> **見出しだけを読む読み手/ツールには撤回済みの主張が残る**状態だった
> (2026-09-18 の台帳 verdict 列 / status バナーと**同型の 3 例目** — 撤回は旧文の横に
> 置くのではなく旧文を置き換える。[[lesson-unscoped-global-replace-2026-09-18]])。

> 📌 **救済時訂正 (2026-09-17、PR #264 レビュー指摘)**: 「毎回」「fill あたりほぼ 1」は**過大**。下表が storm を実証するのは本戦略 11 fill 中 **5 fill** (#677402/#677931/#681149/#837978/#847578) + kalman #859468 で、**#677910/#677917/#677924/#709598/#837947 には storm 証拠が無く**、#893161 は replacement 3 回で storm 非該当と本頁自身が認定している。正しくは「storm は 4 回ではなく **確認済みだけで 11 fill 中 5 fill (45%)**、tx 窓の sampling artifact により実率はこれが下限」。(3) の観測列の分母 7 は「観測された storm 7 件」であり fill 母数ではない点に注意。

| fill | 日時 (UTC) | replacement 数 (下限) | SL 価格の挙動 | 持続 |
|---|---|---|---|---|
| **#677402** | 08-14 06:02 | **251 cycle / 502 tx = 全数確定** | **159.241 単一価格 248 回** | 07:20:31→**07:31:50** (11m19s) |
| #677931 | 08-20 07:03 | ≥705 | **158.409** → 158.472/473/474 (混合) | 07:22:16→07:29:37+ |
| #681149 | 08-20 10:19 | ≥703 | **158.268 単一価格** | 10:51:08→11:03:38+ |
| #837978 | 09-08 10:02 | ≥352 | **153.969 単一価格** | 10:36:56→11:04:29+ (27.5m) |
| #847578 | 09-09 23:28 | ≥453 | **153.392 単一価格** | 23:57:49→00:26:18+ (28.5m) |
| #859468 ([[kalman-d7-po-dn-flip]]) | 09-10 17:00 | 既報 33,675 tx | 154.349⇄**154.350** 振動 | 2h51m |
| #893161 | 09-11 11:02 | 3 | 154.243→154.260→**154.248** | ~1s |

🔑 **「storm 1–4 / 7 日で 183,469 tx」は、調べた tx 窓がそこにしかなかったという sampling artifact だった。** 実発生率は **確認済み 5/11 fill = 45% が下限** (⬛ 2026-09-19 訂正: 旧「fill あたりほぼ 1」は上表が 実証しない — #677910/#677917/#677924/#709598/#837947 に storm 証拠なし、#893161 は本頁自身が storm 非該当と認定。tx 窓の sampling により真率はこれ以上でありうるが、**上表からは 45% しか言えない**)。⇒ [[project_weekend_market_halted_retry_storm_2026_09_07]] の母数は**下限の下限**。
⚠️ 全長の再集計は **`/api/oanda/transactions` の span ≤ 100 制約** (101 以上で `400 range too wide (max 100)`) によりページングが必須で、本 run は下限のみ確定。

### (2) 🔴 **09-14 の「停止機構は存在しない (自己約定で終わる)」は普遍則としては反証された — storm は 2 族ある**

全数確定できた **#677402** が決定的: 07:31:50 に **ループが自分で止まり、建玉はそのまま開いていて**、SL 約定は **07:45:19 = 13m29s 後** (@159.241 / realized **+¥8.00**)。**自己約定ではない。**

| | **族 A: 同一価格ループ** | **族 B: 目標振動** |
|---|---|---|
| 例 | #677402 / #681149 / #837978 / #847578 (+#677931 前半) | #859468 / #893161 |
| SL 価格 | 完全に同一値を秒間 1 回前後で再発行 | 1/10 pip〜1.7 pip 単位で上下 |
| 停止 | **自己約定せずに止まる ⇒ 別の停止条件が存在** | **価格を追い越して自己約定** |

⇒ **09-14 に「09-10 の『別の停止条件が存在する』説を置換した」と書いたのは誤り。** 09-14 の機構は**族 B のみ**に成立する。**族 A の停止条件の同定が新規の未着手項目** (#677402 は 251 cycle / 11m19s で止まっており、キリの良い上限カウンタではなさそう)。

### (3) 🔴🔑 **ガード優先順位を再訂正 — 09-11 に格下げした冪等ガードが観測の過半を単独で止める**

| ガード | 止められる storm | 観測 |
|---|---|---|
| **冪等 (同一価格なら発行しない)** | **族 A 全部** | **5 / 7** |
| 単調性アサート | 族 B の risk-increasing step (#893161 154.260→154.248 / #859468 154.350→154.270) | 2 / 7 |
| dead-band (`|目標−現行| < 1pip`) | #859468 の 0.001 単位微振動 | 1 / 7 |
| 累積 tx breaker | 全族の backstop (族 A の停止条件が未知ゆえ必須) | 7 / 7 |

🔑 **正しいセットは 4 つで、どれも代替関係にない: (1) 累積 tx breaker → (2) 冪等ガード → (3) 単調性アサート → (4) dead-band。**
⚠️ **09-11 の「冪等ガードは storm 4 型を防げないので不十分」/ 09-14 の「dead-band と単調性の 2 つで足りる」は、いずれも族 A を観測母集団に含めていなかったことによる誤り。冪等ガードを撤回してはならない。**

### (4) 🔑🔑 **SL 契約破棄の正体が n=11/11 で測れた — TP は固定、SL だけがボラ連動** — ⬛ *TP 側の結論は 2026-09-22 に superseded (表の直下)*

| fill | 日 | entry | ON_FILL SL | **SL 距離** | ON_FILL TP | **TP 距離** | as-placed R:R |
|---|---|---|---|---|---|---|---|
| #677402 | 08-14 | 159.233 | 159.135 | **−9.8p** | 159.859 | +62.6p | 6.39 |
| #677910 | 08-16 | 159.150 | 159.036 | −11.4p | 159.835 | +68.5p | 6.01 |
| #677917 | 08-17 | 158.979 | 158.860 | −11.9p | 159.644 | +66.5p | 5.59 |
| #677924 | 08-19 | 159.489 | 159.371 | −11.8p | 160.163 | +67.4p | 5.71 |
| #677931 | 08-20 | 158.401 | 158.234 | −16.7p | 159.074 | +67.3p | 4.03 |
| #681149 | 08-20 | 158.258 | 158.087 | −17.1p | 158.862 | +60.4p | 3.53 |
| #709598 | 09-04 | 156.122 | 155.837 | **−28.5p** | 156.771 | +64.9p | 2.28 |
| #837947 | 09-06 | 156.274 | 156.028 | −24.6p | 156.862 | +58.8p | 2.39 |
| #837978 | 09-08 | 153.961 | 153.702 | −25.9p | 154.631 | +67.0p | 2.59 |
| #847578 | 09-09 | 153.383 | 153.165 | −21.8p | 154.043 | +66.0p | 3.03 |
| #893161 | 09-11 | 153.927 | 153.750 | −17.7p | 154.642 | +71.5p | 4.04 |

⬛ **superseded 2026-09-22 (TP 側)**: 「TP は ~65 pip 固定」「置換されているのは SL 側だけ」は誤り。broker TP 距離 / demo TP 距離 = **0.841–0.867 (14/14)** で、`_QUICK_HARVEST_MULT = 0.85` (`modules/demo_trader.py:10281`、適用 `:7834`) による **demo TP × 0.85 の決定論的縮小**。demo TP 自体が 69.6–82.5p と散るため broker TP が 58.8–71.5p に散る (CV 5.6% は demo TP の散りの反映で「固定値」ではない) ⇒ **TP も置換されている** (宣言 80p → demo TP × 0.85)。契約修復時に TP 側の mutation を温存してはいけない。SL 側の「9.8–28.5p / ボラ連動」は 14/14 で不変だが機構は未特定 (demo 行 `sl` 列も同距離 ⇒ demo_trader 内 order construction、[[carry-dip-broker-reconcile-2026-09-22]] §5)。下記 2 段落と箇条書きは 09-16 時点の記録。

🔑 **TP 距離: mean 65.5p / 58.8–71.5p / CV 5.6% = ほぼ定数。SL 距離: mean 17.9p / 9.8–28.5p / CV 35% = 変動。**
⇒ **置換されているのは SL 側だけで、TP は最初から ~65 pip 固定。** SL は 9.8→17→28.5→17.7 と推移し、USDJPY のボラ推移と同符号で動く。
- 🔴 **「固定倍率で置換」説は n=11 で完全棄却** (09-10 に 1 本目、09-14 に 3 本目の反証、本 run で 11/11)
- 🟢 **「ボラ由来ブラケット混入」説 (09-10 提起) が支持される** — **SL のみが ATR 系スケールから引かれている**形
- 🔴 **宣言 150 pip は 11/11 で一度も現れない。実測最小は #677402 の 9.8 pip** (既知最小 17.7p を大幅に下回る)。宣言 R:R 0.53 に対し as-placed は **2.28〜6.39**

### (5) ✅🔑 **置かれたブラケットは執行側では厳密に守られている ⇒ 欠陥は order construction 上流に確定**

**#677910 −¥116.00 = 11.6p / #677917 −¥119.00 = 11.9p / #677924 −¥118.00 = 11.8p / #837947 −¥246.00 = 24.6p** — いずれも自分の `ON_FILL` SL 距離と小数 1 桁まで一致、**slippage ゼロ**。
⇒ **R3 決裁 (08-05 から未決) の調査対象を「執行」から「ブラケット生成コードの SL 側」に絞れる。**

### (6) ⚪ ledger 突合は **0/11 → 7/11 に前進** (6 run 連続未着手を解消中) — ⬛ *2026-09-22 に 14/14 で完了 (下記)*

⬛ **superseded 2026-09-22 — 14/14 突合完了** ([[carry-dip-broker-reconcile-2026-09-22]] §2)。未特定だった 4 本 = **#677931 +¥7 (tx 681146) / #681149 +¥384 (709522) / #837978 +¥5 (847563) / #847578 +¥7 (859453)**、本節に無かった 3 本 = **#549260 +¥291 (573983) / #573986 +¥637 (677393) / #677396 −¥127 (677399)**。broker realized 合計 **+¥793 = +79.3p** (demo +103.0p) で「符号が逆」は 14/14 で **不成立** — 下記 −41.1p は突合 7 本の部分集合の値。broker-corrected 推定 +78.4p は実測 +79.3p に置き換わり「未監査」ではなくなった。REG `carry-dip-v3-revival-watch` R2 は両 estimand で不成立。下表・下記 2 段落は 09-16 時点の記録。

| fill | broker realized | 根拠 tx |
|---|---|---|
| #677402 | **+¥8.00** | 677907 (SL @159.241 = entry+0.8p) |
| #677910 | **−¥116.00** | 677913 |
| #677917 | **−¥119.00** | 677920 |
| #677924 | **−¥118.00** | 677927 |
| #709598 | **−14.1p** | 既報 (halted-exit) |
| #837947 | **−¥246.00** | 837950 |
| #893161 | **+¥321.00** | 893170 |
| #677931 / #681149 / #837978 / #847578 | **未特定** | storm が長く span≤100 の予算内で決済 tx に未到達 |

特定済 7 本合計 ≈ **−41.1 pip** に対し demo book は **+103.0 pip** で**符号が逆**。
⚠️ **残り 4 本が未特定のまま差を主張してはいけない** — 4 本はいずれも storm 発生 fill で、trail が entry より上へ動いた後の決済になり得る。**broker 補正 +78.4 は依然未監査**。

詳細: [[2026-09-16]]

## 🔴 2026-09-25 更新: **fill #15・#16 — 13.7 日ぶりの 2 本が 2 時間以内に連続 SL_HIT、切り詰め SL × 再エントリーで 1 下落 = 2 敗**

| fill | entry (UTC) | entry 価格 | ON_FILL SL | SL 距離 | ON_FILL TP | TP 距離 | demo TP | TP/demo | as-placed R:R | exit | broker `pl` | demo | hold |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| **#893195** | 09-25 04:02:39 | 158.368 | 158.207 | **−16.1p** | 159.047 | +67.9p | 159.167 (+79.7p) | **0.852** | 4.22 | 05:13:50 `STOP_LOSS_ORDER` @158.207 | **−¥161** | −16.3 `SL_HIT` | 71m11s |
| **#893201** | 09-25 06:03:15 | 158.240 | 158.071 | **−16.9p** | 158.858 | +61.8p | 158.970 (+73.0p) | **0.847** | 3.66 | 06:14:21 `STOP_LOSS_ORDER` @158.069 | **−¥171** | −17.0 `SL_HIT` | **11m06s** |

- ✅ **§(4)/(5) と 2026-09-22 superseded 注記は 16/16 で不変**: SL は宣言 150p の 0.11× (帯 9.8–28.5p の内側)、TP は demo TP × 0.85 (`_QUICK_HARVEST_MULT`) と小数 2 桁で一致、置かれたブラケットは執行側で厳密 (slippage 0 / 0.2p)。**欠陥は order construction 上流**という結論に反証なし。R3 決裁 (08-05〜) は依然未決
- 🔴🆕 **新しい観測 — 再エントリー**: #2 は #1 の SL 約定 (05:13:50) の **49 分後**、entry より **12.8p 下**で建て、11 分で SL。宣言セル (150p SL テールキャップ、80p TP で ~91% 勝つ accumulator) なら #1 は 158.368−1.5 = 156.868 まで生きており、#2 は「買い下がり」として機能するはずの場面。**切り詰め SL は「勝ち筋を閉じる」(#837978 / #847578 の BE trail、#837947 の確定損) に加え、accumulator の再エントリーと組み合わさると 1 回の下落を複数回の確定損に変換する** = 3 つ目の損失変換機構。今回は 2 本重ねで −¥332
- ✅ demo↔broker: 差 +0.2p / −0.1p は `entry_price` 158.37 (broker 158.368) と `exit_price` 158.07 (broker 158.069) の丸め。符号反転なし、**16/16 のうち不一致は #709598 の halted-exit 1 本のみ**のまま
- ✅ storm なし: tx 893194〜893205 の 12 本に REPLACEMENT 0。`storm_guard.totals.evaluated` 0 と整合 (trail が動く前に SL に達したため `modify_sl` 未呼出、配線検証は持ち越し)
- ⚪ 累計: demo **N=16 / 8W-7L-1BE / WR 50.0% / +69.7p / EV +4.36**、broker **+¥461 = +46.1p / EV +2.88p**、decided (scratch 4 本除外) **4 正/8 負 = 33.3%**。BT WR 90.9% との乖離は **−40.9pp (符号) / −57.6pp (decided)**。正値の 4 本依存 (#573986 +¥637 / #681149 +¥384 / #893161 +¥321 / #549260 +¥291 = +¥1,633) は不変で、負け側が −¥332 増えた。REG `carry-dip-v3-revival-watch` R2 (N≥10 ∧ EV<0) は両 estimand で**不成立のまま**、ただし broker EV は +5.66→+2.88 と半減。`risk/dashboard` の `strategy_dsr` は n=7 / dsr 0.0 / Sharpe −0.106 / `is_significant: false`
- ⚠️ **pre-reg 評価 N≥30 に対し N=16/30**。LIVE 4 営業日 4 fill 4 敗 (kalman 2 + 本戦略 2) で、book 全体の正セルは本戦略のみという構図は変わらないが、その正値は demo +69.7 / broker +46.1 まで縮んだ

詳細: [[2026-09-25]]

## 🔑🔴 2026-10-15 更新 (wiki-daily 06:36Z、10-13T12Z〜10-15T06:36Z): **fill #24〜#25 — #1253195 は純族 A storm 488 回 (46 min) の末 BE+1.6 で +¥16、#1254215 は 48 分で SL_HIT −¥150。`storm_guard` が 488/488 を全数捕捉 (初)。21:03Z の signal は平日 `MARKET_HALTED` で cancel (demo は shadow −18.8)。N=25、EV +5.04**

| fill | entry (UTC) | entry | ON_FILL SL / TP | exit | broker | demo | hold | MAFE fav / adv |
|---|---|---|---|---|---|---|---|---|
| **#1253195** | 10-14 04:55:59 | 158.192 (signal 158.197) | 158.083 (**−10.9p**) / 158.877 (+68.5p) | 10-14 06:59:55 `STOP_LOSS_ORDER` @158.208 (BE+1.6) | **+¥16** | +0.8 `OANDA_SL_TP` | 2h04m | 15.2 / 8.9 |
| (unfilled) | 10-14 21:03:52 | signal 158.312 | 158.154 (−15.8p) / 158.992 (+68.0p) 指定 | `MARKET_ORDER` 1254212 → `ORDER_CANCEL` **`MARKET_HALTED`** (同 ms) | — | demo #19539 **shadow** @158.34 → 22:39:49 `SL_HIT` −18.8 | — | 0.0 / 18.8 |
| **#1254215** | 10-14 23:03:47 | 158.124 (signal 158.123) | 157.974 (**−15.0p**) / 158.803 (+67.9p) | 10-14 23:52:00 `STOP_LOSS_ORDER` @157.974 | **−¥150** | −15.1 `SL_HIT` | 48m | 4.3 / 15.1 |

- 🔑 **storm (本戦略 7 度目) と guard**: #1253195 は 05:56:50→06:42:53Z に `REPLACEMENT` **488 回 (976 tx)**、636/h、median 1.02 s、**488 回全て 158.208 = BE+1.6** = 純族 A (#948647 672 / #1098462 349 型)。自然停止の 17 分後に SL が市場到達 (自己約定なし)。`storm_guard.trades["f7e75a67-faf"]` = `sent_total` **488** / `breaker` 438 / `idempotent` 49 / `failed_total` 0 / `tripped` true ⇒ **broker と 1:1 (捕捉率 100%)**、10-05 #1022861 の 45.9% と対照。`enforce: false` で block 0 ([[2026-10-15]] 発見 1、O-2026-10-15-1)
- 🆕 **平日 open 側 `MARKET_HALTED`**: 21:03:52.248Z の FOK order が同 ms で cancel (日次ロールオーバー停止帯)。リトライなし (tx 2 本)、bridge `recent_errors` に `OPEN buy ok but no tradeID`、audit は `sent` のみ。demo は trade #19539 を `is_shadow=1` で保持 (entry 158.34 = signal +2.8p、SL は broker 指定 158.154) → −18.8 を shadow book に計上。**LIVE book / broker には入らない** (O-2026-10-15-2)。本戦略は 10-14 に 3 signal (04:55 / 21:03 / 23:03) = 09-25 型の「1 下落 = 複数 entry」が再現 (23:03 の dip-buy は反落の途中で 48 分 SL)
- ✅ SL 契約破棄 **25/25** (−10.9 / −15.0p、未約定分 −15.8p、帯 9.8–28.5p 内)、TP = demo TP × 0.85 (158.997→158.877 / 158.923→158.803)。demo↔broker 2/2 符号一致、差 ≤0.1p
- 🔑 「storm 下で BE へ返す」側が **4 例目** (#950042 / #1027829 / #1098462 / #1253195: MAFE favorable 15.2p → +0.8)、「trail が勝ちを確保」側は 3 例のまま (#1022861 / #1062664 / #1178008)
- 🔴 DD ledger: #1253195 `OANDA_SL_TP` +0.8 **未計上** (欠落 10 例目)、#1254215 −15.1 は計上
- `MARKET_ORDER_REJECT` (`TRADE_DOESNT_EXIST`) 23:52:00.86Z = #1254215 の broker SL 約定 0.26 秒後に demo が close を送った競合 (無害、3 例目)
- **累計**: demo **N 25 / 14W / WR 56.0% / +126.0 / EV +5.04** (`promo_ev` +5.04 一致、wf_h1 +5.94 / wf_h2 +4.21、Wilson 37.1 / BF 26.8)、broker **+¥1,047 = +104.7p / 25 = +4.19p/trade** (25/25 突合)、risk `strategy_kelly` が初めて `insufficient` を外れた (edge 0.1299 / half_kelly 0.0606、窓内 n 11 — サイズ根拠にしない)、DSR 0.203 (n 11、`is_significant` false)。registry `carry-dip-v3-revival-watch` R2 (N≥10 ∧ EV<0) 不成立、D11 `live_count_decision` **25/30** (期日 11-10)。pre-reg N≥30 まで 5 fill
- 詳細 [[2026-10-15]] 発見 1 / 発見 2

## 🔑🔴 2026-10-16 更新 (wiki-daily 12:00Z、10-15T06:36Z〜10-16T12:00Z): **fill #26〜#27 — #1254222 は slippage 6.1p で建ち 16 分で SL_HIT −¥168、#1254229 は純族 A storm 269 回 (8.05 min) の末 BE+0.8 で +¥8。`storm_guard` が 269/269 を全数捕捉 (2 例目、PR #333 deploy の 2.4 h 後)。`[SLTP_CONSTRUCT]` marker が broker ブラケットと一致 (初確認)。N=27、EV +4.04**

| fill | entry (UTC) | entry | ON_FILL SL / TP | exit | broker | demo | hold | MAFE fav / adv |
|---|---|---|---|---|---|---|---|---|
| **#1254222** | 10-15 13:02:38 | 157.882 (signal 157.829 = **+5.3p 追従**、demo entry 157.89 / `slippage_pips` **6.1**) | 157.714 (**−16.8p**) / 158.697 (+81.5p) | 10-15 13:18:57 `STOP_LOSS_ORDER` @157.714 | **−¥168** | −17.6 `SL_HIT` | **16m19s** | 6.4 / 17.6 |
| **#1254229** | 10-16 04:02:18 | 157.918 (signal 157.918、slip 0) | 157.766 (**−15.2p**) / 158.598 (+68.0p) | 10-16 07:22:19 `STOP_LOSS_ORDER` @157.926 (BE+0.8) | **+¥8** | +0.8 `OANDA_SL_TP` | 3h20m | 7.4 / 11.8 |

- 🔑 **storm (本戦略 8 度目) と guard**: #1254229 は 07:07:35→07:15:38Z の **8.05 min に `REPLACEMENT` 269 回 (538 tx)**、**全て 157.926 = BE+0.8** = 純族 A (#948647 672 / #1098462 349 / #1253195 488 型)、median 0.88 s、最大 gap 173 s (2 バースト 186 + 83)、≈2,005/h = `max_tx_per_hour` 50 の 40 倍。自然停止 6m41s 後に SL 市場到達 (自己約定なし) = 純族 A 自然停止 5 例目。`storm_guard.trades["349affe7-c3a"]` = `sent_total` **269** / `breaker` 219 / `idempotent` 49 / `failed_total` 0 / `tripped` true / `confirmed_sl` 157.926 ⇒ **broker と 1:1 (捕捉率 100%)**。10-15 の 2 建玉は 04:42:47Z の PR #333 deploy で `trades` から消えており、storm はその 2h25m 後 ⇒ 「deploy を跨がない窓では 100%」が 2 例連続 ([[2026-10-16]] 発見 1、O-2026-10-16-1)。`enforce: false` で block 0 — enforce なら idempotent で 2 送目から block = 268/269 が消えた計算
- 🆕 **slippage 6.1p** (#1254222): signal 157.829 → fill 157.882、直近 8 fill (0.0–3.5p) で最大。13:02Z (NY 序盤) に dip-buy が 5p の戻りを追従して建ち、16 分で −16.8p SL。1 例、記録のみ
- ✅ SL 契約破棄 **27/27** (−16.8 / −15.2p、帯 9.8–28.5p 内)。🆕 cloud session log 10-16 の fill 行 marker `[SLTP_CONSTRUCT] sl=atr_nosr … sl_p=15.2 / tp_p=80.0` / `[BROKER_TP] basis=qh mult=0.85 tp_p=68.0` が broker ON_FILL (157.766 / 158.598) と一致 = PR #300 計装の live 整合を初確認。TP = demo TP × 0.85 は 2/2 (demo `tp` 158.718 → 158.598、158.851 → 158.697)
- ✅ demo↔broker 2/2 符号一致 (差 0.8p = demo entry 157.89 vs broker 157.882 / 差 0)。`MARKET_ORDER_REJECT` (`TRADE_DOESNT_EXIST`) 13:18:57.675Z = broker SL 約定直後の demo close 競合 (無害、4 例目)
- 🔑 「storm 下で BE へ返す」側 **5 例目** (#950042 / #1027829 / #1098462 / #1253195 / #1254229: MAFE favorable 7.4p → +0.8)、「trail が勝ちを確保」側は 3 例のまま (#1022861 / #1062664 / #1178008)
- 🔴 DD ledger: #1254229 `OANDA_SL_TP` +0.8 **未計上** (欠落 12 例目、累積 104.7 pip)、#1254222 −17.6 は計上
- **累計**: demo **N 27 / 15W / WR 55.6% / +109.2 / EV +4.04** (`promo_n` 27 / `promo_ev` +4.04 一致、wf_h1 +5.53 / wf_h2 +2.66、Wilson 37.3 / BF 27.3)、broker **+¥887 = +88.7p / 27 = +3.29p/trade** (27/27 突合、10-15 の +¥1,047 から −¥160)。risk `strategy_kelly` half_kelly 0.0606 (n 11) → **0.016 (n 13、edge 0.0292 — サイズ根拠にしない)**、DSR 0.203 → 0.1434 (n 13、`is_significant` false)。registry `carry-dip-v3-revival-watch` R2 (N≥10 ∧ EV<0) 不成立、D11 `live_count_decision` **27/30** (期日 11-10)。pre-reg N≥30 まで 3 fill
- 詳細 [[2026-10-16]] 発見 1 / 発見 2

## 🔑🔴 2026-10-20 更新 (wiki-daily 05:31Z、10-16T12:00Z〜10-20T05:40Z): **fill #28 — #1254773 は族 B storm 46,091 回 (11.82 h、3,900/h) の末に broker TP 158.360 で +¥609 (demo +61.0、カード記録上 初の broker TP 約定)。`storm_guard` が 46,098 − 失敗 7 = 46,091 を全数捕捉 (3 例目)。fill #29 = #1346961 が 10-20 05:36:57Z に open (PR #337 deploy の 2m10s 後、SL −10.8p)。N=28、EV +6.08**

| fill | entry (UTC) | entry | ON_FILL SL / TP | exit | broker | demo | hold | MAFE fav / adv |
|---|---|---|---|---|---|---|---|---|
| **#1254773** | 10-19 00:01:43 | 157.751 (signal 157.733 = +1.8p、demo entry 157.75 / `slippage_pips` 1.7、spread 0.8) | 157.583 (**−16.8p**) / 158.359 (+60.8p) | 10-19 12:40:03 **`TAKE_PROFIT_ORDER` @158.360** | **+¥609** | +61.0 `OANDA_SL_TP` (R 3.65) | **12h38m** | 61.1 / 5.3 |
| **#1346961** | 10-20 05:36:57 | 158.152 (signal 158.12 = +3.2p、demo entry 158.151 / `slippage_pips` 3.1、spread 0.8) | 158.044 (**−10.8p**) / 158.800 (+64.8p) | 10-20 **07:10:31** `STOP_LOSS_ORDER` @158.044 (ON_FILL SL に厳密約定、`REPLACEMENT` **0**) | **−¥108** | −10.7 `OANDA_SL_TP` (R −1.0) | **1h33m** | 7.1 / 10.6 |

- 🔑🔴 **storm (本戦略 9 度目、単一建玉で史上 2 位) と guard**: #1254773 は 00:50:52→12:40:03Z の **11.82 h に `REPLACEMENT` 46,091 回 (92,182 tx)**、3,900/h = `max_tx_per_hour` 50 の 78 倍、median 0.86 s、gap >10 min 0 (単一バースト)。**族 B 型**: 価格 347 種 (157.758〜158.275)、同値 30,570 / 上 7,924 / 下 7,596 / **反転 5,222**、**BE+0.7 = 157.758 が 8,091 回** — 時間帯ごとに trail が上げた SL (01Z 157.94 → 12Z 158.28) を BE writer が 157.758 へ引き戻す往復 (#950042 で初観測した trail⇄BE 2-writer 競合の最大規模、BUY の SL を最大 51.7 pip 下げる送信を含む)。**自然停止なし** — 最後の `REPLACEMENT` は TP 約定と同一秒 (族 B「停止機構なし」の再確認、族 A 自然停止 5 例とは別)。`storm_guard.trades["57afa08a-184"]` (05:31Z) = `sent_total` **46,098** / `failed_total` 7 / `breaker` 46,048 / `idempotent` 49 / `tripped` / `confirmed_sl` 158.275 ⇒ **成功 46,091 = broker 1:1 (100%、3 例目: 488 / 269 / 46,091)**。O-2026-10-13-1 の予測「hold >10h なら 30,000 回超 (3,000–4,000/h)」が hold 12h38m / 46,091 / 3,900/h で**成立** (#1062664 57,311 / 3,763/h と同率)。`enforce: false` で block 0 — enforce 時の block 数は検知カウンタからは導けない (10-21 訂正、O-2026-10-20-1 注意書き: 同値・緩めは送信前 skip で breaker 窓に積まれず、正当な tightening は trip まで通る)。状態は **PR #337 deploy (05:34:47Z merge、pid 130→129) で消失 (4 例目、全て code deploy)**、本 run の 05:31Z snapshot が全量を保全 ([[2026-10-20]] 発見 1、O-2026-10-20-1)
- 🔑 **exit 像の第 3 類型**: 従来「storm 下で BE へ返す」5 例 / 「trail が勝ちを確保」3 例 / SL_HIT に、**broker TP 約定** (TP 158.359 = demo `tp` 158.47 (+72.0) × 0.85 = +60.8p) が加わった。storm 中に SL は一度も市場到達せず (最終 SL 158.275 は TP の 8.5p 下)、日中 61p の一方向上昇が TP に届いた。demo `close_reason` は `OANDA_SL_TP` のまま (SL/TP 非区別) — 28 fill の exit 種別を broker tx `reason` で棚卸しするまで「初」はカード記録ベース (未決 18)
- ✅ SL 契約破棄 **29/29** (−16.8 / −10.8p、帯 9.8–28.5p 内)。marker ↔ broker ブラケット整合 **3/3**: #1254773 `[SLTP_CONSTRUCT] sl=atr_nosr decl_sl_p=150.0 sl_p=16.7 tp_p=72.0` / `[BROKER_TP] mult=0.85 tp_p=60.9` ↔ 157.583 / 158.359 ✓、#1346961 `sl_p=10.7 tp_p=76.9` / `[BROKER_TP] tp_p=64.9` ↔ 158.044 / 158.800 ✓
- ✅ demo↔broker 符号一致 (+61.0 vs +60.9p)。slippage 1.7p / 3.1p (10-15 の 6.1p は再発なし)。週末 10-17/18 は建玉なし (halt storm 未発生)
- 🆕 **deploy 窓内 fill**: #1346961 は PR #337 merge (05:34:47Z、規律「open live 0 で merge」は充足) の 2m10s 後に新プロセス (pid 129) が送信 → guard は `6c20d641-972` を sent 0 で登録。registry `storm-guard-enforce-execution-window` (10-21、open live 0 の窓で env `STORM_GUARD_ENFORCE=1` + 再起動) は本建玉が open の間は執行不可 ([[2026-10-20]] 未決 17)
- 🔴 DD ledger: #1254773 `OANDA_SL_TP` +61.0 **未計上** (欠落 13 例目、単一最大、累積 165.7 pip)
- **累計**: demo **N 28 / 16W / WR 57.1% / +170.2 / EV +6.08** (`promo_n` 28 / `promo_ev` +6.08 一致、wf_h1 +7.36 / wf_h2 +4.80、Wilson 39.1 / BF 28.9)、broker **+¥1,496 = +149.6p / 28 = +5.34p/trade** (28/28 突合、10-16 の +¥887 から +¥609)。risk `strategy_kelly` half_kelly 0.016 (n 13) → **0.1162 (n 14、edge 0.2936 — サイズ根拠にしない)**、DSR 0.1434 → 0.3252 (n 14、Sharpe 0.1916 < threshold 0.3184、`is_significant` false)。registry `carry-dip-v3-revival-watch` R2 (N≥10 ∧ EV<0) 不成立、D11 `live_count_decision` **28/30** (期日 11-10、#1346961 が 29 本目)。pre-reg N≥30 まで 2 fill
- 詳細 [[2026-10-20]] 発見 1 / 発見 2

### 12:00Z 追記 (wiki-daily 2nd run、05:40Z〜12:00Z): **fill #29 = #1346961 は 07:10:31Z に ON_FILL SL 158.044 で −¥108 / demo −10.7 (符号一致)、`REPLACEMENT` 0 = trail/BE writer 未起動 exit の 2 例目 (#1254222 型)。N=29、EV +5.50、pre-reg N≥30 まで 1 fill**
- 🔑 **storm 0**: broker tx は fill 1346961 + bracket 1346962/63 + SL fill 1346964 + cancel 1346965 の 5 本のみ。MAFE favorable 7.1p (hold 1h33m) で trail / BE writer の起動閾値に届かず、SL が市場到達。#1254222 (MAFE fav 6.4p、16 分) と同型 ⇒ exit 像は **TP 1 / 「storm 下で BE へ返す」5 / 「trail が勝ちを確保」3 / 「writer 未起動 SL」2** (29 fill の全数分類は未決 18)。SL は ON_FILL 値に slippage 0 で約定 = 「置かれたブラケットは執行側で厳守」の追認、SL 契約破棄 **29/29** (9.8–28.5p 帯)
- entry 時 regime: HMM `ranging` 0.82 / `v2_regime` no_go / MTF `range_tight`・`squeeze` / DOW CHOP (本戦略は regime gate 非参照、記録のみ)。12:00Z 価格 158.143 = entry 水準へ回帰 (SL 刈り後の戻り、1 例)
- 🔴 `storm_guard` は本建玉を 05:39Z に `sent 0` で登録していたが、**07:14:03Z の PR #339 code deploy で状態消失 (5 例目)** — `engine_pid` 129 は再利用 (pid 不変 ≠ 再デプロイなし)。`STORM_GUARD_ENFORCE=1` は autopilot 07:13Z の env 更新が classifier に拒否され未設定 = **user 操作待ち**、12:00Z open live 0 で執行窓は開いている ([[2026-10-20]] PM 発見 2)
- 🔴 DD ledger: #1346961 `OANDA_SL_TP` −10.7 **未計上** (損失側も非計上、欠落 14 例目、累積 155.0 pip)
- **累計**: demo **N 29 / 16W / WR 55.2% / +159.5 / EV +5.50** (`by_type` trades 29 / pnl 159.5、wf_h1 +7.36 / wf_h2 +3.77、Wilson 37.5 / BF 27.8)、broker **+¥1,388 = +138.8p / 29 = +4.79p/trade** (29/29 突合、05:31Z の +¥1,496 から −¥108)。risk `strategy_kelly` half_kelly 0.1162 (n 14) → **0.0911 (n 15、edge 0.2423 — サイズ根拠にしない)**、DSR 0.3252 → 0.2847 (Sharpe 0.1539 < threshold 0.3068、not sig)。D11 `live_count_decision` **29/30** (期日 11-10)、R2 `carry-dip-v3-revival-watch` 不成立。slippage 3.1p (3 fill 連続 ≤3.1p)
- 詳細 [[2026-10-20]] PM 発見 1〜3

## 🔑 2026-10-29 更新 (autopilot、rule:R3 記録のみ): **fill #30 = #1346967 (10-23) BE +¥7 / demo +0.2 → pre-reg 評価 N≥30 到達、D11 は REG 字義で凍結 — および exit 種別の 30/30 棚卸し (registry `carry-dip-exit-type-inventory` 期日 10-31 を 2 日前倒しで resolve)**

> ⚠️ wiki-daily は 10-23〜10-29 の 7 日間 run なし (trade-log 無し)。本 fill は origin KB に未記載だったため autopilot 10-29 が転記した。10-24〜28 は autopilot run も無し。

### fill #30 #1346967
- 10-23 **04:02:13Z** BUY 1000u @**156.921** (DD 0.1369x、signal 156.907、slippage 1.4p、spread 0.8p)。ON_FILL TP 157.587 (+66.6p = `[BROKER_TP] basis=qh mult=0.85`) / SL 156.715 (−20.6p、`[SLTP_CONSTRUCT] sl=atr_nosr`、宣言 150p の 0.137× = SL 契約破棄 **30/30**)。entry 時 regime: HMM trending 0.58 (agree false) / `v2_regime` no_go / MTF `range_tight`・`squeeze` / DOW CHOP (regime gate 非参照、記録のみ)
- **06:42:32Z** SL → **156.929** (= entry + 0.8、Tier1 BE writer、tx 1346970/71) **1 回のみ** — MAFE favorable 23.5p で BE 閾値 (0.8·ATR_eff = 20.6p) を超え、trail 閾値 (1.5·ATR_eff ≈ 38.6p) には届かず。**storm 0** (`storm_guard` evaluated 1 / sent 1 / detected 全 0) = PR #346 (10-21 deploy) 後の初 live trail で family A/B の回帰なし ([[storm-guard-design-2026-09-22]] §8.7)。DB `sl` 156.929 == broker、`sl_initial` 156.715 (新列が埋まった初の LIVE 行)、`pnl_r` 0.01 = 0.2/20.6
- **08:00:44.025Z** broker `STOP_LOSS_ORDER` 約定 @156.928、`pl` **+¥7.00** (hold 3h58m)。0.86 s 後に engine `SL_HIT` @156.923 (bid) → close 要求は 404 `MARKET_ORDER_REJECT` (既決済、無害)。demo `close_reason` **`SL_HIT`** / outcome `BREAKEVEN` / +0.2p — §8.3 推定量変更 (LIVE 行の engine 側 SL_HIT が trail/BE 水準で走る) の**初出**、exit_price (engine bid) − broker averageClosePrice = **−0.5p**
- **累計 (10-29 04:32Z)**: demo **N 30 / +159.7 / EV +5.32 / Wilson_lo(WR) 0.42** (`tools/m1_clean_live_monitor.py --strong` 転記; W/L/BE = 16/13/1)、broker **+¥1,395 = +139.5p / 30 = +4.65p/trade** (30/30 突合、+¥1,388 + ¥7)。両基準とも正 → R2 `carry-dip-v3-revival-watch` (N≥10 ∧ EV<0) 不成立
- 🔑 **pre-reg 評価 N≥30 に到達 (10-23 08:00:44Z)** — 「Rule-1 意図的 LIVE 例外」節の評価 N。到達後の判断 (lot / 昇格 / 降格 / SL 復元 D5) は **Rule 1 = user 決裁**で autopilot は判断しない。D11 (F3 estimand) は user 返答より先に N≥30 が来たため pre-reg 規律により **REG 字義 (clean live N≥30 ∧ PnL>0、demo 簿) で凍結** ([[integrated-decision-packet-d1-d12-2026-09-22]] §8-12、registry `integrated-decision-packet-d11-user-decision` resolved)。monitor 両基準: REG 字義 demo 2 / broker 2 セル、STRONG (EV≥+1.0 ∧ Wilson_lo>0) demo 1 / broker 1 (本セル)、不一致 0
- ⚪ DD ledger: #1346967 は `SL_HIT` ラベルのため**計上された** (`dd_pips` 1334.7 → 1334.5、wiki-daily 02:00Z 発見) — 非計上は `OANDA_SL_TP` ラベルの 14 例 / 155.0 pip のまま (registry `dd-ledger-nonbooking-consumer-audit` 11-07)。⬛ 本節初版の「15 例目未計上」は誤りで同 commit 内で訂正
- NAV ¥273,609.1611 → **¥273,616.1611** (+¥7、残差 0、financing 0)、`lastTransactionID` 1346965 → **1346974** (9 tx = 本 fill の全て)。実 DD −23.81% (不変桁)

### exit 種別棚卸し 30/30 (broker tx `reason` 基準、registry `carry-dip-exit-type-inventory`)
方法: `/api/oanda/transactions` (idrange ≤100) を fill id から exit_time へ二分探索し、`tradesClosed[].tradeID == fill id` の `ORDER_FILL` とそれを約定させた注文 tx を取得 (29/30 一致; #709598 は demo exit_time 09-04 21:45 と broker 約定 09-06 21:04 が 47 h ずれる halted-exit のため直接 tx 837943 を読んだ)。分類は注文の `type` × `reason` × (最終 SL − entry): TP = `TAKE_PROFIT_ORDER` / ON_FILL SL = writer 未起動 / REPLACEMENT SL で最終 SL − entry ≤ +1.5p = BE (Tier1) / >+1.5p = trail (Tier2) / `MARKET_ORDER_TRADE_CLOSE` = halt 経由 market close。**分類不能 0**。PnL の再集計はしない (record-only)。

| # | fill | open (UTC) | entry | 決済 tx | 決済時刻 (UTC) | ORDER_FILL reason | 約定した注文 (type reason price) | 最終 SL − entry | 分類 |
|---|---|---|---|---|---|---|---|---|---|
| 1 | #549260 | 08-05 04:17 | 157.386 | 573983 | 08-05 06:32:49 | `STOP_LOSS_ORDER` | SL REPLACEMENT 157.677 (← 573980) | +29.1p | **trail 置換 SL (Tier2)** |
| 2 | #573986 | 08-09 22:03 | 157.842 | 677393 | 08-10 07:20:34 | `TAKE_PROFIT_ORDER` | TP ON_FILL 158.477 | +63.5p | **broker TP 約定** |
| 3 | #677396 | 08-12 10:50 | 159.172 | 677399 | 08-12 12:10:22 | `STOP_LOSS_ORDER` | SL ON_FILL 159.050 | -12.2p | **writer 未起動 SL (ON_FILL)** |
| 4 | #677402 | 08-14 06:02 | 159.233 | 677907 | 08-14 07:45:19 | `STOP_LOSS_ORDER` | SL REPLACEMENT 159.241 (← 677904) | +0.8p | **BE 置換 SL (Tier1)** |
| 5 | #677910 | 08-16 23:02 | 159.152 | 677913 | 08-17 00:26:43 | `STOP_LOSS_ORDER` | SL ON_FILL 159.036 | -11.6p | **writer 未起動 SL (ON_FILL)** |
| 6 | #677917 | 08-17 06:52 | 158.976 | 677920 | 08-17 07:19:28 | `STOP_LOSS_ORDER` | SL ON_FILL 158.860 | -11.6p | **writer 未起動 SL (ON_FILL)** |
| 7 | #677924 | 08-19 01:05 | 159.488 | 677927 | 08-19 02:16:05 | `STOP_LOSS_ORDER` | SL ON_FILL 159.371 | -11.7p | **writer 未起動 SL (ON_FILL)** |
| 8 | #677931 | 08-20 07:03 | 158.401 | 681146 | 08-20 07:42:30 | `STOP_LOSS_ORDER` | SL REPLACEMENT 158.409 (← 681139) | +0.8p | **BE 置換 SL (Tier1)** |
| 9 | #681149 | 08-20 10:19 | 158.26 | 709522 | 08-20 13:35:16 | `STOP_LOSS_ORDER` | SL REPLACEMENT 158.642 (← 709519) | +38.2p | **trail 置換 SL (Tier2)** |
| 10 | #709598 | 09-04 17:01 | 156.122 | 837943 | 09-06 21:04:58 | `MARKET_ORDER_TRADE_CLOSE` | MARKET_ORDER TRADE_CLOSE (demo exit_time 09-04 21:45 → broker 約定は 47 h 後の再開値 155.981、既知の halted-exit 欠陥) | — | **週末 halt 経由 market close** |
| 11 | #837947 | 09-06 22:03 | 156.274 | 837950 | 09-07 00:23:00 | `STOP_LOSS_ORDER` | SL ON_FILL 156.028 | -24.6p | **writer 未起動 SL (ON_FILL)** |
| 12 | #837978 | 09-08 10:02 | 153.961 | 847563 | 09-08 12:27:24 | `STOP_LOSS_ORDER` | SL REPLACEMENT 153.969 (← 847560) | +0.8p | **BE 置換 SL (Tier1)** |
| 13 | #847578 | 09-09 23:28 | 153.384 | 859453 | 09-10 02:01:28 | `STOP_LOSS_ORDER` | SL REPLACEMENT 153.392 (← 859450) | +0.8p | **BE 置換 SL (Tier1)** |
| 14 | #893161 | 09-11 11:02 | 153.937 | 893170 | 09-11 12:30:04 | `STOP_LOSS_ORDER` | SL REPLACEMENT 154.248 (← 893167) | +31.1p | **trail 置換 SL (Tier2)** |
| 15 | #893195 | 09-25 04:02 | 158.37 | 893198 | 09-25 05:13:50 | `STOP_LOSS_ORDER` | SL ON_FILL 158.207 | -16.3p | **writer 未起動 SL (ON_FILL)** |
| 16 | #893201 | 09-25 06:03 | 158.24 | 893204 | 09-25 06:14:21 | `STOP_LOSS_ORDER` | SL ON_FILL 158.071 | -16.9p | **writer 未起動 SL (ON_FILL)** |
| 17 | #893207 | 09-28 00:01 | 157.567 | 948634 | 09-28 06:07:35 | `STOP_LOSS_ORDER` | SL REPLACEMENT 157.663 (← 948631) | +9.6p | **trail 置換 SL (Tier2)** |
| 18 | #948637 | 09-28 07:01 | 157.558 | 948640 | 09-28 07:55:34 | `STOP_LOSS_ORDER` | SL ON_FILL 157.369 | -18.9p | **writer 未起動 SL (ON_FILL)** |
| 19 | #948647 | 09-29 19:03 | 157.226 | 949999 | 09-30 00:55:02 | `STOP_LOSS_ORDER` | SL REPLACEMENT 157.234 (← 949996) | +0.8p | **BE 置換 SL (Tier1)** |
| 20 | #1022861 | 10-05 02:01 | 157.593 | 1062618 | 10-05 05:56:56 | `STOP_LOSS_ORDER` | SL REPLACEMENT 157.885 (← 1062615) | +29.2p | **trail 置換 SL (Tier2)** |
| 21 | #1062653 | 10-07 22:01 | 158.053 | 1062656 | 10-08 00:02:46 | `STOP_LOSS_ORDER` | SL ON_FILL 157.932 | -12.1p | **writer 未起動 SL (ON_FILL)** |
| 22 | #1062664 | 10-08 01:03 | 157.835 | 1177993 | 10-08 16:17:11 | `STOP_LOSS_ORDER` | SL REPLACEMENT 158.252 (← 1177990) | +41.7p | **trail 置換 SL (Tier2)** |
| 23 | #1178008 | 10-09 02:04 | 157.903 | 1211257 | 10-09 08:56:40 | `STOP_LOSS_ORDER` | SL REPLACEMENT 158.125 (← 1211254) | +22.2p | **trail 置換 SL (Tier2)** |
| 24 | #1253195 | 10-14 04:55 | 158.2 | 1254174 | 10-14 06:59:55 | `STOP_LOSS_ORDER` | SL REPLACEMENT 158.208 (← 1254171) | +0.8p | **BE 置換 SL (Tier1)** |
| 25 | #1254215 | 10-14 23:03 | 158.123 | 1254218 | 10-14 23:52:00 | `STOP_LOSS_ORDER` | SL ON_FILL 157.974 | -14.9p | **writer 未起動 SL (ON_FILL)** |
| 26 | #1254222 | 10-15 13:02 | 157.89 | 1254225 | 10-15 13:18:57 | `STOP_LOSS_ORDER` | SL ON_FILL 157.714 | -17.6p | **writer 未起動 SL (ON_FILL)** |
| 27 | #1254229 | 10-16 04:02 | 157.918 | 1254770 | 10-16 07:22:19 | `STOP_LOSS_ORDER` | SL REPLACEMENT 157.926 (← 1254767) | +0.8p | **BE 置換 SL (Tier1)** |
| 28 | #1254773 | 10-19 00:01 | 157.75 | 1346958 | 10-19 12:40:03 | `TAKE_PROFIT_ORDER` | TP ON_FILL 158.359 | +60.9p | **broker TP 約定** |
| 29 | #1346961 | 10-20 05:36 | 158.151 | 1346964 | 10-20 07:10:31 | `STOP_LOSS_ORDER` | SL ON_FILL 158.044 | -10.7p | **writer 未起動 SL (ON_FILL)** |
| 30 | #1346967 | 10-23 04:02 | 156.921 | 1346972 | 10-23 08:00:44 | `STOP_LOSS_ORDER` | SL REPLACEMENT 156.929 (← 1346969) | +0.8p | **BE 置換 SL (Tier1)** |

**集計**: broker TP 約定 **2** / writer 未起動 SL (ON_FILL) **12** / BE 置換 SL **8** / trail 置換 SL **7** / halt 経由 market close **1** = 30。
- ⬛ **訂正**: 10-20 節の「#1254773 = カード記録上 初の broker TP 約定」は誤り — **#573986 (08-10 07:20Z、TP 158.477 ON_FILL、+¥637 = 累計最大の正値) が最初の TP 約定**で、#1254773 は 2 例目。10-20 時点の exit 像「TP 1 / BE 5 / trail 3 / writer 未起動 SL 2 / 残り未分類」は本表で **TP 2 / BE 8 / trail 7 / ON_FILL SL 12 / halt 1** に確定 (未分類 0)
- 読み: 30 fill のうち **宣言 exit (TP +80p / SL −150p / hold 24H1) に沿った決済は 0** — TP 2 本も `mult=0.85` 等の置換 TP (+60.8p / +66.6p 級)、SL 30/30 が 9.8–28.5p 帯。trail 7 本の最終 SL は entry +9.6〜+41.7p (いずれも TP 到達前に trail SL で決済)、BE 8 本は全て entry +0.8p。D5 (SL 復元 / as-placed 新宣言、user 決裁 11-30) の材料であり、本節は分類の事実のみ

## 🔑🟢 2026-10-29 更新 (wiki-daily 02:00Z — 座礁救出 7 例目、autopilot 10-29 が移植; exit 種別の暫定像「TP 1 / …」は上の autopilot 節の 30/30 表で確定済 (TP 2 / ON_FILL SL 12 / BE 8 / trail 7 / halt 1)、10-22T12:00Z〜10-29T02:00Z): **fill #30 = #1346967 (10-23 04:02:13Z @156.921) — SL を 06:42:32Z に 156.715 → 156.929 (BE+0.8) へ 1 回だけ置換し、08:00:44Z に `STOP_LOSS_ORDER` @156.928 で +¥7 / demo +0.2 `SL_HIT` (`BREAKEVEN`、符号一致)。`REPLACEMENT` 1 = storm 0 — PR #346 (10-21 10:06Z deploy) 後**最初の live trail** で idempotent / monotonic 再送が消えた (N=1)。N=30、EV +5.32、pre-reg D11 **30/30 到達**

| fill | entry (UTC) | entry | ON_FILL SL / TP | exit | broker | demo | hold | MAFE fav / adv |
|---|---|---|---|---|---|---|---|---|
| **#1346967** | 10-23 04:02:13 | 156.921 (signal 156.907 = +1.4p、demo `slippage_pips` 1.4、spread 0.8) | 156.715 (**−20.6p**) / 157.587 (+66.6p) | 10-23 **08:00:44** `STOP_LOSS_ORDER` @156.928 (06:42:32Z の `REPLACEMENT` 156.929 = BE+0.8 に slippage 0.1p で約定) | **+¥7** | +0.2 `SL_HIT` (`BREAKEVEN`、R 0.01) | **3h58m** | 23.5 / 10.7 |

- 🔑 **exit 像の第 5 類型「BE へ返す (storm なし)」が初出**: trail/BE writer は起動した (fav 23.5p) のに broker tx は `CLIENT_REQUEST_REPLACED` + `STOP_LOSS_ORDER REPLACEMENT` の **1 組だけ** (従来この型は 269〜57,311 回の storm を伴った)。`storm_guard` totals **evaluated 1 / sent 1 / failed 0 / detected.idempotent 0 / detected.monotonic 0 / skipped 全 0** = broker 1:1 (全数捕捉 4 例目、最小)。PR #346 の pin `test_real_bridge_guard_counters_zero_after_fix` の期待値を**実 live trail で初観測**。DB `sl` 156.929 == broker SL ✓、`sl_initial` 156.715 = PR #346 の新列が初めて LIVE 行に入った。guard 状態は 10-23 04:02Z 登録から 5.9 d 残存 (本窓 code deploy 0 = 最長)。registry `sl-persist-root-fix-first-live-trail-readout` (11-04) の判定材料 = 本建玉 (回帰なし N=1、Render `update_sl_tp` 失敗ログ確認は未実施)
- ⚪ 🆕 **決済後レース**: broker SL 約定の 0.92 s 後に demo が `MARKET_ORDER` `TRADE_CLOSE` を送り `MARKET_ORDER_REJECT` (#1346974)。損失なし。demo exit 156.923 vs broker 156.928 = 0.5p 差 (demo +0.2 / broker +0.7p、従来 ≤0.3p より大きい = demo mid と broker bid の差)。本戦略では初記録
- ✅ SL 契約破棄 **30/30** (−20.6p、帯 9.8–28.5p 内)。marker ↔ broker ブラケット整合 **4/4**: `[SLTP_CONSTRUCT] sl=atr_nosr decl_sl_p=150.0 sl_p=20.6 decl_tp_p=80.0 tp_p=78.6` ↔ 156.715 / 157.587 (= 157.707 × 0.85 補正 ✓)。slippage 1.4p (帯 1.4〜6.1p)。entry は 10-22〜23 の −200 pip 下落の途中 (10-23 安値 156.18 は entry 後)、10-28 には 158.23 まで全戻し — BE 刈り後の上昇で TP 66.6p には届かず
- 10-22 の「−127 pip 下落で候補 0 (未検証 20)」は翌 10-23 04:02Z の fill で解消 (10-22 は H1 条件未成立、10-23 の 156.9 台で成立)
- ⚪ DD ledger: 本 fill は `SL_HIT` ラベルのため **計上された** (`dd_pips` 1334.7 → 1334.5、`eq_current_jpy` +¥2 = ¥10/pip 換算)。非計上 14 例 / 155.0 pip は不変 = 「SL_HIT のみ計上」規則の 15 例目
- 🔑 **D11 `live_count_decision` 30/30 (10-23 到達)**: registry `integrated-decision-packet-d11-user-decision` の実効窓は「2026-11-10 と N≥30 到達日の前日の早い方」= 10-22 で閉鎖 ⇒ 窓終了条件 (N≥30) で**既定 (REG 字義) を KB に明記して resolved** が手順 (本 run は記録のみ、autopilot / user)。`promotion: pending` 表示は不変。cloud daily report の「N=3 (10-29) / N=6 (10-24)」は rolling 30d の live 本数で累計とは別母集団、weekly audit 10-25 の Kelly −13.4% も同 rolling 基準
- **累計**: demo **N 30 / 16W / WR 53.3% / +159.7 / EV +5.32** (`by_type` trades 30 / pnl 159.7 = `promo_n` / `promo_ev`、wf_h1 +5.78 / wf_h2 +4.87、Wilson 36.1 / BF 26.7)、broker **+¥1,395 = +139.5p / 30 = +4.65p/trade** (30/30 突合、10-20 12:00Z の +¥1,388 から +¥7)。risk `strategy_kelly` half_kelly 0.0911 (n 15) → **0.2147 (n 12、edge 0.6036 — 窓が 09-29 に進み 9 月 fill が抜けた結果、サイズ根拠にしない)**、DSR 0.2847 → 0.4908 (n 12、Sharpe 0.339 < threshold 0.3461、`is_significant` false)。exit 種別 (未決 18、`carry-dip-exit-type-inventory` 10-31): TP 1 / storm 下 BE 5 / trail 確保 3 / writer 未起動 SL 2 / **BE (storm なし) 1** / その他 SL_HIT 18 (全数分類は未実施)
- 詳細 [[2026-10-29]] 発見 1

## ⚪🔴 2026-11-02 更新 (wiki-daily 12:33Z — 座礁救出 9 例目、autopilot 11-03 が移植): **LIVE fill 0 (N 30 / +159.7 / EV +5.32 不変) — ただし live-eligible シグナル 2 本を失った (10-29 21:04Z `MARKET_HALTED` / 10-30 08:03Z `max_open` が shadow 建玉を数えて shadow 化)**
- (a) 10-29 21:04:14Z sent 1000u (SL 157.540 / TP 158.321) → broker 同 ms `ORDER_CANCEL` `MARKET_HALTED` (#1346991/92)、リトライ 0。demo 行 20255 は shadow 化。平日 rollover halt の 2 例目 (10-15 21:03Z に続く、O-2026-10-30-1 cloud 記録、3 例目で lessons 候補)
- (b) 10-30 08:02:59Z `[SHADOW_BYPASS] max_open` — グローバル上限 `max_open_trades`=8 が shadow 建玉込みで数えられ、open live 0 なのに shadow 化 (O-2026-11-02-1 cloud 記録、Live vs Shadow 分離違反の R3 構造バグ、registry `max-open-live-cap-counts-shadow-r3` 11-04)。本戦略は `_COUNT_GATE_BYPASS_LIVE_EXCEPTIONS` 非所属のため影響を受ける (kalman 3 variant は所属)。単一エンジン期 (10-05〜) の live-eligible 12 本中 1 本 = 8%
- shadow 化 2 行の outcome は読まない (S0 規約)。risk 30d `strategy_kelly` half 0.2044 (n 11、edge 0.6532) / DSR 0.5807 (n 11、not sig) は窓ロール由来
- 詳細 [[2026-11-02]] 発見 1 末尾 / [[daily-observations-2026-11]]

## ⚪ 2026-11-04 更新 (wiki-daily 02:03Z、11-02T12:33Z〜11-04T02:03Z): **LIVE fill 0 (N 30 / +159.7 / EV +5.32 / broker +¥1,395 不変)、candidate 0**
- 🔧 **`max_open` が shadow 建玉を数える R3 (O-2026-11-02-1) は PR #363 で修理・deploy 済 (11-03 05:33Z、live 上限 = `is_shadow` 偽の建玉数、CF pin 7 本)**。deploy 以降 `[SHADOW_BYPASS] max_open` の audit 行 0 — ただし本戦略の live-eligible 候補も 0 のため検証未達 (registry `max-open-live-cap-counts-shadow-r3` 11-10 継続)
- 🟢 `storm_guard.enforce` true (11-03 05:33Z 執行)。本戦略の次の live trail 建玉が `storm-guard-enforce-first-storm-readout` (11-15) の material (置換 1 回型 #1346967 と storm 型の両方が標本になる)
- USD_JPY 11-03 157.83 → 158.52 (NY) → 11-04 01:00〜02:00Z **157.70 (−82 pip)** でも H1 dip 条件は未成立 (audit に本戦略の行 0、10-30 08:02Z 以降)。10-22〜23 の −200 pip 下落で翌日 04:02Z に成立した型と同じく「急落当日は候補 0」= ATR / 距離 filter の設計通りの待機と読む (記録のみ、[[2026-11-04]] 未決 26)。急落は `vix_carry_unwind` shadow ×3 が拾った
- risk 30d `strategy_kelly` half 0.2044 (n 11) / DSR 0.5807 不変 (窓ロール 出 0 / 入 0)
- 詳細 [[2026-11-04]] 発見 1 / 発見 2

## 🔑🟢 2026-11-05 更新 (wiki-daily 02:02Z、11-04T02:03Z〜11-05T02:02Z): **LIVE fill 1 / 決済 1 — #1347030 +¥106 / demo +10.2 `SL_HIT` ⇒ N 31 / +169.9 / EV +5.48 / WR 54.8% / broker +¥1,501 (31/31 突合)。`storm_guard.enforce` true 下の初 live trail = `REPLACEMENT` 5 / deadband skip 65 / 喪失 0**
- **建玉**: 11-04 02:39:44Z BUY 1,000u @157.582 (signal 157.586、slippage −0.2p、spread 0.8p、mode `daytrade_1h`、conf 65 / score 4.332、hmm trending 0.83、`mtf_gate_action` kept)。ON_FILL **SL 157.405 (−17.7p、`sl_p=17.9` vs `decl_sl_p=150.0` = SL 契約乖離 31/31) / TP 158.266 (`[BROKER_TP] basis=qh mult=0.85 tp_p=68.2`)**。11-04 01:00〜02:00Z の −82p 急落 (157.70) の **翌 H1 で dip 条件成立** (RSI(14) 31.7 / close < 壁 159.5 / VWAP −1.1σ) = 10-22〜23 型と同型、[[2026-11-04]] 未決 26 閉鎖。fill は **PR #365 Render live 02:39:32Z の 12 秒後** (deploy 直後 LIVE 送信 2 例目)
- **trail**: SL `REPLACEMENT` ×5 — 02:52:39 157.592 (BE+1.0) → 02:55:49 157.656 → 02:56:10 157.666 → 02:56:12 157.678 → 02:57:50 157.689 (単調、同値 0) → 02:58:24Z `STOP_LOSS_ORDER` @157.688 **+¥106**、同秒に engine 側 `SL_HIT` close が `MARKET_ORDER_REJECT` (レース、無害、§8.3 推定量 2 例目: exit_price 157.686 = engine bid、broker 比 +0.2p)。MAFE fav 14.4p / adv 4.0p、hold 18m41s、pnl_r 0.57
- **guard 実測** (registry `storm-guard-enforce-first-storm-readout` 11-15 の material): evaluated **70** / sent **5** / failed 0 / `skipped.deadband` **65** / detected 全 0 / breaker 0、broker `REPLACEMENT` 5 = sent 5、**DB `sl` 157.689 == broker 最終 SL ⇒ 正当な tightening の喪失 0、rollback 条件不成立**。§8.7 で未検証だった Tier2 trail writer (favorable ≥ 1.5·ATR) が初実測、enforce が 65 送信を実際に止めた初例 ([[storm-guard-design-2026-09-22]] §7.5、[[daily-observations-2026-11]] O-2026-11-05-1)
- **`max_open` R3 (PR #363)**: deploy 後初の live-eligible 候補 1/1 が live 送信 (`[SHADOW_BYPASS] max_open` 0) = registry `max-open-live-cap-counts-shadow-r3` 11-10 の material (resolve は autopilot)
- **DD ledger**: +10.2 計上 (`dd_pips` 1344.5→1334.3、+¥102 = ¥10/pip 慣行) = 「SL_HIT は計上」18 例目。PR #365 writer 一本化の `OANDA_SL_TP` readout (11-20) は engine 側決済のため material 外
- **記述級**: 決済後 USD_JPY は 15:24Z 158.585 (+100p) まで上昇 = broker TP 158.266 は ~8 h 後に到達していた水準 (trail-out +10.6p vs TP +68.4p)。payoff-friction (roadmap v2.3) の記録のみ、outcome 判定・パラメータ変更には使わない。exit 種別棚卸し (未決 18、`carry-dip-exit-type-inventory`) に trail-SL 型 +1
- risk 30d `strategy_kelly` half 0.2044 → **0.1888 (n 11、edge 0.5307)** / DSR 0.6832 n.s. (窓ロール 10-06、サイズ根拠にしない)。live-eligible 3 本中 sent 1 / `agg_kelly` blocked 2
- 詳細 [[2026-11-05]] 発見 1 / 発見 2

## ⚪ 2026-11-06 更新 (wiki-daily 03:18Z、11-05T02:02Z〜11-06T03:18Z = 1.05 d): **LIVE fill 0 / 決済 0 (N 31 / +169.9 / EV +5.48 / WR 54.8% / broker +¥1,501 不変)、candidate 0**
- **執行 QA**: audit 84 行に `daytrade_1h` × USD_JPY の候補行 0 (live-eligible 0、`agg_kelly=-0.243<0` blocked 3 は他戦略)。USD_JPY は 11-05 13:09Z 158.45 → 11-06 00:00Z 157.484 の **−97p 下落**だが 11 h の段階的下落 (11-04 の 1 h −82p 型と速度が異なる) で dip 条件 (急落翌 H1 型) は出ていない — 記述のみ (RSI / VWAP 値は未取得)。open live 0 は 11-04 02:58Z から 2.0 d
- 🔑 **guard 状態消失 8 例目**: #1347030 の readout material (evaluated 70 / sent 5 / deadband 65) は **PR #367 deploy (11-05 ≈02:46Z、tools/tests のみ) で全 0** に戻った (`engine_import_pid` 59→60)。registry `storm-guard-enforce-first-storm-readout` は autopilot 11-05 が 02:06Z snapshot で **resolved (enforce 維持、喪失 0、10 日前倒し)** = 消失の約 40 分前に記録済 ✅。`max-open-live-cap-counts-shadow-r3` も 11-05 resolved (deploy 後 147 行で marker 0、本戦略 #20454 が live 化 = 修理の意図どおり)。以後の trail は deploy ごとに fresh state で 1:1 突合 ([[daily-observations-2026-11]] O-2026-11-06-1)
- risk 30d: n 17 / `strategy_kelly` half 0.1888 (n 11、edge 0.5307) / DSR 0.6832 n.s. — 窓ロール 10-07 で出入 0、11-05 と bit-identical。alpha scan 11-06 (01:59Z) は 31 / +5.48 / PF 1.92 で首位不変
- SVK 11 月 15 RT −¥1,180 (11-05 02:03Z / 11-06 00:01Z / 01:01Z / 02:01Z 各 −¥80、`daily_cap` 到達)、NAV ¥272,448.16 (−¥320.00、残差 0)、実 DD −24.13%
- 詳細 [[2026-11-06]] 発見 1 / 発見 2

## 🟢🔴 2026-11-11 更新 (wiki-daily 05:49Z、11-06T03:18Z〜11-11T05:49Z = 5.10 d、11-07〜10 run 欠落を一括): **LIVE fill 2 / 決済 2 — #1347071 +¥271 / demo +26.8 (trail-out)、#1347096 −¥148 / demo −15.1 (ON_FILL SL) ⇒ N 33 / +181.6 / EV +5.50 / WR 54.5% / broker +¥1,624 (33/33 突合)。enforce 下 live trail 2 例目 = `REPLACEMENT` 3 / guard 3/3 / 喪失 0**
- **fill #32 #1347071**: 11-06 06:03:04Z BUY 1,000u @157.767 (signal 157.763、slippage 0.7p、spread 0.8p、conf 65 / score 3.054、hmm ranging 0.53、`mtf_regime` range_tight / squeeze、VWAP −0.2σ / HVN 近接)。ON_FILL **SL 157.593 (−17.4p、`sl=atr_nosr clamp=none`) / TP 158.443** (= demo tp 158.563 × 0.85 ✓)。SL `REPLACEMENT` ×3 — 06:42:06 **157.778** (BE+1.1) → 06:45:03 **158.013** → 06:45:04 **158.038** (単調、刻み 18.5 / 23.5 / 2.5p = 全て dead-band 1.0p 以上) → 06:52:01Z `STOP_LOSS_ORDER` @158.038 **+¥271** (slippage 0)、同秒 engine close `MARKET_ORDER_REJECT` (レース、§8.3 推定量 3 例目)。demo +26.8 `SL_HIT` (WIN、pnl_r 1.51、MAFE fav 37.9 / adv 3.1、hold 48m57s)。fill は PR #368 / #369 merge (05:06 / 05:13Z) の約 50 分後 = `engine_import_pid` 63 の fresh guard state
- **fill #33 #1347096**: 11-09 07:01:06Z BUY 1,000u @158.114 (signal 158.108、slippage 0.6p、conf 65 / score 3.043、hmm ranging 0.81、`v2_regime` no_go、VWAP −0.3σ / LVN 内)。ON_FILL **SL 157.966 (−14.8p) / TP 158.788**。`REPLACEMENT` **0** (MAFE fav 5.6p < trail 起動閾値 = **writer 未起動 exit 3 例目**、#1254222 / #1346961 型) → 07:54:47Z `STOP_LOSS_ORDER` @157.966 (slippage 0) **−¥148** / demo −15.1 `SL_HIT` (LOSS、pnl_r −1.02、hold 53m41s)。11-09 Tokyo open 158.224 → 07:01Z 158.114 の浅い押し目で建ち、−15p で切られた後 11-11 には 158.86 まで上昇 (記述級、payoff-friction の記録のみ)
- **guard 実測** (O-2026-11-11-2、[[storm-guard-design-2026-09-22]] §7.5 追補 2026-11-11): evaluated 3 / sent 3 / failed 0 / deadband 0 / detected 全 0、broker `REPLACEMENT` 3 = sent 3 (1:1)、DB `sl` 158.038 == broker 最終 SL ⇒ 喪失 0 (enforce 下 N=2)。totals は 11-11 05:49Z まで 4.96 d 残存 (再起動なし)
- **SL 契約乖離 33/33**。exit 種別棚卸し: **33 = broker TP 2 / ON_FILL SL 13 / BE 置換 8 / trail 置換 9 / halt 1** (#1347071 → trail、#1347096 → ON_FILL)
- **DD ledger**: 両方 engine 側 `SL_HIT` ⇒ 計上 (19・20 例目、`dd_pips` 1334.3 → 1322.6、+¥117 = ¥10/pip 慣行 vs broker +¥123)。`OANDA_SL_TP` readout (11-20) material 0 継続
- **執行 QA**: 本窓 live-eligible 候補 2/2 が live 送信 (`[SHADOW_BYPASS] max_open` 0、`agg_kelly` は −0.243〜−0.224 で本戦略は bypass)。乖離 0
- risk 30d (窓 10-12〜): `strategy_kelly` half **0.1241 (n 10、edge 0.2824)** / DSR 0.5264 n.s. (窓ロールで 11-05 の 0.1888 / n 11 から低下、サイズ根拠にしない)。alpha scan 11-11 (origin) 33 / +5.50 / PF 1.91 首位不変。`strategy_status` promoted / promo_n 33 / promo_ev 5.5
- SVK 11 月 24 RT −¥1,910、NAV ¥271,841.16 (−¥607.00 = +123 −730、残差 0)、実 DD −24.30%
- 詳細 [[2026-11-11]] 戦略 LIVE 節

## ⚪🔴 2026-11-12 更新 (wiki-daily 01:22Z、11-11T05:49Z〜11-12T01:22Z = 0.81 d): **LIVE fill 0 / 決済 0 (N 33 / +181.6 / EV +5.50 / WR 54.5% / broker +¥1,624 不変)、candidate 0 — guard 状態消失 9 例目**
- **執行 QA**: audit 66 行に `daytrade_1h` × USD_JPY の候補行 0。USD_JPY は 11-11 05:48Z 158.785 → 17:17Z 159.93 (+115p、London/NY) → 11-12 01:01Z 159.64 の上昇日で dip 条件不在 (記述のみ、parquet 5.9 d stale で RSI / VWAP 未取得)。open live 0 は 11-09 07:54:47Z から 2.73 d
- 🔴 **guard 状態消失 9 例目**: #1347071 の readout material (evaluated 3 / sent 3 / deadband 0、enforce 下 2 例目) が 01:22Z に **全 0 / `trades` {}**。同時に learner blacklist も消失 ⇒ 再起動 ≈11-11 09:58Z (`refreshed_at` 09:58:34Z、`engine_pid` 131→130、`engine_import_pid` 63 **不変**)。候補 push は PR #370 (06:30:39Z、tools/tests) のみで 3h28m 遅延 = 帰属未確定 (O-2026-11-12-1)。material は 11-11 に本カード / [[storm-guard-design-2026-09-22]] §7.5 追補に記録済 = **喪失 0**。喪失 0 の N は 2 のまま (本窓 live trail 0)
- risk 30d: n 13 / `strategy_kelly` half 0.1241 (n 10、edge 0.2824) / DSR 0.5264 n.s. — 窓ロール 10-12T23:54 で出入 0、11-11 と bit-identical。`strategy_status` promo_n 33 / promo_ev 5.5 不変
- SVK 11 月 26 RT −¥2,070 (11-12 00:02Z / 01:02Z 各 −¥80、`volume_usd` 520,000 = target 到達 → 以後 RT 停止見込み)、NAV ¥271,681.16 (−¥160.00、残差 0)、実 DD −24.35%
- 詳細 [[2026-11-12]] 戦略 LIVE 節 / guard 節

## ⚪🔴 2026-11-13 更新 (wiki-daily 15:14Z、11-12T01:22Z〜11-13T15:14Z = 1.58 d): **LIVE fill 0 / 決済 0 (N 33 / +181.6 / EV +5.50 / WR 54.5% / broker +¥1,624 不変)、candidate 0 — guard 状態消失 10・11 例目 (material 0)、risk 窓ロールで `strategy_kelly` が insufficient (n 9) に**

- candidate 0: `daytrade_1h` × USD_JPY の audit 行 0、mode `last_signal` WAIT @159.77 (15:14Z)。USD_JPY 159.582 (11-12 10:54Z) 〜 160.146 (11-13 06:15Z) の 56p レンジで dip 条件に届かず (記述のみ、parquet 7.5 d stale)。open live 0 は 11-09 07:54Z から **4.31 d**、最終 fill (#1347096) から 104.2 h = 平日のみの空白 🟡
- 🔴 **guard 状態消失 10・11 例目**: 本カードの readout material は 9 例目 (11-12) で既に 0 のため喪失 0。autopilot 11-13 (origin PR #374 / #375) が Render deploy 一覧で 10 例目 = PR #372 deploy (registry JSON、11-12 04:18Z) / 11 例目 = PR #374 deploy (06:15:02Z) に 1:1 帰属、9 例目は Render 側再起動 (ii)。`engine_import_pid` 63 → 39、`engine_pid` 130 不変 (pid 再利用 3 例目)。enforce true / config 不変。喪失 0 の N は **2 のまま** (本窓 live trail 0、N=3 で O-2026-11-05-1 予測 (a) を閉じる)
- risk 30d: `effective_date_from` 10-14T15:14:03 (n 13 → 11、出 2 / 入 0) で **`strategy_kelly[usdjpy_carry_dip_accumulator]` = insufficient (n 9)** (11-12: n 10 / half 0.1241 / edge 0.2824)、`strategy_dsr` n 9 / DSR 0.5202 / haircut 10.3 n.s. ⇒ 30d 窓の Kelly は窓ロールで出たり消えたりする = サイズ根拠にしない方針の再確認 (カード累計 N 33 / EV +5.50 が一次)。`strategy_status` promo_n 33 / promo_ev 5.5 不変
- 執行 QA: live-eligible は本戦略 0 (他戦略 1 = `doji_breakout` `agg_kelly` blocked)、乖離 0。SVK 11 月 26 RT −¥2,070 で停止確認 (本窓 0 RT)、NAV ¥271,681.16 (±¥0)、実 DD −24.35%
- 詳細 [[2026-11-13]] 戦略 LIVE 節 / guard 節 / [[daily-observations-2026-11]] O-2026-11-13-2

## ⚪🔴 2026-11-18 更新 (wiki-daily 11:54Z、11-13T15:14Z〜11-18T11:54Z = 4.86 d): **LIVE fill 0 / 決済 0 (N 33 / +181.6 / EV +5.50 / WR 54.5% / broker +¥1,624 不変)、candidate 0 — USD_JPY 94p 下落局面でも発火なし、guard 状態消失 12・13・14 例目 (material 0)、risk 窓ロールで `strategy_kelly` insufficient (n 6)**

- candidate 0: `daytrade_1h` × USD_JPY の audit 行 0 (本窓 129 行)、mode `last_signal` WAIT @159.37 (11:53:16Z)。USD_JPY (shadow `signal_price`) 11-13 16:46Z **159.931** (窓高値) → 11-17 10:04Z **158.991** (窓安値、−94p、火曜 Tokyo) → 11-18 09:16Z 159.245 → 11:53Z 159.37。11-12 / 11-13 の「レンジで dip 不在」と違い**本窓は下落局面**だが、dip-buy 条件 (RSI / VWAP 乖離 / H1 構造) の成立は parquet 12.4 d stale で算出不能 ⇒ 「見逃し」とは記録せず、O-2026-11-18-1 予測 (d) (parquet 復旧後に 11-17 10:04Z 前後の 1h 足で再計算) として `live-fill-threshold-recalibration` (12-03) に回付。open live 0 は 11-09 07:54Z から **9.17 d**、最終 fill (#1347096) から 9.2 d (市場開場 ≈7.2 d) 🔴
- 🔴 **guard 状態消失 12・13・14 例目**: 本カードの readout material は 9 例目 (11-12) で既に 0 のため喪失 0。autopilot 11-14 / 11-16 / 11-18 (origin PR #376 / #378 / #380) が Render deploy 一覧で 12 = PR #376 deploy (11-14 03:12:42Z、tools + registry) / 13 = PR #378 (11-16 02:48:34Z) / 14 = PR #380 (11-18 04:47:26Z、registry + tests) に 1:1 帰属。`engine_import_pid` 39 → 63 → 61 → **39** (import pid も再利用)、`engine_pid` 130 → 129。enforce true / config 不変。喪失 0 の N は **2 のまま** (本窓 live trail 0)。11 月 再起動 9 回中 8 回が PR deploy = 永続化 (未決 19) の需要側実測
- risk 30d: `effective_date_from` 10-19T11:53:08 (n 11 → 8、出 3 / 入 0) で **`strategy_kelly[usdjpy_carry_dip_accumulator]` = insufficient (n 9 → 6)**、`strategy_dsr` n 6 / DSR 0.6861 / haircut 53.2 n.s.。全体 Kelly は edge +0.2001 → +0.6393 / half 0.0833 → **0.197** と決済 0 で 3 倍化 = n 8 の幻 (origin weekly audit 11-15 も「N=8 < 50」で不採用) ⇒ 30d 窓の Kelly はサイズ根拠にしない方針の再確認 (カード累計 N 33 / EV +5.50 が一次)。`strategy_status` promo_n 33 / promo_ev 5.5 不変
- 執行 QA: live-eligible は本戦略 0 (他戦略 1 = `vsg_jpy_reversal` EUR_JPY `agg_kelly` blocked)、乖離 0。SVK 11 月 26 RT −¥2,070 で停止 2 run 連続 (本窓 0 RT)、NAV ¥271,681.16 (±¥0)、実 DD −24.35%
- 詳細 [[2026-11-18]] 戦略 LIVE 節 / guard 節 / [[daily-observations-2026-11]] O-2026-11-18-1

## 🟢🔴 2026-11-24 更新 (wiki-daily 09:54Z、11-18T11:54Z〜11-24T09:54Z = 5.92 d、11-19〜23 run 欠落を一括): **LIVE fill 2 / 決済 2 — #1347135 +¥235 / demo +23.5 (trail-out、`REPLACEMENT` 7)、#1347157 −¥182 / demo −18.2 (ON_FILL SL、`REPLACEMENT` 0) ⇒ N 35 / +186.9 / EV +5.34 / WR 54.3% / broker +¥1,677 (35/35 突合)。LIVE 途絶 9.3 d は 11-18 15:03:59Z に終了、guard 状態消失 15 例目 (PR #382 deploy、決済 5 分後) で 3 例目の trail readout は partial**

- **#1347135** (11-18 15:03:59Z、11-18 run の 3h10m 後): BUY 1,000u @159.222 (signal 159.225、slippage −0.5p 有利側)、ON_FILL SL 159.086 (−13.6p) / TP 159.858 (+63.6p)。SL `REPLACEMENT` ×7 = 11-18 19:00:20Z 159.229 (BE+0.7) → 11-19 02:52:28Z 159.390 → 02:52:40Z 159.403 → 02:54:25Z 159.420 → 02:55:41Z 159.433 → 02:56:01Z 159.443 → 02:57:01Z 159.457 (全て単調、刻み 1.0〜16.1p、重複 0)。03:10:21Z `STOP_LOSS_ORDER` @159.457 → **+¥235 / demo +23.5 `SL_HIT`** (engine 検知、OANDA close PUT 404 = broker trail SL 先行約定、autopilot 11-19 と一致)。hold 12h06m、MAFE fav 32.2 / adv 4.6、pnl_r +1.75。11-18 run が「94p 下落局面でも candidate 0」と書いた 3 時間後の発火 = 「下落局面で発火しない」仮説は弱まる (条件の再構成は parquet 18.3 d stale で不能、記録のみ)
- **#1347157** (11-24 01:03:13Z、火曜 Tokyo): BUY 1,000u @158.938 (signal 158.963、slippage −2.5p 有利側)、ON_FILL SL 158.756 (**−18.2p**、SL 契約実測レンジ 9.8〜28.5p 内) / TP 159.643 (+70.5p)。`REPLACEMENT` 0 (MAFE fav 4.4p、trail writer 未始動 = #1346961 / #1254222 / #1346985 型)、02:04:06Z `STOP_LOSS_ORDER` @158.756 → **−¥182 / demo −18.2 `SL_HIT`** (exit 一致、pnl_r −1.0)、hold 1h00m53s
- 🔑 **demo DB `tp` ≠ broker ON_FILL TP (2/2)**: #1347135 demo 159.97 (+75.0p) vs broker 159.858 (+63.6p) = +11.2p、#1347157 demo 159.763 (+82.5p) vs broker 159.643 (+70.5p) = +12.0p。[[project_carrydip_sl_contract_and_slhit_label_2026_08_05]] memo の「TP ≈65p 固定」は broker 値で成立、demo `tp` 列は as-placed ではない (消費者棚卸し対象、記録のみ)
- 🔴 **guard 状態消失 15 例目** (PR #382 deploy 11-19 03:15:42Z、autopilot 11-19 帰属): #1347135 決済の 5 分後。autopilot が 01:10Z に読んだ guard は `evaluated 1 / sent 1` (= 19:00Z の BE 1 本と 1:1) で、02:52〜02:57Z の 6 本は guard 側で誰も読まずに消えた ⇒ **enforce 下 live trail 3 例目は broker 7 / guard 1 の partial readout** (N=2 完全 + 1 partial)。#1347157 は評価 0 のため本 run の totals 全 0 は消失なしで説明がつく (11-19 03:15:42Z 以降 5.3 d 再起動なし、`engine_pid` 130 不変)。詳細 [[storm-guard-design-2026-09-22]] 追補 2026-11-24
- risk 30d: `effective_date_from` 10-25T09:53:12 (n 8 → 7、出 3 / 入 2) で **`strategy_kelly[usdjpy_carry_dip_accumulator]` = insufficient (n 6 → 5)**、`strategy_dsr` n 5 / DSR 0.527 / haircut 13.4 n.s.。全体 Kelly half 0.197 → **0.0802** (11-18 の n 8 幻が決済 2 本で収縮 = 予測どおり、依然サイズ根拠にしない; カード累計 N 35 / EV +5.34 が一次)。origin weekly audit 11-22 は Matrix N 1 (+23.5) vs risk N 6 の乖離を併記し「データ不足」
- 🔑 台帳: `eq_current_jpy` ¥323,293.23 → ¥323,346.23 (**+¥53.00 = broker +235 −182**、残差 0)。#1347157 −¥182 は PR #382 (writer が実約定 units を読む) 後の初計上 = 18.2p × ¥10 × 1,000u で一致 (lossy 解消 1 例目、`dd-ledger-broker-close-first-booking-readout` の材料; 同 readout は 11-20 期日超過で autopilot 沈黙中)
- 執行 QA: live-eligible は本戦略 2 (sent 2 / filled 2、乖離 0)、他戦略 7 = `agg_kelly` −0.215 blocked。SVK 11 月 26 RT −¥2,070 で停止 3 run 連続、NAV ¥271,770.41 (+¥89.25 = +53 + financing 36.25)、実 DD −24.32%。11 月 戦略 +¥282
- 詳細 [[2026-11-24]] 戦略 LIVE 節 / guard 節 / [[daily-observations-2026-11]] O-2026-11-24-1

## ⚪🔴 2026-11-24 22:51Z 再実行 (wiki-daily、09:54Z〜22:51Z = 12.95 h): **LIVE fill 0 / 決済 0 (N 35 / +186.9 / EV +5.34 / WR 54.3% / broker +¥1,677 不変)、candidate 0 — guard 状態消失 16・17 例目 (material 0)、`strategy_kelly` insufficient n 5 不変**

- broker 完全静止: `lastTransactionID` 1347162 不変 (tx 0)、NAV ¥271,770.4111 ±¥0、open 0。#1347157 決済 (02:04Z) 以後 `daytrade_1h` × USD_JPY の audit 候補行 **0** — USD_JPY は 09:58Z 159.542 (窓高値) → 14:01Z 159.082 (窓安値、−46p) → 20:54Z 159.246 で signal 158.963 より上を推移 = dip 条件の再成立なし (記述級、parquet 18.8 d stale で条件再構成は不可)
- 🔴 guard 状態消失 **16・17 例目**: 09:54Z 更新で書いた「5.3 d 再起動なし」は 10:22Z に終了 — PR #384 deploy 失敗 (sentry-sdk 3.0.0) による前ビルド再起動 + PR #385 修理 deploy 10:41:23Z (`engine_pid` 130 → 105 → 133 / import 39 → 42)。本戦略の live trail は本窓 0 のため material 0 (15 例目の partial とは異なる)。累計 17 例。詳細 [[storm-guard-design-2026-09-22]] 追補 2026-11-24 22:51Z
- risk 30d: `effective_date_from` 10-25T22:51:10 (n 7、出 0 / 入 0)、`strategy_kelly` insufficient (n 5) / `strategy_dsr` n 5 / DSR 0.527 / 全体 half 0.0802 — **全て bit-identical**。台帳 `eq_current_jpy` ¥323,346.23 不変 (origin PR #384 の dd-ledger readout も同じ −¥182 一致を記録、`OANDA_SL_TP` 0 件で registry 期日 12-04 へ)
- 執行 QA: live-eligible 1 = 他戦略 blocked 1 (`donchian_momentum_breakout` NZD_USD、`agg_kelly` −0.223)、本戦略 0。SVK 0 RT (停止 4 run 連続)。11 月 戦略 +¥282 不変
- 詳細 [[2026-11-24]] 22:51Z 再実行 節 / [[daily-observations-2026-11]] O-2026-11-24-2


## ⚪🔴 2026-11-26 更新 (wiki-daily 04:43Z、11-24T22:51Z〜11-26T04:43Z = 1.24 d、11-25 run 欠落): **LIVE fill 0 / 決済 0 (N 35 / +186.9 / EV +5.34 / WR 54.3% / wf_h1 +4.66 / wf_h2 +5.98 / broker +¥1,677 不変)、candidate 0 — guard 状態消失 18 例目 (PR #387 deploy、material 0)**

- #1347157 (11-24 01:03Z fill → 02:04Z ON_FILL SL −¥182) 以後 **51.7 h** broker 完全静止 (tx 0、NAV ¥271,770.4111 ±¥0、`lastTransactionID` 1347162 不変)。realized / risk / 台帳 / broker の 4 系統が **2 run 連続 bit-identical**
- candidate 行 (`daytrade_1h` × USD_JPY) 本窓 **0**。USD_JPY (shadow `signal_price`) 159.24 (11-25 03:33Z) → 159.392 (06:07Z) → **158.845** (17:18Z、−55p) → 159.21 (11-26 00:00Z) = 17:18Z 前後で #1347157 の signal 158.963 を**下抜けた**が H1 dip 条件 (RSI dip cross) の再成立なし (記述級、parquet 20.1 d stale で条件再構成は不可)。shadow 側の USD_JPY は本窓 22 本 −74.7 (MR BUY / momentum SELL の両方が逆行 = 往復ボラ局面)
- 🔴 guard 状態消失 **18 例目**: PR #387 (runtime 依存 15 行の上限 pin、autopilot、rule:R3) を open live 0 の窓で merge → Render live 11-25 **02:41:57Z** (`engine_pid` 133 → 134 / import 42 → 65、`refreshed_at` live の 6 秒前)。本戦略の live trail は本窓 0 のため **material 0 (16・17・18 と 3 連続)**。累計 18 例、11 月 再起動 13 回中 12 回が PR deploy。詳細 [[storm-guard-design-2026-09-22]] 追補 2026-11-26
- risk 30d: `effective_date_from` 10-27T04:43:42 (n 7、出 0 / 入 0)、`strategy_kelly` insufficient (n 5) / `strategy_dsr` n 5 DSR 0.527 / 全体 Kelly +0.1672 half 0.0802 — **全て bit-identical**。台帳 `eq_current_jpy` ¥323,346.23 不変 (`OANDA_SL_TP` 0 件、registry `dd-ledger-broker-close-first-booking-readout` 12-04 待ち)。registry `carry-dip-v3-revival-watch` 期日 **11-30**
- 執行 QA: live-eligible 3 = 他戦略 blocked 3 (`doji_breakout` GBP_USD / `xs_momentum_rsi` USD_JPY / `donchian_momentum_breakout` NZD_USD、全て `agg_kelly` −0.223 = 22:51Z から不変)、本戦略 0。SVK 0 RT (停止 5 run 連続、`target_reached`)。11 月 戦略 +¥282 不変。⚠️ cloud pre_tokyo 23:57Z は本戦略を「Cutoff 後 N=2 / EV +2.65」と記述 — 本カード / `demo/stats` の 2026-04-08 cutoff (N 35) と定義が異なる (cloud 側 cutoff 未特定、記録のみ = [[2026-11-26]] 未決 45)
- 詳細 [[2026-11-26]] / [[daily-observations-2026-11]] O-2026-11-26-1

## ⚪🔴 2026-11-26 12:33Z 再実行 (wiki-daily、04:43Z〜12:33Z = 7.8 h、本日 2 run 目): **LIVE fill 0 / 決済 0 (N 35 / +186.9 / EV +5.34 / WR 54.3% / broker +¥1,677 不変)、candidate 0 — guard 状態消失 19 例目 (PR #389 docs-only deploy、material 0 ×4)**

- #1347157 (11-24 01:03Z fill → 02:04Z SL) 以後 **58.5 h (12:33Z) / 63.2 h (16:13Z)** broker 完全静止 (tx 0、NAV ¥271,770.4111 ±¥0、`lastTransactionID` 1347162 不変)。realized / risk / 台帳 / broker の 4 系統が **3 run 連続 bit-identical**
- candidate 行 (`daytrade_1h` × USD_JPY) 本窓 **0**。USD_JPY (shadow `signal_price`、04:58Z → 16:08Z) 159.165 → 159.116 (06:19Z) → 159.30 (16:08Z) = レンジ **18p** (前窓 55p の往復から収縮)、#1347157 signal 158.963 への再接近なし、H1 dip 条件未成立 (記述級、parquet 20.4 d stale)。shadow 側 USD_JPY は本窓 12 本 +2.7 (前 2 窓の −75.9 / −74.7 から損失源を脱落)
- 🔴 guard 状態消失 **19 例目**: PR #389 (daily market review 廃止提案 → 既定 (b) 縮退継続の記録、registry + docs のみ、autopilot、rule:R3) を open live 0 の窓で merge 04:56:31Z → Render live **04:58:16Z** (`engine_pid` 134 → 98 / `engine_import_pid` 65 → **42 = 11-24 の値の再利用**、`refreshed_at` live の 8 秒前)。本戦略の live trail は本窓 0 のため **material 0 (16〜19 で 4 連続)**。docs-only PR でも deploy が走る (`ignoredPaths` 外の registry JSON / `.claude/commands/*`) = 永続化なしでは「PR の種類を問わず」消える。詳細 [[storm-guard-design-2026-09-22]] 追補 7.9
- risk 30d: `effective_date_from` 10-27T12:49:01 (n 7、出 0 / 入 0)、`strategy_kelly` insufficient (n 5) / `strategy_dsr` n 5 DSR 0.527 / 全体 Kelly +0.1672 half 0.0802 — **全て bit-identical (3 run 連続)**。`agg_kelly` −0.223 は 3 窓不変 (O-2026-11-26-1 予測 (c) 1 run 目 ✅ = 30d 窓ロール入力説)。registry `carry-dip-v3-revival-watch` 期日 **11-30** (次 run で確認)
- 執行 QA: 12:33Z 時点 live-eligible 0 / sent 0、本戦略 0。14:17Z に他戦略 (`ema200_trend_reversal` USD_JPY BUY) が blocked `agg_kelly` −0.223 (双子 +8.3、次 run 本窓)。SVK 0 RT (停止 6 run 連続、skip 理由 `target_reached` → `outside_window(h=16)`)。11 月 戦略 +¥282 不変。cloud post_tokyo 06:43Z / post_london 16:40Z は本戦略に言及なし (未決 45 の cutoff 定義は未特定のまま)
- 詳細 [[2026-11-26]] 12:33Z 再実行 節 / [[daily-observations-2026-11]] O-2026-11-26-2

## ⚪ 2026-11-30 wiki-daily 12:00Z (11-26 12:33Z から 3.98 d、11-27〜29 run 欠落、月曜・月末): **LIVE fill 0 / 決済 0 (N 35 / +186.9 / EV +5.34 / WR 54.3% / broker +¥1,677 不変)、candidate 0 — LIVE 途絶 6.46 d 🔴、risk 窓ロールで n 7 → 5 (本戦略の 5 fill のみ残存)、guard 状態消失 20 例目 (PR #391 code deploy、material 0 ×5)**

- #1347157 (11-24 01:03Z fill → 02:04Z SL) 以後 **155 h = 6.46 d** broker 完全静止 (tx 0、NAV ¥271,770.4111 ±¥0、`lastTransactionID` 1347162 不変)。realized / 台帳 / broker の 3 系統が **4 run 連続 bit-identical**。≈105 市場時間 (`live_fill_stagnation` 閾値 120 h は 12-01 03Z 以降に超過見込み)
- candidate 行 (`daytrade_1h` × USD_JPY) 本窓 **0**。USD_JPY (shadow `signal_price`) 11-26 16:08Z 159.30 → 11-27 窓高値 **159.73** → 11-30 12:00Z 159.65 = **+53p の上昇局面** (dip 条件未成立 = 記述級、parquet 24.4 d stale)、#1347157 signal 158.963 への再接近なし。shadow 側 USD_JPY は本窓 35 本 +17.8 (W18)
- 🔑 risk 30d: `effective_date_from` 10-27T12:49:01 → **10-31T12:00:29**、出 2 (`kalman_d7_po_dn_flip` #1346976 / #1346985 の 10-29 fill が 11-28 に窓抜け) / 入 0 → **n 5 = 本戦略の 11-04 / 06 / 09 / 18 / 24 の 5 fill のみ** (`by_instrument` USD_JPY のみ、correlation `strategy_names` 本戦略のみ)。全体 Kelly edge +0.3267 / half **0.1349** (0.0802 から)、gross +27.2 / friction 12.5、DSR **0.527** (= `strategy_dsr` n 5 と一致、not significant)、MC median DD 24.72 / worst99 52.5、`strategy_kelly` insufficient (n 5) 不変、`dd_pips` 1317.3 不変 — **全て決済 0 の窓ロール artefact、サイズ根拠にしない** (origin 週次監査 11-29: cutoff 後 N=2 +5.3p、Kelly 適用停止、0.2x 継続)。`agg_kelly` −0.223 は本窓 blocked 4 行 (全てロール前) で不変、ロール後の live-eligible 0 のため O-2026-11-26-2 予測 (c) は**未観測** (次の blocked 行で判定)
- 🔴 guard 状態消失 **20 例目**: PR #391 (`kb_rescue_fold` 修正 + tests、code 型、autopilot 11-27) を open live 0 の窓で merge 05:37:33Z → Render live **11-27 05:39:08Z** (`engine_pid` 98 → 99 / import 42 → 64、`refreshed_at` live の 6 秒前)。本戦略の live trail は本窓 0 のため **material 0 (16〜20 で 5 連続)**。PR #392 (KB docs のみ) は deploy なし。詳細 [[storm-guard-design-2026-09-22]] 追補 7.10
- 執行 QA: live-eligible 4 / blocked 4 (他戦略、`agg_kelly` −0.223) / sent 0、本戦略 0。SVK 0 RT (停止 7 run 連続、`outside_window(h=11)`)。11 月確定: 戦略 +¥282 / financing +¥36.25 / SVK −¥2,070。registry **`carry-dip-v3-revival-watch` 期日 11-30 到来・origin で active のまま** (autopilot 沈黙 3.3 d、記録のみ)、candidate 0 は `live-fill-threshold-recalibration` (12-03) frame へ回付。cloud 11-28 pre_tokyo「Cutoff 後 N=2 +5.3p」= #1347135 + #1347157 のみ (未決 45: cutoff は 11-18 以降相当の別条件、定義未特定)
- 詳細 [[2026-11-30]] / [[daily-observations-2026-11]] O-2026-11-30-1

## 🟢🔴 2026-12-02 wiki-daily 01:58Z (11-30 12:00Z から 1.58 d、12-01 run 欠落、水曜): **LIVE fill 1 / 決済 1 — #1347164 (11-30 20:02:41Z BUY 1,000u @159.512 → 12-01 00:17:43Z broker SL @159.532 +¥20 / +2.0p trail-out、REPLACEMENT 2)、N 35 → 36 / +186.9 → +188.9 / EV +5.25 / WR 55.6% (broker +¥1,677 → +¥1,697)、途絶 6.79 d 終了 — guard 状態消失 21 例目 (PR #393 deploy 12-01 03:55:50Z) で本 fill の enforce 下 trail readout (4 例目) が全損**

- 発火: demo `dfb420e8-e94`、`daytrade_1h` USD_JPY、signal 159.505 / entry 159.512 (slippage 0.7p、spread 0.8)、conf 65 / score 3.03、HMM ranging 0.70、`[SLTP_CONSTRUCT] sl=atr_nosr decl_sl_p=150.0 sl_p=12.6 decl_tp_p=80.0 tp_p=79.3`。11-30 20:00Z の shadow signal 159.494 = 窓安値 (dip 条件成立点)。audit 21053 sent / 21054 filled (`entry_type` `daytrade_1h`)。到着間隔 #1347157 → #1347164 = **163 h wall / ≈113 市場時間** (`live_fill_stagnation` 120 h 未達、前 run 予測「12-01 03Z 超過」は fill 先行で不成立) → registry `live-fill-threshold-recalibration` (12-03) の材料
- ブラケット: broker ON_FILL **SL 159.386 (12.6p) = DB `sl_initial` ✓ / TP 160.185 (67.3p) ≠ DB `tp` 160.305 (79.3p)** = 既知 family「TP ~65p 固定 / SL のみボラ連動、宣言 150p 不出現」の **12 本目** (新主張なし)。trail: `REPLACEMENT` 21:28:41Z → 159.520 / 23:00:02Z → 159.532 (単調、DB `sl` == broker 最終 SL)。MAFE fav 14.0 / adv 1.2、hold 4h15m。決済 00:17:43.634Z `STOP_LOSS_ORDER` @159.532 **+¥20.00** (halfSpreadCost ¥4) = demo +2.0 / R 0.16 / `SL_HIT` (pnl>0 のラベル欠陥 family) / WIN。DAILY_FINANCING 22:00Z +¥8.9908。決済後 USD_JPY は 160.888 (12-01 21:01Z) まで +136p (記述級、gate に使わない)
- 🔑 決済 race: broker SL 約定の **0.24 s 後** に engine が `TRADE_CLOSE` (1347164 ALL、FOK) を送り `MARKET_ORDER_REJECT` / `TRADE_DOESNT_EXIST` (tx 1347174)。demo `close_reason` は `SL_HIT` のまま (`OANDA_SL_TP` ではない) ⇒ registry `dd-ledger-broker-close-first-booking-readout` (12-04) の前提ラベルはこの経路では出ない (記録のみ、autopilot 回付)。台帳 `eq_current_jpy` ¥323,346.23 → **¥323,366.23 (+¥20、同 tick、価格のみ確認)**
- 🔴 guard: PR #393 (autopilot 12-01、registry 7 entry 一括消化、ignoredPaths 外) を open live 0 の窓で merge 03:53:59Z → Render live **03:55:50Z** (pid 99 → 98 / import 64 → 42 = 再利用 2 例目)、totals 全 0。本 fill は決済済 (3h38m 前) のため autopilot は「material 0 継続」と記録したが、**trail 2 回の guard 計数 (evaluated / sent / deadband) は未読のまま消失 = enforce 下 live trail 4 例目の readout 全損** (1 例目 70/5/65、2 例目 3/3、3 例目 partial)。金銭 0 は broker tx で検証 (単調、SL fill 1:1)。詳細 [[storm-guard-design-2026-09-22]] 追補 7.11
- risk 30d: `effective_date_from` 10-31T12:00:29 → **11-02T01:58:06**、n 5 → **6 (入 1 = 本 fill)**、gross +29.2 / friction 14.8 (2.47/trade)、Kelly edge +0.2923 / half **0.1557** (0.1349 →)、DSR **0.5501** (not significant、z 0.126)、MC median DD 22.66 / worst99 47.82、`strategy_kelly` insufficient (n 6)、`dd_pips` 1317.3 → 1315.3 — **n=6 artefact、サイズ根拠にしない**。🔑 `agg_kelly` −0.223 は本 fill 決済後の blocked 7 行 (12-01 10:31〜17:46Z) でも不変 = O-2026-11-26-2 予測 (c) 窓ロール入力説 **反証**、値変化 6/6 が過去の live 決済直後に初出 → (c') live 決済更新の累積簿 (+2.0p は桁落ち)
- registry: `carry-dip-v3-revival-watch` は autopilot 12-01 (PR #393) が readout 済 — N 36 / demo EV +5.25 / broker STRONG、両基準 **R2 不成立**、テールキャップ ≤ −150p 0 件 (08-26〜12-01 の 27 件、最小 −24.8p)、deadline → **12-31** (月次 backstop)。D5 既定 (d) 現行 live 継続 (D1〜D12 user 無回答で既定確定)。cloud pre_tokyo 12-02「前日 1 件 +2.0p」✓ / 「Cutoff 後 N=2 / EV −8.10」= #1347157 + #1347164 (cutoff 窓が 11-28 の #1347135 + #1347157 からスライド = rolling 2 本相当、定義未特定 [[2026-11-30]] 未決 45)
- 執行 QA: live-eligible 8 = 本戦略 sent 1 + 他戦略 blocked 7 (`agg_kelly` −0.223)、乖離 0。SVK 12 月 5 RT −¥400 再開 (停止 7 run の後)。12 月累計 戦略 **+¥20** / financing +¥8.99 / SVK −¥400。11 月確定 +¥282 不変
- 詳細 [[2026-12-02]] / [[daily-observations-2026-12]] O-2026-12-02-1

## ⚪🔴 2026-12-04 wiki-daily 04:19Z (12-02 01:58Z から 2.10 d、12-03 run 欠落、金曜): **LIVE fill 0 / 決済 0 (N 36 / +188.9 / EV +5.25 / WR 55.6% / broker +¥1,697 不変)、candidate 0 — USD_JPY −115p dip 日 (12-03) に `daytrade_1h` 候補行なし (🆕 未決 52)、risk 窓ロールで n 6 → 5 (出 #1347030 +10.2)、guard 状態消失 22・23 例目 (material 0 ×2)、`live_fill_stagnation` 閾値は autopilot 12-03 が 120 h 据え置きで readout**

- 執行 QA: audit 1500 窓 (10-30〜) に本戦略 / `daytrade_1h` 行の追加 0、最終 fill #1347164 (11-30 20:02:41Z) から 3.35 d = 市場オープン換算 **80.9 h** (freshness `ok`、閾値 120 h)。12-03 は USD_JPY 161.417 (12-02 12:16Z) → **160.271 (12-03 12:48Z) = −115p** の dip → 160.771 (17:46Z) に反発したが候補行なし (dip 条件の実装詳細は outcome と結合しない、記述級)。双子 `xs_momentum_rsi` USD_JPY blocked 4 行 (`agg_kelly` −0.223) は本戦略と無関係
- registry: `live-fill-threshold-recalibration` **resolved 12-03** (PR #397) — 較正後 09-03〜 gaps 45 / median 18.0 h / p90 79.8 h / max 176.9 h、>120 h の 2 回は両方とも枯渇 (欠陥 0)、現行構成 10-30〜 fills 6 / median 82.0 h / max 176.0 h ⇒ 誤発火 0 で据え置き、n=5 では再フィットせず、deadline → 2027-01-21。前 run 回付の「163 h / ≈113 市場時間」は readout に取り込まれた。`carry-dip-v3-revival-watch` 12-31 月次 backstop 不変 (R2 不成立のまま)
- risk 30d: `effective_date_from` 11-02T01:58:06 → **11-04T04:19:28**、**出 1 = #1347030 (11-04 02:39:44Z fill、+10.2)** / 入 0 → n **5** (全て本戦略: 11-06 / 11-09 / 11-18 / 11-24 / 11-30 fill)、gross +29.2 → **+19.0** / friction 13.0 (2.6/trade)、Kelly edge +0.2282 / half **0.109** / WR 0.6、DSR **0.4668** (z −0.083、sharpe 0.1811 vs 閾 0.2231)、MC median DD 29.68 / worst99 65.08 / ruin 0.0、`strategy_kelly` insufficient (n 5) — **窓ロール artefact 2 run 連続、サイズ根拠にしない**。🔑 `agg_kelly` −0.223 は本窓 blocked 4 行 (12-02 12:16〜12-03 12:48Z) で不変 = (c') live 決済更新説の 1 run 目 消極的通過 (live 決済 0)、窓ロールは最終 blocked 行より後で単独分岐は未検証
- guard: 22 例目 (PR #395 deploy 12-02 02:48:42Z、code 型) / 23 例目 (PR #397 deploy 12-03 07:11:54Z、registry-only 型)、いずれも open live 0 で merge、本戦略の未読 readout は 21 例目で既に全損のため material 0 ×2。pid 98 → 97 → 99 / import 42 → 62 → 64 (再利用 3 例目)。詳細 [[storm-guard-design-2026-09-22]] 追補 7.12
- 台帳 `eq_current_jpy` ¥323,366.23 不変、NAV −¥560 は SVK 7 RT のみ (12 月累計 戦略 +¥20 / financing +¥8.99 / SVK −¥960)。cloud 12-03 4 report「約定 0」✓、12-04 pre_tokyo「Cutoff 後 N=2 / −16.2」= #1347157 + #1347164 不変 (未決 45)
- 詳細 [[2026-12-04]] / [[daily-observations-2026-12]] O-2026-12-04-1

## ⚪ 2026-12-04 wiki-daily 11:50Z 再実行 (04:19Z から 7.52 h、本日 2 run 目、金曜): **LIVE fill 0 / 決済 0 (N 36 / +188.9 / EV +5.25 / WR 55.6% / broker +¥1,697 不変)、candidate 0 — tx 0 / NAV ±¥0、risk 30d 窓は 0 出 / 0 入で n 5 の全数値 bit-identical (artefact 3 run 連続)、guard 状態消失 24 例目 (PR #399 deploy 05:22:37Z、material 0 ×3)**

- 本窓 USD_JPY は shadow `signal_price` で 160.733 (05:31Z) → 160.92 (07:32Z) = +19p の小幅高、dip 条件なし = 候補 0 は設計通り (記述級)。`daytrade_1h` 行 0、audit 1500 窓の is_live 12 行 (sent 6 / filled 6) は 11-04〜11-30 の本戦略のみ。最終 fill #1347164 から **3.66 d / 市場 87.8 h** (閾値 120 h、ok)。未決 52 (12-03 −115p dip × 候補 0) は変化なし、`carry-dip-v3-revival-watch` 12-31 のまま
- risk 30d: `effective_date_from` 11-04T04:19:28 → **11-04T11:50:31**、出 0 / 入 0 → n 5 / gross +19.0 / friction 13.0 / Kelly half 0.109 / DSR 0.4668 / MC worst99 65.08 / `strategy_kelly` insufficient = 04:19Z と同値。`agg_kelly` は本窓 live-eligible 0 (blocked 0) で読み取り行なし
- guard: 24 例目 (PR #399 deploy 05:22:37Z、registry+docs 型、pid 99 → 97 / import 64 → 42 = 再利用 4 例目 本 run 計数)、本戦略の未読 readout は 21 例目で全損済 = material 0。詳細 [[storm-guard-design-2026-09-22]] 追補 7.13
- autopilot 12-04 (PR #399) が `dd-ledger-broker-close-first-booking-readout` を resolve: 11-04 以降の live 6 行 (#1347030 / 71 / 96 / 135 / 157 / 164 = 全て本戦略) は `close_reason` 全て `SL_HIT`、`OANDA_SL_TP` 0 件、engine 経路 6/6 で台帳 +¥20 一致 → estimand 再定義 (CF pin 9+8 ケース) = 未決 50 closed。台帳 ¥323,366.23 不変
- 詳細 [[2026-12-04]] 11:50Z 節 / [[daily-observations-2026-12]] O-2026-12-04-2

## ⚪ 2026-12-07 wiki-daily 14:42Z (12-04 11:50Z から 3.12 d、12-05 / 12-06 run 欠落、月曜): **LIVE fill 0 / 決済 0 (N 36 / +188.9 / EV +5.25 / WR 55.6% / broker +¥1,697 不変)、candidate 0 × USD_JPY −79p (161.051 → 160.261、dip 日に候補なし 2 例目)、risk 30d 窓ロール n 5 → 4 (出 #1347071 11-06 +26.8) で Kelly 符号反転 = artefact、🔑 `agg_kelly` −0.223 はロール前後で不変、LIVE 途絶 116.7 市場 h = 閾値 120 h 接近**

- 最終 fill #1347164 (11-30 20:02:41Z) から **6.86 d / 市場オープン換算 116.7 h** (閾値 120 h、level `ok`)。12-03 readout (120 h 据え置き、2027-01-21) 後 初の閾値接近、本日 ≈20:00Z 到達予測 (次 run で `live_fill_row` warn 初観測 = 予測 (h))。現行構成 (10-30〜) の median 82.0 h に対し 1.4 倍
- candidate **0** (audit に `usdjpy_carry_dip_accumulator` / `daytrade_1h` 行なし)。本窓 USD_JPY は金曜 NFP 後〜月曜で **161.051 (12-04 12:18Z) → 160.261 (12-07 16:31Z) = −79p** の下落 = 12-03 (−115p、未決 52) に続く「dip 日に候補行 0」**2 例目** (記述級、`carry-dip-v3-revival-watch` 12-31 の材料。data-first 不能 13 run 連続のため dip 条件 (ATR / 時間帯) の成立は未判定)
- risk 30d: `effective_date_from` 11-04T11:50:31 → **11-07T14:42:17**、出 1 = **#1347071 (11-06 fill +26.8)** / 入 0 → n **4** (= #1347096 / 135 / 157 / 164 の 4 本)、gross +19.0 → **−7.8** / friction 10.7 / net −7.8、Kelly edge +0.2282 → **−0.1171** / half 0.109 → **0.0** / WR 0.5、DSR → 0.0 (sharpe −0.10)、MC `n_simulations` 0 / `insufficient`、VaR95 17.73 / CVaR95 18.2。**n=4 の符号反転は窓ロール artefact、サイズ根拠にしない** (4 run 連続)。`strategy_kelly` / `strategy_dsr` insufficient
- 🔑 **`agg_kelly` −0.223 不変** (blocked 6 行 = ロール前 12-04 15:06 / 15:31Z、ロール後 12-07 07:02 / 08:20 / 12:02 / 12:51Z) ⇒ risk 30d の Kelly half が 0.109 → 0 に落ちても gate 値は不動 = **窓ロール単独では動かない** (12-04 で未検証だった分岐、(c') 2 run 目 積極的通過)。本戦略の live 送信可否 (`agg_kelly` gate) は live 決済更新でのみ動く累積簿に依存する = 次の live 決済 (|pnl| ≥ 10p) が初の判定点
- guard: 25〜28 例目 (PR #401 12-05 06:56:15Z / #403 12-06 05:00:28Z / #404 12-06 12:15:14Z / #406 12-07 01:27:03Z、全て open live 0、material 0 ×4、12 月 8 回 / 7 日連続 deploy)、本戦略の未読 readout は 21 例目で全損済。永続化は user 決裁待ち。詳細 [[storm-guard-design-2026-09-22]] 追補 7.14
- NAV ¥270,599.4019 (−¥240 = SVK 3 RT)、台帳 ¥323,366.23 不変、12 月 戦略 +¥20 / financing +¥8.99 / SVK −¥1,200。registry: 本戦略関連の期日なし (`carry-dip-v3-revival-watch` 12-31 月次 backstop)
- 詳細 [[2026-12-07]] / [[daily-observations-2026-12]] O-2026-12-07-1

## 🔴 2026-12-08 wiki-daily 20:57Z (12-07 14:42Z から 1.26 d、火曜): **LIVE fill 0 / 決済 0 (N 36 / +188.9 / EV +5.25 / WR 55.6% / broker +¥1,697 不変、4 run 連続 bit-identical)、candidate 0 × USD_JPY +56p の戻り (dip なし = 設計通り) — 🔴 LIVE 途絶 8.04 d = 市場 144.9 h ≥ 120 h で `freshness_ui` `live_fill_row` が初めて `stale` (12-07 予測 (h) ✅)、risk 30d は 0 出 / 0 入で n 4 の全数値 bit-identical、`agg_kelly` −0.223 (c'') 3 run 目 消極的通過**

- 最終 fill #1347164 (11-30 20:02:41Z) から **8.04 d = 192.9 wall h − 48 h (週末閉場) = 市場オープン換算 144.9 h**、`demo/status.freshness_ui.families[live_fill_row]` level **`stale`** / `worst_level` stale (12-07 16:42Z は 116.7 h `ok`)。12-07 予測 (h) は時刻 ✅ (≈20:00Z に 120 h 超過)、level 名は `warn` でなく **`stale`** (`freshness_policy.py` LEVEL_STALE、記述の修正のみ)。top-level `last_live_fill_row_status` `ok` は行クエリの成否で鮮度ではない。12-03 readout (`live-fill-threshold-recalibration`、resolved、120 h 据え置き、現行構成 10-30〜 fills 6 / median 82.0 h / max 176.0 h、「>120 h の 2 回は両方とも枯渇 (欠陥 0)」) に対し本途絶は 1.77 × median / 0.82 × max = **閾値超過だが較正 max 内** ⇒ 検知器は設計どおり鳴った。原因 (候補 0 の継続 = 市場側 vs 欠陥) は data-first 不能 (USD_JPY parquet 32.7 d) のため本 run では分離不能、再起票は autopilot / user 権限 (本 run は記録のみ)。現行構成の次の到着が max 176 h を超える (≈12-10 04:00Z 市場 h 換算) と較正根拠の外に出る (記述級の節目)
- candidate **0** (audit に `usdjpy_carry_dip_accumulator` / `daytrade_1h` 行なし)。本窓 USD_JPY は shadow `signal_price` で **160.261 (12-07 16:31Z) → 160.817 (12-08 15:31Z) = +56p** の戻り = 月曜の −79p (未決 52 の 2 例目) の半戻し、dip 条件なし ⇒ 候補 0 は設計通り (記述級)。未決 52 は 2 例のまま。audit 1500 窓 (11-04 11:36Z〜) の is_live 行は **10 (sent 5 / filled 5、11-06〜11-30 の本戦略のみ)** = #1347030 (11-04 02:39Z) の 2 行が窓始点の手前へ抜けた (窓始点 < 最終 LIVE 約定 ✓ は維持)
- risk 30d: `effective_date_from` 11-07T14:42:17 → **11-08T20:57:38**、出 0 / 入 0 → n **4** (#1347096 / 135 / 157 / 164)、gross −7.8 / friction 10.7 / Kelly edge −0.1171 / half 0.0 / DSR 0.0 / MC `n_simulations` 0 / VaR95 17.73 = **12-07 と bit-identical (artefact 5 run 連続、サイズ根拠にしない)**。次の窓抜け = #1347096 (11-09 07:01Z fill) ≈ 12-09 07:01Z → 次 run で n 3 の予測。🔑 `agg_kelly` −0.223 は本窓 blocked 9 行 (12-07 15:11Z〜12-08 20:18Z、本戦略以外) で不変 = (c'') 3 run 目 消極的通過 (live 決済 0 / 窓ロール 0 出 0 入 = 動く材料なし、累積簿説と整合)。`strategy_status` promo_n 36 / promo_ev +5.25 / promo_wr 55.6 / `promotion: promoted` / enabled
- guard: 29 例目 (PR #408 deploy 12-08 03:50:33Z、scripts+tests 型 = trade_monitor 恒真 detector 修理、open live 0 / shadow 0、material 0 ×8 連続、12 月 9 回 / 8 日連続 deploy)、本戦略の未読 readout は 21 例目で全損済。enforce 下の次の live trail は途絶解消後にしか来ず、その readout が翌日の deploy までに読まれなければ 21 例目型の再現 (読み手 = wiki-daily + autopilot)。詳細 [[storm-guard-design-2026-09-22]] 追補 7.15
- NAV ¥270,359.4019 (−¥240 = SVK 3 RT、rt 18 / 69.2%)、台帳 ¥323,366.23 不変、12 月 戦略 +¥20 / financing +¥8.99 / SVK −¥1,440。registry: 本戦略関連の期日なし (`carry-dip-v3-revival-watch` 12-31 月次 backstop、`live-fill-threshold-recalibration` 2027-01-21)
- 詳細 [[2026-12-08]] / [[daily-observations-2026-12]] O-2026-12-08-1

### 2026-12-09 wiki-daily 12:01Z (12-08 20:57Z から 0.63 d、水曜 London 午後) — LIVE fill 0 / 決済 0 (5 run 連続)、候補 0 (USD_JPY +39p 続伸 = dip なし)、LIVE 途絶 **160.0 市場 h (`stale` 2 run 連続)**、risk 30d **n 4 → 3** (#1347096 窓抜け = 12-08 予測 ✅)
- realized **36 / +188.9 / EV +5.25 / WR 55.6 / wf_h1 +3.29 / wf_h2 +7.21 不変**。audit 30 窓 (12-08 17:02Z〜12-09 11:40Z) / 1500 窓 (11-04 16:47Z〜) に本戦略 / `daytrade_1h` 行 0 (1500 窓の is_live 10 行 = 11-06〜11-30 の sent 5 / filled 5 不変、最終 fill #1347164 id 21054 包含 ✓)。本窓 USD_JPY **160.866 (00:38Z) → 161.254 (07:20Z) = +39p** (12-08 +56p に続く続伸、12-07 安値 160.261 から +99p) = dip 条件なし、候補 0 は設計通り (記述級)。未決 52 (dip 日 × 候補 0) は 2 例のまま
- LIVE 途絶: #1347164 (11-30 20:02:41Z) から 8.67 d = **160.0 市場 h** (`freshness_ui` `live_fill_row` `stale`、12-08 144.9 h)。12-03 readout の較正 max 176.0 h まで 16 h。🔑 本窓は **live-eligible 0 (blocked 0 / sent 0)** = 本戦略に限らず live 候補そのものが無い窓 (供給枯渇側の一次証拠、autopilot 12-09 が「切り分けは wiki-daily 執行 QA」と委譲した分)。autopilot 12-09 は trade_monitor が同 SSOT を読んでいなかった欠陥を R3 修理 (PR #410、[[trade-monitor-live-fill-blindness-2026-12-09]] origin-only)
- risk 30d: `effective_date_from` 11-09T12:01:02、**n 3** (出 #1347096 11-09 07:01Z fill = −15.1、gross −7.8 → **+7.3** / friction 8.5 / net +7.3)、Kelly edge +0.1337 / half **0.0954** / WR 0.6667 / DSR 0.3897 / MC `n_simulations` 0 / VaR95 16.18 / CVaR95 18.2 = **n-3 artefact (`insufficient` / `small_sample_lowconf`、12-08 の 0.0 からの符号反転は 1 行の出入り、サイズ根拠にしない)**。次の窓抜け = #1347135 (11-18 15:03:59Z) ≈ 12-18 15:04Z → n 2。`agg_kelly` は本窓 readout 行なし ((c''') 検証不能)
- guard: 30 例目 (PR #410 deploy 12-09 08:38:29Z、scripts+tests 型 2 例目、open live 0 / shadow 3、material 0 ×9 連続、12 月 10 回 / 9 日連続 deploy)、本戦略の未読 readout は 21 例目で全損済。詳細 [[storm-guard-design-2026-09-22]] 追補 7.16
- NAV ¥270,129.4019 (−¥230 = SVK 3 RT −70/−80/−80、rt 21 / 80.8%)、台帳 ¥323,366.23 不変、12 月 戦略 +¥20 / financing +¥8.99 / SVK −¥1,670。registry: 本戦略関連の期日なし (`carry-dip-v3-revival-watch` 12-31 月次 backstop、`live-fill-threshold-recalibration` 2027-01-21)
- 詳細 [[2026-12-09]] / [[daily-observations-2026-12]] O-2026-12-09-1

### 2026-12-13 wiki-daily 20:20Z (12-09 12:01Z から 4.35 d、日曜 週末クローズ中) — LIVE fill 0 / 決済 0 (6 run 連続)、候補 0 × **USD_JPY −74p 押し (未決 52 3 例目)**、LIVE 途絶 **217.0 市場 h (`stale` 3 run、較正 max 176 h 超過 = (h'') ✅)**、🔴 **OANDA API 認可エラー 12-12 15:38Z〜 36.9 h = 本戦略の次の fill は 401 解消が前提条件に**、autopilot 12-10 が「bypass 供給 0 は Poisson P(0) ≈ 0.07〜0.15 = まだ異常ではない」と評価し registry `carry-dip-supply-drought-watch` (12-17) を新設
- realized **36 / +188.9 / EV +5.25 / WR 55.6 / wf_h1 +3.29 / wf_h2 +7.21 不変**。audit 30 窓 (12-11 08:21Z〜17:17Z) / 1500 窓 (11-06 09:03Z〜) に本戦略 / `daytrade_1h` 行 0 (1500 窓の is_live 行は 10 → **8** = 窓左端が 11-06 の fill 2 行を越えた、最終 fill #1347164 id 21054 は包含 ✓)。本窓 USD_JPY **161.524 (12-09 19:30Z) → 160.78 (12-10 01:47Z) = −74p の押し** → 161.743 (12-10 20:08Z) +96p → 12-11 161.007〜161.617 = 押し目はあったが候補 0 ⇒ 未決 52 (dip 日 × 候補 0) **3 例目** (12-03 −115p / 12-07 −79p / 12-10 −74p、記述級、読み手 = registry 12-17)
- 🔑 autopilot 12-10 (PR #412、[[live-silence-decomposition-agg-kelly-gate-2026-12-10]] origin-only): 11-30 以降の demo 402 行は全て shadow、audit 521 entry のうち live-eligible 27 件は全て 5,000u (`agg_kelly` 設計 gate、本戦略外)、**1,000u bypass セル (本戦略 / weekend_gap_fade / vix_carry_unwind / sweep_reversion_eurgbp_late) の候補は 0** — 本戦略の cadence 10-01 以降 20 本 / 10 週 = 2.0 本/週 (11 月 fill のみなら 1.4/週) ⇒ 9.4 日無候補は Poisson P(0) ≈ 0.07〜0.15、「まだ異常とは言えない」= 供給側の統計的評価 初 (記述級、本 run 13.0 d で P(0) はさらに低下するが閾値は registry 12-17 が持つ)
- LIVE 途絶: #1347164 (11-30 20:02:41Z) から 13.0 d = **217.0 市場 h** (12-09 160.0 h、+57.0 h = 104.3 wall h − 週末 48 h)。較正 max 176 h を 41 h 超過 = 12-09 予測 (h'') ✅、autopilot 12-11 は 196.7 h を「fill 自体が届いていない = 『fill 到着中に stale』ではない、誤発火に数えない、`live-fill-threshold-recalibration` (a) 不成立、120 h 据え置き」と判定 = 本 run 同分岐。月曜 04:31Z 224.5 h
- 🔴 **OANDA 401**: `heartbeat.status` `error` / `account` error / `oanda/transactions` 401 (`Insufficient authorization to perform request.`)、`nav_at` 12-12 15:38:29Z が最後の正常読出、12-14 04:29Z (月曜 東京) まで継続。本戦略への含意: bypass 経由の送信も同じ OandaClient を通るので **候補が出ても fill は不可能** (12-12 15:38Z 以降 候補 0 = 未検証)、途絶解消は「401 解消 → 候補 → fill」の 2 段先に。token は user 専権。SL/TP の REPLACEMENT は open live 0 で対象なし
- risk 30d: n **3** bit-identical (12-09 と同値: gross +7.3 / Kelly half 0.0954 / DSR 0.3897 / MC n_sim 0、artefact)、次の窓抜け = #1347135 (11-18 15:03:59Z) ≈ **12-18 15:04Z → n 2** 不変。`agg_kelly` −0.223 は本窓の blocked 2 行で不変 ((c'''') ✅、本戦略外の `xs_momentum_rsi`)。weekly audit 12-13 15:29Z は N=3 で本戦略のみ記載「🔴 データ不足」、Kelly 19.08 / 9.54% 採用禁止
- guard: 31・32 例目 (PR #412 12-10 07:32:57Z / PR #414 12-11 07:50:17Z、open live 0、material 0 ×11 連続、12 月 12 回 / 11 日連続 deploy)、本戦略の未読 readout は 21 例目で全損済。詳細 [[storm-guard-design-2026-09-22]] 追補 7.17
- NAV ¥269,739.4019 (12-12 15:38Z キャッシュ、−¥390 = SVK 5 RT 推定、rt 26 / 520,000 = **12 月 target 完走**、tx は 401 で未読)、台帳 ¥323,366.23 不変、12 月 戦略 +¥20 / financing +¥8.99 / SVK −¥2,060。registry: 🆕 **`carry-dip-supply-drought-watch` 12-17** (本戦略関連 初の期日)、`carry-dip-v3-revival-watch` 12-31、`live-fill-threshold-recalibration` 2027-01-21
- 詳細 [[2026-12-13]] / [[daily-observations-2026-12]] O-2026-12-13-1

### 2026-12-14 wiki-daily 20:01Z (12-13 20:20Z から 0.93 d、月曜 定時 run) — LIVE fill 0 / 決済 0 (7 run 連続)、候補 **0 (11-30 20:03Z 以降 14.0 d)** × 押し目なし (USD_JPY −4.5p のみ = dip 日でない、未決 52 は 3 例のまま)、LIVE 途絶 **240.0 市場 h (`stale` 4 run、較正 max +64 h)**、🔴 OANDA 401 2 日目 (52.6 h、`nav_at` null) = 候補が出ても送信は通らない

- audit: `usdjpy_carry_dip_accumulator` / `daytrade_1h` USD_JPY 行 **0** (1500 窓 11-09〜、最終 fill #1347164 id 21054 は包含)。本窓 USD_JPY 161.403 (00:01Z) → 161.358 (04:32Z 安値) → 161.972 (11:27Z 高値) → 161.813 (20:01Z) = +41p 陽線 / レンジ 61p、dip-in-uptrend の押しは無し。registry `carry-dip-supply-drought-watch` (12-17、autopilot 12-10 新設) は「0 本のまま期日到達 → Poisson P(0) ≈ 0.01〜0.03 → signal 経路 (env / `_usdjpy_carry_dip_live_eligible` / `daytrade_1h` tick / dedup / regime gate / `[CARRY_DIP]` marker) の R3 点検」の分岐へ進行中 (残 2.7 d)、gate 側は触らない (Rule 1)
- realized 36 / +188.9 / EV +5.25 / WR 55.6 不変。risk 30d n 3 bit-identical (7 run)、次の窓抜け = #1347135 (11-18 15:03:59Z) ≈ **12-18 15:04Z → n 2** 不変
- 🔴 送信口: OANDA 401 (12-12 15:26:28Z〜) 継続、本窓の blocked 2 (`xs_momentum_rsi`、別戦略) は 401 の最中で gate が先に止めた。carry_dip は 1,000u bypass セル = 候補が出れば gate を通るが **401 で fill は構造的に不可能** ((h''') ✅)。復旧 = user 専権 (registry `oanda-api-401-token-restore` 12-15)。autopilot は「復旧まで fill 到着なし = `live-fill-threshold-recalibration` の誤発火計数に入れない」を継続
- `storm_guard` 状態消失 33・34 例目 (PR #416 / #417 deploy、open live 0、material 0) = 本戦略の enforce 下 readout は依然「401 解消 → 候補 → fill → trail」の 4 段先 ([[storm-guard-design-2026-09-22]] 追補 7.18)
- 詳細 [[2026-12-14]] / [[daily-observations-2026-12]] O-2026-12-14-1

### 2026-12-15 wiki-daily 12:01Z (12-14 20:01Z から 0.67 d、火曜 定時 run) — LIVE fill 0 / 決済 0 (8 run 連続)、候補 **0 (11-30 20:03Z 以降 14.7 d)** × 押し目なし (USD_JPY −14p のみ = レンジ日、未決 52 は 3 例のまま)、LIVE 途絶 **256.0 市場 h (`stale` 5 run、較正 max +80 h)**、🔴 OANDA 401 3 日目 (68.6 h、`nav_at` null、registry 期日当日 未復旧) = 候補が出ても送信は通らない、registry `carry-dip-supply-drought-watch` 12-17 (残 1.5 d) は「0 本で期日到達 → R3 点検」分岐が **ほぼ確定**

- audit: `usdjpy_carry_dip_accumulator` / `daytrade_1h` USD_JPY 行 **0** (1500 窓 11-10〜、最終 fill #1347164 id 21054 は包含、`vix_carry_unwind` USD_JPY の shadow 行は別戦略)。本窓 USD_JPY 161.813 (20:01Z) → **161.675 (22:03Z 安値、−14p)** → 161.961 (07:08Z 高値) → 161.834 (10:54Z) = 2 日続いた USD 高の後のレンジ 29p、dip-in-uptrend の押しは無し。本窓 live-eligible 0 (blocked 0 / sent 0 = 候補不在) = 本戦略の 1,000u bypass に限らず全 live cell で候補 0
- realized 36 / +188.9 / EV +5.25 / WR 55.6 不変。risk 30d n 3 bit-identical (8 run)、次の窓抜け = #1347135 (11-18 15:03:59Z) ≈ **12-18 15:04Z → n 2** 不変。12 月 戦略 PnL +¥20 不変、台帳 ¥323,366.23 不変
- 🔴 送信口: OANDA 401 (12-12 15:26:28Z〜) 68.6 h 継続、読み手 3/3 (trade_monitor 08:59Z + autopilot 03:34Z)。復旧 = user 専権 (registry `oanda-api-401-token-restore` 12-15 期日当日 未復旧 → 12-16 00:20Z TRIGGERED 予定)。**fill は 401 解消 → 候補 → gate の 3 段先のまま** ((h'''') ✅)
- 12-17 分岐の予告: autopilot 12-17 run が本カードの registry entry を読み、carry_dip 行 0 のまま → Poisson P(0) ≈ 0.01〜0.03 → signal 経路 (env / `_usdjpy_carry_dip_live_eligible` / `daytrade_1h` tick / dedup / regime gate / `[CARRY_DIP]` marker) の R3 点検へ。gate 側は触らない (Rule 1)。本 run は記録のみ
- `storm_guard` 状態消失 35 例目 (PR #419 deploy 04:03:32Z、open live 0、material 0) = enforce 下 readout は依然 4 段先 ([[storm-guard-design-2026-09-22]] 追補 7.19)。🟢 本カードの 12-13 までの節は autopilot carrier (PR #419) で origin 到達、12-14 節は local のみ (座礁 20 例目)
- 詳細 [[2026-12-15]] / [[daily-observations-2026-12]] O-2026-12-15-1
