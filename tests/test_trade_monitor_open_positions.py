"""scripts/trade_monitor.py — check_open_positions LIVE-only pins (rule:R3, 2026-12-10).

Same family as the 2026-12-09 freshness blindness (shadow rows folded into a
detector that is read as money): `check_open_positions` summed `unrealized_pips`
over every row of /api/demo/status `open_trades`, shadow included (is_shadow=1 =
never sent to OANDA, zero account P&L), and on shadow paper profit it nudged
"PAIR_PROMOTED追加を検討" — a promotion prompt from unrealized shadow pips,
which is not a Rule 1 input. Estimand after the fix: the sum over LIVE rows
only; shadow is reported as a count and never drives a notification.
KB: wiki/decisions/live-silence-decomposition-agg-kelly-gate-2026-12-10.md §4

Pins:
  (1) shadow-only book (the 2026-12-10 07:03Z production state: open live 0 /
      shadow 2) is silent whatever the shadow pips say;
  (2) LIVE paper profit above +20 pip fires with the LIVE-only sum and names
      the shadow count as excluded;
  (3) shadow pips never enter the sum: LIVE +5 with shadow +40 is silent,
      LIVE +25 with shadow -40 fires;
  (4) LIVE loss below -30 pip fires; the old promotion nudge text is gone;
  (5) missing / None fields are tolerated (no crash, no notification).
"""
from __future__ import annotations

import scripts.trade_monitor as tm


def _t(entry_type, instrument, pips, shadow):
    return {"entry_type": entry_type, "instrument": instrument,
            "unrealized_pips": pips, "is_shadow": 1 if shadow else 0}


# (1) production snapshot 2026-12-10 07:03Z: open live 0 / shadow 2 (donchian AUD_JPY twins)
def test_shadow_only_book_is_silent_even_with_large_shadow_profit():
    status = {"open_trades": [
        _t("donchian_momentum_breakout", "AUD_JPY", 35.0, True),
        _t("donchian_momentum_breakout", "AUD_JPY", 28.0, True),
    ]}
    assert tm.check_open_positions(status) == []


def test_shadow_only_book_is_silent_on_large_shadow_loss():
    status = {"open_trades": [_t("dual_sr_bounce", "EUR_USD", -45.0, True)]}
    assert tm.check_open_positions(status) == []


# (2) LIVE profit fires with LIVE-only numbers
def test_live_profit_fires_with_live_sum_and_names_shadow_as_excluded():
    status = {"open_trades": [
        _t("usdjpy_carry_dip_accumulator", "USD_JPY", 24.5, False),
        _t("xs_momentum_rsi", "USD_JPY", 9.0, True),
    ]}
    out = tm.check_open_positions(status)
    assert len(out) == 1
    msg = out[0]
    assert "LIVE 含み益+24.5pip" in msg
    assert "1 LIVE 建玉" in msg
    assert "shadow 1 本は集計外" in msg
    assert "usdjpy_carry_dip_accumulator×USD_JPY +24.5pip" in msg
    assert "xs_momentum_rsi" not in msg


# (3) shadow pips never enter the sum
def test_shadow_profit_does_not_push_live_over_threshold():
    status = {"open_trades": [
        _t("usdjpy_carry_dip_accumulator", "USD_JPY", 5.0, False),
        _t("dual_sr_bounce", "AUD_JPY", 40.0, True),
    ]}
    assert tm.check_open_positions(status) == []


def test_shadow_loss_does_not_mask_live_profit():
    status = {"open_trades": [
        _t("usdjpy_carry_dip_accumulator", "USD_JPY", 25.0, False),
        _t("dual_sr_bounce", "AUD_JPY", -40.0, True),
    ]}
    out = tm.check_open_positions(status)
    assert len(out) == 1 and "LIVE 含み益+25.0pip" in out[0]


# (4) LIVE loss fires; the promotion nudge is gone from the module
def test_live_loss_fires_and_promotion_nudge_is_gone():
    status = {"open_trades": [
        _t("usdjpy_carry_dip_accumulator", "USD_JPY", -18.0, False),
        _t("weekend_gap_fade", "USD_JPY", -14.0, False),
        _t("dual_sr_bounce", "AUD_JPY", 60.0, True),
    ]}
    out = tm.check_open_positions(status)
    assert len(out) == 1
    assert "LIVE 含み損-32.0pip" in out[0]
    assert "2 LIVE 建玉" in out[0]
    assert "shadow 1 本は集計外" in out[0]
    assert "PAIR_PROMOTED" not in "\n".join(out)
    import inspect
    assert "PAIR_PROMOTED追加を検討" not in inspect.getsource(tm.check_open_positions)


# (5) tolerant of missing / None fields
def test_missing_and_none_fields_are_tolerated():
    assert tm.check_open_positions({}) == []
    assert tm.check_open_positions({"open_trades": None}) == []
    status = {"open_trades": [{"is_shadow": 0, "unrealized_pips": None},
                              {"is_shadow": None, "unrealized_pips": 3.0}]}
    assert tm.check_open_positions(status) == []
