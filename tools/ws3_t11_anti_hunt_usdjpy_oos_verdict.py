#!/usr/bin/env python3
"""WS3 T11 — sr_anti_hunt_bounce × USD_JPY の 1 回限り OOS スクリーン (rule:R1 verdict、機械判定)

pre-reg (2026-07-11、変更禁止): knowledge-base/wiki/analyses/ws3-t10-t11-entry-quality-diagnosis-2026-07-11.md §2-3
  「shadow N≥30 到達で round-1/round-2 と同一の OOS スクリーン (非診断窓での ratio 再計測 +
   block bootstrap + BH-FDR + first-touch EV レグ + ナイフエッジ3点) の 1 回限り検証枠」
registry: ws3-t11-anti-hunt-usdjpy-recheck (shadow_count_decision、since 2026-07-11、n_decide 30)
事前宣言 (本 tool 実行前に固定、観測前): knowledge-base/wiki/decisions/ws3-t11-anti-hunt-usdjpy-oos-verdict-2026-12-25.md §1

2 モード (round-2 / stage-2 と同じ執行順序 — エントリー抽出 → N 凍結を判定より先に):
  --freeze   本番 /api/demo/trades (since 2026-07-11) から当該セルの shadow 行を抽出し、
             verdict 母集団 (unique = dedup_violation!=1 ∧ closed ∧ is_shadow=1) と
             探索窓分位点 grid (round-1 checkpoint、H=24) を凍結保存。判定統計は一切計算しない。
  --verdict  凍結済み entries を読み、主 checkout の Massive 15m parquet で forward MFE/MAE と
             first-touch EV を計算し、§1 の gate を機械判定。

判定 (全て充足で PASS、1 つでも欠ければ FAIL):
  (A) ratio レグ: 主 horizon H=24 (15m bars = 6h、探索窓の 1.71 が立つ horizon) の
      median(MFE)/median(MAE) ≥ 1.2 ∧ 日次ブロックブートストラップ (B=10,000、seed=20260709、
      round-1 判定器 tools/ws3_oos_verdict.py の cell_stats を import 流用) p=P(ratio≤1) ≤ 0.10
      (BH-FDR q=0.10、m=1 ⇒ p≤q) ∧ unique N ≥ 30
  (B) EV レグ: 探索窓 (round-1 checkpoint、同セル N=19、H=24) の分位点 {50,75,90} で凍結した
      TP×SL 3×3 grid (OOS で再アンカーしない) の first-touch 摩擦調整 EV (hold=24 bars、
      同一バー TP+SL = SL 優先、timeout = 最終バー close、摩擦 USD_JPY 2.14p RT) について
      best 構成の 3×3 近傍平均 ≥ +0.5 p/t ∧ 隣接 (Manhattan 距離1) 過半 EV>0
  ナイフエッジ (stage-2 §5): 擬似反復 = 日次ブロック設計 + lag-1 ρ 記録 / 孤立格子点 = (B) 隣接過半 /
      fold 集中 = best 構成の時系列 3-fold + LOFO>0 (gate) / EV' (timeout pnl→0) ≥ 0 (gate)
  整合: ep (shadow fill) が entry bar の [Low−tol, High+tol] の外 → recon_fail (除外、fail-loud)。
      recon_fail が母集団の 10% 超なら verdict=INVALID (判定しない)。

実行:
  python3 tools/ws3_t11_anti_hunt_usdjpy_oos_verdict.py --freeze [--app-base URL]
  python3 tools/ws3_t11_anti_hunt_usdjpy_oos_verdict.py --verdict --parquet-dir <main repo data/cache/massive>
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from datetime import datetime, timezone

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BT_DIR = os.path.join(REPO, "knowledge-base", "raw", "bt-results")
R1_CHECKPOINT = os.path.join(BT_DIR, ".ws3_mfe_scan_checkpoint.json")
OOS1_SCAN = os.path.join(BT_DIR, "ws3_mfe_scan_2026_07_oos_2024_2025.json")
FROZEN = os.path.join(BT_DIR, "ws3_t11_anti_hunt_usdjpy_oos_entries.json")
OUT_JSON = os.path.join(BT_DIR, "ws3_t11_anti_hunt_usdjpy_oos_2026_12.json")
OUT_MD = os.path.join(BT_DIR, "ws3_t11_anti_hunt_usdjpy_oos_2026_12.md")

ENTRY_TYPE = "sr_anti_hunt_bounce"
PAIR = "USD_JPY"
SINCE = "2026-07-11"            # registry `since` (診断起票日)
APP_BASE = "https://fx-ai-trader.onrender.com"
PRIMARY_H = 24                  # 15m bars (= 6h)
HORIZONS = [6, 12, 24, 48, 96]
PCTS = (50, 75, 90)
FRICTION_RT_PIPS = 2.14         # USD_JPY 往復 (round-2 §2b と同値、a priori)
MIN_N = 30
RATIO_FLOOR = 1.2
FDR_Q = 0.10                    # m=1 ⇒ p ≤ q
NB_MEAN_FLOOR = 0.5
EP_TOL_PIPS = 3.0               # shadow fill vs Massive bar range の許容 (feed 差)
INVALID_RECON_SHARE = 0.10
PIP = 0.01


def _pip(pair: str) -> float:
    return 0.01 if pair.endswith("_JPY") else 0.0001


def is_verdict_row(r: dict) -> bool:
    """verdict 母集団 = shadow ∧ closed ∧ unique (dedup_violation != 1) ∧ 当該セル"""
    return (r.get("entry_type") == ENTRY_TYPE and r.get("instrument") == PAIR
            and r.get("is_shadow") in (1, True, "1")
            and r.get("pnl_pips") is not None
            and r.get("dedup_violation") != 1
            and r.get("direction") in ("BUY", "SELL")
            and r.get("entry_price") is not None and r.get("entry_time"))


def freeze_grid(checkpoint_rows: list, h: int = PRIMARY_H) -> dict:
    """探索窓 checkpoint の当該セルから round-2 §2(ii) と同形の 3×3 grid を凍結。
    TP = int(round(percentile(mfe_H, p))) / SL = int(round(percentile(mae_H, p)))、SL/TP 下限 1 pip。"""
    import numpy as np
    rows = [r for r in checkpoint_rows
            if r.get("entry_type") == ENTRY_TYPE and r.get("pair") == PAIR]
    mfe = np.array([r[f"mfe_{h}"] for r in rows], dtype=float)
    mae = np.array([r[f"mae_{h}"] for r in rows], dtype=float)
    tp = [max(1, int(round(float(np.percentile(mfe, p))))) for p in PCTS]
    sl = [max(1, int(round(float(np.percentile(mae, p))))) for p in PCTS]
    return {"n_explore": len(rows), "h": h, "tp_grid": tp, "sl_grid": sl,
            "explore_ratio_h": (round(float(np.median(mfe) / np.median(mae)), 4)
                                if len(rows) and np.median(mae) > 0 else None)}


def entry_bar_pos(idx, ts) -> int:
    """entry_time を含む bar (start ≤ ts) の位置。shadow は bar 内約定なので
    BT の「entry bar = 次バー」に対応する bar は ts を含む bar 自身。"""
    pos = int(idx.searchsorted(ts, side="right")) - 1
    return pos


def forward_mfe_mae(hi, lo, pos: int, sig: str, ep: float, h: int):
    """round-1 forward_mfe と同形: [pos, pos+h] の h+1 bars。"""
    import numpy as np
    end = min(pos + h + 1, len(hi))
    if end <= pos or pos < 0:
        return None, None
    hh, ll = hi[pos:end], lo[pos:end]
    if sig == "BUY":
        return float(np.max(hh) - ep), float(ep - np.min(ll))
    return float(ep - np.min(ll)), float(np.max(hh) - ep)


def first_touch(hi, lo, cl, ep, sig, tp_px, sl_px):
    """stage-2 / round-2 と同形 (SL 優先 / timeout = 最終バー close)"""
    d = 1.0 if sig == "BUY" else -1.0
    tp_lvl = ep + d * tp_px
    sl_lvl = ep - d * sl_px
    for i in range(len(hi)):
        hit_tp = hi[i] >= tp_lvl if d > 0 else lo[i] <= tp_lvl
        hit_sl = lo[i] <= sl_lvl if d > 0 else hi[i] >= sl_lvl
        if hit_tp and hit_sl:
            return -sl_px, "sl"
        if hit_sl:
            return -sl_px, "sl"
        if hit_tp:
            return tp_px, "tp"
    return (cl[-1] - ep) * d, "timeout"


def ev_grid_sim(ok_rows, hi_a, lo_a, cl_a, H, configs, pip, offset=0):
    """各 entry (pos+offset から H bars) で grid 全構成の first-touch pnl (pips) と leg を返す。"""
    pnl = {cfg: [] for cfg in configs}
    leg = {cfg: [] for cfg in configs}
    for x in ok_rows:
        start = x["pos"] + offset
        if start + H > len(hi_a):
            continue
        sl_ = slice(start, start + H)
        hi, lo, cl = hi_a[sl_], lo_a[sl_], cl_a[sl_]
        for (tp, sl) in configs:
            p, lg = first_touch(hi, lo, cl, x["ep"], x["sig"], tp * pip, sl * pip)
            pnl[(tp, sl)].append(p / pip)
            leg[(tp, sl)].append(lg)
    return pnl, leg


def evaluate_gates(s: dict, p_floor: float = FDR_Q) -> dict:
    """§1 の gate 合成。s = cell 分析 dict (ratio / boot_p / n / ev_leg / recon_share)。"""
    e_ = s.get("ev_leg") or {}
    adj = str(e_.get("adjacent_positive", "0/0")).split("/")
    if s.get("recon_share") is not None and s["recon_share"] > INVALID_RECON_SHARE:
        return {"pass": False, "verdict": "INVALID",
                "fail_reason": f"recon_fail share {s['recon_share']:.3f} > {INVALID_RECON_SHARE}"}
    g = {
        "A_ratio_floor": bool(s.get("ratio") is not None and s["ratio"] >= RATIO_FLOOR),
        "A_boot_p": bool(s.get("boot_p") is not None and s["boot_p"] <= p_floor),
        "A_min_n": bool(int(s.get("n") or 0) >= MIN_N),
        "B_nb_mean_floor": bool(e_.get("nb3x3_mean_ev") is not None
                                and e_["nb3x3_mean_ev"] >= NB_MEAN_FLOOR),
        "B_adjacent_majority": int(adj[0]) * 2 > int(adj[1]) if len(adj) == 2 and adj[1].isdigit() and int(adj[1]) > 0 else False,
        "knife_fold_lofo": bool(e_.get("lofo_ev") is not None and e_["lofo_ev"] > 0),
        "knife_ev_prime": bool(e_.get("ev_prime_timeout0") is not None
                               and e_["ev_prime_timeout0"] >= 0),
    }
    g["pass"] = all(g.values())
    g["verdict"] = "PASS" if g["pass"] else "FAIL"
    return g


def _sha(obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, default=str).encode()).hexdigest()


def run_freeze(app_base: str) -> dict:
    sys.path.insert(0, os.path.join(REPO, "tools"))
    import prereg_trigger_watch as w  # 監視器と同じ取得経路 (count の estimand を揃える)
    trades = w.fetch_trades_window(SINCE, app_base)
    if trades is None:
        raise SystemExit("trades API unavailable — freeze 中止 (判定しない)")
    cell = [t for t in trades if t.get("entry_type") == ENTRY_TYPE
            and t.get("instrument") == PAIR]
    keep = ["id", "trade_id", "entry_type", "instrument",
            "entry_time", "entry_price", "direction", "is_shadow",
            "dedup_violation", "pnl_pips", "outcome", "status", "exit_time",
            "spread_at_entry", "mode", "tf", "sl_initial", "tp"]
    rows = [{k: t.get(k) for k in keep} for t in cell]
    rows.sort(key=lambda r: (r.get("entry_time") or "", str(r.get("id"))))
    verdict_rows = [r for r in rows if is_verdict_row(r)]
    ck = json.load(open(R1_CHECKPOINT))
    grid = freeze_grid(ck, PRIMARY_H)
    out = {
        "registry_id": "ws3-t11-anti-hunt-usdjpy-recheck",
        "prereg": "knowledge-base/wiki/analyses/ws3-t10-t11-entry-quality-diagnosis-2026-07-11.md §2-3",
        "declaration": "knowledge-base/wiki/decisions/ws3-t11-anti-hunt-usdjpy-oos-verdict-2026-12-25.md §1",
        "frozen_utc": datetime.now(timezone.utc).isoformat(),
        "source": f"{app_base}/api/demo/trades (since {SINCE}, fetch_trades_window)",
        "cell": f"{ENTRY_TYPE}__{PAIR}",
        "n_contract_count": len(cell),          # 監視器の count (全方向・dedup 込み・closed 込み)
        "n_verdict": len(verdict_rows),         # unique ∧ closed ∧ shadow
        "n_dedup_excluded": sum(1 for r in rows if r.get("dedup_violation") == 1),
        "n_open_excluded": sum(1 for r in rows if r.get("pnl_pips") is None),
        "direction_counts": {d: sum(1 for r in verdict_rows if r["direction"] == d)
                             for d in ("BUY", "SELL")},
        "entry_time_range": [verdict_rows[0]["entry_time"], verdict_rows[-1]["entry_time"]]
        if verdict_rows else None,
        "grid": grid,
        "friction_rt_pips": FRICTION_RT_PIPS,
        "primary_h": PRIMARY_H,
        "rows_sha256": _sha(rows),
        "rows": rows,
    }
    os.makedirs(BT_DIR, exist_ok=True)
    with open(FROZEN, "w") as f:
        json.dump(out, f, indent=1, ensure_ascii=False)
    return out


def analyze(frozen: dict, df) -> dict:
    """凍結 entries + parquet → cell 分析 dict (gate 判定前)。"""
    import numpy as np
    import pandas as pd
    sys.path.insert(0, os.path.join(REPO, "tools"))
    import ws3_oos_verdict as r1judge

    rows = [r for r in frozen["rows"] if is_verdict_row(r)]
    idx = df.index
    if idx.tz is None:
        df = df.tz_localize("UTC")
        idx = df.index
    hi_a, lo_a, cl_a = df["High"].values, df["Low"].values, df["Close"].values
    H = frozen["primary_h"]
    pip = _pip(PAIR)
    ok_rows, recon_fail, recon_reasons = [], 0, {}
    for r in rows:
        ts = pd.Timestamp(r["entry_time"])
        if ts.tzinfo is None:
            ts = ts.tz_localize("UTC")
        pos = entry_bar_pos(idx, ts)
        if pos < 0 or pos + H + 1 > len(idx):
            recon_fail += 1
            recon_reasons["window"] = recon_reasons.get("window", 0) + 1
            continue
        ep = float(r["entry_price"])
        if ep < lo_a[pos] - EP_TOL_PIPS * pip or ep > hi_a[pos] + EP_TOL_PIPS * pip:
            recon_fail += 1
            recon_reasons["ep_out_of_bar"] = recon_reasons.get("ep_out_of_bar", 0) + 1
            continue
        row = {"entry_time": r["entry_time"], "sig": r["direction"], "ep": ep,
               "pos": pos, "pnl_pips_realized": r.get("pnl_pips")}
        for h in HORIZONS:
            mfe, mae = forward_mfe_mae(hi_a, lo_a, pos, r["direction"], ep, h)
            if mfe is None:
                row = None
                break
            row[f"mfe_{h}"] = round(mfe / pip, 2)
            row[f"mae_{h}"] = round(mae / pip, 2)
        if row is None:
            recon_fail += 1
            recon_reasons["window"] = recon_reasons.get("window", 0) + 1
            continue
        ok_rows.append(row)
    n = len(ok_rows)
    s = {"cell": frozen["cell"], "primary_h": H, "n": n,
         "n_verdict_frozen": frozen["n_verdict"],
         "recon_fail": recon_fail, "recon_reasons": recon_reasons,
         "recon_share": (recon_fail / frozen["n_verdict"]) if frozen["n_verdict"] else None,
         "explore_ratio_h24": frozen["grid"].get("explore_ratio_h"),
         "direction_counts": {d: sum(1 for x in ok_rows if x["sig"] == d) for d in ("BUY", "SELL")}}
    if s["recon_share"] is not None and s["recon_share"] > INVALID_RECON_SHARE:
        # §1.5: INVALID は「統計を見ていない」ことが再判定の前提 — ここで打ち切る
        # (recon 診断のみ返し、ratio / bootstrap / EV grid は計算も出力もしない)
        s["invalid"] = True
        return s
    if n == 0:
        return s
    # pre-fill 露出 (記述): entry_time − bar start。shadow は closed-bar 評価直後に約定するので小さいはず
    pre = np.array([(pd.Timestamp(x["entry_time"]) - idx[x["pos"]]).total_seconds() for x in ok_rows])
    s["prefill_seconds"] = {"p50": round(float(np.median(pre)), 1), "p90": round(float(np.percentile(pre, 90)), 1),
                            "max": round(float(pre.max()), 1), "share_le_120s": round(float((pre <= 120).mean()), 3)}
    rng = np.random.default_rng(r1judge.SEED)
    s.update(r1judge.cell_stats(ok_rows, H, rng))
    adj = {}
    for ha in HORIZONS:
        m = np.array([x[f"mfe_{ha}"] for x in ok_rows], dtype=float)
        a = np.array([x[f"mae_{ha}"] for x in ok_rows], dtype=float)
        am = float(np.median(a))
        adj[f"h{ha}"] = {"ratio": round(float(np.median(m)) / am, 3) if am > 0 else None,
                         "mfe_p50": round(float(np.median(m)), 2), "mae_p50": round(am, 2),
                         "p_mfe_ge15": round(float((m >= 15).mean()), 3)}
    s["horizon_table"] = adj
    # 感度 (記述のみ、判定不使用): entry bar を次バーに取った場合の h24 ratio
    alt = []
    for x in ok_rows:
        mfe, mae = forward_mfe_mae(hi_a, lo_a, x["pos"] + 1, x["sig"], x["ep"], H)
        if mfe is not None:
            alt.append((mfe / pip, mae / pip))
    if alt:
        am = float(np.median([a for _, a in alt]))
        s["sensitivity_next_bar_ratio_h24"] = round(float(np.median([m for m, _ in alt])) / am, 3) if am > 0 else None
    # 実現 shadow pnl (記述)
    rp = np.array([x["pnl_pips_realized"] for x in ok_rows], dtype=float)
    s["realized_shadow"] = {"n": n, "ev_pips": round(float(rp.mean()), 3),
                            "wr": round(float((rp > 0).mean()), 3), "sum_pips": round(float(rp.sum()), 1)}

    # ── レグ B: 凍結 grid first-touch EV ──
    tp_grid, sl_grid = frozen["grid"]["tp_grid"], frozen["grid"]["sl_grid"]
    configs = [(tp, sl) for tp in tp_grid for sl in sl_grid]
    fr = frozen["friction_rt_pips"]
    pnl, leg = ev_grid_sim(ok_rows, hi_a, lo_a, cl_a, H, configs, pip, offset=0)
    # 感度 (記述のみ、判定不使用): entry bar を次バーに取る = pre-fill 価格を両レグから除外
    pnl_nb, _ = ev_grid_sim(ok_rows, hi_a, lo_a, cl_a, H, configs, pip, offset=1)
    if pnl_nb[configs[0]]:
        ev_nb = [float(np.mean(pnl_nb[c])) - fr for c in configs]
        s["sensitivity_next_bar_ev_leg"] = {
            "n_sim": len(pnl_nb[configs[0]]),
            "best_ev_adj": round(max(ev_nb), 3),
            "best_config": "tp%d_sl%d" % configs[int(np.argmax(ev_nb))],
            "n_configs_positive": sum(1 for e in ev_nb if e > 0),
            "configs": {f"tp{c[0]}_sl{c[1]}": round(e, 3) for c, e in zip(configs, ev_nb)},
        }
    ev = {cfg: float(np.mean(v)) - fr for cfg, v in pnl.items()}
    ev_arr = [ev[cfg] for cfg in configs]
    best_i = int(np.argmax(ev_arr))
    bt_, bs_ = configs[best_i]
    ti, si = best_i // 3, best_i % 3
    nb_idx = [(a, b) for a in range(max(0, ti - 1), min(3, ti + 2))
              for b in range(max(0, si - 1), min(3, si + 2))]
    nb_mean = float(np.mean([ev_arr[a * 3 + b] for a, b in nb_idx]))
    adj_idx = [(a, b) for (a, b) in [(ti - 1, si), (ti + 1, si), (ti, si - 1), (ti, si + 1)]
               if 0 <= a < 3 and 0 <= b < 3]
    adj_evs = [ev_arr[a * 3 + b] for a, b in adj_idx]
    n_pos = sum(1 for e in adj_evs if e > 0)
    best_pnl = np.array(pnl[(bt_, bs_)]) - fr
    best_legs = leg[(bt_, bs_)]
    folds = np.array_split(np.arange(n), 3) if n >= 3 else []
    fold_ev = [float(best_pnl[f].mean()) for f in folds if len(f)]
    lofo = None
    if len(fold_ev) == 3:
        wbest = int(np.argmax(fold_ev))
        rest = np.concatenate([folds[j] for j in range(3) if j != wbest])
        lofo = float(best_pnl[rest].mean())
    evp = float(np.mean([(-fr if lg == "timeout" else v) for v, lg in zip(best_pnl, best_legs)]))
    pnl_lag1 = (float(np.corrcoef(best_pnl[:-1], best_pnl[1:])[0, 1])
                if n > 2 and np.std(best_pnl) > 0 else None)
    s["ev_leg"] = {
        "n_sim": n, "hold_bars": H, "friction_rt_pips": fr,
        "tp_grid": tp_grid, "sl_grid": sl_grid,
        "best_config": f"tp{bt_}_sl{bs_}",
        "best_ev_adj": round(ev_arr[best_i], 3),
        "nb3x3_mean_ev": round(nb_mean, 3),
        "adjacent_positive": f"{n_pos}/{len(adj_evs)}",
        "best_tp_rate": round(best_legs.count("tp") / n, 3),
        "best_sl_rate": round(best_legs.count("sl") / n, 3),
        "best_timeout_rate": round(best_legs.count("timeout") / n, 3),
        "fold_ev": [round(v, 3) for v in fold_ev],
        "lofo_ev": round(lofo, 3) if lofo is not None else None,
        "ev_prime_timeout0": round(evp, 3),
        "pnl_lag1_rho": round(pnl_lag1, 4) if pnl_lag1 is not None else None,
        "configs": {f"tp{c[0]}_sl{c[1]}": round(ev[c], 3) for c in configs},
        "n_configs_positive": sum(1 for e in ev_arr if e > 0),
    }
    s["entries"] = ok_rows
    return s


def run_verdict(parquet_dir: str) -> dict:
    import pandas as pd
    frozen = json.load(open(FROZEN))
    rows = frozen["rows"]
    if _sha(rows) != frozen["rows_sha256"]:
        raise SystemExit("frozen rows sha256 mismatch — 凍結後改変 (判定しない)")
    df = pd.read_parquet(os.path.join(parquet_dir, f"{PAIR}_15m.parquet"))
    s = analyze(frozen, df)
    gates = evaluate_gates(s)
    s["gates"] = gates
    oos1 = {}
    if os.path.exists(OOS1_SCAN):
        c = json.load(open(OOS1_SCAN)).get("cells", {}).get(f"{ENTRY_TYPE}__{PAIR}")
        if c:
            h = c.get(f"h{PRIMARY_H}", {})
            oos1 = {"n": c.get("n"), "h24_mfe_p50": h.get("mfe_p50"), "h24_mae_p50": h.get("mae_p50"),
                    "h24_ratio": (round(h["mfe_p50"] / h["mae_p50"], 3)
                                  if h.get("mae_p50") else None),
                    "note": "OOS-1 窓 (2024-07-07〜2025-07-07) BT 同セル。N<30 で判定資格なし、記述のみ"}
    out = {
        "registry_id": frozen["registry_id"], "prereg": frozen["prereg"],
        "declaration": frozen["declaration"], "rule": "R1",
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "frozen_utc": frozen["frozen_utc"], "rows_sha256": frozen["rows_sha256"],
        "oos_sample": f"shadow forward {SINCE}.. (本番 DB、探索窓 2025-07-08〜2026-06-07 の外、未消費窓)",
        "n_contract_count": frozen["n_contract_count"], "n_verdict_frozen": frozen["n_verdict"],
        "primary_h": PRIMARY_H, "min_n": MIN_N, "ratio_floor": RATIO_FLOOR, "p_floor": FDR_Q,
        "nb_mean_floor": NB_MEAN_FLOOR, "friction_rt_pips": FRICTION_RT_PIPS,
        "ep_tol_pips": EP_TOL_PIPS, "invalid_recon_share": INVALID_RECON_SHARE,
        "tie_break": "SL 優先 (両ヒット=LOSS)",
        "mechanical_verdict": gates.get("verdict"),
        "pass_composition": "PASS = A(ratio≥1.2 ∧ boot p≤0.10 (m=1) ∧ unique N≥30) ∧ "
                            "B(凍結 grid best 3×3 近傍平均 ≥ +0.5 ∧ 隣接過半 EV>0) ∧ "
                            "knife(LOFO>0 ∧ EV'≥0)。擬似反復 = 日次ブロック + lag1ρ 記録",
        "oos1_bt_descriptive": oos1,
        "cell": {k: v for k, v in s.items() if k != "entries"},
        "entries": s.get("entries", []),
    }
    with open(OUT_JSON, "w") as f:
        json.dump(out, f, indent=1, ensure_ascii=False)
    c = out["cell"]
    e_ = c.get("ev_leg", {})
    g = gates
    lines = [
        "# WS3 T11 sr_anti_hunt_bounce×USD_JPY OOS verdict (機械判定、rule:R1)",
        "",
        f"- 生成: {out['generated_utc']} / 凍結: {out['frozen_utc']} / verdict(機械): **{out['mechanical_verdict']}**",
        f"- 母集団: shadow forward since {SINCE} (監視器 count {out['n_contract_count']} / "
        f"unique∧closed {out['n_verdict_frozen']} / 整合済 {c.get('n')}、recon_fail {c.get('recon_fail')})",
        f"- {out['pass_composition']}",
        "",
        "| H | N | ratio (探索 1.71) | boot p | ratio≥1.2 | N≥30 | best EV (grid) | 近傍平均 | 隣接正 | LOFO | EV' | 判定 |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
        f"| h{PRIMARY_H} | {c.get('n')} | **{c.get('ratio')}** | {c.get('boot_p')} "
        f"| {'✓' if g.get('A_ratio_floor') else '✗'} | {'✓' if g.get('A_min_n') else '✗'} "
        f"| {e_.get('best_ev_adj')} ({e_.get('best_config')}) | {e_.get('nb3x3_mean_ev')} "
        f"| {e_.get('adjacent_positive')} | {e_.get('lofo_ev')} | {e_.get('ev_prime_timeout0')} "
        f"| **{out['mechanical_verdict']}** |",
        "",
        "horizon 表 / config 別 EV / fold / lag-1 ρ / 実現 shadow pnl / OOS-1 BT 記述値は JSON 参照。",
        "",
    ]
    with open(OUT_MD, "w") as f:
        f.write("\n".join(lines))
    print(json.dumps({"mechanical_verdict": out["mechanical_verdict"],
                      "n": c.get("n"), "ratio": c.get("ratio"), "boot_p": c.get("boot_p"),
                      "gates": {k: v for k, v in g.items() if k not in ("verdict",)}},
                     ensure_ascii=False))
    print(f"saved: {OUT_JSON}\nsaved: {OUT_MD}")
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--freeze", action="store_true")
    mode.add_argument("--verdict", action="store_true")
    ap.add_argument("--app-base", default=APP_BASE)
    ap.add_argument("--parquet-dir",
                    default=os.path.join(REPO, "data", "cache", "massive"))
    args = ap.parse_args()
    if args.freeze:
        out = run_freeze(args.app_base)
        print(json.dumps({k: out[k] for k in ("n_contract_count", "n_verdict", "n_dedup_excluded",
                                              "n_open_excluded", "direction_counts",
                                              "entry_time_range", "grid", "rows_sha256")},
                         ensure_ascii=False))
        print(f"saved: {FROZEN}")
    else:
        run_verdict(args.parquet_dir)


if __name__ == "__main__":
    main()
