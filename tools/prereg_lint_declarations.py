#!/usr/bin/env python3
"""registry lint の検査宣言を**評価器から導出**し、手写し定数と突合する (rule:R3, 2026-12-28).

対象: ``tools/prereg_trigger_watch.py`` の評価器 (``_evaluate_trigger_impl`` と
そこから呼ばれる ``evaluate_*`` / ``fetch_*`` / ``count_*`` / ``scan_*``) と、
同ファイルの lint 側の手写し定数 (``REQUIRED_FIELDS_BY_TYPE`` 等)。
根拠: registry entry ``registry-lint-declaration-generation`` (期日 2026-12-31) /
[[pr-review-gate-2026-09-08]] 9 巡目 /
[[process-meta-audit-2026-09-07]] §4.2 R3 (estimand 宣言表 + CI 突合チェッカー)。
説明: knowledge-base/wiki/analyses/registry-lint-declaration-generation-2026-12-28.md

なぜ: lint は評価器の型強制を**手で書き写した**ものなので、写し間違いが原理的に
尽きない (PR #227 で同一家系の写し漏れが 11 巡 / 計 25 件)。1 件ずつ直しても
終わらないので、評価器の AST を SSOT として宣言を**導出**し、手写し側と
突合する。乖離は authoring 時 (``--lint`` / scripts/check.py / pytest) に落ちる。

導出するもの (構造的 = AST から一意に決まるもの):
    - type 一覧 (dispatch の ``ttype == ...`` / ``ttype in (...)`` 分岐)
    - type ごとに評価器が **添字アクセス** する field (= 欠けると KeyError)
      と ``.get`` で読む field (= 任意)、入れ子 dict (``source.*``) と
      コレクション要素 (``checks[].*`` 等) の深さまで
    - 型強制: ``float()`` / ``int()`` / ``bool()`` / ``str()`` の引数になる field、
      定数との ``==`` 比較 (enum / 値一致)
    - 日付性: 束縛先 param が ``today`` (or ``str(...)``) と**順序比較**される
      = 辞書順 date、``datetime.fromisoformat`` に渡される = パース date
    - sentinel: param が文字列定数と ``!=`` 比較される (``"no-deadline"``)
    - 空文字ワイルドカード: 束縛先 param が ``if param:`` で truthiness
      ガードされる (= 空なら絞り込まない、の評価器側の実装)

導出しないもの (意味論 = コードから一意に決まらない、手書きのまま):
    ``INT_MIN`` / ``FLOAT_MIN_*`` (下限)、``SHAPE_IF_NONEMPTY`` (形)、
    ``HISTORICAL_MODES``、``ALTERNATIVE_FIELDS_BY_TYPE``、
    ``EXCLUSIVE_ELEMENT_GROUPS`` の**選択** (「どちらか必須」は評価器の
    ``if prefix:`` 分岐の意味を読む必要がある — ここでは「評価器が条件付きで
    添字する」事実までを導出し、group の存在と整合することだけを見る)。

突合の向き (原則): **lint は評価器より厳しくてよいが、緩くてはならない**。
    - 添字 field: 等しい (欠けると KeyError / 余ると正当な entry を拒否)
    - ``.get`` field: 等しい (余ると「allowlist にあるのに評価器が読まない」
      = 綴りが正しくても黙って無視される 14 巡目の欠陥)
    - 型強制 / enum / 日付 / sentinel: 等しい
    - 空文字許容: lint の許容集合 ⊆ 評価器の truthiness ガード集合

例外は **名前 + 理由** で本ファイルに明示する (黙って読み飛ばさない)。

設計原則 (lessons 準拠):
    - モジュールトップの副作用なし。導出は純関数 (source text → dict)
    - 読めない形 (dispatch が見つからない等) は **例外** — 空集合に畳むと
      「突合した」と「突合できなかった」が区別できなくなる
    - 陽性対照: tests/test_prereg_lint_declarations.py で評価器側を 1 箇所
      改変した source を注入し、乖離が名指しで報告されることを pin する

使用:
    python3 tools/prereg_lint_declarations.py            # 突合 (違反で exit 1)
    python3 tools/prereg_lint_declarations.py --json     # 導出した宣言を出力
    python3 tools/prereg_trigger_watch.py --lint         # registry lint に同梱
"""
from __future__ import annotations

import argparse
import ast
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
EVALUATOR_PATH = ROOT / "tools" / "prereg_trigger_watch.py"
DISPATCH_FUNC = "_evaluate_trigger_impl"
TRIG_NAME = "trig"
TYPE_NAME = "ttype"
TODAY_NAME = "today"
COERCIONS = ("float", "int", "bool", "str")
MAX_DEPTH = 6

# ── 明示例外 (名前 + 理由)。黙って読み飛ばさず、ここに列挙する ──────────

# lint の OPTIONAL_FIELDS_BY_TYPE にあるが評価器は読まない field。
# これらの type では `deadline` は台帳上の目安であり、評価器の分岐は
# 機械条件 (成果物着地 / 被覆 / CSV 述語) のみを見る。lint は値の形だけ検査する。
DECLARED_UNCONSUMED_OPTIONAL: dict[str, dict[str, str]] = {
    "artifact_presence": {"deadline": "台帳上の目安。評価器は requirements のみ"},
    "data_coverage": {"deadline": "台帳上の目安。評価器は threshold_date のみ"},
    "csv_row_match": {"deadline": "台帳上の目安。評価器は source.match のみ"},
}

# 評価器は読まないが **別の読み手** が消費する field と、その読み手。
# 読み手ファイルが field 名を実際に含むことを grep レベルで検証する。
EXTERNAL_READER_FIELDS: dict[str, tuple[str, str]] = {
    "outcome_lock": ("tools/cell_deepdive_audit.py",
                     "P-10 redaction の opt-out (`is False`)"),
}

# コレクション要素の field で、型検査が STRING/NUMERIC 等の宣言表ではなく
# **専用の検査関数**で行われるもの (= 宣言表に無くて正しい)。
# 検査関数の名前が lint 側コードに存在することを検証する。
ELEMENT_SPECIAL_CHECKS: dict[str, str] = {
    "op": "_CSV_OPS",                  # 演算子集合との membership
    "value": "_scalar_predicate_reason",  # スカラー限定
}

# list[str] として消費される field (評価器は要素を走査する)。list-性は
# AST からは「走査される」事実しか取れないので宣言は手書き、消費されて
# いることだけを検証する。
STRING_LIST_DECLARED = frozenset({"label_columns"})


# ── AST ユーティリティ ───────────────────────────────────────────────

class _Parents(ast.NodeVisitor):
    def __init__(self) -> None:
        self.parent: dict[ast.AST, ast.AST] = {}

    def generic_visit(self, node: ast.AST) -> None:
        for child in ast.iter_child_nodes(node):
            self.parent[child] = node
        super().generic_visit(node)


def _is_name(node: ast.AST, name: str) -> bool:
    return isinstance(node, ast.Name) and node.id == name


def _str_const(node: ast.AST) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _access_parts(node: ast.AST) -> tuple[ast.AST, ast.AST | None, str] | None:
    """`base["k"]` → (base, key_node, "required") / `base.get("k", ..)` → (base, key_node, "optional")。
    key_node は定数でないこともある (呼び側が unsupported として報告する)。"""
    if isinstance(node, ast.Subscript):
        return node.value, node.slice, "required"
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and node.func.attr == "get"):
        return node.func.value, (node.args[0] if node.args else None), "optional"
    return None


def _resolve_chain(node: ast.AST, bases: dict[str, str]
                   ) -> tuple[str, str] | None:
    """`trig["a"]["b"]` / `alias.get("c")["d"]` のような**連鎖**を dotted に解く。

    bases: 変数名 → dotted 接頭辞 ("" = registry entry そのもの)。
    連鎖の根が bases に無ければ None (registry を読んでいない)。
    非定数キーは呼び側 (`_unsupported`) が別途報告するので、ここでは None。
    Codex P2 (PR #443): alias を経ない `trig["source"]["lag_days"]` を内側の
    `trig["source"]` しか認識せず、入れ子キーと型強制を黙って落としていた。
    """
    parts = _access_parts(node)
    if parts is None:
        return None
    base, key_node, presence = parts
    key = _str_const(key_node) if key_node is not None else None
    if key is None:
        return None
    if isinstance(base, ast.Name):
        if base.id not in bases:
            return None
        prefix = bases[base.id]
        return (f"{prefix}.{key}" if prefix else key), presence
    inner = _resolve_chain(base, bases)
    if inner is None:
        return None
    return f"{inner[0]}.{key}", presence


def _chain_hops(node: ast.AST, bases: dict[str, str]
                ) -> tuple[str, list[tuple[str, str]]] | None:
    """連鎖の各段を (dotted, presence) で列挙する。戻り値 = (根の接頭辞, hops)。

    中間 dict の presence は**その段のアクセス形** (`["k"]` = required /
    `.get("k", default)` = optional) から取る。子孫が添字されるからといって
    中間を required に昇格させない — `trig.get("source", {...})["path"]` は
    source 欠落を評価器が許す (Codex P2 PR #443 2 巡目)。根 (alias / param)
    自身の presence は alias 代入時 / 束縛時に記録済みなので hops に含めない。
    """
    parts = _access_parts(node)
    if parts is None:
        return None
    base, key_node, presence = parts
    key = _str_const(key_node) if key_node is not None else None
    if key is None:
        return None
    if isinstance(base, ast.Name):
        if base.id not in bases:
            return None
        prefix = bases[base.id]
        return prefix, [((f"{prefix}.{key}" if prefix else key), presence)]
    inner = _chain_hops(base, bases)
    if inner is None:
        return None
    prefix, hops = inner
    return prefix, hops + [(f"{hops[-1][0]}.{key}", presence)]


def _unsupported(node: ast.AST, bases: dict[str, str]) -> str | None:
    """registry を読んでいるのに dotted に解けない形 — 「検査した」と言えない
    ので名指しで報告する (黙って通さない)。"""
    parts = _access_parts(node)
    if parts is not None:
        base, key_node, _ = parts
        rooted = (isinstance(base, ast.Name) and base.id in bases) or \
            _resolve_chain(base, bases) is not None
        if rooted and (key_node is None or _str_const(key_node) is None):
            return f"非定数キーでの読取 (行 {node.lineno}): {ast.unparse(node)}"
        return None
    # trig.items() / trig.keys() / **trig / dict(trig) など
    if (isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
            and node.value.id in bases and node.attr != "get"):
        return f"属性経由の読取 (行 {node.lineno}): {ast.unparse(node)}"
    if (isinstance(node, ast.keyword) and node.arg is None
            and isinstance(node.value, ast.Name) and node.value.id in bases):
        return f"** 展開 (行 {node.lineno}): {ast.unparse(node)}"
    return None


def _key_access(node: ast.AST, var: str) -> tuple[str, str] | None:
    """`var["k"]` → ("k", "required") / `var.get("k", ...)` → ("k", "optional")
    (連鎖は `_resolve_chain`)。"""
    r = _resolve_chain(node, {var: ""})
    return r


def _is_stringish(node: ast.AST) -> bool:
    """`today` / `str(...)` / `str(...)[:10]` — 辞書順 date 比較の相手。"""
    if _is_name(node, TODAY_NAME):
        return True
    if isinstance(node, ast.Call) and _is_name(node.func, "str"):
        return True
    if isinstance(node, ast.Subscript):
        return _is_stringish(node.value)
    return False


_ORDER_OPS = (ast.Gt, ast.GtE, ast.Lt, ast.LtE)


class _Field:
    """1 つの dotted path (例 "source.match[]") に対する導出結果。"""

    def __init__(self) -> None:
        self.presence: set[str] = set()      # {"required", "optional"}
        self.coercions: set[str] = set()     # {"float", "int", "bool", "str"}
        self.eq_values: set[Any] = set()     # 定数との == 比較
        self.sentinels: set[str] = set()     # 定数との != 比較 (文字列)
        self.date_kinds: set[str] = set()    # {"lexical", "parsed"}
        self.truthiness_guarded: bool = False
        self.subkeys: bool = False           # dict として添字/get される
        self.iterated: bool = False          # list として走査される

    def to_json(self) -> dict[str, Any]:
        return {
            "presence": sorted(self.presence),
            "coercions": sorted(self.coercions),
            "eq_values": sorted(self.eq_values, key=repr),
            "sentinels": sorted(self.sentinels),
            "date_kinds": sorted(self.date_kinds),
            "truthiness_guarded": self.truthiness_guarded,
            "subkeys": self.subkeys,
            "iterated": self.iterated,
        }


class _Deriver:
    def __init__(self, source: str) -> None:
        self.tree = ast.parse(source)
        self.funcs: dict[str, ast.FunctionDef] = {
            n.name: n for n in self.tree.body
            if isinstance(n, ast.FunctionDef)}
        p = _Parents()
        p.visit(self.tree)
        self.parent = p.parent
        self.unsupported: list[str] = []
        if DISPATCH_FUNC not in self.funcs:
            raise RuntimeError(f"{DISPATCH_FUNC} が見つからない — 宣言を導出できない")

    # ── dispatch の分岐 ──
    def branches(self) -> tuple[list[tuple[tuple[str, ...], list[ast.stmt]]],
                                list[ast.stmt]]:
        """(types, body) の列 + if-chain 外の共通 stmt。"""
        fn = self.funcs[DISPATCH_FUNC]
        chain: ast.If | None = None
        common: list[ast.stmt] = []
        for stmt in fn.body:
            if isinstance(stmt, ast.If) and chain is None and self._types_of(stmt.test):
                chain = stmt
            else:
                common.append(stmt)
        if chain is None:
            raise RuntimeError(f"{DISPATCH_FUNC}: `{TYPE_NAME} == ...` の分岐が無い")
        out: list[tuple[tuple[str, ...], list[ast.stmt]]] = []
        node: ast.stmt | None = chain
        while isinstance(node, ast.If):
            types = self._types_of(node.test)
            if not types:
                raise RuntimeError(
                    f"{DISPATCH_FUNC}: 解釈できない分岐条件 (行 {node.lineno})")
            out.append((types, node.body))
            node = node.orelse[0] if len(node.orelse) == 1 else None
            if node is not None and not isinstance(node, ast.If):
                break  # 最後の else (unknown type)
        return out, common

    def _types_of(self, test: ast.AST) -> tuple[str, ...]:
        if not (isinstance(test, ast.Compare) and _is_name(test.left, TYPE_NAME)
                and len(test.ops) == 1):
            return ()
        op, comp = test.ops[0], test.comparators[0]
        if isinstance(op, ast.Eq):
            s = _str_const(comp)
            return (s,) if s is not None else ()
        if isinstance(op, ast.In) and isinstance(comp, (ast.Tuple, ast.List)):
            vals = [_str_const(e) for e in comp.elts]
            return tuple(v for v in vals if v is not None) if all(vals) else ()
        return ()

    # ── 1 分岐の走査 ──
    def derive_type(self, body: list[ast.stmt], fields: dict[str, _Field],
                    empty_ok: set[str]) -> None:
        aliases: dict[str, str] = {}  # local name → dotted
        for stmt in body:
            if (isinstance(stmt, ast.Assign) and len(stmt.targets) == 1
                    and isinstance(stmt.targets[0], ast.Name)):
                acc = self._dotted_access(stmt.value, aliases)
                if acc is not None:
                    dotted, presence = acc
                    aliases[stmt.targets[0].id] = dotted
                    fields.setdefault(dotted, _Field()).presence.add(presence)
        for stmt in body:
            for node in ast.walk(stmt):
                bad = _unsupported(node, {TRIG_NAME: "", **aliases})
                if bad:
                    self.unsupported.append(f"{DISPATCH_FUNC}: {bad}")
                acc = self._dotted_access(node, aliases)
                if acc is None:
                    # 裸の alias (`reqs`) を関数へ渡す → その param を走査
                    if (isinstance(node, ast.Name) and node.id in aliases
                            and isinstance(self.parent.get(node),
                                           (ast.Call, ast.keyword))):
                        self._consume(node, aliases[node.id], fields, empty_ok,
                                      set(), 0)
                    continue
                dotted, presence = acc
                f = fields.setdefault(dotted, _Field())
                f.presence.add(presence)
                self._record_hops(node, {TRIG_NAME: "", **aliases}, fields)
                self._consume(node, dotted, fields, empty_ok, set(), 0)

    @staticmethod
    def _record_hops(node: ast.AST, bases: dict[str, str],
                     fields: dict[str, _Field]) -> None:
        """連鎖の中間段を**実際のアクセス形の presence** で記録し、根と中間を
        添字 dict (subkeys) として印す。葉は呼び側が記録する。"""
        r = _chain_hops(node, bases)
        if r is None:
            return
        prefix, hops = r
        if prefix:
            fields.setdefault(prefix, _Field()).subkeys = True
        for d, pres in hops[:-1]:
            mid = fields.setdefault(d, _Field())
            mid.presence.add(pres)
            mid.subkeys = True

    def _dotted_access(self, node: ast.AST, aliases: dict[str, str]
                       ) -> tuple[str, str] | None:
        """trig["a"] / alias["b"] / alias.get("c") / trig["a"]["b"] → (dotted, presence)。"""
        return _resolve_chain(node, {TRIG_NAME: "", **aliases})

    # ── 値の消費文脈 (型強制 / == 比較 / 関数への束縛) ──
    def _consume(self, node: ast.AST, dotted: str, fields: dict[str, _Field],
                 empty_ok: set[str], visited: set[tuple[str, str]],
                 depth: int) -> None:
        f = fields.setdefault(dotted, _Field())
        p = self.parent.get(node)
        # 入れ子 dict: node 自体が添字/get される (alias 経由は derive_type 側)
        if p is None:
            return
        if (isinstance(p, ast.Call) and isinstance(p.func, ast.Name)
                and p.func.id in COERCIONS and p.args and p.args[0] is node):
            f.coercions.add(p.func.id)
            self._consume(p, dotted, fields, empty_ok, visited, depth)
            return
        if isinstance(p, ast.Compare) and p.left is node and len(p.ops) == 1:
            comp = p.comparators[0]
            if isinstance(comp, ast.Constant):
                if isinstance(p.ops[0], ast.Eq):
                    f.eq_values.add(comp.value)
                elif isinstance(p.ops[0], ast.NotEq) and isinstance(comp.value, str):
                    f.sentinels.add(comp.value)
            return
        if isinstance(p, ast.Call):
            self._bind_call(p, node, dotted, fields, empty_ok, visited, depth)
            return
        if isinstance(p, ast.keyword):
            call = self.parent.get(p)
            if isinstance(call, ast.Call):
                self._bind_call(call, node, dotted, fields, empty_ok, visited,
                                depth, keyword=p.arg)

    def _bind_call(self, call: ast.Call, arg: ast.AST, dotted: str,
                   fields: dict[str, _Field], empty_ok: set[str],
                   visited: set[tuple[str, str]], depth: int,
                   keyword: str | None = None) -> None:
        if not isinstance(call.func, ast.Name) or call.func.id not in self.funcs:
            return
        fn = self.funcs[call.func.id]
        params = [a.arg for a in fn.args.args]
        pname: str | None = None
        if keyword is not None:
            pname = keyword if keyword in params or keyword in {
                a.arg for a in fn.args.kwonlyargs} else None
        else:
            for i, a in enumerate(call.args):
                if a is arg and i < len(params):
                    pname = params[i]
        if pname is None:
            return
        self.scan_param(fn, pname, dotted, fields, empty_ok, visited, depth + 1)

    # ── 関数 param の消費 (再帰) ──
    def scan_param(self, fn: ast.FunctionDef, pname: str, dotted: str,
                   fields: dict[str, _Field], empty_ok: set[str],
                   visited: set[tuple[str, str]], depth: int) -> None:
        key = (fn.name, pname)
        if key in visited or depth > MAX_DEPTH:
            return
        visited = visited | {key}
        f = fields.setdefault(dotted, _Field())
        elem_vars: set[str] = set()
        for node in ast.walk(fn):
            # 走査: for v in param / comprehension
            if isinstance(node, ast.For) and _is_name(node.iter, pname) \
                    and isinstance(node.target, ast.Name):
                elem_vars.add(node.target.id)
                f.iterated = True
            if isinstance(node, ast.comprehension) and _is_name(node.iter, pname) \
                    and isinstance(node.target, ast.Name):
                elem_vars.add(node.target.id)
                f.iterated = True
            # 辞書順 date / sentinel / enum
            if isinstance(node, ast.Compare) and len(node.ops) == 1:
                left, right = node.left, node.comparators[0]
                if isinstance(node.ops[0], _ORDER_OPS):
                    if (_is_name(left, pname) and _is_stringish(right)) or \
                            (_is_name(right, pname) and _is_stringish(left)):
                        f.date_kinds.add("lexical")
                if _is_name(left, pname) and isinstance(right, ast.Constant):
                    if isinstance(node.ops[0], ast.NotEq) and isinstance(right.value, str):
                        f.sentinels.add(right.value)
                    elif isinstance(node.ops[0], ast.Eq):
                        f.eq_values.add(right.value)
            # パース date
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and node.func.attr == "fromisoformat" and node.args
                    and _is_name(node.args[0], pname)):
                f.date_kinds.add("parsed")
            # truthiness ガード (`if param:` / `if param and ...`)
            if isinstance(node, ast.If):
                t = node.test
                if _is_name(t, pname) or (
                        isinstance(t, ast.BoolOp) and isinstance(t.op, ast.And)
                        and t.values and _is_name(t.values[0], pname)):
                    f.truthiness_guarded = True
            # dict として添字 / get (連鎖 `param["a"]["b"]` も解く)
            bad = _unsupported(node, {pname: dotted})
            if bad:
                self.unsupported.append(f"{fn.name}({pname}): {bad}")
            ka = _key_access(node, pname)
            if ka is not None:
                f.subkeys = True
                sub = fields.setdefault(f"{dotted}.{ka[0]}", _Field())
                sub.presence.add(ka[1])
                self._record_hops(node, {pname: dotted}, fields)
                self._consume(node, f"{dotted}.{ka[0]}", fields, empty_ok,
                              visited, depth)
            # 型強制 (param 自身が float()/int() 等の引数)
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                    and node.func.id in COERCIONS and node.args
                    and _is_name(node.args[0], pname)):
                f.coercions.add(node.func.id)
            # 他の module 関数へ param をそのまま渡す → 再帰
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) \
                    and node.func.id in self.funcs and node.func.id != fn.name:
                for i, a in enumerate(node.args):
                    if _is_name(a, pname):
                        self._bind_call(node, a, dotted, fields, empty_ok,
                                        visited, depth)
                for kw in node.keywords:
                    if _is_name(kw.value, pname):
                        self._bind_call(node, kw.value, dotted, fields,
                                        empty_ok, visited, depth, keyword=kw.arg)
        # 要素 var のアクセス → "dotted[]" 配下
        for ev in elem_vars:
            ed = f"{dotted}[]"
            for node in ast.walk(fn):
                bad = _unsupported(node, {ev: ed})
                if bad:
                    self.unsupported.append(f"{fn.name}({pname}[]): {bad}")
                ka = _key_access(node, ev)
                if ka is not None:
                    sub = fields.setdefault(f"{ed}.{ka[0]}", _Field())
                    sub.presence.add(ka[1])
                    self._record_hops(node, {ev: ed}, fields)
                    self._consume(node, f"{ed}.{ka[0]}", fields, empty_ok,
                                  visited, depth)
                # 要素 var を module 関数へ渡す → 再帰 (要素 = dict)
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) \
                        and node.func.id in self.funcs and node.func.id != fn.name:
                    for a in node.args:
                        if _is_name(a, ev):
                            self._bind_call(node, a, ed, fields, empty_ok,
                                            visited, depth)


def derive_declarations(source: str | None = None) -> dict[str, Any]:
    """評価器 source → 宣言 (JSON 化可能な dict)。純関数。"""
    if source is None:
        source = EVALUATOR_PATH.read_text(encoding="utf-8")
    d = _Deriver(source)
    branches, common = d.branches()
    types: dict[str, dict[str, Any]] = {}
    for tnames, body in branches:
        fields: dict[str, _Field] = {}
        empty_ok: set[str] = set()
        d.derive_type(body, fields, empty_ok)
        for t in tnames:
            # "x[]" (要素そのもの) は field ではないので落とす
            types[t] = {k: v.to_json() for k, v in sorted(fields.items())
                        if not k.endswith("[]")}
    common_fields: dict[str, _Field] = {}
    d.derive_type(common, common_fields, set())
    return {
        "evaluator": str(EVALUATOR_PATH.relative_to(ROOT)),
        "dispatch": DISPATCH_FUNC,
        "types": types,
        "common": {k: v.to_json() for k, v in sorted(common_fields.items())},
        # dotted に解けない registry 読取 (非定数キー / 属性経由 / ** 展開)。
        # 空でなければ reconcile が違反として報告する = 「検査した」と言わない。
        "unsupported": sorted(set(d.unsupported)),
    }


# ── 突合 ─────────────────────────────────────────────────────────────

def _leaf(dotted: str) -> str:
    return dotted.rsplit(".", 1)[-1]


def _top(dotted: str) -> bool:
    return "." not in dotted and "[]" not in dotted


def _collection_root(dotted: str) -> str | None:
    """"checks[].key" → "checks"、"source.match[].op" → "source.match"。"""
    if "[]" not in dotted:
        return None
    return dotted.split("[]", 1)[0]


def _hand_tables(module: Any) -> dict[str, Any]:
    names = (
        "REQUIRED_FIELDS_BY_TYPE", "OPTIONAL_FIELDS_BY_TYPE", "META_FIELDS",
        "MACHINE_EVALUABLE_TYPES", "NUMERIC_FIELDS", "INT_FIELDS",
        "STRING_FIELDS", "BOOL_FIELDS", "EXACT_INT_FIELDS", "ENUM_FIELDS",
        "DATE_FIELDS", "LEXICAL_DATE_FIELDS", "DATE_SENTINELS_BY_FIELD",
        "DEADLINE_CONSUMING_TYPES", "SENTINEL_OK_TYPES", "EMPTY_OK_FIELDS",
        "EMPTY_ENTRY_TYPE_OK_TYPES", "NESTED_SPEC_ALLOWED_KEYS",
        "COLLECTION_ELEMENT_FIELDS", "STRING_LIST_FIELDS",
        "ALTERNATIVE_FIELDS_BY_TYPE", "EXCLUSIVE_ELEMENT_GROUPS",
    )
    if isinstance(module, dict):
        missing = [n for n in names if n not in module]
        if missing:
            raise RuntimeError(f"手写し定数が無い: {missing}")
        return {n: module[n] for n in names}
    out = {}
    for n in names:
        if not hasattr(module, n):
            raise RuntimeError(f"手写し定数 {n} が {module!r} に無い")
        out[n] = getattr(module, n)
    return out


def reconcile(derived: dict[str, Any], tables: Any, *,
              lint_source: str | None = None,
              root: Path = ROOT) -> list[str]:
    """導出宣言 vs 手写し定数。違反を名指しの文字列で返す (空 = 整合)。

    tables: tools.prereg_trigger_watch モジュール、または同名キーの dict。
    lint_source: 専用検査関数の存在確認に使う lint 側ソース (既定 = 評価器
    ファイル全体)。
    """
    T = _hand_tables(tables)
    errors: list[str] = []
    types = derived["types"]
    for u in derived.get("unsupported", []):
        errors.append(
            f"評価器が registry を dotted に解けない形で読む — 突合できない: {u} "
            "(定数キーの添字 / .get に書き直すか、本突合器を拡張せよ)")

    # (0) type 集合
    hand_types = set(T["REQUIRED_FIELDS_BY_TYPE"])
    if set(types) != hand_types:
        errors.append(
            f"type 集合が不一致: 評価器 {sorted(types)} vs "
            f"REQUIRED_FIELDS_BY_TYPE {sorted(hand_types)}")
    # 機械評価型 = 分岐内で registry field を**添字**する type (info 系は
    # `.get` しか使わない = 欠けても落ちない人手判定エントリ)
    machine = {t for t, fs in types.items()
               if any("required" in v["presence"] for v in fs.values())}
    if machine != set(T["MACHINE_EVALUABLE_TYPES"]):
        errors.append(
            f"MACHINE_EVALUABLE_TYPES が不一致: 評価器 {sorted(machine)} vs "
            f"{sorted(T['MACHINE_EVALUABLE_TYPES'])}")

    # (0b) 共通 field (if-chain 外) は全て META
    for dotted, v in derived["common"].items():
        if _leaf(dotted) not in T["META_FIELDS"]:
            errors.append(
                f"評価器が全 type 共通で読む {dotted!r} が META_FIELDS に無い")

    consumed_leaves: dict[str, set[str]] = {}  # leaf → {kind}
    all_fields: dict[str, dict[str, Any]] = {}
    for t, fs in types.items():
        if t not in hand_types:
            continue
        hand_req = set(T["REQUIRED_FIELDS_BY_TYPE"][t])
        hand_opt = set(T["OPTIONAL_FIELDS_BY_TYPE"].get(t, frozenset()))
        meta = set(T["META_FIELDS"])
        # (1) 添字 field (top-level + 入れ子 dict、コレクション要素は別)
        der_req = {d for d, v in fs.items()
                   if "required" in v["presence"] and "[]" not in d}
        if der_req != hand_req:
            errors.append(
                f"type={t}: 添字 field が不一致 — 評価器 {sorted(der_req)} vs "
                f"REQUIRED_FIELDS_BY_TYPE {sorted(hand_req)} "
                "(欠けると実行時 KeyError、余ると正当な entry を拒否)")
        # (2) .get field (top-level のみ)
        der_opt = {d for d, v in fs.items()
                   if _top(d) and v["presence"] == ["optional"]} - meta
        exc = DECLARED_UNCONSUMED_OPTIONAL.get(t, {})
        hand_opt_eff = hand_opt - set(exc)
        if der_opt != hand_opt_eff:
            errors.append(
                f"type={t}: 任意 field が不一致 — 評価器 .get {sorted(der_opt)} vs "
                f"OPTIONAL_FIELDS_BY_TYPE {sorted(hand_opt)}"
                f"{' (例外 ' + sorted(exc).__repr__() + ' 除外後)' if exc else ''} "
                "— allowlist にあるのに評価器が読まない field は綴りが正しくても"
                "黙って無視される")
        for k in exc:
            if k not in hand_opt:
                errors.append(
                    f"type={t}: DECLARED_UNCONSUMED_OPTIONAL の {k!r} が "
                    "OPTIONAL_FIELDS_BY_TYPE に無い (例外が宙に浮いている)")
        # (3) 入れ子 dict の許可キー
        nested_hand = T["NESTED_SPEC_ALLOWED_KEYS"].get(t, {})
        der_nested: dict[str, set[str]] = {}
        for d, v in fs.items():
            if "[]" in d or "." not in d:
                continue
            parent, key = d.rsplit(".", 1)
            der_nested.setdefault(parent, set()).add(key)
        if {k: v for k, v in der_nested.items()} != {
                k: set(v) for k, v in nested_hand.items()}:
            errors.append(
                f"type={t}: 入れ子 spec の許可キーが不一致 — 評価器 "
                f"{ {k: sorted(v) for k, v in der_nested.items()} } vs "
                f"NESTED_SPEC_ALLOWED_KEYS { {k: sorted(v) for k, v in nested_hand.items()} }")
        # (4) コレクション要素
        der_coll: dict[str, dict[str, list[str]]] = {}
        for d, v in fs.items():
            rt = _collection_root(d)
            if rt is None:
                continue
            key = d.split("[].", 1)[1]
            der_coll.setdefault(rt, {})[key] = v["presence"]
        hand_coll = {spec[0]: spec for spec in T["COLLECTION_ELEMENT_FIELDS"].get(t, ())}
        if set(der_coll) != set(hand_coll):
            errors.append(
                f"type={t}: コレクション field が不一致 — 評価器 {sorted(der_coll)} vs "
                f"COLLECTION_ELEMENT_FIELDS {sorted(hand_coll)}")
        for rt, keys in der_coll.items():
            if rt not in hand_coll:
                continue
            _, req, alts, opt = hand_coll[rt]
            alt_keys = {k for g in alts for k in g}
            universe = set(req) | alt_keys | set(opt)
            if set(keys) != universe:
                errors.append(
                    f"type={t}: {rt}[] の要素キーが不一致 — 評価器 {sorted(keys)} "
                    f"vs 許可 {sorted(universe)}")
            for k, presence in keys.items():
                if "required" in presence and k not in req and k not in alt_keys:
                    errors.append(
                        f"type={t}: {rt}[].{k} を評価器は添字するが必須でも"
                        "択一 group でもない (欠けると KeyError)")
            for k in req:
                if "required" not in keys.get(k, []):
                    errors.append(
                        f"type={t}: {rt}[].{k} は必須宣言だが評価器は添字しない")
        # (5) leaf ごとの消費種別を集約
        for d, v in fs.items():
            all_fields[f"{t}:{d}"] = v
            leaf = _leaf(d)
            kinds = consumed_leaves.setdefault(leaf, set())
            kinds.update(v["coercions"])
            if v["eq_values"]:
                kinds.add("eq")
            if v["subkeys"]:
                kinds.add("dict")
            if v["iterated"]:
                kinds.add("list")
            for dk in v["date_kinds"]:
                kinds.add(f"date:{dk}")
            if v["sentinels"]:
                kinds.add("sentinel")

    # (6) 型強制
    der_int = {l for l, k in consumed_leaves.items() if "int" in k}
    der_float = {l for l, k in consumed_leaves.items() if "float" in k}
    der_bool = {l for l, k in consumed_leaves.items() if "bool" in k}
    if der_int != set(T["INT_FIELDS"]):
        errors.append(f"INT_FIELDS 不一致: 評価器 int() {sorted(der_int)} vs "
                      f"{sorted(T['INT_FIELDS'])}")
    if der_int | der_float != set(T["NUMERIC_FIELDS"]):
        errors.append(f"NUMERIC_FIELDS 不一致: 評価器 float()/int() "
                      f"{sorted(der_int | der_float)} vs {sorted(T['NUMERIC_FIELDS'])}")
    hand_bool = set(T["BOOL_FIELDS"]) - set(EXTERNAL_READER_FIELDS)
    if der_bool != hand_bool:
        errors.append(f"BOOL_FIELDS 不一致: 評価器 bool() {sorted(der_bool)} vs "
                      f"{sorted(T['BOOL_FIELDS'])} (外部読み手 "
                      f"{sorted(EXTERNAL_READER_FIELDS)} 除外後)")
    for fld, (reader, why) in EXTERNAL_READER_FIELDS.items():
        if fld not in T["BOOL_FIELDS"]:
            errors.append(f"EXTERNAL_READER_FIELDS の {fld!r} が BOOL_FIELDS に無い")
        rp = root / reader
        if not rp.exists() or fld not in rp.read_text(encoding="utf-8"):
            errors.append(
                f"外部読み手 {reader} が {fld!r} を含まない — 宣言 ({why}) が宙に浮いている")
    # (7) enum / 値一致 (top-level で == 比較される field)
    der_eq: dict[str, set[Any]] = {}
    for key, v in all_fields.items():
        d = key.split(":", 1)[1]
        if _top(d) and v["eq_values"]:
            der_eq.setdefault(d, set()).update(v["eq_values"])
    hand_enum = {k: set(v) for k, v in T["ENUM_FIELDS"].items()}
    if der_eq != hand_enum:
        errors.append(f"ENUM_FIELDS 不一致: 評価器 == 定数 "
                      f"{ {k: sorted(v, key=repr) for k, v in der_eq.items()} } vs "
                      f"{ {k: sorted(v, key=repr) for k, v in hand_enum.items()} }")
    der_exact = {k for k, vs in der_eq.items()
                 if all(isinstance(x, int) and not isinstance(x, bool) for x in vs)}
    if der_exact != set(T["EXACT_INT_FIELDS"]):
        errors.append(f"EXACT_INT_FIELDS 不一致: 評価器 == int {sorted(der_exact)} vs "
                      f"{sorted(T['EXACT_INT_FIELDS'])}")
    # (8) 日付
    der_date = {l for l, k in consumed_leaves.items() if any(x.startswith("date:") for x in k)}
    der_lex = {l for l, k in consumed_leaves.items() if "date:lexical" in k}
    if der_date != set(T["DATE_FIELDS"]):
        errors.append(f"DATE_FIELDS 不一致: 評価器 {sorted(der_date)} vs "
                      f"{sorted(T['DATE_FIELDS'])}")
    if der_lex != set(T["LEXICAL_DATE_FIELDS"]):
        errors.append(f"LEXICAL_DATE_FIELDS 不一致: 評価器 (today/str と順序比較) "
                      f"{sorted(der_lex)} vs {sorted(T['LEXICAL_DATE_FIELDS'])}")
    der_sent: dict[str, set[str]] = {}
    sentinel_types: set[str] = set()
    deadline_types: set[str] = set()
    for key, v in all_fields.items():
        t, d = key.split(":", 1)
        if v["sentinels"]:
            der_sent.setdefault(_leaf(d), set()).update(v["sentinels"])
            sentinel_types.add(t)
        if d == "deadline":
            deadline_types.add(t)
    if der_sent != {k: set(v) for k, v in T["DATE_SENTINELS_BY_FIELD"].items()}:
        errors.append(f"DATE_SENTINELS_BY_FIELD 不一致: 評価器 != 定数 "
                      f"{ {k: sorted(v) for k, v in der_sent.items()} } vs "
                      f"{ {k: sorted(v) for k, v in T['DATE_SENTINELS_BY_FIELD'].items()} }")
    if sentinel_types != set(T["SENTINEL_OK_TYPES"]):
        errors.append(f"SENTINEL_OK_TYPES 不一致: sentinel を実装する評価器を呼ぶ type "
                      f"{sorted(sentinel_types)} vs {sorted(T['SENTINEL_OK_TYPES'])}")
    if deadline_types != set(T["DEADLINE_CONSUMING_TYPES"]):
        errors.append(f"DEADLINE_CONSUMING_TYPES 不一致: deadline を読む type "
                      f"{sorted(deadline_types)} vs {sorted(T['DEADLINE_CONSUMING_TYPES'])}")
    # (9) 空文字ワイルドカード: lint の許容 ⊆ 評価器の truthiness ガード
    guarded_by_type: dict[str, set[str]] = {}
    for key, v in all_fields.items():
        t, d = key.split(":", 1)
        if _top(d) and v["truthiness_guarded"] and "bool" not in v["coercions"]:
            guarded_by_type.setdefault(t, set()).add(d)
    for t in hand_types & set(types):
        consumed_top = {d for d in types[t] if _top(d)}
        allowed = set(T["EMPTY_OK_FIELDS"]) & consumed_top
        if t in T["EMPTY_ENTRY_TYPE_OK_TYPES"]:
            allowed.add("entry_type")
        loose = allowed - guarded_by_type.get(t, set())
        if loose:
            errors.append(
                f"type={t}: lint は {sorted(loose)} の空文字を許すが評価器は "
                "truthiness でガードしない — 空文字が startswith('') 等に流れて"
                "母集団が黙って全件になる")
    # (10) 文字列 field = 消費される scalar leaf − 数値/bool/enum/dict/list − META − 専用検査
    meta = set(T["META_FIELDS"])
    special = set(ELEMENT_SPECIAL_CHECKS) | set(T["STRING_LIST_FIELDS"])
    der_str = {l for l, k in consumed_leaves.items()
               if not (k & {"int", "float", "bool", "eq", "dict", "list"})
               and l not in meta and l not in special}
    if der_str != set(T["STRING_FIELDS"]):
        errors.append(f"STRING_FIELDS 不一致: 評価器 (文字列として消費) {sorted(der_str)} "
                      f"vs {sorted(T['STRING_FIELDS'])}")
    if set(T["STRING_LIST_FIELDS"]) != STRING_LIST_DECLARED:
        errors.append(f"STRING_LIST_FIELDS {sorted(T['STRING_LIST_FIELDS'])} が本"
                      f"チェッカーの宣言 {sorted(STRING_LIST_DECLARED)} と不一致")
    for l in STRING_LIST_DECLARED | set(ELEMENT_SPECIAL_CHECKS):
        if l not in consumed_leaves:
            errors.append(f"{l!r} は宣言されているが評価器のどこにも消費されない")
    src = lint_source if lint_source is not None else EVALUATOR_PATH.read_text(
        encoding="utf-8")
    for l, fn in ELEMENT_SPECIAL_CHECKS.items():
        if fn not in src:
            errors.append(f"要素 field {l!r} の専用検査 {fn} が lint 側に無い")
    # (11) 択一 / 排他 group のキーは評価器が実際に読む要素キー
    for t, groups in list(T["ALTERNATIVE_FIELDS_BY_TYPE"].items()):
        for g in groups:
            for k in g:
                if t in types and k not in types[t]:
                    errors.append(f"ALTERNATIVE_FIELDS_BY_TYPE[{t}] の {k!r} を評価器は読まない")
    for t, groups in list(T["EXCLUSIVE_ELEMENT_GROUPS"].items()):
        elem_keys = {d.split("[].", 1)[1] for d in types.get(t, {}) if "[]." in d}
        for g in groups:
            for k in g:
                if k not in elem_keys:
                    errors.append(f"EXCLUSIVE_ELEMENT_GROUPS[{t}] の {k!r} を評価器は要素から読まない")
    return errors


def lint_declarations() -> list[str]:
    """registry lint から呼ばれる入口 (評価器 ⇄ 手写し定数の突合)。"""
    from tools import prereg_trigger_watch as ptw
    return reconcile(derive_declarations(), ptw)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--json", action="store_true", help="導出した宣言を出力")
    args = ap.parse_args()
    derived = derive_declarations()
    if args.json:
        print(json.dumps(derived, ensure_ascii=False, indent=2, default=repr))
        return 0
    from tools import prereg_trigger_watch as ptw
    errors = reconcile(derived, ptw)
    for e in errors:
        print(f"ERROR {e}", file=sys.stderr)
    n_fields = sum(len(v) for v in derived["types"].values())
    print(f"registry lint 宣言突合: type {len(derived['types'])} / field {n_fields} / "
          f"違反 {len(errors)} 件")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    sys.exit(main())
