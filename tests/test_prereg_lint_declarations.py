"""評価器 ⇄ registry lint 宣言の突合器 (tools/prereg_lint_declarations.py) の pin。

背景 (registry `registry-lint-declaration-generation`、期日 2026-12-31):
lint の NUMERIC/STRING/BOOL/… は評価器の型強制の**手写し**で、PR #227 では
写し漏れが 11 巡 / 25 件出た。本テストは (a) 実評価器と実宣言表が整合する
こと、(b) 評価器側 / 宣言表側のどちらを 1 箇所改変しても**名指しで**乖離が
報告されること (陽性対照) を固定する。network なし、実ファイルは読むだけ。
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from tools import prereg_trigger_watch as ptw
from tools.prereg_lint_declarations import (
    DECLARED_UNCONSUMED_OPTIONAL,
    EVALUATOR_PATH,
    derive_declarations,
    lint_declarations,
    reconcile,
)

ROOT = Path(__file__).resolve().parent.parent
SRC = EVALUATOR_PATH.read_text(encoding="utf-8")


def _mutated(old: str, new: str) -> str:
    """評価器 source を 1 箇所だけ改変する (陽性対照用)。改変点は一意であること。"""
    assert SRC.count(old) == 1, f"陽性対照の改変点が一意でない: {old!r}"
    return SRC.replace(old, new)


def _tables(**overrides):
    """実宣言表を dict に写し、指定キーだけ差し替える (宣言表側の陽性対照用)。"""
    from tools.prereg_lint_declarations import _hand_tables
    t = _hand_tables(ptw)
    t.update(overrides)
    return t


# ── (a) 実評価器 ⇄ 実宣言表 ────────────────────────────────────────────

def test_real_evaluator_reconciles_with_hand_tables():
    assert lint_declarations() == []


def test_derivation_reproduces_the_hand_tables_structurally():
    """導出結果そのものを pin — 宣言表と独立に、評価器の読み方が変わったら気付く。"""
    d = derive_declarations(SRC)
    assert set(d["types"]) == set(ptw.REQUIRED_FIELDS_BY_TYPE)
    scd = d["types"]["shadow_count_decision"]
    assert scd["n_decide"]["coercions"] == ["int"]
    assert scd["closed_only"]["coercions"] == ["bool"]
    assert scd["dedup_violation"]["eq_values"] == [0]
    assert scd["match"]["eq_values"] == ["prefix"]
    assert scd["deadline"]["date_kinds"] == ["lexical"]
    assert scd["instrument"]["truthiness_guarded"] is True
    assert d["types"]["shadow_count_info"]["since"]["date_kinds"] == ["parsed"]
    assert d["types"]["info"]["deadline"]["sentinels"] == ["no-deadline"]
    ing = d["types"]["ingest_freshness"]
    assert ing["checks"]["iterated"] is True
    assert ing["checks[].max_age_hours"]["coercions"] == ["float"]
    assert ing["checks[].min_keys"]["coercions"] == ["int"]
    csv = d["types"]["csv_row_match"]
    assert csv["source"]["subkeys"] is True
    assert csv["source.match[].op"]["presence"] == ["optional"]
    assert csv["source.match[].column"]["presence"] == ["required"]
    assert set(d["common"]) == {"id", "type", "doc", "message"}


def test_registry_lint_entry_point_includes_the_reconciliation(monkeypatch):
    """`--lint` / scripts/check.py が通る lint_registry に突合が同梱される。"""
    import tools.prereg_lint_declarations as decl
    monkeypatch.setattr(decl, "lint_declarations", lambda: ["INJECTED 乖離"])
    assert "INJECTED 乖離" in ptw.lint_registry([])


def test_reconciliation_failure_is_reported_not_swallowed(monkeypatch):
    """突合器が動かない = 空集合ではなく違反 (「突合した」と区別する)。"""
    import tools.prereg_lint_declarations as decl

    def boom():
        raise RuntimeError("AST 形状が変わった")
    monkeypatch.setattr(decl, "lint_declarations", boom)
    errs = ptw.lint_registry([])
    assert len(errs) == 1 and "実行不能" in errs[0] and "AST 形状" in errs[0]


def test_registry_lint_cli_runs_the_reconciliation_as_cron_launches_it():
    """`python3 tools/prereg_trigger_watch.py --lint` (sys.path[0] = tools/) でも
    突合が**実行され** (実行不能の違反ではなく) 0 件で exit 0。"""
    r = subprocess.run([sys.executable, "tools/prereg_trigger_watch.py", "--lint"],
                       cwd=ROOT, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr
    assert "実行不能" not in r.stderr
    assert "評価器⇄宣言突合" in r.stdout and "0 件" in r.stdout


def test_cli_exit_zero_on_real_tree():
    r = subprocess.run([sys.executable, "tools/prereg_lint_declarations.py"],
                       cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    assert "違反 0 件" in r.stdout


# ── (b) 陽性対照: 評価器側の改変 ────────────────────────────────────────

def test_positive_control_evaluator_reads_a_field_the_allowlist_lacks():
    """14 巡目の型: 評価器が読むのに allowlist に無い (正当な entry を拒否)。
    逆向き (allowlist にあるが読まない) は宣言表側の対照で見る。"""
    src = _mutated(
        'reasons_marker=trig.get("reasons_marker", ""),',
        'reasons_marker=trig.get("reasons_marker", ""),\n'
        '                             mode=trig.get("mode", ""),')
    errs = reconcile(derive_declarations(src), ptw)
    assert any("type=live_count_decision" in e and "任意 field" in e
               and "'mode'" in e for e in errs), errs


def test_positive_control_evaluator_changes_a_coercion():
    """float → int の写し違い (9 巡目の型) を INT/NUMERIC の両方で名指しする。"""
    src = _mutated('float(trig["threshold"])', 'int(trig["threshold"])')
    errs = reconcile(derive_declarations(src), ptw)
    assert any("INT_FIELDS" in e and "threshold" in e for e in errs), errs


def test_positive_control_evaluator_subscripts_a_new_required_field():
    src = _mutated('res = evaluate_deadline_info(trig["deadline"], today)',
                   'res = evaluate_deadline_info(trig["deadline"], today)\n'
                   '        _ = trig["grace_days"]')
    errs = reconcile(derive_declarations(src), ptw)
    assert any("type=deadline_info" in e and "添字 field" in e
               and "grace_days" in e for e in errs), errs


def test_positive_control_evaluator_drops_the_sentinel():
    src = _mutated('if deadline and deadline != "no-deadline" and today > deadline:',
                   'if deadline and today > deadline:')
    errs = reconcile(derive_declarations(src), ptw)
    assert any("DATE_SENTINELS_BY_FIELD" in e for e in errs), errs


def test_positive_control_evaluator_renames_an_element_key():
    src = _mutated('check_key(chk["key"], max_h)', 'check_key(chk["kye"], max_h)')
    errs = reconcile(derive_declarations(src), ptw)
    assert any("checks[]" in e and "kye" in e for e in errs), errs


def test_positive_control_evaluator_drops_a_truthiness_guard():
    """lint が空文字を許す field は評価器が truthiness でガードしていなければ
    ならない (空文字が startswith('') に流れると母集団が全件になる)。"""
    src = _mutated(
        '    if instrument:\n'
        '        trades = [t for t in trades if t.get("instrument") == instrument]\n',
        '    trades = [t for t in trades if t.get("instrument") == instrument]\n')
    errs = reconcile(derive_declarations(src), ptw)
    assert any("空文字" in e and "'instrument'" in e for e in errs), errs


def test_positive_control_evaluator_adds_a_type_without_lint_spec():
    src = _mutated('    elif ttype == "deadline_info":',
                   '    elif ttype == "grace_info":\n'
                   '        res = evaluate_deadline_info(trig["deadline"], today)\n'
                   '    elif ttype == "deadline_info":')
    errs = reconcile(derive_declarations(src), ptw)
    assert any("type 集合が不一致" in e and "grace_info" in e for e in errs), errs


def test_derivation_fails_loud_when_the_dispatch_is_missing():
    with pytest.raises(RuntimeError, match="_evaluate_trigger_impl"):
        derive_declarations("def other():\n    return 1\n")


# ── (b') 陽性対照: 宣言表側の改変 ──────────────────────────────────────

def test_positive_control_allowlist_names_a_field_the_evaluator_ignores():
    """綴りが正しくても評価器が読まない field は黙って無視される (14 巡目)。"""
    opt = dict(ptw.OPTIONAL_FIELDS_BY_TYPE)
    opt["shadow_count_decision"] = opt["shadow_count_decision"] | {"instrumnt"}
    errs = reconcile(derive_declarations(SRC), _tables(OPTIONAL_FIELDS_BY_TYPE=opt))
    assert any("type=shadow_count_decision" in e and "instrumnt" in e for e in errs), errs


def test_positive_control_required_table_drops_a_subscripted_field():
    req = dict(ptw.REQUIRED_FIELDS_BY_TYPE)
    req["deadline_info"] = ()
    errs = reconcile(derive_declarations(SRC), _tables(REQUIRED_FIELDS_BY_TYPE=req))
    assert any("type=deadline_info" in e and "添字 field" in e for e in errs), errs


def test_positive_control_string_table_misses_a_consumed_field():
    errs = reconcile(derive_declarations(SRC),
                     _tables(STRING_FIELDS=ptw.STRING_FIELDS - {"endpoint"}))
    assert any("STRING_FIELDS" in e and "endpoint" in e for e in errs), errs


def test_positive_control_empty_ok_table_is_looser_than_the_evaluator():
    """lint が評価器より緩い向き (entry_type の空を shadow 系で許す) を落とす。"""
    errs = reconcile(derive_declarations(SRC),
                     _tables(EMPTY_ENTRY_TYPE_OK_TYPES=frozenset(
                         {"live_count_decision", "shadow_count_decision"})))
    assert any("type=shadow_count_decision" in e and "entry_type" in e
               and "空文字" in e for e in errs), errs


def test_declared_exceptions_are_anchored_to_the_tables():
    """例外 (評価器が読まない optional) は宣言表に実在する field だけを名指しする。"""
    for t, exc in DECLARED_UNCONSUMED_OPTIONAL.items():
        assert set(exc) <= set(ptw.OPTIONAL_FIELDS_BY_TYPE[t]), (t, exc)
    opt = dict(ptw.OPTIONAL_FIELDS_BY_TYPE)
    opt["artifact_presence"] = frozenset()
    errs = reconcile(derive_declarations(SRC), _tables(OPTIONAL_FIELDS_BY_TYPE=opt))
    assert any("宙に浮いている" in e for e in errs), errs


# ── (c) Codex P2 (PR #443): alias を経ない連鎖アクセス / 解けない形 ─────────

def test_positive_control_chained_subscript_without_alias_is_followed():
    """`int(trig["source"]["lag_days"])` は内側の trig["source"] だけでなく
    入れ子キー + 型強制まで導出される (以前は黙って落ちて違反 0 のままだった)。"""
    src = _mutated(
        '        src = trig["source"]\n        res = evaluate_csv_row_match(',
        '        src = trig["source"]\n        _ = int(trig["source"]["lag_days"])\n'
        '        res = evaluate_csv_row_match(')
    d = derive_declarations(src)
    csv = d["types"]["csv_row_match"]
    assert csv["source.lag_days"]["presence"] == ["required"]
    assert csv["source.lag_days"]["coercions"] == ["int"]
    errs = reconcile(d, ptw)
    assert any("type=csv_row_match" in e and "添字 field" in e
               and "source.lag_days" in e for e in errs), errs
    assert any("入れ子 spec" in e and "lag_days" in e for e in errs), errs
    assert any("INT_FIELDS" in e and "lag_days" in e for e in errs), errs


def test_positive_control_chained_get_is_followed():
    src = _mutated(
        '        src = trig["source"]\n        res = evaluate_csv_row_match(',
        '        src = trig["source"]\n        _ = trig.get("source", {}).get("lag_days")\n'
        '        res = evaluate_csv_row_match(')
    d = derive_declarations(src)
    assert d["types"]["csv_row_match"]["source.lag_days"]["presence"] == ["optional"]
    errs = reconcile(d, ptw)
    assert any("入れ子 spec" in e and "lag_days" in e for e in errs), errs


def test_positive_control_chained_subscript_inside_a_bound_function():
    """束縛先 (fetch_data_coverage_max の spec) での連鎖も解く。"""
    src = _mutated('    path = root / spec["path"]\n    if not path.exists():\n        return None\n    try:\n        import pandas as pd',
                   '    path = root / spec["path"]\n    _ = spec["extra"]["x"]\n    if not path.exists():\n        return None\n    try:\n        import pandas as pd')
    d = derive_declarations(src)
    dc = d["types"]["data_coverage"]
    assert dc["source.extra.x"]["presence"] == ["required"]
    assert dc["source.extra"]["subkeys"] is True
    errs = reconcile(d, ptw)
    assert any("type=data_coverage" in e and "添字 field" in e
               and "source.extra.x" in e for e in errs), errs


def test_unsupported_access_shapes_are_reported_not_treated_as_checked():
    """非定数キー / 属性経由 / ** 展開で registry を読む形は「突合できない」と名指しする。"""
    src = _mutated('res = evaluate_deadline_info(trig["deadline"], today)',
                   'res = evaluate_deadline_info(trig["deadline"], today)\n'
                   '        _ = trig[ttype]\n        _ = list(trig.items())')
    d = derive_declarations(src)
    assert len(d["unsupported"]) == 2, d["unsupported"]
    errs = reconcile(d, ptw)
    assert sum("突合できない" in e for e in errs) == 2, errs
    assert any("非定数キー" in e for e in errs) and any("属性経由" in e for e in errs)
    assert derive_declarations(SRC)["unsupported"] == []


def test_optional_intermediate_dict_keeps_its_get_presence():
    """`src = trig.get("source", {...})` なら source は optional のまま (子孫の添字で
    required に昇格させない)。宣言表を optional に直せば違反 0 になる (Codex P2 2 巡目)。"""
    src = _mutated('        src = trig["source"]\n        res = evaluate_csv_row_match(',
                   '        src = trig.get("source", {"path": "missing.csv", "match": []})\n'
                   '        res = evaluate_csv_row_match(')
    d = derive_declarations(src)
    csv = d["types"]["csv_row_match"]
    assert csv["source"]["presence"] == ["optional"] and csv["source"]["subkeys"] is True
    assert csv["source.match"]["presence"] == ["required"]
    errs = reconcile(d, ptw)
    assert any("type=csv_row_match" in e and "添字 field" in e and "'source'" in e
               for e in errs), errs
    req = dict(ptw.REQUIRED_FIELDS_BY_TYPE)
    req["csv_row_match"] = ("source.path", "source.match")
    opt = dict(ptw.OPTIONAL_FIELDS_BY_TYPE)
    opt["csv_row_match"] = opt["csv_row_match"] | {"source"}
    assert reconcile(d, _tables(REQUIRED_FIELDS_BY_TYPE=req,
                                OPTIONAL_FIELDS_BY_TYPE=opt)) == []


def test_chained_get_intermediate_is_optional_and_subscripted_leaf_is_required():
    src = _mutated('res = evaluate_deadline_info(trig["deadline"], today)',
                   'res = evaluate_deadline_info(trig["deadline"], today)\n'
                   '        _ = trig.get("grace", {})["days"]')
    d = derive_declarations(src)
    di = d["types"]["deadline_info"]
    assert di["grace"]["presence"] == ["optional"] and di["grace"]["subkeys"] is True
    assert di["grace.days"]["presence"] == ["required"]
