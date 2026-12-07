"""tools/be_lock_ab_monitor.py — entrypoint import + fail-loud pins (rule:R3, 2026-12-07).

Same defect family as tools/shadow_promote_r2_alert.py (2026-12-06): launched
as `python3 tools/be_lock_ab_monitor.py`, sys.path[0] is tools/, so
`modules.demo_trader` was unimportable and the `except Exception` folded the
production BE-lock trigger table into a silent default. The eligibility
count derived from it was computed and never printed, so nothing could
reveal the fold. Pins: (1) run the way the docstring says (cwd=tools/, no
project root on sys.path) and the table is readable; (2) an unreadable
table is visible on stdout + stderr and exits 1; (3) the counterfactual —
with the project root stripped and the `sys.path` repair undone — fails to
import, proving the pin is load-bearing.
wiki/lessons/lesson-script-entrypoint-import-silently-empty-2026-12-06.md
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import tools.be_lock_ab_monitor as blm

_TOOLS_DIR = Path(blm.__file__).resolve().parent
_ROOT = _TOOLS_DIR.parent


def _trades(n: int = 6) -> list[dict]:
    rows = []
    for i in range(n):
        rows.append({
            "trade_id": f"t{i}",
            "is_shadow": 1,
            "instrument": "USD_JPY",
            "direction": "BUY",
            "entry_type": "ema_trend_scalp",
            "entry_time": "2026-07-01T00:00:00",
            "pnl_pips": 1.5 if i % 2 else -2.0,
        })
    return rows


def _clean_env() -> dict:
    return {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}


def test_trigger_table_readable_when_run_from_tools_dir(tmp_path):
    # Positive control: cwd=tools/, project root removed from sys.path, the
    # script launched by path exactly like the docstring usage.
    dump = tmp_path / "trades.json"
    dump.write_text(json.dumps({"trades": _trades()}))
    proc = subprocess.run(
        [sys.executable, str(_TOOLS_DIR / "be_lock_ab_monitor.py"),
         "--json", str(dump), "--ab-fraction", "0.5"],
        cwd=str(_TOOLS_DIR),
        env=_clean_env(),
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "BE-lock trigger table: readable" in proc.stdout
    assert "UNREADABLE" not in proc.stdout
    assert "trigger table unreadable" not in proc.stderr


def test_counterfactual_without_sys_path_repair_cannot_import_modules():
    # Undo the repair in-process (strip the project root, cwd=tools/) and
    # show the loader reports unreadable instead of a silent default. This
    # is the pre-fix state: it proves the sys.path insert is load-bearing.
    code = (
        "import sys, json\n"
        "sys.path[:] = [p for p in sys.path if p not in (%r, '')]\n"
        "sys.path.insert(0, %r)\n"
        "import be_lock_ab_monitor as m\n"
        "sys.path[:] = [p for p in sys.path if p != %r]\n"
        "sys.modules.pop('modules', None); sys.modules.pop('modules.demo_trader', None)\n"
        "r = m.load_be_lock_trigger_table()\n"
        "print(json.dumps({'readable': r['readable'], 'error': r['error']}))\n"
    ) % (str(_ROOT), str(_TOOLS_DIR), str(_ROOT))
    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(_TOOLS_DIR),
        env=_clean_env(),
        capture_output=True,
        text=True,
        check=True,
    )
    out = json.loads(proc.stdout.strip().splitlines()[-1])
    assert out["readable"] is False
    assert "ModuleNotFoundError" in out["error"]


def test_unreadable_trigger_table_is_loud_and_exits_1(capsys):
    def _broken():
        return {
            "readable": False,
            "error": "ModuleNotFoundError: No module named 'modules'",
            "trigger_for": None,
            "default_trigger_pips": blm.MFE_BE_LOCK_FALLBACK_TRIGGER_PIPS,
        }

    rc = blm.report(_trades(), 0.5, trigger_loader=_broken)
    captured = capsys.readouterr()
    assert rc == 1
    assert "UNREADABLE" in captured.out
    assert "n/a" in captured.out
    assert "trigger table unreadable" in captured.err


def test_readable_trigger_table_prints_eligibility_count(capsys):
    def _ok():
        return {
            "readable": True,
            "error": None,
            "trigger_for": lambda et, default: 2.0,  # every strategy eligible
            "default_trigger_pips": 2.0,
        }

    trades = _trades()
    rc = blm.report(trades, 1.0, trigger_loader=_ok)  # fraction 1.0 → all B
    captured = capsys.readouterr()
    # ab_fraction=1.0 puts every trade in B and A is empty → rc 1 by the
    # pre-existing "both groups non-empty" rule, not by the table check.
    assert rc == 1
    assert "BE-lock trigger table: readable" in captured.out
    assert f"B trades in BE-lock-eligible strategies: {len(trades)}" in captured.out
    assert captured.err == ""
