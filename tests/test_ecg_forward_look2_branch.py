"""ECG forward harness — second look 分岐の pin (rule:R3、estimand 不変)。

spec: knowledge-base/wiki/decisions/equity-curve-shadow-gating-explore-prereg-2026-08-03.md
(🔒 LOCKED v2 forward) §5 UNDERPOWERED → second look cutoff 2027-01-31 1 回のみ、
registry `ecg-forward-second-look` の前提 tool 変更 (「look 2 分岐 (cutoff 2027-01-31、
date gate 2027-01-31 以降のみ実行可、unit test pin)」)。

全テストはオフライン・合成 sqlite のみ。本番 snapshot / gate×outcome ジョイント計算には
触れない (P-10)。合成行は 1 本だけなので permutation 検定は一切走らない (N<150)。
"""
import json
import sqlite3
import sys

import pytest

from tools import equity_curve_gating_explore as m

CELL_EUR = ("daytrade_eur", "session_time_bias", "EUR_USD")


def _make_snapshot(path, rows):
    db = sqlite3.connect(str(path))
    db.execute(
        """CREATE TABLE demo_trades (
             trade_id TEXT, status TEXT, direction TEXT, entry_time TEXT,
             exit_time TEXT, pnl_pips REAL, entry_type TEXT, mode TEXT,
             instrument TEXT, oanda_trade_id TEXT, is_shadow INTEGER,
             dedup_violation INTEGER)""")
    db.executemany(
        "INSERT INTO demo_trades VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", rows)
    db.commit()
    db.close()
    return path


def _row(trade_id, entry, exit_, pnl=1.0, cell=CELL_EUR, oanda=""):
    mode, etype, inst = cell
    return (trade_id, "CLOSED", "BUY", entry, exit_, pnl, etype, mode, inst,
            oanda, 1, 0)


# 12-15 の行 = look 1 窓 [08-04, 11-01) の外、look 2 窓 [08-04, 01-31) の内
ROW_DEC = _row("t-dec", "2026-12-15T10:00:00+00:00",
               "2026-12-15T11:00:00+00:00")


@pytest.fixture
def snapshot(tmp_path):
    return _make_snapshot(tmp_path / "snap.sqlite", [ROW_DEC])


@pytest.fixture
def harness_env(tmp_path, monkeypatch):
    """git / 本番 / repo 書込みを遮断: epoch 境界は空、出力は tmp 配下。"""
    monkeypatch.setattr(m, "derive_epochs", lambda cutoff=m.FORWARD_CUTOFF: [])
    monkeypatch.setattr(m, "REPO_ROOT", tmp_path)
    return tmp_path


def _run(monkeypatch, snapshot, today, *extra):
    monkeypatch.setattr(m, "utc_today", lambda: today)
    monkeypatch.setattr(sys, "argv",
                        ["x", "--snapshot", str(snapshot)] + list(extra))
    return m.main()


# ── 凍結値の pin ──────────────────────────────────────────────────────

def test_look_specs_pinned_to_prereg():
    assert m.LOOK_SPECS[1] == {"label": "first look", "look_date": "2026-11-06",
                               "cutoff": "2026-11-01"}
    assert m.LOOK_SPECS[2] == {"label": "second look",
                               "look_date": "2027-01-31",
                               "cutoff": "2027-01-31"}
    assert sorted(m.LOOK_SPECS) == [1, 2]  # 3 回目 look は存在しない


def test_frozen_design_unchanged_by_look2_branch():
    assert m.FORWARD_FROM == "2026-08-04"
    assert len(m.PRIMARY_CELLS) == 4 and m.KS == (5, 10, 20)
    assert m.ALPHA == pytest.approx(0.05 / 12)
    assert m.N_PERM == 10000 and m.MIN_CELL_N == 150
    assert m.SEED == 20260803 and m.WARMUP_FROM == "2026-04-08"
    assert m.COVERAGE_RANGE == (0.25, 0.75) and m.LOYO_MAX_FLIPS == 3


# ── 日付ゲート (P-10) ─────────────────────────────────────────────────

def test_look2_refuses_before_2027_01_31(harness_env, monkeypatch, tmp_path,
                                         capsys):
    missing = tmp_path / "does-not-exist.sqlite"
    rc = _run(monkeypatch, missing, "2027-01-30", "--look", "2")
    assert rc == 2
    assert "second look is 2027-01-31" in capsys.readouterr().err
    # ゲートは snapshot を読む前に効く (存在しない path でも例外にならない)
    assert not list((tmp_path / "knowledge-base").rglob("*.json")) \
        if (tmp_path / "knowledge-base").exists() else True


def test_look1_gate_unchanged(harness_env, monkeypatch, tmp_path, capsys):
    rc = _run(monkeypatch, tmp_path / "nope.sqlite", "2026-11-05")
    assert rc == 2
    assert "first look is 2026-11-06" in capsys.readouterr().err


def test_n_perm_floor_applies_to_look2(harness_env, monkeypatch, snapshot,
                                       capsys):
    rc = _run(monkeypatch, snapshot, "2027-01-31", "--look", "2",
              "--n-perm", "9999")
    assert rc == 2
    assert "n_perm >= 10000" in capsys.readouterr().err


# ── cutoff が SQL まで届く (positive control) ────────────────────────

def test_cutoff_flows_into_cell_query(snapshot):
    cur = sqlite3.connect("file:%s?mode=ro" % snapshot, uri=True).cursor()
    assert m.load_cell_trades(cur, CELL_EUR, [], m.FORWARD_CUTOFF) == []
    got = m.load_cell_trades(cur, CELL_EUR, [], m.FORWARD_CUTOFF_LOOK2)
    assert len(got) == 1 and got[0]["forward"] is True
    # 既定引数 = look 1 (後方互換)
    assert m.load_cell_trades(cur, CELL_EUR, []) == []
    assert m.live_hole_fraction(cur, CELL_EUR, m.FORWARD_CUTOFF_LOOK2) == 0.0


# ── look 2 の family verdict / 成果物 ─────────────────────────────────

def test_look2_all_underpowered_closes_family(harness_env, monkeypatch,
                                              snapshot):
    rc = _run(monkeypatch, snapshot, "2027-01-31", "--look", "2")
    assert rc == 0
    raw = harness_env / "knowledge-base" / "raw" / "bt-results" / \
        "ecg_forward-2027-01-31.json"
    run = json.loads(raw.read_text())
    assert run["look"] == 2 and run["look_date"] == "2027-01-31"
    assert run["forward_window"] == ["2026-08-04", "2027-01-31"]
    assert run["m"] == 12 and run["n_perm"] == 10000
    assert run["family_verdict"].startswith("UNDERPOWERED-CLOSE")
    assert "no third look" in run["family_verdict"]
    assert all(r["underpowered"] for r in run["results"])
    assert all("p_one_sided" not in r for r in run["results"])  # 検定ゼロ
    eur = [r for r in run["results"] if r["cell"] == "/".join(CELL_EUR)]
    assert [r["n_forward"] for r in eur] == [1, 1, 1]
    md = (harness_env / "reports" / "ecg-forward-2027-01-31.md").read_text()
    assert md.startswith("# ECG forward second look (#22) — 2027-01-31")


def test_look1_verdict_string_unchanged(harness_env, monkeypatch, snapshot):
    rc = _run(monkeypatch, snapshot, "2026-11-06")
    assert rc == 0
    raw = harness_env / "knowledge-base" / "raw" / "bt-results" / \
        "ecg_forward-2026-11-06.json"
    run = json.loads(raw.read_text())
    assert run["look"] == 1
    assert run["forward_window"] == ["2026-08-04", "2026-11-01"]
    assert run["family_verdict"] == \
        "UNDERPOWERED (all cells N<150 — second look 2027-01-31)"
    # 12-15 の行は look 1 窓の外 → forward N 0
    assert all(r["n_forward"] == 0 for r in run["results"])
