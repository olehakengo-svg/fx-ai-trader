# 教訓: スクリプト起動の読み手は「起動されるとおりに」pin せよ — import 失敗の黙殺は「空」を「正常」に変える (2026-12-06)

**種別**: 監視 tool の構造欠陥 (write-only 検知器族、読み手空振り 4 形状目) / **発見**: autopilot 2026-12-06、[[r2-shadow-demote-2026-12-05]] §7 の実効確認
**関連**: [[r2-alert-apply-demote-reader-vacuous-2026-12-06]] / MEMORY `project_review_gate_vacuous_2026_09_11` / [[lesson-validity-check-pins-proxy-2026-09-02]]

## 何が起きたか

R2 alert (`tools/shadow_promote_r2_alert.py`、6h cron) の「Apply Demote Suggestion」は
registry `SHADOW_DEMOTED_CELLS` を import し、CRITICAL セルのうち未登録のものを `Missing` として出す設計。
cron は `python3 tools/<script>.py` で起動する = `sys.path[0]` は `tools/`。`import modules.*` は毎回
`ModuleNotFoundError` になり、`except Exception: existing = set()` がそれを**空の registry**に変換していた。
7 ヶ月 (2026-05-08 → 12-05)、**762/762 報告**で `Missing` = CRITICAL 全件。誰も気付かなかったのは、
(a) 出力が「それらしい」(CRITICAL セルが並ぶ)、(b) pytest は rootdir を `sys.path` に乗せるので pin は通る、
(c) Discord 本文には Missing が無い、の 3 つが揃っていたから。

## なぜ間違えたか

- **実行環境 ≠ test 環境**: pin は関数を直接呼ぶ。cron はスクリプトとして起動する。「import できるか」は後者でしか壊れない。
- **黙殺の方向が「安全側」に見えた**: registry が読めない → 「全部 Missing として提案」は保守的に見えるが、「demote 済み」と「未処置」の区別を消す = 読み手として**無情報**。
- 12-05 の §7 は「`missing_cells` 検査は synthetic cell で registry 非依存」と書いた — 既存 pin が `bb_rsi_reversion` を除外できていたのは registry が読めていたからで、依存していた。**pin が通っている理由を言えないなら、その pin は読めていない。**

## 教訓

1. **cron / workflow から起動する tool の pin は subprocess で、起動されるとおりの cwd・`sys.path` で 1 本置く** (陽性対照 = 本物の registry が読めること)。関数直呼びの pin だけでは import 経路は検査できない。
2. **外部資源 (registry / DB / API) の読込失敗を「空」に折り畳まない**。`readable=False` + エラー文字列を出力に載せ、出力本文に「読めた証拠」(件数) を置く。空集合が正常値と区別できない設計は write-only 検知器と同じ。
3. **読み手が「期待する変化」を書いたら、その読み手が過去に一度でも期待どおりに動いた記録があるか確認する** (762 本の履歴で Missing ≠ CRITICAL が 0 回 = 変化したことが無い読み手を信じていた)。「次 alert で 5 → 1」は、alert が 1 を print できる構造か先に確かめるべきだった。
4. 同族 scan を同じ PR で行う (`tools/*.py` で `modules` を import し `sys.path` 無し → 4 本、cron 起動は本件 1 本のみ)。

## 再発防止

- `tests/test_shadow_promote_r2_alert.py::test_apply_demote_suggestion_reads_registry_when_run_from_tools_dir` (subprocess、修理前コードで FAIL を実測)
- registry `r2-alert-apply-demote-reader-postfix-readout` (期日 12-07): 修理後の最初の alert が `Registry cells: 33` を print すること
