"""قواعد الشراء المبكر (v11) — تُشغَّل: python3 -m pytest tests/test_v11_early_entry.py

اختبارات محلية فقط: لا اتصال بـAlpaca ولا أوامر حقيقية.
"""
import ast
import os
import sys
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace as NS
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("ALPACA_API_KEY", "test")
os.environ.setdefault("ALPACA_SECRET_KEY", "test")
os.environ.pop("ENTRY_MODE", None)
os.environ["SIGNAL_GUARD"] = "off"  # قواعد v11 تُختبر بدون فحوص v12

from config import Settings  # noqa: E402
import strategy  # noqa: E402

S = Settings()


def early_wave(last_vol=6000):
    """25 دقيقة هادئة قرب 2.00$ ثم 5 دقائق صعود هادئ إلى 2.05$ بحجم يتزايد."""
    closes = [2.00] * 25 + [2.01, 2.02, 2.03, 2.04, 2.05]
    highs = [c + 0.005 for c in closes]
    lows = [c - 0.005 for c in closes]
    volumes = [2000] * 27 + [last_vol] * 3
    return closes, highs, lows, volumes


def early(closes, highs, lows, volumes, day_high=2.20, s=S, price_spread=0.002):
    p = closes[-1]
    return strategy.evaluate_early("TEST", closes, highs, lows, volumes,
                                   p * (1 - price_spread), p * (1 + price_spread), s, day_high=day_high)


def test_default_mode_is_early_with_old_rule_as_fallback():
    assert S.entry_mode == "both"


def test_buys_at_start_of_rise_before_the_top():
    c, h, l, v = early_wave()
    sig = early(c, h, l, v, day_high=2.20)   # السعر 2.05 وقمة اليوم 2.20 (أدنى منها بـ 6.8%)
    assert sig is not None and sig.price == 2.05 and sig.strength >= 1.5
    # الطريقة القديمة ترفض نفس السهم لأنه ليس عند قمة اليوم
    old = strategy.evaluate("TEST", c[-15:], v[-15:], 2.046, 2.054, S, day_high=2.20)
    assert old is None


def test_rejects_jump_that_already_happened():
    c, h, l, v = early_wave()
    c[-1] = 2.12; h[-1] = 2.125; l[-1] = 2.10   # +6% في 5 دقائق: فات وقت الدخول المبكر
    assert early(c, h, l, v) is None


def test_rejects_wave_that_ran_more_than_six_percent():
    closes = [2.00 + 0.005 * i for i in range(30)]      # صعود متواصل +7% خلال نصف ساعة
    highs = [x + 0.005 for x in closes]
    lows = [x - 0.005 for x in closes]
    volumes = [2000] * 27 + [6000] * 3
    assert (closes[-1] - min(lows)) / min(lows) * 100 > S.early_max_run_pct
    assert early(closes, highs, lows, volumes) is None


def test_rejects_rise_without_growing_volume():
    c, h, l, v = early_wave(last_vol=2000)
    assert early(c, h, l, v) is None


def test_rejects_when_lows_are_falling():
    c, h, l, v = early_wave()
    l[-1] = l[-2] - 0.02
    assert early(c, h, l, v) is None


def test_rejects_weak_move_under_one_percent():
    c, h, l, v = early_wave()
    c[-5:] = [2.002, 2.004, 2.006, 2.008, 2.01]
    h[-5:] = [x + 0.005 for x in c[-5:]]; l[-5:] = [x - 0.005 for x in c[-5:]]
    assert early(c, h, l, v) is None


def test_rejects_stock_collapsed_from_day_high():
    c, h, l, v = early_wave()
    assert early(c, h, l, v, day_high=2.40) is None      # أدنى من القمة بـ 14.6% > 12%


def test_rejects_wide_spread_and_low_liquidity():
    c, h, l, v = early_wave()
    assert early(c, h, l, v, price_spread=0.01) is None  # سبريد 2% > 0.6%
    assert early(c, h, l, [x // 10 for x in v]) is None  # حجم 10 دقائق < 20000


def test_price_limits_still_apply():
    c, h, l, v = early_wave()
    k = 10
    assert early([x * k for x in c], [x * k for x in h], [x * k for x in l], v, day_high=22) is None  # 20.5$ > 16$


def test_stop_and_size_rules_unchanged():
    assert S.stop_loss_pct == 25.0 and S.risk_per_trade_usd == 1.0 and S.trade_budget_usd == 25.0
    target, stop = strategy.exit_levels(2.00, S)
    assert stop == 1.50 and target >= 3.00
    assert strategy.position_qty(2.00, 70.0, S) == 2


def test_old_breakout_rule_still_works():
    closes = [2.00] * 10 + [2.01, 2.02, 2.03, 2.05, 2.08]
    volumes = [3000] * 14 + [9000]
    sig = strategy.evaluate("TEST", closes, volumes, 2.076, 2.084, S, day_high=2.08)
    assert sig is not None and sig.strength == 0.0


def test_universe_adds_most_active_only_in_early_modes():
    gainers = [("AAA", 30.0, 3.0), ("BBB", 12.0, 4.0)]
    actives = ["CCC", "AAA", "DDD"]
    base = replace(S, movers_max_symbols=4)
    old = strategy.merge_universe(["WWW"], gainers, actives, replace(base, entry_mode="breakout"))
    assert old == ["WWW", "AAA", "BBB"]
    new = strategy.merge_universe(["WWW"], gainers, actives, base)
    assert new == ["WWW", "AAA", "BBB", "CCC", "DDD"]
    tight = strategy.merge_universe(["WWW"], gainers, actives, replace(base, movers_max_symbols=2))
    assert tight == ["WWW", "AAA", "CCC"]      # نصف المقاعد للأكثر نشاطًا والحد محترم


# ---------- المحرك: الشراء فقط، بدون اتصال ----------
class FakeDT(datetime):
    """ساعة ثابتة للاختبار."""
    _now = None

    @classmethod
    def now(cls, tz=None):
        return cls._now.astimezone(tz) if tz else cls._now


def at(hh, mm):
    return FakeDT(2026, 12, 2, hh, mm, tzinfo=ZoneInfo("America/New_York")).astimezone(timezone.utc)


def load_scan(mode, bars, bought, now):
    tree = ast.parse((ROOT / "engine.py").read_text(encoding="utf-8"))
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Engine")
    cls.body = [n for n in cls.body if isinstance(n, ast.FunctionDef)
                and n.name in ("__init__", "scan", "entry_window_open")]

    FakeDT._now = now
    counts = {"n": 0}
    def buy(sym, price, ask, phase, strength=0.0):
        bought.append(sym); counts["n"] += 1
        return {"status": "submitted"}
    scope = dict(
        datetime=FakeDT, timezone=timezone, ZoneInfo=ZoneInfo, time=NS(time=lambda: 0),
        settings=replace(S, entry_mode=mode), strategy=strategy,
        log=NS(info=lambda *a, **k: None),
        broker=NS(minute_bars=lambda syms, minutes=15: {s: bars[s] for s in syms if s in bars}),
        state=NS(active_count=lambda: counts["n"], state_of=lambda s: "NONE", in_cooldown=lambda s: False),
    )
    exec(compile(ast.Module(body=[cls], type_ignores=[]), "engine.py", "exec"), scope)
    eng = scope["Engine"](NS(buy=buy))
    return eng


def make_bars(closes, highs, lows, volumes, end):
    n = len(closes)
    return [NS(close=closes[i], high=highs[i], low=lows[i], volume=volumes[i],
               timestamp=end - timedelta(minutes=n - 1 - i)) for i in range(n)]


def snap(price, day_high):
    return NS(latest_quote=NS(bid_price=price * 0.998, ask_price=price * 1.002), daily_bar=NS(high=day_high))


NOON = at(12, 0)


def test_engine_buys_early_signal_and_old_mode_does_not():
    c, h, l, v = early_wave()
    bars = {"EARLY": make_bars(c, h, l, v, NOON)}
    snaps = {"EARLY": snap(2.05, 2.20)}
    for mode, expected in (("both", ["EARLY"]), ("early", ["EARLY"]), ("breakout", [])):
        bought = []
        eng = load_scan(mode, bars, bought, NOON); eng.universe = ["EARLY"]
        eng.scan("REGULAR", snaps)
        assert bought == expected, (mode, bought)


def test_engine_ignores_stale_bars_for_early_signal():
    c, h, l, v = early_wave()
    bars = {"EARLY": make_bars(c, h, l, v, NOON - timedelta(minutes=10))}
    bought = []
    eng = load_scan("both", bars, bought, NOON); eng.universe = ["EARLY"]
    eng.scan("REGULAR", {"EARLY": snap(2.05, 2.20)})
    assert bought == []


def test_engine_buy_clock_unchanged_no_buy_in_first_15_or_last_30_minutes():
    c, h, l, v = early_wave()
    for hh, mm in ((9, 40), (15, 45)):
        t = at(hh, mm)
        bought = []
        eng = load_scan("both", {"EARLY": make_bars(c, h, l, v, t)}, bought, t); eng.universe = ["EARLY"]
        eng.scan("REGULAR", {"EARLY": snap(2.05, 2.20)})
        assert bought == [], (hh, mm)


def test_engine_respects_two_open_positions_limit():
    c, h, l, v = early_wave()
    syms = ["AAA", "BBB", "CCC"]
    bars = {s: make_bars(c, h, l, v, NOON) for s in syms}
    bought = []
    eng = load_scan("both", bars, bought, NOON); eng.universe = syms
    eng.scan("REGULAR", {s: snap(2.05, 2.20) for s in syms})
    assert len(bought) == S.max_open_positions == 2


def test_engine_both_mode_still_catches_old_breakout():
    closes = [2.00] * 10 + [2.01, 2.02, 2.03, 2.05, 2.08]
    volumes = [3000] * 14 + [9000]
    bars = {"JUMP": make_bars(closes, [x + 0.002 for x in closes], [x - 0.002 for x in closes], volumes, NOON)}
    bought = []
    eng = load_scan("both", bars, bought, NOON); eng.universe = ["JUMP"]
    eng.scan("REGULAR", {"JUMP": snap(2.08, 2.08)})
    assert bought == ["JUMP"]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); print("OK", name)
