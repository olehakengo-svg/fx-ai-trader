from __future__ import annotations

from datetime import datetime, timedelta, timezone

from tools import shadow_promote_r2_alert as spr2


NOW = datetime(2026, 5, 7, 0, 0, tzinfo=timezone.utc)


def _promoted(*strategies: str) -> list[dict[str, str]]:
    return [
        {
            "strategy": strategy,
            "env_key": f"{strategy.upper()}_REDESIGN_V2_SHADOW_PROMOTE",
        }
        for strategy in strategies
    ]


def _trades(strategy: str, n: int, pnl: float, *, instrument: str = "USD_JPY") -> list[dict]:
    return [
        {
            "entry_type": strategy,
            "instrument": instrument,
            "is_shadow": 1,
            "pnl_pips": pnl,
            "created_at": (NOW - timedelta(minutes=i)).isoformat(),
        }
        for i in range(n)
    ]


def _cell(result: dict, strategy: str, instrument: str = "USD_JPY") -> dict:
    for cell in result["cells"]:
        if cell["strategy"] == strategy and cell["instrument"] == instrument:
            return cell
    raise AssertionError(f"missing cell {strategy} x {instrument}")


def test_n9_negative_ev_no_alert(tmp_path):
    result, exit_code = spr2.run(
        _trades("n9", 9, -1.0),
        _promoted("n9"),
        now=NOW,
        report_dir=tmp_path,
        write_md=False,
    )

    assert _cell(result, "n9")["severity"] == "OK"
    assert exit_code == 0


def test_n10_negative_ev_warn(tmp_path):
    result, exit_code = spr2.run(
        _trades("n10", 10, -1.0),
        _promoted("n10"),
        now=NOW,
        report_dir=tmp_path,
        write_md=False,
    )

    cell = _cell(result, "n10")
    assert cell["severity"] == "WARN"
    assert cell["n"] == 10
    assert cell["ev"] == -1.0
    assert exit_code == 0


def test_n30_negative_ev_critical(tmp_path):
    result, exit_code = spr2.run(
        _trades("n30_bad", 30, -0.5),
        _promoted("n30_bad"),
        now=NOW,
        report_dir=tmp_path,
        write_md=False,
    )

    cell = _cell(result, "n30_bad")
    assert cell["severity"] == "CRITICAL"
    assert cell["n"] == 30
    assert cell["ev"] == -0.5
    assert exit_code == 1


def test_apply_demote_suggestion_is_read_only_and_excludes_existing_registry_cells(tmp_path):
    result, exit_code = spr2.run(
        _trades("new_bad_cell", 30, -0.5, instrument="EUR_USD")
        + _trades("bb_rsi_reversion", 30, -0.5, instrument="EUR_USD"),
        _promoted("new_bad_cell", "bb_rsi_reversion"),
        now=NOW,
        report_dir=tmp_path,
        write_md=False,
        apply_demote=True,
    )

    suggestion = result["apply_demote_suggestion"]
    assert suggestion["mode"] == "read_only"
    assert ("new_bad_cell", "EUR_USD") in suggestion["missing_cells"]
    assert ("bb_rsi_reversion", "EUR_USD") not in suggestion["missing_cells"]
    assert exit_code == 1


def test_n30_positive_ev_no_alert(tmp_path):
    result, exit_code = spr2.run(
        _trades("n30_good", 30, 0.5),
        _promoted("n30_good"),
        now=NOW,
        report_dir=tmp_path,
        write_md=False,
    )

    cell = _cell(result, "n30_good")
    assert cell["severity"] == "OK"
    assert cell["n"] == 30
    assert cell["ev"] == 0.5
    assert exit_code == 0


def test_network_error_maps_to_exit_2(monkeypatch):
    def fail_fetcher(api: str, limit: int) -> list[dict]:
        raise spr2.ApiError("boom")

    monkeypatch.setattr("sys.argv", ["shadow_promote_r2_alert.py", "--no-report"])

    assert spr2.cli(fetcher=fail_fetcher) == 2


def test_empty_trades_exit_0(tmp_path):
    result, exit_code = spr2.run(
        [],
        _promoted("empty_strategy"),
        now=NOW,
        report_dir=tmp_path,
        write_md=False,
    )

    assert result["summary"]["critical_count"] == 0
    assert result["summary"]["warn_count"] == 0
    assert result["summary"]["ok_count"] == 1
    assert exit_code == 0


def test_xau_and_live_rows_are_excluded(tmp_path):
    trades = (
        _trades("critical_without_filters", 30, -10.0, instrument="XAU_USD")
        + [
            {
                "entry_type": "critical_without_filters",
                "instrument": "USD_JPY",
                "is_shadow": 0,
                "pnl_pips": -10.0,
                "created_at": NOW.isoformat(),
            }
            for _ in range(30)
        ]
    )

    result, exit_code = spr2.run(
        trades,
        _promoted("critical_without_filters"),
        now=NOW,
        report_dir=tmp_path,
        write_md=False,
    )

    only_cell = result["cells"][0]
    assert only_cell["instrument"] is None
    assert only_cell["n"] == 0
    assert only_cell["severity"] == "OK"
    assert exit_code == 0


def test_dedup_violation_rows_are_excluded(tmp_path):
    """dedup_violation=1 (per-bar dedup gate leak の二重記録) は N から除外する。

    含めると N が水増しされ昇格閾値 N>=30 が幻の重複で達成される
    (2026-06-08 Claude 検証: 全 shadow の 16% が dedup duplicate)。
    """
    clean = _trades("dedup_cell", 12, -2.0)
    dupes = _trades("dedup_cell", 30, -2.0)
    for d in dupes:
        d["dedup_violation"] = 1

    result, exit_code = spr2.run(
        clean + dupes,
        _promoted("dedup_cell"),
        now=NOW,
        report_dir=tmp_path,
        write_md=False,
    )

    cell = _cell(result, "dedup_cell")
    # 12 clean のみ残る → N=12 WARN。dedup を含めれば N=42 CRITICAL になるはずが、
    # 除外により誤った CRITICAL 昇格判定を回避できる。
    assert cell["n"] == 12
    assert cell["severity"] == "WARN"
    assert result["summary"]["critical_count"] == 0
    assert exit_code == 0


# --- 2026-12-06 (rule:R3): registry reader must not be vacuous -------------
# From 2026-05-08 to 2026-12-05 every one of the 762 alert reports printed
# "Missing CRITICAL cells" == number of CRITICAL cells, because the script,
# run as `python3 tools/shadow_promote_r2_alert.py` (sys.path[0] = tools/),
# could not import `modules.shadow_demote_registry` and the failure was
# swallowed into an empty registry. The pytest import path masked it (rootdir
# on sys.path), so the positive control below runs the module the way the
# workflow does: from tools/ with no project root on sys.path.

import json
import os
import subprocess
import sys
from pathlib import Path

_TOOLS_DIR = Path(spr2.__file__).resolve().parent
_ROOT = _TOOLS_DIR.parent


def test_apply_demote_suggestion_reads_registry_when_run_from_tools_dir():
    code = (
        "import json, sys\n"
        "sys.path[:] = [p for p in sys.path if p not in (%r, '')]\n"
        "sys.path.insert(0, %r)\n"
        "import shadow_promote_r2_alert as t\n"
        "r = t.build_apply_demote_suggestion([\n"
        "  {'strategy': 'bb_rsi_reversion', 'instrument': 'EUR_USD', 'severity': 'CRITICAL'},\n"
        "  {'strategy': 'new_bad_cell', 'instrument': 'EUR_USD', 'severity': 'CRITICAL'},\n"
        "])\n"
        "print(json.dumps(r))\n"
    ) % (str(_ROOT), str(_TOOLS_DIR))
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(_TOOLS_DIR),
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    out = json.loads(proc.stdout.strip().splitlines()[-1])
    assert out["registry_readable"] is True, proc.stderr
    assert out["registry_import_error"] is None
    assert out["registry_cell_count"] >= 33
    assert ["bb_rsi_reversion", "EUR_USD"] in out["existing_cells"]
    assert ["bb_rsi_reversion", "EUR_USD"] in out["already_registered_cells"]
    assert out["missing_cells"] == [["new_bad_cell", "EUR_USD"]]


def test_apply_demote_suggestion_fails_loud_when_registry_unreadable(tmp_path, capsys):
    def _broken_loader():
        raise ModuleNotFoundError("No module named 'modules'")

    suggestion = spr2.build_apply_demote_suggestion(
        [{"strategy": "bb_rsi_reversion", "instrument": "EUR_USD", "severity": "CRITICAL"}],
        registry_loader=_broken_loader,
    )
    assert suggestion["registry_readable"] is False
    assert "ModuleNotFoundError" in suggestion["registry_import_error"]
    # unknown, not "all CRITICAL are missing"
    assert suggestion["missing_cells"] == []
    assert suggestion["existing_cells"] == []
    assert "registry unreadable" in capsys.readouterr().err

    result = {
        "generated_at": NOW.isoformat(),
        "source_url": "x",
        "lookback_days": 30,
        "summary": spr2.summarize([], promoted_count=0),
        "promoted_strategies": [],
        "cells": [],
        "report_path": None,
        "discord_alert_sent": False,
        "apply_demote_suggestion": suggestion,
    }
    md = spr2.render_markdown(result)
    assert "Registry unreadable" in md
    assert "Missing CRITICAL cells" not in md


def test_run_exit_code_1_when_registry_unreadable_even_without_critical(tmp_path, monkeypatch):
    def _broken_loader():
        raise ImportError("boom")

    monkeypatch.setattr(spr2, "_load_registry_cells", _broken_loader)
    # build_apply_demote_suggestion binds the default at def time; patch via
    # a wrapper so run() sees the broken loader.
    orig = spr2.build_apply_demote_suggestion
    monkeypatch.setattr(
        spr2,
        "build_apply_demote_suggestion",
        lambda cells, **kw: orig(cells, registry_loader=_broken_loader, **kw),
    )
    result, exit_code = spr2.run(
        _trades("n30_good", 30, 0.5),
        _promoted("n30_good"),
        now=NOW,
        report_dir=tmp_path,
        write_md=True,
        apply_demote=True,
    )
    assert result["summary"]["critical_count"] == 0
    assert result["apply_demote_suggestion"]["registry_readable"] is False
    assert exit_code == 1
    assert "Registry unreadable" in Path(result["report_path"]).read_text(encoding="utf-8")


def test_run_registry_readable_lists_registered_critical_as_not_missing(tmp_path):
    result, exit_code = spr2.run(
        _trades("bb_rsi_reversion", 30, -0.5, instrument="EUR_USD"),
        _promoted("bb_rsi_reversion"),
        now=NOW,
        report_dir=tmp_path,
        write_md=True,
        apply_demote=True,
    )
    s = result["apply_demote_suggestion"]
    assert s["registry_readable"] is True
    assert s["already_registered_cells"] == [("bb_rsi_reversion", "EUR_USD")]
    assert s["missing_cells"] == []
    md = Path(result["report_path"]).read_text(encoding="utf-8")
    assert "Already registered CRITICAL cells: `1`" in md
    assert "Missing CRITICAL cells: `0`" in md
    assert exit_code == 1
