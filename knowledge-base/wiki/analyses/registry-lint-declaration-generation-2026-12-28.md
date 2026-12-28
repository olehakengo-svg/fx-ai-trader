# registry lint 検査宣言の評価器からの導出 — 手写し定数の突合器 (2026-12-28)

**rule:R3** — 構造欠陥への即応。365日BT 不要 (取引ロジック非接触、監視インフラの authoring lint のみ)。
**根拠**: registry entry `registry-lint-declaration-generation` (2026-09-10 起票、期日 2026-12-31) / [[pr-review-gate-2026-09-08]] 9 巡目「lint は評価器の写しではなく、評価器と同じ呼び出しをせよ」/ [[process-meta-audit-2026-09-07]] §4.2 R3 (estimand 宣言表 + CI 突合チェッカー) の適用先。
**執行**: autopilot 2026-12-28 (月、固定日 entry ゼロの空き run、期日 3 日前倒し)。

## 1. 何を作ったか

| 成果物 | パス | 役割 |
|---|---|---|
| 導出器 + 突合器 | `tools/prereg_lint_declarations.py` | 評価器 (`tools/prereg_trigger_watch.py::_evaluate_trigger_impl` とその呼び先) の **AST** から検査宣言を導出し、同ファイルの手写し定数と突合 |
| lint 同梱 | `tools/prereg_trigger_watch.py::lint_registry` → `lint_declarations_safe` | `--lint` / `scripts/check.py` (pre-commit) / Tier-A cron の lint 経路で毎回突合。突合器自身が動かない場合は**空に畳まず**違反として名乗る |
| pin | `tests/test_prereg_lint_declarations.py` (25 本) | 実評価器 ⇄ 実宣言表の整合 1 本 + 導出結果の構造 pin + **陽性対照 17 本** (評価器側 7 + 連鎖 3 + 解けない形 1 + optional 中間 2 / 宣言表側 4) + fail-loud + cron 起動形 (sys.path[0] = tools/) の subprocess 2 本 |

実行結果 (2026-12-28): `type 11 / field 59 / 違反 0 件` — 導出が 09-10 以降 18 巡で積み上がった手写し宣言表を**全て再現**した (= 手写しは現時点で正しい。恒久解の価値は「次に乖離したとき」にある)。

## 2. なぜ (問題の型)

lint の `NUMERIC_FIELDS` / `STRING_FIELDS` / `BOOL_FIELDS` / `REQUIRED_FIELDS_BY_TYPE` / `OPTIONAL_FIELDS_BY_TYPE` / `DATE_FIELDS` / … は、評価器の `float(trig["threshold"])` や `trig.get("instrument", "")` を**人が読んで写した**定数である。PR #227 では同一家系の写し漏れが 11 巡にわたり計 25 件出た ([[pr-review-gate-2026-09-08]])。写しは原理的に評価器と乖離し続けるので、1 件ずつの修正では終わらない。9 巡目で「評価器と同じ関数を lint でも呼ぶ」に転換したが、**どの field がどの型か**は依然手書きだった。

R2 alert 読み手の 762/762 黙殺 ([[r2-alert-apply-demote-reader-vacuous-2026-12-06]]) と同じく、「通っている lint」が「正しい lint」の証拠にならない状態を、SSOT (評価器) からの導出 + 突合に置き換える。

## 3. 導出 (code derivation)

### 3.1 構造的に決まるもの (導出する)

| 宣言 | 評価器側の事実 (AST) | 導出規則 |
|---|---|---|
| type 一覧 / `MACHINE_EVALUABLE_TYPES` | dispatch の `ttype == "x"` / `ttype in (...)` 分岐 | 分岐条件の文字列定数。機械評価型 = 分岐内で 1 つ以上**添字**する type (info 系は `.get` のみ) |
| `REQUIRED_FIELDS_BY_TYPE` | `trig["k"]`、alias (`src = trig["source"]`) 経由の `src["match"]`、関数 param への束縛先での `spec["path"]` | 添字 = 欠けると KeyError。dotted (`source.path`) まで追う |
| `OPTIONAL_FIELDS_BY_TYPE` | `trig.get("k", default)` | `.get` = 任意。META (`id`/`doc`/`message`/`condition`/`reachability`/…) は除く |
| `NUMERIC_FIELDS` / `INT_FIELDS` / `BOOL_FIELDS` | `float(x)` / `int(x)` / `bool(x)` の第 1 引数 (dispatch 内 or 束縛先 param) | 型強制の関数名そのもの |
| `ENUM_FIELDS` / `EXACT_INT_FIELDS` | `trig.get("match") == "prefix"`、`== 0` | 定数との `==` 比較の右辺集合。全て int なら EXACT_INT |
| `DATE_FIELDS` / `LEXICAL_DATE_FIELDS` | 束縛先 param が `today` (or `str(...)[:10]`) と**順序比較** / `datetime.fromisoformat(param)` | 順序比較 = 辞書順 date、fromisoformat = パース date。順序比較の相手は `today` / `str(...)` に限定 (`count >= n_decide` を date にしない) |
| `DATE_SENTINELS_BY_FIELD` / `SENTINEL_OK_TYPES` / `DEADLINE_CONSUMING_TYPES` | `deadline != "no-deadline"` (文字列定数との `!=`) / その評価器を呼ぶ type / `deadline` を読む type | 比較の右辺 / 呼び出し関係 |
| `NESTED_SPEC_ALLOWED_KEYS` | 束縛先 param への `spec["k"]` / `spec.get("k")` | dict として添字される field の子キー集合 |
| `COLLECTION_ELEMENT_FIELDS` | `for chk in checks` / 内包表記の要素 var への `chk["k"]` / `chk.get("k")`、要素 var を渡した先 (`_csv_row_predicate(r, c)`) の param | 走査される field の要素キー集合 + 添字/任意 |
| `EMPTY_OK_FIELDS` / `EMPTY_ENTRY_TYPE_OK_TYPES` | 束縛先 param の `if param:` / `if param and ...` ガード (bool 強制は除く) | **lint の許容 ⊆ 評価器のガード** (向きあり、§3.3) |
| `STRING_FIELDS` | 消費される scalar leaf − 数値/bool/enum/dict/list − META − 専用検査 | 残余。`since` は date かつ string (評価器は文字列として API に渡しつつ info では parse する) |

束縛の追跡: dispatch の呼び出し `evaluate_X(fetch_Y(trig["a"], instrument=trig.get("b", "")), int(trig["c"]), ...)` で、引数 (型強制を剥がした後) が registry field なら呼び先の param 名に束縛し、その関数内で (i) dict 添字 / get、(ii) 走査、(iii) 順序比較 / fromisoformat / `!=` 定数、(iv) truthiness ガード、(v) さらに別の module 関数へ素通し (位置/keyword) を再帰で追う (深さ上限 6、(関数, param) の visited 集合)。例: `mode=trig.get("mode", "")` → `fetch_shadow_count(mode)` → `fetch_trades_window(mode=mode)` → `if mode:` = ワイルドカード。

### 3.2 意味論 (導出しない、手書きのまま)

`INT_MIN` / `FLOAT_MIN_EXCLUSIVE` / `FLOAT_MIN_INCLUSIVE` (下限の意味)、`SHAPE_IF_NONEMPTY` (OANDA 銘柄の形、URL の絶対パス)、`HISTORICAL_MODES`、`ALTERNATIVE_FIELDS_BY_TYPE` / `EXCLUSIVE_ELEMENT_GROUPS` の**選択** (「key か prefix のどちらか」は `if prefix:` 分岐の意味を読む必要がある)。これらは **group のキーを評価器が実際に読む**ことだけ突合する。

### 3.3 突合の向き (原則: lint は評価器より厳しくてよいが、緩くてはならない)

| 宣言 | 向き | 根拠 |
|---|---|---|
| 添字 field | **等しい** | 欠けると KeyError (09-08 の 51 件停止)、余ると正当な entry を拒否 |
| `.get` field | **等しい** (明示例外あり) | 余ると「allowlist にあるのに評価器が読まない」= 綴りが正しくても黙って無視 (14 巡目)。欠けると正当な entry を拒否 |
| 型強制 / enum / date / sentinel / 要素キー | **等しい** | 写し違いそのもの |
| 空文字許容 | **lint ⊆ 評価器** | 評価器がガードしない field の空文字を lint が通すと `startswith("")` で母集団が全件になる (10 巡目)。逆 (評価器は空を許すが lint は拒否 — info の `deadline: ""`) は authoring 衛生として厳しい側を許容 |

### 3.4 明示例外 (名前 + 理由、`tools/prereg_lint_declarations.py` 冒頭)

| 例外 | 内容 | 検証 |
|---|---|---|
| `DECLARED_UNCONSUMED_OPTIONAL` | `artifact_presence` / `data_coverage` / `csv_row_match` の `deadline` = 台帳上の目安、評価器は読まない | 例外が `OPTIONAL_FIELDS_BY_TYPE` に実在すること (宙に浮いた例外を落とす) |
| `EXTERNAL_READER_FIELDS` | `outcome_lock` = 評価器は読まないが `tools/cell_deepdive_audit.py` の P-10 redaction が `is False` で読む | 読み手ファイルが field 名を含むこと (grep レベル、[[estimand-declaration-system-2026-09-10]] と同方式) |
| `ELEMENT_SPECIAL_CHECKS` | `op` (= `_CSV_OPS` membership) / `value` (= `_scalar_predicate_reason`) は宣言表でなく専用検査 | 検査関数名が lint 側コードに存在 + 評価器が消費していること |
| `STRING_LIST_DECLARED` | `label_columns` は list[str] — list-性は「走査される」事実までしか AST から取れない | 消費されていること |

## 4. 陽性対照 (突合器が「見ている」証拠)

評価器 source を 1 箇所だけ改変して注入 (実ファイル非接触):

| # | 改変 (評価器側) | 報告される乖離 |
|---|---|---|
| 1 | live_count_decision に `mode=trig.get("mode", "")` を追加 | `type=live_count_decision: 任意 field が不一致 … 'mode'` |
| 2 | `float(trig["threshold"])` → `int(...)` | `INT_FIELDS 不一致 … threshold` |
| 3 | deadline_info に `trig["grace_days"]` を追加 | `type=deadline_info: 添字 field が不一致 … grace_days` |
| 4 | manual_info の `deadline != "no-deadline"` を削除 | `DATE_SENTINELS_BY_FIELD 不一致` |
| 5 | `chk["key"]` → `chk["kye"]` | `checks[] の要素キーが不一致 … kye` |
| 6 | count_matching の `if instrument:` ガードを削除 | `lint は ['instrument'] の空文字を許すが評価器は truthiness でガードしない` |
| 7 | 新 type `grace_info` を lint 仕様なしで追加 | `type 集合が不一致 … grace_info` |

宣言表側: allowlist に `instrumnt` を足す (14 巡目の再現) / `REQUIRED` から `deadline` を落とす / `STRING_FIELDS` から `endpoint` を落とす / `EMPTY_ENTRY_TYPE_OK_TYPES` を shadow 系へ緩める — いずれも名指しで落ちる。fail-loud: dispatch が無い source は `RuntimeError`、`lint_registry` 内で突合器が例外なら「実行不能」の違反 1 件 (空集合に畳まない)。

cron 起動形: `python3 tools/prereg_trigger_watch.py --lint` は `sys.path[0] = tools/` で `tools.` パッケージが見えず、初回実装では突合が「実行不能」になった (12-06 の R2 alert 読み手と同じ経路、[[lesson-script-entrypoint-import-silently-empty-2026-12-06]]) — fail-loud 設計がその場で検出。root を sys.path に明示し、subprocess pin で cron と同じ起動形を固定。

## 5. 限界 (明示)

- 導出は **構文パターン**に依存する (`trig["k"]` / `trig.get("k")` / 連鎖 `trig["a"]["b"]` / `float(...)` / `for v in param` / `if param:` / `today > param` / `fromisoformat(param)`)。registry を読んでいるのに dotted に解けない形 (非定数キー `trig[var]`、属性経由 `trig.items()`、`**trig` 展開) は **「突合できない」の違反として名指し**する (「検査した」と言わない、Codex P2 PR #443)。評価器が別の書き方 (例: `operator.itemgetter`、`getattr`) に変わると「読まない」と導出され、**lint 側が余計**として落ちる = 気付く方向 (黙って通る方向ではない)。
- 🔑 **Codex P2 (PR #443、初回実装の盲点)**: alias を経ない連鎖 `int(trig["source"]["lag_days"])` を内側の `trig["source"]` しか認識せず、入れ子キーと型強制を**黙って落として違反 0 のまま**だった = 突合器自身が「通っている ≠ 正しい」の型を 1 つ抱えていた。`_resolve_chain` で連鎖を再帰的に解き (dispatch / 束縛先 / 要素 var の 3 経路)、中間 dict を添字 dict として記録。陽性対照 +4 (連鎖添字 / 連鎖 get / 束縛先の連鎖 / 解けない形 2 種)。
- 🔑 **Codex P2 2 巡目 (PR #443)**: 1 巡目の修正が連鎖の中間 dict を**無条件に required** に昇格させていた — `src = trig.get("source", {...})` (評価器は source 欠落を許す) でも宣言表 (source 必須) との突合が違反 0 を返し、宣言表を正しく optional に直すと逆に違反が出た。各段の presence は**その段のアクセス形** (`["k"]` / `.get`) から取り、子孫の添字で中間を昇格させない (`_chain_hops` / `_record_hops`)。陽性対照 +2。
- `since` が shadow_count_decision / live_count_decision では文字列として API に渡るだけで date 検証されないが、lint は `DATE_FIELDS` (全 type 共通) で検査する = lint が厳しい側。
- 意味論 (§3.2) は手書きのまま。下限や形の写し違いは本突合の対象外。
- 導出器のテストは実評価器 source の改変で行うため、評価器のリファクタで改変点の文字列が変わると陽性対照の `assert SRC.count(old) == 1` が落ちる (= 陽性対照の張り替えを要求する、意図どおり)。

## 6. 処分

- registry `registry-lint-declaration-generation` → **resolved 2026-12-28** (期日 12-31 の 3 日前倒し)。12-31 の固定日 readout は 6 本に減る ([[sprint-1122-close-review-2026-12-22]] §4 #2 の「×7」→「×6」)。
- shadow / live / tier / lot / Kelly / env / registry の判定値 **不変**。`modules/` `app.py` 非接触。評価器 (`_evaluate_trigger_impl` と `evaluate_*`) の**ロジックは不変** (lint 入口と注釈のみ)。
- 関連: [[pr-review-gate-2026-09-08]] 9 巡目 / [[estimand-declaration-system-2026-09-10]] / [[r2-alert-apply-demote-reader-vacuous-2026-12-06]] / [[lesson-script-entrypoint-import-silently-empty-2026-12-06]]
