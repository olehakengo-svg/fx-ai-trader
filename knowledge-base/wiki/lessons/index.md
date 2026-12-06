# Lessons Learned — 間違い・修正・教訓の蓄積

## なぜこのページが必要か
同じ間違いを繰り返さないために、「何を間違えて、なぜ間違えて、どう修正したか」を記録する。
次のセッション開始時にwiki/index.mdから辿れるようにすることで、判断の精度が複利で向上する。

## 追加基準（いつ lesson を作るか）
以下のいずれかに該当する事象が発生したら、lesson ページを作成する:
1. **バグ修正**: コード上のバグを発見・修正した場合（特に統計やデータ選択に関わるもの）
2. **想定外の結果**: BT/Live乖離 >15pp、または分析結果が直感と大きく矛盾した場合
3. **判断変更**: 過去の判断が覆された場合（audit rejection, 戦略停止/復活, パラメータ巻き戻し）
4. **同じ間違いの繰り返し**: 過去lessonに類似の問題が再発した場合（根本原因が未解決の証拠）
5. **システム設計の教訓**: 開発フロー・KBフロー・自動化で構造的問題が発覚した場合

### ページテンプレート
```markdown
### `[[lesson-kpi-without-a-reader-2026-09-04]]`
**発見日**: 2026-09-04 | **rule**: R3
- 問題: roadmap 最重要 KPI **M1 (clean live 30d PnL)** を再計算する主体が存在せず、07-06 の手動実測値のまま **60 日凍結**していた
- 症状: その間に **符号がプラスへ反転していたのに誰も気づかなかった** (09-04 実測 N=15 / +19.8p)
- 原因: 「収集経路の write-only」の一段手前 = **指標そのものに読み手が無い**。roadmap の表に数字を書くのは計測ではなくスナップショット
- 修正: `tools/m1_clean_live_monitor.py` (verdict 3 状態 + 符号反転の帰属 + 1 件脆弱性) を新設し日次 Tier A cron へ配線。counterfactual 10/10 落ちることを確認
- 教訓: **KPI を定義したら同じコミットで「毎日再計算する主体」を定義せよ。「定義済み ≠ 計測済み」。rolling 窓の符号変化は必ず「新規流入」と「窓外脱落」へ分解せよ — 新規約定ゼロのまま古い −123.2p が窓外へ抜けただけで M1 は符号反転していた。閾値のみの KPI は分母が縮むと縮退する**

### `[[lesson-名前]]`
**発見日**: YYYY-MM-DD | **修正**: vX.Y
- 問題: （何が起きたか）
- 症状: （どう表面化したか）
- 原因: （なぜ起きたか）
- 修正: （どう直したか）
- 教訓: **（一文で一般化した学び）**
```

### セッション中の候補検出
PreCompact hookがセッション中の以下のキーワードからlesson候補を自動検出する:
`fix`, `bug`, `バグ`, `間違`, `修正`, `想定外`, `乖離`, `覆`, `REJECT`, `DEMOTE`

## バグ・設計ミスの教訓

### `[[lesson-mtf-regime-range-cascade-2026-10-30]]`
**発見日**: 2026-10-30 | **rule**: R1 (6 ヶ月再評価) | **判定**: REJECT、`enabled = False` 継続、次回 2027-04-30
- 問題: 2026-04-30 に N=462 の実測で停止した range-regime MR cascade を、Pre-reg 閾値 (Wilson_BF_lower ≥ 0.50 AND N ≥ 50) で再評価
- 症状: 本番 180d (12,025 行、XAU / dedup 除外) の継承 3 戦略 × {range_tight, range_wide} 6 cell が **WR 28〜36% / Wilson_BF lo 12〜25% / PF 0.41〜0.56 / EV 全負**。N は 10 倍 (32〜107) になったが edge は再出現せず、m=114 の全 range cell でも survivor 0
- 原因: 「regime が変われば edge が戻る」仮説が実測で不成立。bb_rsi_reversion は range で non-range より WR が約 20pp 低い (4 月の方向性と整合)
- 修正: コード無変更。lesson + 戦略カード + raw cell 全表を docs-only PR で記録。構造的発見 3 点 (`REGIME_RANGE` が `no_go` の alias で range 条件がコード上消滅 / 1m parquet cache が 2026-05 で stale / 1h parquet が `datetime64[ms]` で `merge_asof` 退行) と代理指標の供給停止 (継承 3 戦略が 8 月以降 demote で発火 0) を次回へ引き継ぎ
- 教訓: **再評価タスクは「戦略の edge」と「それを測る装置が生きているか」を別々に判定せよ。N 不足は観測装置の停止であって re-enable の根拠ではない**

### [[lesson-wallclock-flaky-tests-2026-10-15]]
**発見日**: 2026-10-15 | **rule**: R3
- 問題: main CI が 12 run 中 5 回失敗し「flaky、push し直せば通る」と記録されていたが、失敗 run の UTC 時刻 × test 名を並べると **壁時計依存 2 系統 (22–23 時台の Layer 0 深夜禁止 / 00 時台の `now−1h` 日付跨ぎ) + プロセス共有状態 2 系統 (`redirect_stdout` が他スレッドの print を拾う / `id(df)` を cache key にした偽ヒット)** の決定論的失敗だった
- 修正: ツールは明示 `out` ストリームへ (redirect_stdout 撤廃)、test は時刻と cache の前提を自分で固定、layer0 は estimand 外として stub。反事実 (旧ツール + 新 pin = FAIL) と壁時計 22:45 固定の再現で確認
- 教訓: **「flaky」はラベルであって診断ではない — 失敗の時刻分布と同一プロセス順序を先に見る**。本体コードでプロセス共有状態を差し替えない

### `[[lesson-wait-tick-block-attribution-2026-09-23]]`
**発見日**: 2026-09-23 | **rule**: R3 | **計数器契約バグ 3 例目**
- 問題: `_tick_entry` の `if signal == "WAIT": return` guard が 3 つの count ゲート (`max_per_mode_pair` / `hedge_block` / `max_open`) の**後ろ**にあり、建玉がある限り **WAIT tick が毎 tick それらの理由名で計上**されていた
- 症状: 本番 30d で `hedge_block` が **block 理由 #1 (59,881 件 / 27.3%)** に見えた。**建玉 0 本の時間帯に 75 分で 79 件**という算数の不整合が入口
- 原因: 述語が**対象外入力で自明に真**になる。`hedge_block` は `_ot["direction"] != signal` で signal="WAIT" なら恒真、`max_open` は述語に signal が現れない。guard 自身のコメントが「WAITはカウントしない」と宣言していたのに、**その宣言が効いていたのは guard より後ろのゲートだけ**だった
- 実測: hedge_block 92.2% / max_open 91.2% が WAIT 由来、**他の 20+ reason は 0.0%** (汚染は「WAIT で述語が真になるゲート」に厳密に一致)。補正後 hedge_block は **#1 → #5 (3.0%)**
- 検査: カウンタは `reason.split('(')[0]` で `:WAIT` を捨てるので**自己申告できない**。判別は別経路 — entry_type unknown/wait は 2 reason にしか現れず、方向を要求する 20+ reason には皆無 / 記録 trade 1,800 本に 0 本。⚠️ Render ログの `:WAIT)` 0 件は**反証ではない** (`SENTINEL_BLOCK_DIAG` は sentinel 限定 = 証拠が届かない経路)
- 修正: guard を 3 ゲート直前へ移動 (取引挙動は不変)。汚染ゼロのゲートは guard 前に**残す**スコープ pin を同時に置いた — 上げ過ぎると今度は正当な block が消える (2026-09-19「自分が足したガードは広すぎる方向に壊れる」の反映)
- 教訓: **早期 return が「これは数えない」と宣言しても、その return より前のゲートには効かない。述語が対象外入力で自明に真になるゲート (方向比較・総数比較) は、ガードの後ろに置かれた瞬間に別物を数え始める。ゲートを追加・移動したら、上流の早期 return の宣言がまだ成り立つかを確認せよ。不在の証拠を出せない経路 (sentinel 限定ログ) を反証に使うな**

### `[[lesson-symmetric-side-check-2026-09-19]]`
**発見日**: 2026-09-19 | **rule**: R3 | **PR #272 レビュー 1・2 巡目**
- 問題: `stage_a_audit` の `events` 側だけを fail-closed にし、readout に「どの呼び出し元からも**再発できない**」と書いた。**`benchmark_events` 経路ではその主張が偽**で、未ラベル行が `bench_n` に入り `bench_wins` から落ちて `net_edge` が過大になる (promotion verdict が変わりうる)
- 🔴 **前日 2026-09-18 に自分で定式化した教訓の再発** — family A A-8 で「レビューが片側の穴を指摘したら対称な反対側を自分で確認する」と書いた翌日、今度は**レビューを待たずに片側だけ塞いだ**
- 2 巡目: 対称化しようとして benchmark を**同じ `prepare()` に通し**、logger 固有の provenance 規約 (feed-symbol) を別母集団に課して**妥当な baseline を全行隔離**した
- 3 巡目: dedup identity に post-hoc outcome 列が残っており、**labeler が動いた瞬間に collapse をやめる** = N 膨張が復活するのは **validity gate が通り始めるのと同じタイミング**。今日は全行未ラベルで実害ゼロ = だから気づけなかった
- 4 巡目: その修正が benchmark を壊した — **`entry_time` は hunt_events では書込み時刻だが benchmark では bar identity**。2 巡目で書いた「対称にすべき軸」の表が**不完全だった** (列挙は仮説であって検証ではない)
- 5 巡目: 3 巡目で足した**衝突検出器が広すぎた** — 部分帰属 `(True,None,None)`+`(True,"WIN",10.0)` を衝突扱い / 別ペアの衝突 1 件で無関係な clean セルを DATA-BLOCKED
- 🔴 **パターン: 自分が足したガードはほぼ毎回「広すぎる」方向の新しい欠陥を作った**。fail-closed は安全側だが倒しすぎると「正常入力を止める」別の故障 ⇒ **NG 入力の pin と PASS 入力の pin は対**
- **5 巡で P1 2 件 + P2 6 件、すべて正しく、自分では 1 度も先に見つけられなかった**
- 対策: ガードを 1 箇所入れたら同型の入力 (signal↔label / primary↔benchmark / write↔read) を grep で列挙。ただし当てる前に**どの規約がどの母集団に固有か**を先に列挙する。pin は両側 (片側汚染→NG / 両側 clean→PASS) に置く
- 教訓: **片側だけ塞いだ fail-closed は「再発できない」という主張を偽にする。「対称に処置せよ」は「同じ関数に通せ」ではない — ただし**その列挙自体が仮説**で、同名フィールドが母集団で別の意味を持つ (`entry_time` = 書込み時刻 vs bar identity) 形で破れる。教訓を書くことと、次の設計でそれを検索することは別の作業である**

### [[lesson-bsd-stat-cloud-hook-blackout-2026-09-14]]
**発見日**: 2026-09-14 | **rule**: R3
- 問題: クラウド (Linux) セッションで SessionStart / UserPromptSubmit hook が exit 1 で全損 — KB 自動注入 (index/未解決/lessons/判断プロトコル) が一切効いていなかった
- 症状: 静かな全損 — hook が死んでも additionalContext が無いだけでセッションは動くため、2026-07 以降のクラウド並行セッションは全て「素の Claude」で判断していた
- 原因: BSD 専用 `stat -f %m` が GNU stat では FS 統計モードとして「成功」しフォールバック (`|| stat -c %Y`) が発火せず、複数行出力が set -u 下の算術展開を即死させた。副次: `grep -c || echo 0` の二重 0 出力 (3 箇所)
- 修正: stat フォールバックを GNU 優先に入替 + grep -c を `|| true` + `${VAR:-0}` に + session-end-save の push 失敗握り潰し廃止。Linux で exit 0 + JSON 妥当性を実測確認
- 教訓: **クロスプラットフォームのフォールバック連鎖は「異環境では失敗する」ことを前提にできない — 同名オプションが別の意味で「成功」すると静かに死ぬ。注入系の失敗は数ヶ月気づかれない「静かな全損」になるため、環境を増やしたら実行検証せよ**

### [[lesson-shadow-emit-dedup-writetime-2026-09-02]]
**発見日**: 2026-09-02 | **修正**: rule:R3 (同 PR、`open_trade` write-time DB flag + audit 自己記述)
- 問題: `_maybe_reserve_signal_emit` の dedup ゲートはプロセスローカル in-memory 状態で、プロセス境界 (デプロイ重複 / コンテナ置換 / 一時 2nd インスタンスの並走書込み) を越えられず同一キーを重複 INSERT していた (dedup 系 5 例目)。かつ `_backfill_dedup_violation` は起動時のみ = boot 後の重複を次回起動まで未 flag に残す
- 症状: 単一インスタンスで `shadow_called=1` なのに shadow_emit 2 行 (counter 矛盾で別プロセス由来と確定)。90d intra-window dup 1,434 行中 99.8% は backfill 回収済みだが、未 flag 窓で走った point-in-time 分析 (07-31 ema200 N=79) が水増しを見た
- 修正: `open_trade` に共有 DB 参照の write-time dedup flag (同一キー・TF 窓内 dv=0 先行行があれば dv=1、行は保持・挙動不変・live 対象外)。audit units:0 を `shadow_tracking(shadow_emit_no_lot)` に自己記述化
- 教訓: **In-memory な dedup/cooldown/cache はプロセス境界 (restart だけでなく並走) を越えられない — またいで守る不変条件は共有 DB を write-time で参照せよ。retroactive cleanup (boot backfill) は「いつ走るか」がそのまま盲点で、皮肉にも churn 抑制で盲点が広がる**

### [[lesson-constructed-url-404-is-not-absence-2026-08-31]]
**発見日**: 2026-08-31 | **修正**: rule:R3 (同 PR、`csv_row_match` 新設)
- 問題: ① 外部一次情報 (MoF 月次介入額) の公表 URL を命名規則の**推測**から組み立て、404 を「未公表」と誤読した (実際は別名で公表済、15兆3,993億円) ② 日次 cron は同じ値を **2 日前に収集済み**だったが、その CSV を読む検知器が存在しなかった (write-only 6 例目)
- 症状: registry は `deadline_info` 型で期日まで無反応、宣言された到達経路も人手 URL 直叩き。値はリポジトリに座ったまま誰も読まず、期日到来まで気付けなかった
- 教訓: **自分で組み立てた URL の 404 は「不在」の証拠ではなく「自分が予測した名前ではない」しか意味しない — 索引があるなら列挙せよ。そして収集経路を足したら読み手を同じコミットで足せ (「収集済み」≠「監視済み」)。pin は失敗 mode を凍結しうる (旧 pin は誤設計そのものを固定していた) ので構文でなく性質で書く**

### [[lesson-yfinance-jpy-daily-utc-shift-2026-08-18]]
**発見日**: 2026-08-18 | **修正**: 検出・補正済み (介入全史解剖 wf 内)、既存 verdict への波及なし確認
- 問題: yfinance `JPY=X` 日足の日付ラベルが当プロジェクトの UTC-day 規約に対し系統的に +1 日ずれる (実測)
- 教訓: **ベンダー日足の日付境界は「前提」でなく「検証対象」。外部日足を混ぜるハーネスは MASSIVE/OANDA との突き合わせ実測 + 境界変換の明示コード + test pin が必須**

### [[lesson-rolling-window-cache-overwrite-2026-08-14]]
**発見日**: 2026-08-14 | **修正**: rule:R3 (同 PR)
- 問題: ① `modules/yield_data.py` が rolling 窓 API (yfinance) の結果でキャッシュを無条件 overwrite していた ② registry `ws3-round4-eur-divergence-conditional` の発火条件に到達する経路 (キャッシュを伸ばすジョブ) が存在しなかった
- 症状: ZN=F 1h キャッシュが 2026-05-15 で停止 (12,760 行)。`interval="1h"` の呼び出しは period=60d を選ぶため、一度実行すれば 1,162 行に潰れる。**2024-02-18→2024-03-21 の約 1 ヶ月は既に yfinance 窓外 = ファイルにしか存在しない**。トリガは毎日 "watching" と表示され続けていたが実体はゼロ
- 原因: overwrite 実装が「取得できる期間 = 保有できる期間」を暗黙に仮定。rolling API ではこの仮定は常に偽。加えて条件付きトリガ登録時に到達経路の実在検査をしていなかった
- 修正: `merge_bar_cache()` で union-merge 化 (行数単調非減少) + 1h period を 730d へ + test pin 7 件 + `.github/workflows/zn-cache-refresh.yml` (週次) で伸長経路を新設。キャッシュは 14,175 行 / 右端 2026-08-14 へ回復
- 教訓: **rolling 窓 API のキャッシュは union-merge が既定。overwrite は偽の仮定を含む。そして条件付き registry トリガは「条件を書く」と「条件が起こりうる」が別物 — 登録時に到達経路 (どのジョブが状態を進めるか) を message に明記し、`watching` 表示を健全性の証拠と誤読しない**

### [[lesson-frozen-telemetry-value-2026-08-09]]
**発見日**: 2026-08-09 | **修正**: rule:R3 (同コミット)
- 問題: live の DT `ctx.hour_utc` が定数 12 に凍結し、全 DT 戦略の時間帯ゲートが BT と別物になっていた (潜伏 123 日)。うち 34 日は原因を映す QUALBAR ログが本番に出続けていたのに読み飛ばされた
- 症状: kalman_d7 が LIVE 化から 73 日 0 fire (h=12 は session 窓の唯一の穴)。逆に窓が h=12 を含む戦略は BT 窓外で発火 (実測 35.0%)、金曜ブロックは live で一度も作動せず
- 原因: ① `bar_time` を渡すのは BT 経路のみで live は渡さない → 固定フォールバック 12 が常用、② 0-fire 判定表に「計装値が定数に張り付いていないか」の欄が無く、breakdown を見ても入力値の妥当性まで届かなかった、③ 2026-04-04 に同型バグを修正済みだったが回帰テストが無く 4 日後に再混入
- 修正: DT ctx の時刻導出を `bar_time → df.index[-1] → now(UTC)` に統一 + 回帰 pin 9 件 (旧ソースで 7 件落ちることを検証)。併せて `prereg_trigger_watch` の live 側 prefix 未配線 (監視が沈黙する) も修正
- 教訓: **テレメトリを足すときは「この値が定数だったら異常」という不変条件を判定表に同梱する。本来変動する量が N バー連続同値なら市場ではなくコードを疑う。既存値を無視して別経路で取り直しているコードは基盤バグの症状であり、回避策はバグ報告である**

### [[lesson-freeze-rule-topEV-selects-overfit-2026-07-14]]
**発見日**: 2026-07-14 | **出典**: WS3 round-3 divergence-reversion verdict
- 問題: 探索→OOS の候補凍結を「first-touch EV 降順 top-8」で行った結果、最も過学習したセル (GBP_JPY W120 z2.5、2024 円 carry-unwind regime で EV amplify) を優先的に凍結し、OOS で 8/8 反転。一方、凍結対象外だった EUR_USD/EUR_JPY は OOS 生存 (post-hoc・claimable 不可)。
- 原因: 探索窓の raw EV は regime-amplified で凍結指標として脆弱。raw EV 最大 = 探索窓レジームに最適合 = 最過学習。
- 修正/次から: freeze 規則を pre-reg 明記し、raw EV 単独ランクを避け pair/param 分散・fold 間 IC 安定性・exploration Sharpe を併用。
- 教訓: **探索→OOS の候補凍結で raw EV 降順ランクだけに委ねると、最も過学習したセルを選び頑健なシグナルを取り逃す。**

### [[lesson-post-commit-verify-silent-misfire-2026-07-09]]
**発見日**: 2026-07-09 | **修正**: rule:R3 (同コミット)
- 問題: post-commit-verify check #3 (tier set 整合検証) が bash double-quoted `python3 -c "..."` 内の f-string `"` でコード截断され、導入 (2026-04-14) 以来一度も実行完了していなかった
- 症状: 毎回 SyntaxError → `|| echo "SKIP"` が吸収 → 健全時ですら OK 到達不能。さらに修復後、旧 assertion (PP/FD∩SENTINEL) は sentinel 優先時代の遺物で、現行設計の意図的共存 4 件を誤検出する stale 状態だった
- 原因: inline python の bash クォート衝突 + SKIP への縮退 + 不発期間中の assertion 陳腐化
- 修正: quoted heredoc 化 (クォート衝突クラス消滅) / 空出力・import 失敗の FAIL 可視化 / assertion を現行 invariant (PP∩PD, ELITE∩FD) へ張替え / テストシームで red→green 実証
- 教訓: **検証スクリプトの python は quoted heredoc で渡す (inline `python3 -c "..."` は `"` 1文字で silent 不発化)。不発だった検証の修復時は「動くか」と「assertion が現行設計と今も整合するか」の両方を再検証する**

### [[lesson-import-time-env-pollution-2026-05-13]]
**発見日**: 2026-05-13 | **修正**: rule:R3 commit `8dc7502e`
- 問題: `tools/regime_gate_full_bt.py` がモジュールトップで `os.environ.setdefault("BT_MODE", "1")` を実行
- 症状: `tests/test_regime_gate_full_bt.py` が import した瞬間に環境変数が pytest プロセス全体に漏れ、`tests/test_bt_data_loader_parquet_fallback.py` 等 3 テストが落ちる。`pytest tests/X.py` 単独では通るが `pytest tests/` で失敗
- 原因: `if __name__ == "__main__":` ガードが無く、CLI 用 env-setup がライブラリ import 経路でも実行された
- 修正: env-setup 3 行を `if __name__ == "__main__":` ブロックに退避
- 教訓: **`tools/*.py` はスクリプトと同時にライブラリにもなる二重存在。モジュールトップでの `os.environ` / `os.chdir` / `argparse.parse_args` / `Thread.start` 等の副作用は禁止**。pre-commit `--no-verify` 習慣化を防ぐ動機にも直結

### [[lesson-shadow-eligible-exposure-bypass-2026-04-30]]
**発見日**: 2026-04-30 | **修正**: rule:R3 commit `a88852f` + `d955aae` (test)
- 問題: ExposureManager bypass が `_is_shadow_eligible` (資格) で gating され、FORCE_DEMOTED / Sentinel 戦略が Live スロット空き時に通貨 / 同方向 cap を全バイパスして OANDA 実弾注文
- 症状: 本番ログで `[ALERT] Exposure blocked` が FORCE_DEMOTED 戦略について発火 0 件
- 原因: `_is_shadow_eligible_full` (資格) と `_is_shadow` (実状態) を v8.9 で分離した時、exposure check を最終フラグで gate するべきポイントが見落とされた
- 修正: `if not _is_shadow_eligible:` → `if not _is_shadow:` (実フラグで gate)
- 教訓: **「資格 (eligible)」と「実状態 (effective)」を区別する**。bypass 条件式は最終状態で gate すべき。設計レビュー時、bypass 条件の右辺がどの抽象レベルの変数かを確認する。

### [[lesson-cooldown-key-globalization-2026-04-30]]
**発見日**: 2026-04-30 | **修正**: rule:R3 commit `a88852f` + `d955aae` (test)
- 問題: `self._last_exit` が `mode` 単独 key で、pair / direction / shadow が独立追跡されていない
- 症状: USD_JPY scalp の SL 直後に EUR_USD scalp も全停止 / 反対方向 signal も block / 連敗カウンタの direction-aware と非対称
- 原因: 初期実装の単一 pair × 単一方向想定が multi-pair / multi-direction 拡張で更新されず、value 内に保存していた `direction` を read 側で使わなかった (key 構造の責務拡大が見落とされた技術負債)
- 修正: key を `(mode, instrument, direction, is_shadow)` tuple に拡張、`_cooldown_key` / `_get_cooldown_age` ヘルパーで lookup を集約
- 教訓: **辞書 key は「同一 block 域に属する単位」を全て含める**。value 内に分類情報を保存しているのに read で使っていない場合、key の責務が古い (技術負債のシグナル)。direction-aware / agnostic が同ファイルで混在するなら設計の非対称が必ずバグを生む。

### `lesson-is-shadow-drift-on-oanda-fill-2026-05-03`
**発見日**: 2026-05-03 | **修正**: rule:R3 (本コミット)
- 問題: `DemoDB.set_oanda_trade_id` が `oanda_trade_id` のみ更新し `is_shadow` を flip しなかった結果、OANDA 実弾約定でも `is_shadow=1` のまま残留
- 症状: 直近 2000 trade で OANDA 実約定 34 件のうち **13 件 (38.2%) が is_shadow=1** にドリフト。`WHERE is_shadow=0` ベースの Live PnL 集計が 38% 過小計上。fib_reversal C1 promote は memory S467 で N=4 と見えていたが、実は N=11 (7 件隠れていた)
- 原因: 「OANDA fill = live」という SSOT が DB スキーマ上 2 列 (oanda_trade_id, is_shadow) に分散。書き込み経路で片方しか更新されないと整合性が崩れる
- 修正: `set_oanda_trade_id` で oanda_trade_id 非空時に `is_shadow=0` を atomic flip、起動時 backfill マイグレーションで歴史データを is_shadow=0 に補正
- 教訓: **同じ事実を表す複数列は同じ statement で更新する。SSOT は 1 列に正規化するか、UPDATE の片方欠落を CI で防ぐ。「is_shadow=0 で集計する」ルール (memory feedback_live_shadow_separation) より「`oanda_trade_id IS NOT NULL` で集計する」が正しい live 判定**

### [[lesson-per-bar-dedup-tf-aware-2026-05-03]]
**発見日**: 2026-05-03 | **修正**: rule:R3 (本コミット)
- 問題: `_maybe_reserve_signal_emit` の dedup window が 60s ハードコードで、15m / 5m バー戦略は同一バー再発火を素通し
- 症状: 28 戦略×ペア combo / 318 件未フラグ violation / 約 -1,000p 累積（うち sr_anti_hunt_bounce -357p / sr_fib_confluence -290p / ema_trend_scalp -85p 等）。OANDA fill は 4 件のみで Live 直撃は限定的、大半は Shadow phantom emission による Live N/WR/EV の統計汚染
- 原因: [[lesson-shadow-emit-dedup-2026-04-30]] で「shadow 経路バイパス」は塞いだが、window 値そのものが TF 非対応のまま
- 修正: `_tf_to_window_sec(tf)` helper を追加、primary / shadow 両 caller を TF 経由に切替（1m=60s, 5m=300s, 15m=900s, 1h=3600s）
- 教訓: **gate の挙動を「すべての対象に等しく適用する」と仮定してはいけない。bar-based 戦略の per-bar guard は bar 長そのもので測る。固定値はマルチTF系で必ず壊れる**

### [[lesson-shadow-emit-dedup-2026-04-30]]
**発見日**: 2026-04-30 | **修正**: rule:R3 commit `6a45bb2`
- 問題: SHADOW_EMIT 経路 (`demo_trader.py:2700-2734`) が `_tick_entry` の 60s `_recent_signal_emits` dedup をバイパスし、tick 毎に同 (entry_type, instrument, signal) の shadow を量産
- 症状: 本番デモで `vsg_jpy_reversal` / `rsk_gbpjpy_reversion` / `mqe_gbpusd_fix` の shadow が同タイミングで複数発火、`learning_engine` の N が tick 数で過大計上
- 原因: SHADOW_EMIT 導入時に「dedup は primary の責務」という暗黙仮定で `_recent_signal_emits` を共有しなかった。`lesson-shadow-always-emit-cleanup-2026-04-28` で既知の「per-bar dedup なし」が SHADOW_ALWAYS 再投入 (`febe1cd`, 2026-04-29) で再発
- 修正: shadow_emit ループに primary と key 空間を共有する 60s dedup gate を移植
- 教訓: **bypass 経路 (shadow / sentinel / variant 等) を作るときは、primary 側の guard chain のうちどれを共有しどれを意図的に外すかを明示する。dedup は機能要件で、共有しない設計は構造バグ。**

### [[lesson-shadow-always-emit-cleanup-2026-04-28]]
**発見日**: 2026-04-28 | **修正**: rule:R2 commit (本コミット)
- 問題: `SHADOW_ALWAYS_STRATEGIES` set 登録戦略が **EV<0 でも無条件 emit** され、shadow trade DB に汚染データを蓄積
- 症状: sr_anti_hunt_bounce / sr_liquidity_grab がそれぞれ N=300 / sum -355.7p / -390.8p の負エッジで Shadow 蓄積、cell_edge_audit の N に直接影響
- 原因: SHADOW_ALWAYS が「N 蓄積」を主張するが「N の質」を保証する自動 demotion gate 不在
- 修正: 一旦 `SHADOW_ALWAYS_STRATEGIES = frozenset()` で出血止め。次セッションで `ShadowAlwaysGate (MIN_N=30, EV>-0.5p)` 自動 gate 実装
- 教訓: **無条件 emit 設計は EV<0 で自動的にデータ汚染源化する。SHADOW_ALWAYS 等の bypass 機構には必ず R2 自動 demotion gate を併設する。**

### [[lesson-data-source-production-first-2026-04-28]]
**発見日**: 2026-04-28 | **修正**: 教訓記録 + hookify 提案
- 問題: 「sr_anti_hunt_bounce 大量発火調査」依頼に対し、最初に**ローカル demo_trades.db** を query (CLAUDE.md L121「分析は本番(Render)データを使用」違反)
- 症状: ローカル 0 件 vs 本番 N=300 (うち is_shadow=0 25 件 + OANDA forwarded 2 件) の乖離を見落とし、「Option B 未実装」という誤った RCA を 1 ターン構築
- 原因: engineering reflex (sqlite3 → local file) が production-first ルールを上書き、判断前 checklist 不在
- 修正: PreToolUse hook (`sqlite3.*demo.*\.db` 検出で警告) を user に提案、auto-memory に `feedback_data_source_production_first` 保存
- 教訓: **ファイルがあるから query できる ≠ 分析として正しい。tool 実行前に「production 参照の質問か？」を必ず作動させる。**

### [[lesson-silent-except-hides-nameerror]]
**発見日**: 2026-04-22 | **修正**: commit `0981945` (app.py:L7992)
- 問題: `_compute_scalp_signal_v2` 内で `htf_agreement` 未定義 → silent except が NameError を飲み込み、10 cell 全てで `vwap_mean_reversion` が発火ゼロ
- 原因: DT 版 L2074 の抽出パターンを Scalp 側にコピーし忘れ、type-mismatch が runtime まで潜伏
- 修正: `htf_agreement = htf.get("agreement", "mixed")` を追加、post-fix BT で vwap_mr が N=36 で発火復活
- 教訓: **silent except (`except Exception: pass`) は「不発」と「ゼロ件」を区別不能にする。BT で戦略仕様に反する trades=0 cell が多すぎる時は silent except を疑え。**

### [[lesson-shadow-contamination]]
**発見日**: 2026-04-10 | **修正**: v8.4
- 問題: get_stats()がShadowトレードを含めてWR/EVを算出 → 統計が実態を反映しない
- 症状: bb_rsi WR=52.2%(post-cut) vs 34.0%(current window)の矛盾
- 原因: is_shadow=0フィルターの欠如
- 修正: get_stats() + get_all_closed()にexclude_shadow=Trueデフォルト追加
- 教訓: **統計を出す前に「このデータに何が含まれているか」を常に確認する**

### [[lesson-xau-friction-distortion]]
**発見日**: 2026-04-10 | **修正**: v8.4
- 問題: avg_friction=7.04pip/tradeは「全戦略がフリクションに負けている」と誤解させた
- 実態: FX-only friction=2.14pip、XAU=217.5pip。XAUが平均を30倍に歪めていた
- 修正: XAU停止 + ペア別摩擦分離分析
- 教訓: **集計値は必ずセグメント分解する。平均値は嘘をつく**

### [[lesson-bt-endpoint-hardcoded]]
**発見日**: 2026-04-12 | **修正**: v8.5
- 問題: DTのBTエンドポイントがUSD_JPYハードコード → EUR/GBP/EURJPYのBTが不可能
- 発見経緯: 新エッジ戦略のBTで他ペアが動かずユーザーが指摘
- 修正: symbolとdaysをリクエストパラメータ化
- 教訓: **BT/本番統一原則は「ロジック統一」だけでなく「ペア・期間のパラメータ化」も含む**

### [[lesson-1m-scalp-not-the-problem]]
**発見日**: 2026-04-10 | **修正**: なし（誤った提案を却下）
- 問題: 独立監査が「1m scalpを全廃し15m DTへ移行」を勧告
- 実態: bb_rsi×JPYはPost-cutoffでPF>1の実測データがある唯一の戦略
- FX-onlyのPost-cutoff PnL=+96.8pip（当時黒字、後に-646pipへ悪化）→ 当時の判断根拠は正しかったが、N不足で結論が反転した
- 教訓: **理論計算(friction/SL=43-71%)が実測データ(PF=1.13)と矛盾する場合、Nが十分か確認してから実測を信じる**

### [[lesson-macdh-absorption-risk]]
**発見日**: 2026-04-10 | **修正**: 提案を却下（独立監査勧告）
- 問題: macdh_reversalをbb_rsiに+0.5スコアボーナスとして吸収する提案
- リスク: 唯一のPF>1戦略(edge=0.45pip)を汚染し、エッジ消滅の可能性
- 教訓: **唯一の正エッジ戦略に対する実験は、リスク/リワードが非対称（最悪=エッジ消滅）**

### [[lesson-tier-classification-data-mixing]]
**発見日**: 2026-04-10
- 問題: bb_rsiを全ペア混合でWR=44.3%→「Tier 3」と分類
- 実態: USD_JPY限定ではWR=54.7% PF=1.13 → 正しくはTier 1
- 教訓: **ペア×戦略の粒度で評価しないと、「勝てるペア」と「勝てないペア」が相殺される**

### [[lesson-kb-drift-on-context-limit]]
**発見日**: 2026-04-13 | **修正**: 手動整合
- 問題: v8.6-v8.8のコード変更がgitにコミットされたが、changelog/wiki/session logに未反映
- 原因: KB構築(Phase 4)後にv8.6-v8.8の実装が進行→使用量制限でセッションが途切れ、KB更新が実行されなかった
- 症状: changelog=v8.4止まり、index.md=v8.4、未解決事項に「DSR未実装」「GBPアジア除外未実装」（実際は実装済み）
- 修正: git log全件精査→changelog/index/session log/edge-pipeline を実態に合わせて更新
- 教訓: **コード変更とKB更新は同一コミットで行う。コードだけ先にコミットしてKBを後回しにすると、セッション断で不整合が固定化する**
- 対策: feat()コミット時に関連するchangelog/wiki更新も同じコミットに含める。セッション終了が近い場合はコード変更よりKB更新を優先する

### [[lesson-strategies-page-drift]]
**発見日**: 2026-04-20 | **修正**: v9.4 (tools/strategies_drift_check.py + 13 ページ書き換え)
- 問題: `wiki/strategies/*.md` の Status 行が `tier-master.md`（自動生成）と乖離
- 症状: bb-rsi-reversion.md が "Tier 1 (PAIR_PROMOTED x USD_JPY)" のまま — 実態は SCALP_SENTINEL + PAIR_DEMOTED(全4ペア)。orb-trap / trendline-sweep / bb-squeeze-breakout 等 13 ページで同種ドリフト
- 原因: lesson-kb-drift-on-context-limit と同じ病理（Tier 変更コミットに strategies/*.md の更新が同梱されない）。tier_integrity_check は code 内整合のみ検証し、md 文面は走査していなかった
- 修正: 13 ページの Status 行を tier-master.json と一致させ、旧 Status は「履歴」「Previously ...」で保持
- 対策: **仕組み化** — `tools/strategies_drift_check.py` 新規導入。tier-master.json を truth として md の Status 行を検証、exit 1 で pre-commit/CI に組み込み可能
- 教訓: **自動生成 KB と手書き KB は必ず機械的整合チェックで固定する** — レビューだけでは見逃す（bb_rsi はヒーロー戦略扱いで v8.9 降格後も Tier 1 記述が 7 日間放置された）

### [[lesson-raw-json-to-llm]]
**発見日**: 2026-04-13 | **修正**: v8.9
- 問題: daily_report.pyが500件の生JSONを `[:5000]` 文字列切断してClaude APIに送信 → 299件中4件しか分析不能
- 症状: レポートに「JSONが途中切断」「確認できた範囲4件」と記載。戦略別集計が不可能
- 原因: 「LLMは賢いから生データを渡せば集計してくれる」という設計思想
- 修正: Python側で戦略×ペア集計・セッション時間帯フィルタ・OANDA突合を事前計算し、集計テーブルをLLMに渡す
- 教訓: **LLMに渡すのは「判断材料（集計済みテーブル）」であって「生データ（JSON）」ではない**

## 開発プロセスの教訓

### `[[lesson-unscoped-global-replace-2026-09-18]]`
**発見日**: 2026-09-18 | **rule**: R3 | **PR #270 第12波**
- 問題: レビュー対応でKB 4ファイルに**スコープを絞らない全文置換**を当て、`0.132`→`0.130` が **Gate A の 0.1327** に、`4.2%`→`4.7%` が **SL_HIT 実測 54.2%** に食い込み、**無関係な過去の記録 5 箇所を改竄**した (うち 1 つは**凍結 pre-reg**)
- 症状: 置換は成功し CI も pre-commit も通る。捕捉したのは **Codex connector のレビュー** — 自力では見つけられなかった
- 修正: 真値を分子・分母から再計算し文脈アンカー完全一致で復旧 / コミット全体を `--word-diff` でトークン全数照合 / 算術 pin `tests/test_kb_numeric_consistency.py` 新設 (counterfactual 3/3 落ちる)
- 教訓: **数値リテラルは必ず他の数値の部分文字列である** (`0.132`⊂`0.1327`、`4.2%`⊂`54.2%`)。一括置換のスコープはファイルでなく**行**。**触ってよい範囲外の差分が出たら、それは対応ではなく事故**。数値主張には**算術の pin** が置ける — 文言 grep と違い誤爆しない

### [[lesson-bt-before-deploy]]
- ユーザー指摘: 「先にBTを行って欲しい」
- 問題: 6新エッジ戦略をBTなしでSentinelデプロイした
- 正しいフロー: 実装 → BT → BT結果で判断 → デプロイ
- 教訓: **Edge Pipeline Stage 2→3のGate（BT N≥30, WR>BEV+5pp）を飛ばさない**

### [[lesson-changelog-as-evaluation-anchor]]
- 発見: 「いつからのデータを使うか」で分析結論が180度変わる
- 例: bb_rsi WR=52.2%(post-cutoff) vs 34.0%(全体) → changelog参照で解決
- 教訓: **定量評価の最初のステップは「changelog.mdを読んでdate_fromを決める」**

### [[lesson-tool-verification-gap]]
**発見日**: 2026-04-13 | **修正**: v8.9
- 問題: BT乖離パーサーを実装したが、regexバグで0件出力。気付かずに戦略変更を実施
- 原因: (1) スモークテストが「壊れない」しか検証しない (2) ツール作成→忘却→直感で判断 (3) 並列実行で検証スキップ
- 修正: 正例テスト追加 (TestBtDivergenceParser)、パーサーregex修正、ファイル選択ロジック改善
- 教訓: **分析ツールは実データで「正しい出力が返る」ことを検証してから使う。空結果はバグ**
- 対策: [[claude-harness-design]] RC6対策ルール参照

### [[lesson-sentinel-promoted-conflict]]
**発見日**: 2026-04-13 (3回目: 2026-04-14) | **修正**: v8.9
- 問題: PAIR_PROMOTEDとUNIVERSAL_SENTINELの両方に同じ戦略 → shadow化 → OANDA遮断、QH/BE未適用
- 再発3回 (session_time_bias, london_fix_reversal, xs_momentum)
- 修正: post-commit-verifyにPAIR_PROMOTED×SENTINEL重複チェック追加
- 教訓: **PAIR_PROMOTEDに追加したら、SENTINEL/FORCE_DEMOTEDに残っていないか自動検出で確認する**

### [[lesson-reactive-changes]]
**発見日**: 2026-04-15 | **修正**: 判断プロトコル追加
- 問題: 4/14の1日データ分析で反射的に4件の対策を実装。「データを待て」と言いながら待たなかった
- 原因: 「分析」と「対策」を同じ思考プロセスで処理。問題発見→即修正のエンジニア的衝動
- 修正: 判断プロトコル追加（根拠データ日数/既存戦略整合性/バグvsパラメータ/動機記録）
- 教訓: **「分析」は1日で有用。「対策」は365日BTまたはLive N≥30に基づくこと。根拠が1日データなら実装保留。**

### [[lesson-dte-htf-bypass]]
**発見日**: 2026-04-16 | **修正**: v9.1 (36e5cbb)
- 問題: DTE戦略がHTF Hard Blockをバイパスし、GBP_USD session_time_bias 4/4 SELL全敗、dt_sr_channel_reversal 4/4全敗
- 症状: HTF=bullでSELLトレードが実行される。reasonsに「📈 4H+1D 上昇一致 → SELLブロック」が記録されているのにトレードが通過
- 原因: (1) DTE HTF Hard Blockが最善候補にのみ適用（リスト段階でフィルタリングしていなかった） (2) 個別戦略にHTFチェックがなかった
- 修正: 3重HTFガード実装 — (a) DTE候補リスト全体からHTF違反を除外 (b) session_time_bias.py/dt_sr_channel.py内にself-contained HTFチェック追加 (c) mainパイプラインのscore=0化
- 教訓: **セーフティネットは単一レイヤーに依存してはならない。戦略自身がHTFを知っているべき（self-contained guard）。中央フィルターのみに依存すると、パイプラインの構造変更でバイパスが生まれる**

### [[lesson-reactive-changes-repeat]]
**発見日**: 2026-04-16 | **修正**: ADX gate revert
- 問題: lesson-reactive-changesと同じ失敗を翌日に繰り返した。4日間N=628のインサンプルデータでADX>30閾値を3戦略に実装→即デプロイ→ユーザー指摘で巻き戻し
- 原因: IC分析・MAFE分析の「発見の興奮」で判断プロトコルを飛ばした。KBを1ページも読まずに実装に突入
- 修正: ADX gate revert。分析結果はKBに記録、実装はBT検証後に保留
- 教訓: **lesson-reactive-changesが存在するにも関わらず再発 = 判断プロトコルの遵守が構造的に担保されていない。pre-commitにKB参照チェックを入れるか、判断前の強制pause機構が必要**

### [[lesson-asymmetric-agility-2026-04-25]] ★ 規律改定
**発見日**: 2026-04-25 | **修正**: 3層 Asymmetric Agility ルール導入
- 問題: lesson-reactive-changes / -repeat の「全変更に一律 N≥30 / 365日BT」運用が止血遅延・算数破綻温存・構造バグ放置の副作用を生じた
- 原因: HARKing 抑止の重みを「促進判定」と「停止/構造修正」に対称的に課したのが過誤
- 修正: 3層非対称ルール導入 — Rule 1 (Slow & Strict, エッジ主張系), Rule 2 (Fast & Reactive, 損失停止系), Rule 3 (Immediate, 算数/構造バグ修正系)
- 適用第1号: bb_rsi_reversion RR=1.17 → RR=2.5 即時修正 ([[bb-rsi-fix-rr-2.5-2026-04-25]])
- 教訓: **「停止は安価、放置は致命的」 / 「2+2=5 ではないことを 365 日かけて検証する必要はない」 — 統計検定は新規エッジ主張にのみ必要、算数 evidence と構造バグには別ルールを設ける**

### [[lesson-confidence-ic-zero]]
**発見日**: 2026-04-16 | **修正**: 未（分析結果として記録）
- 問題: 全戦略のconfidenceスコアのIC(Information Coefficient)が0.009 — 勝敗予測力ゼロ
- 分析: conf = min(85, 50 + score*4) の線形変換+capが予測力を破壊。scoreのIC=0.089は弱いが実在
- 発見: 12戦略(382/628=61%のトレード)がscore=0固定。scoreフィールドを返していない
- 発見: ema_conf IC=-0.058（逆相関: 高いほど負ける）
- 発見: レジーム×方向の順張り/逆張りでWR差なし（両方21-23%）→ レジーム判定が方向予測に寄与していない
- 教訓: **指標の有効性はIC計測で定量的に検証すべき。「理論的に正しいはず」は検証ではない。confidenceスコアの設計はBT段階でICを測定してから決めるべきだった**
- 次のアクション: (1) 全戦略にscore return義務化 (2) BT上でADX閾値の最適化検証 (3) HMM Phase 2でレジーム判定改善

### [[lesson-orb-trap-bt-divergence]]
**発見日**: 2026-04-16 | **修正**: v9.1 (36e5cbb)
- 問題: orb_trapが短期BT(60d)ではWR=79-83% EV>+0.5だったが、365d BTでは全ペア負EV (JPY=-0.854, EUR=-0.488, GBP=-0.258)
- 症状: PAIR_PROMOTED 3ペア + LOT_BOOST 1.5xで損失拡大
- 原因: 短期BTのカーブフィッティング。60日の好調期間がたまたまBTウィンドウに入っていた
- 修正: FORCE_DEMOTE + PAIR_PROMOTED削除 + LOT_BOOST削除
- 教訓: **短期BT(60d)のWR/EVを365d BTで必ず検証すべき。特にN<30の戦略は短期BTの分散が大きく、カーブフィッティングと区別がつかない**

### [[lesson-kb-ssot-unmerged-branch-2026-07-02]]
**発見日**: 2026-07-03 | **修正**: origin/main へ cherry-pick 復旧 (同日)
- 問題: MEMORY が SSOT 指定する KB doc 2件 (fable5-system-audit / bb-rsi-t10-kill) が worktree ブランチに滞留し main 未到達。hotfix PR #29 に防御コミットのみ選択的 cherry-pick し、残りの行き先未決のままセッション終了
- 症状: 次セッションの SSOT 参照が dangling — 監査25件バックログの不可視化リスク。MEMORY の hash 参照も branch-local で main と不一致
- 原因: [[lesson-kb-drift-on-context-limit]] の変種。「同一コミット」ルールは守られたが「main 到達」が担保されず。worktree 運用下では commit ≠ 永続化
- 教訓: **KB doc は main 到達で初めて永続化。MEMORY に SSOT を書く条件は「同セッション中に main 反映を確認したこと」。選択的 cherry-pick 時は選択しなかった commit の行き先を同時に決める**

### [[lesson-preregistration-gate-mechanism-mismatch]]
**発見日**: 2026-04-24 | **修正**: 次 pre-reg 設計から反映
- 問題: MAFE 動的 exit BT (N=14,185) で 16 cells が ΔEV +0.54p (Welch/Fisher p=0, WF 同符号) を達成したが、Wilson WR lower > 53% の単一ゲートで SURVIVOR=0
- 症状: 48 cells 全てで wilson_lo < 35% → holdout で N を倍増しても構造的に 53% 到達不能
- 原因: cut-loss 機構 (WR 下げて loss magnitude 縮める型) に対し、対称 R:R 前提の "WR 上げて勝つ" 型の BEV gate を流用していた — 機構の作用方向と指標の方向が不整合
- 修正: 今 pre-reg は §6.2 を遵守 (遡及変更は HARKing 禁止)。次 pre-reg から "mechanism-gate alignment" sanity を §4 前に記述
- 教訓: **pre-reg の binding gate は、機構の作用方向と同じ軸の指標を選ばなければならない。cut-loss 型なら ΔCVaR / PF lower / mean-loss Wilson を使い、WR gate は win-rate 改善型に限定する**

## Related
- [[changelog]] — バージョン別変更タイムライン
- [[independent-audit-2026-04-10]] — 覆された判断の詳細
- [[edge-pipeline]] — Stage Gate（飛ばしてはいけない手順）

### [[lesson-conf-undefined-bug]]
**発見日**: 2026-04-14 | **修正**: v9.0 C1
- 問題: demo_trader.py L2974/2993/3035で `conf` 変数が未定義 → NameErrorで tick全体が中断
- 症状: RANGE+SELL, TREND_BULL+BUY, TREND_BEAR+BUY のシグナルが全て無音で消失。ログは「シグナル取得失敗」に誤分類
- 原因: `confidence` 変数を `conf` として参照（タイポ）
- 修正: `conf` → `confidence` に全箇所置換 + ログ文字列も修正
- 教訓: **変数名変更時は全参照箇所をgrepで確認する。新変数が既存フィルターで使われていないか検証する。**

### [[lesson-shadow-persistence-bug]]
**発見日**: 2026-04-16 | **修正**: v9.x
- 問題: FORCE_DEMOTED戦略がis_shadow=0でDBに書き込まれ、統計を汚染（114件）
- 症状: get_stats()でFORCE_DEMOTED戦略のトレードが非shadow扱い → PnL/WR/Kellyが実態より悪化
- 原因: open_trade() (L3890)でis_shadow書込み → 安全ネット(L4049)でis_shadow=True変更 → DB UPDATEなし。~160行の乖離
- 修正: (1) 安全ネット後にDB UPDATE追加 (2) 起動時マイグレーションで既存114件を修正
- 教訓: **DB書込み後にフラグを変更するロジックは、変更をDBに反映しないと無意味。書込みと後処理の順序を常に確認する**

### [[lesson-all-time-vs-post-cutoff-confusion]]
**発見日**: 2026-04-20 | **修正**: 判断プロトコル追加
- 問題: aggregate edge=-0.1348, strategy Kelly edge=-0.353 等を根拠に複数施策提案したが、全て all-time data 由来。post-cutoff Live N=14 EV=+0.36 (わずか正) が真の状態
- 原因: /api/demo/stats デフォルトが all-time、Risk dashboard の edge 計算ウィンドウ不明のまま使用、KB 確認を怠った
- 修正: 数値を信じる前に算出ウィンドウ確認、cutoff 明示指定、複数 source 比較前に filter を揃える
- 教訓: **All-time data は pre-cutoff 汚染を含むため Kelly/edge 判断に使ってはならない**

### [[lesson-user-challenge-as-signal]]
**発見日**: 2026-04-20 | **修正**: Challenge-Response Protocol 追加 ([[claude-harness-design]] 内)
- 問題: 同一セッション内でユーザー challenge を4回受け、各回で分析の欠陥を指摘されたが、challenge パターン自体を診断信号として扱わなかった。末に「次から気をつけます」と宣言し KB 未保存 = lesson-say-do-gap 再発
- 原因: Challenge を "修正の機会" として個別処理し、"構造欠陥の診断信号" として扱わなかった
- 修正: claude-harness-design.md に Challenge-Response Protocol 追加。trigger 発話別の強制応答、即 codify 原則
- 教訓: **ユーザーの challenge は自分の分析の診断信号。同セッション内反復は構造欠陥。「次から」は言行不一致、今すぐ KB に書け**

### [[lesson-late-stage-signal-override]]
**発見日**: 2026-04-16 | **修正**: v9.x
- 問題: vwap_mean_reversion/streak_reversalがSL/TP計算後にsignal方向を変更 → SL/TPが逆方向のまま + HTF Hard Blockをバイパス
- 症状: BUYなのにTPがentry下方(158.706→158.612)、0.3秒で即TP_HIT損失。HTF=bearなのにBUY発行
- 原因: compute_signal_daytrade()内の実行順序。SL/TP計算(L1707)→HTFブロック(L2464)→vwap/streak(L3092+)の順で、後段がSL/TPもHTFも無視
- 修正: (1) vwap/streak: signal変更後にSL/TP再計算 (2) 独立HTFチェック追加 (3) vwap: score上書き(旧方向のscore汚染防止)
- 教訓: **関数内で後段がsignal/SL/TPを変更する場合、前段の計算結果(SL/TP, HTF, score)との整合性を再確認する。直列処理の後段は前段の前提条件を壊しやすい**

### [[lesson-say-do-gap]]
**発見日**: 2026-04-13 | **修正**: ハーネスv2 原則0追加
- 問題: 「0.5秒でやる」と宣言→5分別スレッドを実装。「即時アクション」→数時間放置。繰り返し発生
- 原因: コンテキストウィンドウ内で中間タスクが割り込み、元の宣言を忘却。トラッキング仕組みなし
- 修正: ハーネス原則0(Say→Do→Verify)追加。TodoWriteでの宣言即タスク化を徹底
- 教訓: **「Xする」と言った瞬間にXを実行する。次のタスクに移る前にXの完了を確認する**

### [[lesson-resend-shadow-leak]]
**発見日**: 2026-04-20 | **修正**: v9.x hotfix (demo_db.py)
- 問題: `_resend_pending_oanda_trades()` が is_shadow フィルターなしで全 open trades を OANDA 送信
- 症状: is_shadow=1 の FORCE_DEMOTED/MTF-shadow 戦略に oanda_trade_id が設定される
- 原因: `get_open_trades_without_oanda()` SQL に `AND is_shadow=0` が欠如
- 修正: `AND is_shadow=0` 追加 (1行)
- 教訓: **補完送信パスは通常の OANDA 送信ガードと同じ is_shadow/is_promoted チェックを持つべき**

### [[lesson-sentinel-score-gate-gap]]
**発見日**: 2026-04-20 | **修正**: v9.x (task/priority1-sentinel-score-gate)
- 問題: Clean Slate後 Sentinel N=1 停滞。score_gate(score<0) が Sentinel 経路も一律ブロック → shadow すら蓄積できず
- 原因: spread_wide/spike は `_is_shadow_eligible` でバイパスしていたが、score_gate のみ Sentinel 非対称に厳しい
- 修正: score_gate に SCALP_SENTINEL ∪ UNIVERSAL_SENTINEL のバイパス追加。Live/FORCE_DEMOTED は従来通り
- 教訓: **Shadow経路のフィルターは「学習汚染リスク vs データ蓄積価値」で判断。is_shadow=1強制戦略はバイパスがデフォルト**

### [[lesson-sentinel-n-measurement-bug]]
**発見日**: 2026-04-20 | **修正**: v9.x (task/priority3-sentinel-n-measurement)
- 問題: UI で 62 戦略中 bb_squeeze_breakout のみ N=1 表示、他 61 戦略 N=0 (実態 shadow 1,466件)
- 原因: `_build_strategy_status_map` が `get_trades_for_learning` (is_shadow=0 固定) を使用 → Sentinel 統計が構造的に常にゼロ
- 修正: `get_shadow_trades_for_evaluation()` 新関数 (is_shadow=1 固定) + `/api/sentinel/stats` 新設
- 教訓: **is_shadow=0 フィルタは Kelly 学習用、Sentinel 監視用には別関数が必要。「見えない指標はゼロ」と誤認しないよう UI 側のソースを常に検証**

### [[lesson-kb-blind-pp-proposal]]
**発見日**: 2026-04-21 | **修正**: 提案撤回（コード変更未発生）
- 問題: shadow post-cutoff `engulfing_bb × EUR_USD` N=23 +EV を「未トラッキングの新エッジ → 即時PP登録」と提案。実態はFORCE_DEMOTED + EUR_USD PAIR_DEMOTED + KB page既存
- 原因: strategy提案前のKB照合（tier-master.md, strategies/*.md）を飛ばした。Edge Pipeline Stage 2→3 Gate 飛ばしを直前訂正したのに同セッション内で再発
- 教訓: **「shadow +EV が出た」は Edge Pipeline が動いている証拠。次の行動は KB を読むこと。読まずに「新エッジ発見」と結論するのは KB を飾り扱い**

### [[lesson-wr-only-fd-flag]]
**発見日**: 2026-04-21 | **修正**: `tools/bayesian_edge_check.py` FD_FLAG に `mean_pnl ≤ 0` AND 条件追加
- 問題: 初版 FD_FLAG (`P(WR>BEV)<0.10 AND n≥20`) が bb_squeeze_breakout × USD_JPY を誤陽性で FD 判定。BT N=43 WR=74.4% PF=1.818 で PAIR_PROMOTED 維持確定セルを「止血候補」扱いする矛盾
- 原因: 判定式が対称 R:R (=1:1) を暗黙前提。BO / reversion 系の高 R:R 戦略は WR<BEV でも mean_pnl>0 が成立
- 修正: FD_FLAG に `mean_pnl ≤ 0` を AND 追加 → 11 FD_FLAG → 10 FD_FLAG (真陽性のみ)
- 教訓: **止血判定は EV 軸で行う。WR は補助指標。BEV_WR は対称 R:R 近似であり、高 R:R 戦略にそのまま適用すると正エッジを誤殺する**

### [[lesson-backfill-task-pivot-2026-04-21]]
**発見日**: 2026-04-21 | **修正**: 判断のみ (コード変更なし)
- 問題: `REGIME_ADAPTIVE_FAMILY` 拡張タスク実装中に前提破壊 (instrument×regime 交絡, BT-Live 乖離は市場遷移原因). さらに Phase 3 で shadow contamination による誤診発覚 (LIVE vs SHADOW 混同)
- 症状: 当初タスクは意思決定に使えない. Phase 2 で「全戦略崩壊」と結論したが Phase 3 で LIVE post-Cutoff は実際黒字 (+5 pips) と判明. [[lesson-shadow-contamination]] の同じ間違いを ad-hoc 分析で再発
- 原因: (a) タスク前提検証不足 (b) is_shadow フィルタなしで LIVE + SHADOW を合算
- 修正: REGIME_ADAPTIVE 拡張は凍結. P0 = BT 摩擦 Tier 1 (レジーム判定の unfreeze). 誤った「range_tight 止血」「Gate leak 調査」は削除
- 教訓: **(1) ユーザー challenge は diagnostic depth 指示 + 事実訂正機会. (2) Live trades 解析時 is_shadow 分布を必ず print, 混在なら別集計. (3) 「全戦略 losing」等の極端結論が出たら shadow contamination を疑う**

### [[lesson-vwap-slope-label-inversion-2026-04-23]]
**発見日**: 2026-04-23 | **修正**: `modules/massive_signals.py` (label 観察化, conf_adj は前commit で中立化済)
- 問題: `VWAPスロープ rising/falling` ラベル付き trades が WR -7.0pp 劣る (N=1647, TF -13.3, MR -4.1)
- 原因: VWAP 短期勾配 = モメンタム継続、という直感仮説。実データは mean reversion 兆候
- 修正: 断定ラベル `"VWAPスロープ rising"` → 観察表記 `"[observed] vwap_slope=rising"`
- 教訓: **label の直感的正しさと market calibration は別問題。必ず has/no × WR 実測で verify**

### [[lesson-mtf-category-dependent-calibration-2026-04-23]]
**発見日**: 2026-04-23 | **修正**: KB文書化 + Layer 1 boost 要ユーザー review
- 問題: MTF aligned が **TF で -7.5pp 逆校正、MR で +10.8pp 正校正** — category 依存
- 原因: 既存の boost が category-naive (全体一律 boost)、aggregate では打ち消し合って見えていた
- 修正: Label audit で category 分解が必須と確立。`app.py:8869-8878` Layer 1 `大口方向一致` score *= 1.15 は active のまま (要 user confirm)
- 教訓: **Aggregate label × WR だけでなく category × label × WR の 2D を常に見る。aggregate 0 でも +11/-7 が打ち消している可能性**
- **訂正 (同日)**: [[quant-validation-label-audit-2026-04-23]] で Bonferroni 後 TF Δ=-8.7pp p=0.36 / MR Δ=+10.7pp p=0.012 → **両方 α=1e-3 未通過**。MTF category dependence は仮説レベル、確立していない

### [[lesson-premature-neutralization-2026-04-23]]
**発見日**: 2026-04-23 | **修正**: 訂正 KB + pre-registration 作成
- 問題: label audit で Δ WR ≤ -5pp を「逆校正」と断定し 3 件 cosmetic 変更を commit。Bonferroni 後に生存するのは `方向一致` のみ
- 原因: Δ threshold 一次検定で止まり、Fisher exact p / Bonferroni / WF までやり切らなかった (`feedback_partial_quant_trap` の promotion 側では守っていた基準を逆校正判定で適用失敗)
- 修正: [[quant-validation-label-audit-2026-04-23]] で全 hypothesis を Bonferroni 補正 / [[pre-registration-label-holdout-2026-05-07]] で holdout criteria を pre-register
- 教訓: **促進判定 (Kelly)も逆校正判定 (Bonferroni) も同じ統計厳格さで行う。Δ だけで断定しない**

### [[lesson-cell-audit-bt-required-2026-04-27]]
**発見日**: 2026-04-27 | **修正**: C1-PROMOTE lot 0.05→0.01 縮小 + Pre-reg LOCK 改訂
- 問題: Q1' Cell Edge Audit で fib_reversal × Tokyo × q0 × Scalp が Bonferroni p=0.0007 で有意と判定し 0.05 lot Live promote。KB 未読のまま実装 → 既存 BT cache で USD_JPY scalp aggregate が 180d EV=-0.308 negative と判明
- 原因: KB 必読プロトコル (CLAUDE.md) を 5 連続違反。fib_reversal の FORCE_DEMOTED (Recovery Path Active) 状態 + 180d BT 符号反転履歴 を確認せず、cell-conditional BT も走らせなかった
- 修正: lot 0.05 → 0.01 (Recovery Path SENTINEL 整合) / lesson 作成 / cell promote の 3 段階防御プロトコル明文化
- 教訓: **Cell-level 統計分析だけで Live promote するな。KB 必読 + cell-conditional 180d BT + Recovery Path lot サイズ の 3 段階防御を全段クリアして初めて promote 可**

### `[[lesson-validity-check-pins-proxy-2026-09-02]]`
**発見日**: 2026-09-02 | **修正**: 妥当性チェックの設計是正 (コード変更なし)
- 問題: pre-reg の妥当性チェックが「再構成が engine と一致するか」という**性質**でなく、「今日の exempt 集合に入っているか」という**時変の代理**を pin していた
- 症状: 違反 104 行を検出し、字義どおりなら研究中止だった (実際は再構成が正しく、チェックが誤り)
- 修正: 読み出し経路のコード同一性で直接検証 + 違反行の時系列分解 (2026-08 で 0/12)
- 再発: PR #209 の「構造 pin は性質を書け」と同型 = **通算 2 領域目** (今度は統計の妥当性チェック側)

### `[[lesson-prefork-master-must-not-touch-db-2026-09-22]]`
**発見日**: 2026-09-22 | **修正**: DailyReview を serving process へ defer + `/healthz/http` health check (rule:R3)
- 問題: Render の gunicorn は app.py を master で import し直後に fork する。import 時に起動した DailyReview スレッドが 0 時台起動で SQLite を回している最中に fork → worker が SQLite mutex を locked のまま継承 → DB を触る全 HTTP ルートが永久ハング
- 症状: HTTP 全盲 3h19m〜3h31m × 3 回 (09-12 / 09-15 / 09-22)。engine は master で生存 = 「engine 生存」と「HTTP 生存」は別プロセスの別 estimand
- 修正: import 時スレッド起動を廃し heartbeat 経路で起動 (§11 と同型) / HTTP health check で数分検知 / 検知器を read-timeout と接続失敗で分離 / 生成器は原因を書かない
- 再発: [[e1-positioning-ingest-2026-07-14]] §11 (network thread、2026-07-16) と**同じ fork 問題の DB 側** = 「対称に処置せよ」の 3 例目
- 教訓: **pre-fork サーバの master では import 時スレッドを一切起動しない (network も DB も)。HTTP 層の生死はプロセス・エンジンと別に測り、外部には失敗クラスだけを渡す**

### `[[lesson-script-entrypoint-import-silently-empty-2026-12-06]]`
**発見日**: 2026-12-06 | **修正**: `tools/shadow_promote_r2_alert.py` に project root の `sys.path` 挿入 + registry 不読込の fail-loud 化 + subprocess 陽性対照 (rule:R3)
- 問題: 6h cron の R2 alert は `python3 tools/...` 起動で `sys.path[0]` = `tools/` のため `modules.shadow_demote_registry` を import できず、`except Exception` が registry を空集合に変換。「Missing CRITICAL cells」= CRITICAL 全件
- 症状: 2026-05-08 → 12-05 の **762/762 報告**で Missing = CRITICAL 件数 (不一致 0)。PR #401 で demote した 3 セルが merge 後の alert でも Missing に並び、[[r2-shadow-demote-2026-12-05]] §7 の実効読み手「5 → 1」は到達不能だった。判定本体 (N / EV / severity) と Discord 本文は無傷
- 修正: root を `sys.path` へ / `registry_readable` + エラー文字列を JSON・markdown に露出し `missing` は「不明」(空) / `Registry cells` `Already registered` を本文に / 不読込は exit 1 / subprocess pin (cwd=tools、root 除外) で修理前 FAIL を実測
- 再発: 読み手空振り 4 形状目 (MEMORY `project_review_gate_vacuous_2026_09_11` の 3 形状 + 「import 失敗を空に折り畳む」)。[[lesson-validity-check-pins-proxy-2026-09-02]] と同じ「pin が通る理由を言えない」型
- 教訓: **cron 起動の tool は起動されるとおり (subprocess・同じ cwd) に pin する / 外部資源の読込失敗を空に折り畳まず、読めた証拠 (件数) を出力本文に置く / 「次 alert で X → Y」と書く前に、その読み手が過去に一度でも変化した記録を探す**
