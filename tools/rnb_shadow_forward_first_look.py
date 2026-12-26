#!/usr/bin/env python3
"""rnb_support_bounce × USD_JPY × BUY — stage-1 shadow forward LOCK の **first look** (rule:R1、機械判定)

pre-reg LOCK (2026-09-10、user 承認、変更禁止):
  knowledge-base/wiki/decisions/rnb-support-bounce-r1-packet-2026-09-10.md §9.1 (+ §6 草案)
  registry: rnb-support-bounce-shadow-forward (shadow_count_decision、since 2026-09-10、n_decide 41)
  amendment 2026-09-23 (層別既定): 同 registry message / packet (marker `[SHADOW_RELAX]` 一次キー、
  修理デプロイ 2026-09-22T20:06:42Z 二次キー、境界帯 20:04:56Z〜20:06:42Z は両側併記)
事前宣言 (本 tool の --verdict 実行前に固定):
  knowledge-base/wiki/decisions/rnb-shadow-forward-first-look-2026-12-26.md §1

LOCK の estimand / 境界 (そのまま転記、ここで再解釈しない):
  母集団 = 登録デプロイ (2026-09-10) 以降の forward shadow rows
           (USD_JPY × BUY, closed, dedup_violation=0, 厳格 shadow = is_shadow=1 ∧ oanda_trade_id 空)
           — 棄却側監視 tools/rnb_shadow_demote_gate.py::filter_gate_population と **同一関数** で抽出
  WR / net EV (friction 2.14p RT; shadow pnl_pips は mid-to-mid の gross なので net = gross − 2.14)
  採用境界 (stage-2 R1 起案条件) : N>=41 ∧ Wilson_lo(WR) > 49.0% ∧ net EV > 0   → ADOPT_BOUNDARY (user 決裁 = stage-2 起案)
  棄却境界                        : Wilson_hi(WR) < 42.9% (gross BEV)            → REJECT_BOUNDARY (user 決裁 = クローズ + auto_start=False)
  どちらでもない                  : N>=82 まで継続し 1 回限り再判定                 → CONTINUE_TO_82 (registry n_decide 41→82、Claude 執行)

2 モード (T11 verdict と同じ執行順序 — 凍結を判定より先に、判定は凍結ファイルだけを読む):
  --freeze   本番 /api/demo/trades から母集団を抽出し、行と sha256 を凍結保存。**outcome 統計は一切計算しない**
             (出力は件数のみ: 総数 / 宣言 N=41 到達時刻 / 層別 count)。
  --verdict  凍結ファイルを読み (sha 不一致なら判定しない)、§1 の境界を機械判定して JSON + MD を書く。

実行:
  python3 tools/rnb_shadow_forward_first_look.py --freeze  [--app-base URL]
  python3 tools/rnb_shadow_forward_first_look.py --verdict
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sys
from datetime import datetime, timezone

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AUDIT_DIR = os.path.join(REPO, "knowledge-base", "raw", "audits")
FROZEN = os.path.join(AUDIT_DIR, "rnb_shadow_forward_first_look_entries.json")
OUT_JSON = os.path.join(AUDIT_DIR, "rnb_shadow_forward_first_look_2026_12.json")
OUT_MD = os.path.join(AUDIT_DIR, "rnb_shadow_forward_first_look_2026_12.md")

REGISTRY_ID = "rnb-support-bounce-shadow-forward"
APP_BASE = "https://fx-ai-trader.onrender.com"
SINCE = "2026-09-10"                 # LOCK: 登録デプロイ日 = forward 母集団起点
MODE = "rnb_usdjpy"
N_DECLARED = 41                      # LOCK first look 閾値
N_SECOND_LOOK = 82                   # LOCK 「どちらでもない場合」の再判定閾値 (1 回限り)
FRICTION_RT_PIPS = 2.14              # USD_JPY RT (packet §3 / LOCK と同値、a priori)
WILSON_LO_ADOPT = 0.490              # 採用境界 (厳密超過)
WILSON_HI_REJECT = 0.429             # 棄却境界 (厳密未満)
Z = 1.96
RELAX_MARKER = "[SHADOW_RELAX]"      # amendment 一次キー
RELAX_DEPLOY_LIVE = "2026-09-22T20:06:42+00:00"    # amendment 二次キー (Render live)
RELAX_DEPLOY_BUILD_START = "2026-09-22T20:04:56+00:00"  # 境界帯の始点 (両側併記)
BOOT_B = 10_000
BOOT_SEED = 20260910

KEEP_KEYS = (
    "id", "trade_id", "entry_type", "instrument", "direction", "mode", "status",
    "is_shadow", "oanda_trade_id", "dedup_violation", "entry_time", "exit_time",
    "entry_price", "exit_price", "pnl_pips", "close_reason", "outcome",
    "spread_at_entry", "slippage_pips", "sl_initial", "sl", "tp", "tf",
)


def _sha(obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False,
                                     default=str).encode()).hexdigest()


def _parse_ts(s: str) -> datetime:
    s = str(s).replace("Z", "+00:00")
    dt = datetime.fromisoformat(s)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def wilson(wins: int, n: int, z: float = Z) -> tuple[float, float]:
    """Wilson score interval (lo, hi)。hi は棄却側監視 rnb_shadow_demote_gate.wilson_hi と同式。"""
    if n <= 0:
        return 0.0, 0.0
    p = wins / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    margin = (z * math.sqrt((p * (1 - p) / n) + (z * z / (4 * n * n)))) / denom
    return max(0.0, centre - margin), min(1.0, centre + margin)


def relax_gates(reasons) -> list[str]:
    """reasons から `[SHADOW_RELAX] <gate>` marker の gate 名を抽出 (無ければ [])。"""
    out: list[str] = []
    if isinstance(reasons, str):
        try:
            reasons = json.loads(reasons)
        except (ValueError, TypeError):
            reasons = [reasons]
    for r in reasons or []:
        s = str(r)
        if s.startswith(RELAX_MARKER):
            out.append(s[len(RELAX_MARKER):].strip() or "?")
    return out


def deploy_stratum(entry_time: str) -> str:
    """二次キー: 修理デプロイ前 / 境界帯 / 後。"""
    ts = _parse_ts(entry_time)
    if ts < _parse_ts(RELAX_DEPLOY_BUILD_START):
        return "pre_deploy"
    if ts < _parse_ts(RELAX_DEPLOY_LIVE):
        return "boundary_band"
    return "post_deploy"


def decide(n: int, wins: int, net_ev: float, *,
           n_declared: int = N_DECLARED,
           lo_adopt: float = WILSON_LO_ADOPT,
           hi_reject: float = WILSON_HI_REJECT) -> dict:
    """純関数 (テスト対象): LOCK §9.1 の境界をそのまま写像する。

    順序: 棄却境界 → 採用境界 → CONTINUE。両境界は排他 (hi<0.429 なら lo<0.49)。
    N < n_declared は first look の資格なし (INSUFFICIENT_N) — 本 tool は呼ばれない想定だが fail-loud。
    """
    lo, hi = wilson(wins, n)
    base = {"n": n, "wins": wins, "wr": (wins / n if n else 0.0),
            "wilson_lo": lo, "wilson_hi": hi, "net_ev": net_ev}
    if n < n_declared:
        return {**base, "state": "INSUFFICIENT_N",
                "detail": f"N={n} < {n_declared} — first look の資格なし (判定しない)"}
    if hi < hi_reject:
        return {**base, "state": "REJECT_BOUNDARY",
                "detail": (f"Wilson_hi={hi:.3f} < {hi_reject:.3f} — 棄却境界: クローズ + "
                           "auto_start=False 提案 (user 決裁)")}
    if lo > lo_adopt and net_ev > 0:
        return {**base, "state": "ADOPT_BOUNDARY",
                "detail": (f"Wilson_lo={lo:.3f} > {lo_adopt:.3f} ∧ net EV={net_ev:+.2f} > 0 — "
                           "採用境界: stage-2 R1 起案 (user 決裁)")}
    why = []
    if not lo > lo_adopt:
        why.append(f"Wilson_lo={lo:.3f} ≤ {lo_adopt:.3f}")
    if not net_ev > 0:
        why.append(f"net EV={net_ev:+.2f} ≤ 0")
    return {**base, "state": "CONTINUE_TO_82",
            "detail": ("どちらの境界でもない (" + " / ".join(why) + f"; Wilson_hi={hi:.3f} ≥ "
                       f"{hi_reject:.3f}) — N≥{N_SECOND_LOOK} まで継続し 1 回限り再判定 (LOCK §9.1)")}


def stats(rows: list[dict], *, friction: float = FRICTION_RT_PIPS,
          boot: bool = True) -> dict:
    """記述統計 (判定は decide() が境界だけを読む)。pnl_pips は gross (mid-to-mid)。"""
    n = len(rows)
    if n == 0:
        return {"n": 0}
    pnl = [float(r["pnl_pips"]) for r in rows]
    wins = sum(1 for p in pnl if p > 0)
    losses = sum(1 for p in pnl if p < 0)
    gross = sum(pnl) / n
    lo, hi = wilson(wins, n)
    gp = sum(p for p in pnl if p > 0)
    gl = -sum(p for p in pnl if p < 0)
    out = {
        "n": n, "wins": wins, "losses": losses, "flat": n - wins - losses,
        "wr": wins / n, "wilson_lo": lo, "wilson_hi": hi,
        "gross_ev": gross, "net_ev": gross - friction, "friction": friction,
        "sum_gross": sum(pnl), "sum_net": sum(pnl) - friction * n,
        "avg_win": (gp / wins if wins else 0.0),
        "avg_loss": (-gl / losses if losses else 0.0),
        "profit_factor": (gp / gl if gl > 0 else float("inf")),
        "median": sorted(pnl)[n // 2] if n % 2 else (sorted(pnl)[n // 2 - 1] + sorted(pnl)[n // 2]) / 2,
        "entry_time_range": [rows[0]["entry_time"], rows[-1]["entry_time"]],
    }
    if n >= 2:
        mean = gross
        var = sum((p - mean) ** 2 for p in pnl) / (n - 1)
        se = math.sqrt(var / n)
        out["sd"] = math.sqrt(var)
        out["t_gross"] = mean / se if se > 0 else 0.0
        out["t_net"] = (mean - friction) / se if se > 0 else 0.0
        # lag-1 autocorrelation of pnl in entry order (擬似反復の記録)
        num = sum((pnl[i] - mean) * (pnl[i + 1] - mean) for i in range(n - 1))
        den = sum((p - mean) ** 2 for p in pnl)
        out["lag1_rho"] = num / den if den > 0 else 0.0
    if boot and n >= 5:
        import random
        rng = random.Random(BOOT_SEED)
        means = []
        for _ in range(BOOT_B):
            s = 0.0
            for _ in range(n):
                s += pnl[rng.randrange(n)]
            means.append(s / n)
        means.sort()
        out["boot_gross_ci95"] = [means[int(0.025 * BOOT_B)], means[int(0.975 * BOOT_B) - 1]]
        out["boot_p_net_le_0"] = sum(1 for m in means if m - friction <= 0) / BOOT_B
    # close_reason / monthly sign (記述)
    cr: dict[str, int] = {}
    monthly: dict[str, dict] = {}
    for r in rows:
        k = str(r.get("close_reason") or "?")
        cr[k] = cr.get(k, 0) + 1
        m = str(r["entry_time"])[:7]
        d = monthly.setdefault(m, {"n": 0, "wins": 0, "sum_gross": 0.0})
        d["n"] += 1
        d["wins"] += 1 if float(r["pnl_pips"]) > 0 else 0
        d["sum_gross"] += float(r["pnl_pips"])
    for m, d in monthly.items():
        d["sum_net"] = d["sum_gross"] - friction * d["n"]
    out["close_reason"] = cr
    out["monthly"] = monthly
    return out


def strata(rows: list[dict]) -> dict:
    """amendment 2026-09-23 の層別: 一次 = marker 有/無、二次 = デプロイ前/境界帯/後。"""
    out: dict = {}
    for r in rows:
        k1 = "marker_yes" if r.get("relax_gates") else "marker_no"
        k2 = r.get("deploy_stratum") or deploy_stratum(r["entry_time"])
        for key in (k1, k2, f"{k1}__{k2}"):
            out.setdefault(key, []).append(r)
    return out


def declared_subset(rows: list[dict], n_declared: int = N_DECLARED) -> list[dict]:
    """宣言 N 到達時に見えていたはずの標本 = entry_time 昇順の先頭 n_declared 行。"""
    rows = sorted(rows, key=lambda r: (str(r.get("entry_time") or ""), str(r.get("id"))))
    return rows[:n_declared]


# ───────────────────────────── freeze ─────────────────────────────

def run_freeze(app_base: str, trades: list[dict] | None = None) -> dict:
    sys.path.insert(0, os.path.join(REPO, "tools"))
    from rnb_shadow_demote_gate import filter_gate_population  # 棄却側監視と同一の母集団関数
    if trades is None:
        import prereg_trigger_watch as w  # 監視器と同じ取得経路
        trades = w.fetch_trades_window(SINCE, app_base, mode=MODE)
        if trades is None:
            raise SystemExit("trades API unavailable — freeze 中止 (判定しない)")
    kept, excluded = filter_gate_population(trades)
    rows = []
    for t in kept:
        r = {k: t.get(k) for k in KEEP_KEYS}
        r["relax_gates"] = relax_gates(t.get("reasons"))
        r["deploy_stratum"] = deploy_stratum(r["entry_time"])
        rows.append(r)
    rows.sort(key=lambda r: (str(r.get("entry_time") or ""), str(r.get("id"))))
    n = len(rows)
    st = strata(rows)
    out = {
        "registry_id": REGISTRY_ID,
        "prereg": "knowledge-base/wiki/decisions/rnb-support-bounce-r1-packet-2026-09-10.md §9.1",
        "declaration": "knowledge-base/wiki/decisions/rnb-shadow-forward-first-look-2026-12-26.md §1",
        "frozen_utc": datetime.now(timezone.utc).isoformat(),
        "source": f"{app_base}/api/demo/trades (since {SINCE}, mode={MODE}, fetch_trades_window)",
        "population": "rnb_support_bounce × USD_JPY × BUY, closed, dedup_violation=0, is_shadow=1 ∧ oanda_trade_id 空 "
                      "(rnb_shadow_demote_gate.filter_gate_population)",
        "n_fetched": len(trades),
        "n_strict": n,
        "excluded": excluded,
        "n_declared": N_DECLARED,
        # 宣言 N 到達時刻 = first look が due になった時刻 (optional-stopping 露出の開示用、件数のみ)
        "declared_n_reached_at": rows[N_DECLARED - 1]["entry_time"] if n >= N_DECLARED else None,
        "entry_time_range": [rows[0]["entry_time"], rows[-1]["entry_time"]] if rows else None,
        "strata_counts": {k: len(v) for k, v in sorted(st.items())},
        "relax_gate_counts": _gate_counts(rows),
        "friction_rt_pips": FRICTION_RT_PIPS,
        "rows_sha256": _sha(rows),
        "rows": rows,
    }
    os.makedirs(AUDIT_DIR, exist_ok=True)
    with open(FROZEN, "w") as f:
        json.dump(out, f, indent=1, ensure_ascii=False, default=str)
    return out


def _gate_counts(rows: list[dict]) -> dict:
    c: dict[str, int] = {}
    for r in rows:
        for g in r.get("relax_gates") or []:
            c[g] = c.get(g, 0) + 1
    return c


# ───────────────────────────── verdict ─────────────────────────────

INVALID_EXCLUSION_KEYS = ("ambiguous_shadow_with_fill", "pnl_missing")


def invalid_reasons(frozen: dict) -> list[str]:
    """§1.4 INVALID 条件 (fail-loud): 凍結時の除外計数のうち shadow_only 構造保証の破れ
    (is_shadow=1 なのに fill id) / pnl 欠落が 1 件でもあれば判定しない。"""
    exc = frozen.get("excluded") or {}
    out = []
    for k in INVALID_EXCLUSION_KEYS:
        v = int(exc.get(k, 0) or 0)
        if v > 0:
            out.append(f"{k}={v}")
    if frozen.get("n_strict") is not None and frozen["n_strict"] != len(frozen.get("rows") or []):
        out.append(f"n_strict={frozen['n_strict']} != rows={len(frozen.get('rows') or [])}")
    return out


def analyze(frozen: dict) -> dict:
    rows = frozen["rows"]
    if _sha(rows) != frozen["rows_sha256"]:
        raise SystemExit("rows sha256 mismatch — 凍結ファイルが改変されている (判定しない)")
    bad = invalid_reasons(frozen)
    if bad:
        # §1.4: 統計を「計算もしない」早期 return (T11 verdict の Codex P2 と同型)
        return {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "registry_id": REGISTRY_ID,
            "frozen_utc": frozen.get("frozen_utc"),
            "rows_sha256": frozen["rows_sha256"],
            "n_strict": frozen.get("n_strict"),
            "decision": {"state": "INVALID",
                         "detail": "§1.4 INVALID: " + ", ".join(bad) + " — 判定しない (修理後 1 回だけ再判定可)"},
        }
    primary = stats(rows)
    dec = decide(primary["n"], primary["wins"], primary["net_ev"])
    sub41 = declared_subset(rows)
    s41 = stats(sub41)
    dec41 = decide(s41["n"], s41["wins"], s41["net_ev"]) if s41["n"] else {"state": "INSUFFICIENT_N"}
    st = strata(rows)
    strata_stats = {k: stats(v, boot=False) for k, v in sorted(st.items())}
    # amendment: marker 無し副次表 = stage-2 live 化でも到達可能な母集団の代理
    mk_no = st.get("marker_no", [])
    s_no = stats(mk_no, boot=False)
    dec_no = (decide(s_no["n"], s_no["wins"], s_no["net_ev"], n_declared=1)
              if s_no.get("n") else {"state": "EMPTY"})
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "registry_id": REGISTRY_ID,
        "frozen_utc": frozen["frozen_utc"],
        "rows_sha256": frozen["rows_sha256"],
        "n_strict": primary["n"],
        "n_declared": N_DECLARED,
        "declared_n_reached_at": frozen.get("declared_n_reached_at"),
        "primary": primary,
        "decision": dec,
        "declared_subset": {"stats": s41, "decision": dec41},
        "strata": strata_stats,
        "marker_no_subtable": {"stats": s_no, "boundary_read": dec_no},
        "relax_gate_counts": frozen.get("relax_gate_counts"),
    }


def _fmt_stats(s: dict) -> str:
    if not s or not s.get("n"):
        return "| (空) | | | | | | | |"
    return (f"| {s['n']} | {s['wins']} | {s['wr']*100:.1f}% | {s['wilson_lo']*100:.1f}% | "
            f"{s['wilson_hi']*100:.1f}% | {s['gross_ev']:+.2f} | **{s['net_ev']:+.2f}** | "
            f"{s.get('profit_factor', 0):.2f} |")


def render_md(res: dict) -> str:
    if res["decision"]["state"] == "INVALID":
        return (f"# rnb_support_bounce shadow forward — first look ({res['generated_at']})\n\n"
                f"- **判定: INVALID** — {res['decision']['detail']}\n")
    p, d = res["primary"], res["decision"]
    hdr = ("| 標本 | N | wins | WR | Wilson_lo | Wilson_hi | gross EV | net EV (f2.14) | PF |\n"
           "|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    lines = [
        f"# rnb_support_bounce shadow forward — first look ({res['generated_at']})",
        "",
        f"- registry: `{res['registry_id']}` / 凍結 {res['frozen_utc']} / rows sha256 `{res['rows_sha256'][:16]}…`",
        f"- 母集団: 厳格 shadow N={res['n_strict']} (宣言 N={res['n_declared']} 到達 {res['declared_n_reached_at']})",
        f"- **判定 (総数、凍結境界): {d['state']}** — {d['detail']}",
        "",
        "## 主表 (総数) / 宣言 N 到達時標本 (先頭 41 行) / marker 無し副次表",
        "", hdr,
        "| **総数** " + _fmt_stats(p),
        "| 先頭 41 行 (宣言 N) " + _fmt_stats(res["declared_subset"]["stats"]),
        "| marker 無し " + _fmt_stats(res["marker_no_subtable"]["stats"]),
        "",
        f"- 先頭 41 行の境界読み: {res['declared_subset']['decision'].get('state')} / "
        f"marker 無しの境界読み: {res['marker_no_subtable']['boundary_read'].get('state')}",
        f"- gross EV boot 95% CI [{p.get('boot_gross_ci95', [0, 0])[0]:+.2f}, {p.get('boot_gross_ci95', [0, 0])[1]:+.2f}] / "
        f"P(net ≤ 0) {p.get('boot_p_net_le_0')} / "
        f"t_net {p.get('t_net', 0):.2f} / lag-1 ρ {p.get('lag1_rho', 0):+.2f} / sd {p.get('sd', 0):.1f}",
        f"- avg win {p['avg_win']:+.2f} / avg loss {p['avg_loss']:+.2f} / median {p['median']:+.2f} / "
        f"sum net {p['sum_net']:+.1f}",
        f"- close_reason: {json.dumps(p['close_reason'], ensure_ascii=False)}",
        "",
        "## 層別 (amendment 2026-09-23: marker 有/無 × デプロイ前/境界帯/後)",
        "", hdr,
    ]
    for k, s in res["strata"].items():
        lines.append(f"| {k} " + _fmt_stats(s))
    lines += ["", f"- relax gate counts: {json.dumps(res['relax_gate_counts'], ensure_ascii=False)}",
              "", "## 月別 (記述)", "", "| 月 | N | wins | sum gross | sum net |", "|---|---:|---:|---:|---:|"]
    for m, v in sorted(p["monthly"].items()):
        lines.append(f"| {m} | {v['n']} | {v['wins']} | {v['sum_gross']:+.1f} | {v['sum_net']:+.1f} |")
    return "\n".join(lines) + "\n"


def run_verdict() -> dict:
    with open(FROZEN) as f:
        frozen = json.load(f)
    res = analyze(frozen)
    with open(OUT_JSON, "w") as f:
        json.dump(res, f, indent=1, ensure_ascii=False, default=str)
    with open(OUT_MD, "w") as f:
        f.write(render_md(res))
    print(render_md(res))
    print(f"saved: {OUT_JSON} / {OUT_MD}")
    return res


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--freeze", action="store_true")
    mode.add_argument("--verdict", action="store_true")
    ap.add_argument("--app-base", default=APP_BASE)
    args = ap.parse_args()
    if args.freeze:
        out = run_freeze(args.app_base)
        print(json.dumps({k: out[k] for k in ("n_fetched", "n_strict", "excluded", "n_declared",
                                              "declared_n_reached_at", "entry_time_range",
                                              "strata_counts", "relax_gate_counts", "rows_sha256")},
                         ensure_ascii=False))
        print(f"saved: {FROZEN}")
    else:
        run_verdict()


if __name__ == "__main__":
    main()
