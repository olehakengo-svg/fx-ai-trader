# R2 alert「Apply Demote Suggestion」読み手の空振り — 762/762 報告で registry 未読 (2026-12-06、rule:R3)

> **rule:R3 (構造バグ、即時修理)**。取引挙動・live 転送・tier・Kelly・env は不変更。変更 = `tools/shadow_promote_r2_alert.py` の import 経路 + fail-loud 化 + test pin 4 本のみ。
> 発見経路: autopilot 2026-12-06 が [[r2-shadow-demote-2026-12-05]] §7 の実効読み手「次 alert の Missing CRITICAL cells 5 → 1」を確認しに行き、PR #401 merge (12-05 06:54Z) **後**の alert `raw/audits/shadow-promote-r2-alert-2026-12-05-1952.md` が demote 済み 3 セルを含む **Missing 4** を print していたことから逆算。

## 1. 何が起きていたか

- `r2-alert-scheduled.yml` は `python3 tools/shadow_promote_r2_alert.py --json --include-all-static --apply-demote` で起動する。Python はスクリプト実行時 `sys.path[0]` を**スクリプトのディレクトリ** (`tools/`) にするため、`from modules.shadow_demote_registry import SHADOW_DEMOTED_CELLS` は `ModuleNotFoundError: No module named 'modules'` になる。
- `build_apply_demote_suggestion` は `except Exception: existing = set()` でこれを**黙って空集合**にしていた。結果、`missing_cells` = 全 CRITICAL セル。
- GitHub Actions 12-05 19:52Z run (47562047018) の JSON: `"existing_cells": []` / `missing_cells` 4 本 (PR #401 merge 059cb82e9 は当該 checkout の祖先 = コードは最新、読めていないだけ)。
- ローカル再現 (修理前): `cd tools && python3 -c "import shadow_promote_r2_alert as t; t.build_apply_demote_suggestion([...])"` → `existing 0 / missing [cell]` + `ModuleNotFoundError`。pytest では rootdir が `sys.path` に乗るため既存 pin `test_apply_demote_suggestion_is_read_only_and_excludes_existing_registry_cells` は通る = **実行環境と pin の環境が違う** (synthetic cell で registry 非依存とも 12-05 §7 に書いていた — 依存している。registry が読めたから `bb_rsi_reversion` を除外できていた、pytest 下でだけ)。

## 2. 範囲 (全数)

`knowledge-base/raw/audits/shadow-promote-r2-alert-*.md` 763 本のうち「Apply Demote Suggestion」節を持つ **762 本全てで `Missing CRITICAL cells` = `CRITICAL:` 件数** (不一致 0 本)。初出 2026-05-08 05:37 (commit 0208ba854、`--apply-demote` 導入と同時) から 2026-12-05 19:52 まで **7 ヶ月、1 度も registry を読んでいない**。

| 期間 | 読み手の状態 |
|---|---|
| 2026-05-08 〜 2026-12-05 19:52Z | 空振り (existing 常に空、Missing = CRITICAL 全件) |
| 本 PR merge 後の最初の alert 〜 | 有効 (registry 33 セル読込、`Already registered` / `Missing` 分離) |

## 3. 何が壊れていなかったか (切り分け)

- 判定本体 (`aggregate_cells` の N / EV / WR / Wilson / PF、severity) は registry 非依存 = **過去の全 CRITICAL / WARN 判定と R2 batch 1〜3 の根拠は無傷**。batch 3 ([[r2-shadow-demote-2026-12-05]]) は All Cells 表の集計値だけで判定しており、Missing 行は使っていない。
- Discord 通知本文 (`send_discord_alert`) は CRITICAL セルの N / EV / WR のみで Missing を含まない = Discord 側の誤情報は無い。
- `is_shadow_demoted` gate (engine 側) は demo_trader からの通常 import で、本件と無関係 (PR #401 の test 37 本が pin)。
- 壊れていたのは「demote 済みかどうか」を alert が自分で答える部分だけ = **「このセルはもう止めた」が alert から読めない**状態が 7 ヶ月続いた。batch 2 以降 4 ヶ月の batch 空白 ([[r2-shadow-demote-2026-12-05]] §0) の一因でもある — demote 済みセルも未処置セルも同じ「Missing」で並び、未処置の目印にならなかった。

## 4. 修理 (本 PR)

1. `_PROJECT_ROOT` を `sys.path` に挿入 (スクリプト実行でも package import が通る)。
2. `build_apply_demote_suggestion(registry_loader=...)`: 読込失敗を **`registry_readable=False` + `registry_import_error` 文字列**で JSON / markdown に露出 (`⚠️ Registry unreadable ... missing list NOT computed`)、`missing_cells` は空 (「不明」であり「全件 missing」ではない)、stderr に WARNING。
3. markdown に `Registry cells` / `Already registered CRITICAL cells` を追加 — 「読めている」ことが報告自体から分かる (write-only 検知器の pin は性質で: [[lesson-validity-check-pins-proxy-2026-09-02]])。
4. `run()` の exit code: registry 不読込は CRITICAL 0 でも **1** (workflow の fail-loud step に乗る)。
5. pin (`tests/test_shadow_promote_r2_alert.py` +4): **陽性対照 = subprocess で `cwd=tools/`・project root を `sys.path` から除いて実行**し registry 33 セル以上が読めること (修理前コードで `existing 0` を実測 = counterfactual FAIL) / 読込失敗時の fail-loud (JSON・markdown・exit 1) / 登録済み CRITICAL が `Missing` に出ないこと。

## 5. 同族 (scan: `tools/*.py` で `modules` を import し `sys.path` 操作が無いもの)

| tool | 起動元 | 失敗時の挙動 | 処置 |
|---|---|---|---|
| `tools/shadow_promote_r2_alert.py` | cron (6h) | 黙って空集合 | **本 PR で修理** |
| `tools/be_lock_ab_monitor.py` | 手動 | `except Exception: None` (同型の黙殺、docstring の起動例 `python3 tools/...` で再現するはず) | ✅ **2026-12-07 修理** (autopilot、rule:R3): `_PROJECT_ROOT` を `sys.path` へ / `load_be_lock_trigger_table()` が `readable` / `error` を返す / 黙殺されていた `be_lock_eligible_count` (計算のみで未印字 = 誰も fold に気付けない構造) を `BE-lock trigger table: readable … / ⚠️ UNREADABLE` 行で印字 / 不読込は stderr WARNING + exit 1。pin: `tests/test_be_lock_ab_monitor.py` (tools/ cwd 陽性対照 / 修理を取り消した counterfactual = `ModuleNotFoundError` / fail-loud)。修理前の docstring 起動では `modules.demo_trader` が import 不能だった (counterfactual で実測) |
| `tools/ff_calendar_import.py` | 手動 | ImportError が素通り (loud) | 不要 |
| `tools/phase3_bt.py` | 手動 | `{"passed": False, "error": ...}` (loud) | 不要 |

cron 起動の他 6 tool (`nav_floor_projection` / `mof_statements_daily` / `kb_rescue_fold` / `rnb_shadow_demote_gate` / `mof_intervention_watch` / `rate_anchor_ingest`) は `sys.path` 操作あり、または `modules` 非依存。

## 6. 影響を受けた KB 記述の訂正

- [[r2-shadow-demote-2026-12-05]] §7「実効の読み手: 次 alert の Missing CRITICAL cells 5 → 1」— 修理前の alert では**到達不能**な読み手だった (本 doc で訂正、§7 に追記)。有効な読み手 = 本 PR merge 後の最初の alert で `Registry cells: 33` ∧ `Already registered CRITICAL cells` に demote 済みセルが入ること (registry `r2-alert-apply-demote-reader-postfix-readout`、期日 12-07)。
- 12-05 session log「(i) Missing CRITICAL cells 5 → 1」は同じ理由で読めない — 12-07 run は本 doc の読み手に差し替える。

## 7. 教訓 → [[lesson-script-entrypoint-import-silently-empty-2026-12-06]]

## 8. 関連

[[r2-shadow-demote-2026-08-05]] / [[r2-shadow-demote-2026-08-10]] / [[r2-shadow-demote-2026-12-05]] / MEMORY `project_review_gate_vacuous_2026_09_11` (読み手空振りの先行 3 形状) / [[lesson-validity-check-pins-proxy-2026-09-02]] / [[2026-12-06-session]]
