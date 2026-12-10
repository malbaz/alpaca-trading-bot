"""تفادي الإشارات الكاذبة (v12) — تُشغَّل: python3 -m pytest tests/test_v12_signal_guard.py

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
for k in ("ENTRY_MODE", "SIGNAL_GUARD", "MARKET_SYMBOL", "MARKET_MIN_VS_VWAP_PCT",
          "MIN_DAY_RANGE_PCT", "CONFIRM_MIN_SEC", "CONFIRM_MAX_SEC"):
    os.environ.pop(k, None)

from config import Settings  # noqa: E402
import strategy  # noqa: E402

S = Settings()


def test_guard_is_on_by_default_and_one_setting_turns_it_off():
    assert S.signal_guard == "on" and strategy.guard_on(S)
    assert not strategy.guard_on(replace(S, signal_guard="off"))
    assert not strategy.guard_on(replace(S, signal_guard="anything"))


def test_market_rule_blocks_only_a_weak_market():
    assert strategy.market_ok(500.0, 500.0, S)          # عند المتوسط
    assert strategy.market_ok(499.6, 500.0, S)          # -0.08%: مسموح
    assert not strategy.market_ok(499.0, 500.0, S)      # -0.2%: سوق ضعيف
    assert strategy.market_ok(None, 500.0, S)           # بيانات ناقصة لا تمنع
    assert strategy.market_ok(499.0, 500.0, replace(S, market_symbol=""))  # الفحص ملغى


def test_day_range_rule_needs_five_percent():
    assert strategy.day_range_ok(2.00, 2.06, 1.95, S)       # 5.5%
    assert not strategy.day_range_ok(2.00, 2.04, 1.98, S)   # 3%
    assert strategy.day_range_ok(2.00, None, 1.98, S)       # بيانات ناقصة لا تمنع
    assert strategy.day_range_ok(2.00, 2.04, 1.98, replace(S, min_day_range_pct=0))


def test_confirmation_waits_then_buys_only_if_price_held():
    assert strategy.confirm_signal(2.05, 30, 2.06, S) == "wait"    # لم تمضِ 55 ثانية
    assert strategy.confirm_signal(2.05, 60, 2.05, S) == "buy"     # صمد السعر
    assert strategy.confirm_signal(2.05, 60, 2.04, S) == "drop"    # نزل: إشارة كاذبة
    assert strategy.confirm_signal(2.05, 200, 2.10, S) == "drop"   # انتهت المهلة
    assert strategy.confirm_signal(2.05, 60, None, S) == "wait"    # لا سعر موثوق
    assert strategy.confirm_signal(2.05, 0, 2.00, replace(S, confirm_min_sec=0)) == "buy"


def test_exit_and_size_rules_untouched():
    target, stop = strategy.exit_levels(2.00, S)
    assert stop == 1.50 and S.stop_loss_pct == 25.0
    assert S.partial_tp_pct == 3.5 and S.trail_activate_pct == 4.5 and S.trail_back_pct == 3.0
    assert S.skip_open_min == 15 and S.no_entry_before_close_min == 30


# ---------- المحرك: الشراء فقط، بدون اتصال ----------
class FakeDT(datetime):
    _now = None

    @classmethod
    def now(cls, tz=None):
        return cls._now.astimezone(tz) if tz else cls._now


def at(hh, mm, ss=0):
    return FakeDT(2026, 12, 2, hh, mm, ss, tzinfo=ZoneInfo("America/New_York")).astimezone(timezone.utc)


def load_scan(settings, bars, bought):
    tree = ast.parse((ROOT / "engine.py").read_text(encoding="utf-8"))
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Engine")
    cls.body = [n for n in cls.body if isinstance(n, ast.FunctionDef)
                and n.name in ("__init__", "scan", "entry_window_open", "market_ok")]
    counts = {"n": 0}

    def buy(sym, price, ask, phase, strength=0.0):
        bought.append((sym, round(price, 4))); counts["n"] += 1
        return {"status": "submitted"}
    scope = dict(
        datetime=FakeDT, timezone=timezone, ZoneInfo=ZoneInfo, time=NS(time=lambda: 0),
        settings=settings, strategy=strategy, replace=replace,
        log=NS(info=lambda *a, **k: None, warning=lambda *a, **k: None),
        broker=NS(minute_bars=lambda syms, minutes=15: {s: bars[s] for s in syms if s in bars}),
        state=NS(active_count=lambda: counts["n"], state_of=lambda s: "NONE", in_cooldown=lambda s: False),
    )
    exec(compile(ast.Module(body=[cls], type_ignores=[]), "engine.py", "exec"), scope)
    return scope["Engine"](NS(buy=buy))


def wave_bars(end):
    closes = [2.00] * 25 + [2.01, 2.02, 2.03, 2.04, 2.05]
    vols = [2000] * 27 + [6000] * 3
    n = len(closes)
    return [NS(close=closes[i], high=closes[i] + 0.005, low=closes[i] - 0.005, volume=vols[i],
               timestamp=end - timedelta(minutes=n - 1 - i)) for i in range(n)]


def snap(price, high=2.20, low=1.95):
    return NS(latest_quote=NS(bid_price=price * 0.998, ask_price=price * 1.002),
              daily_bar=NS(high=high, low=low))


def spy(price, vwap=500.0):
    return NS(latest_trade=NS(price=price), daily_bar=NS(vwap=vwap, close=price), latest_quote=None)


T0 = at(12, 0)


def run(settings=S, later_price=2.06, spy_price=500.5, low=1.95, wait=60):
    bought = []
    eng = load_scan(settings, {"EARLY": wave_bars(T0)}, bought)
    eng.universe = ["EARLY"]
    FakeDT._now = T0
    eng.scan("REGULAR", {"EARLY": snap(2.05, low=low), "SPY": spy(spy_price)})
    first = list(bought)
    FakeDT._now = T0 + timedelta(seconds=wait)
    eng.scan("REGULAR", {"EARLY": snap(later_price, low=low), "SPY": spy(spy_price)})
    return first, bought


def test_engine_does_not_buy_on_first_sight_and_buys_after_price_holds():
    first, bought = run()
    assert first == [] and bought == [("EARLY", 2.06)]


def test_engine_skips_signal_that_fell_back():
    first, bought = run(later_price=2.03)
    assert first == [] and bought == []


def test_engine_keeps_waiting_before_the_minute_passes():
    first, bought = run(wait=30)
    assert first == [] and bought == []


def test_engine_no_buy_in_weak_market():
    first, bought = run(spy_price=498.0)
    assert first == [] and bought == []


def test_engine_no_buy_in_quiet_stock():
    first, bought = run(low=2.15)   # مدى اليوم 2.4% فقط
    assert first == [] and bought == []


def test_engine_guard_off_buys_at_once_like_before():
    first, bought = run(settings=replace(S, signal_guard="off"), spy_price=498.0, low=2.15)
    assert first == [("EARLY", 2.05)]


def test_engine_never_buys_the_market_index_itself():
    bought = []
    eng = load_scan(replace(S, confirm_min_sec=0, max_price=1000), {"SPY": wave_bars(T0)}, bought)
    eng.universe = ["SPY"]
    FakeDT._now = T0
    eng.scan("REGULAR", {"SPY": NS(latest_quote=NS(bid_price=2.046, ask_price=2.054),
                                   latest_trade=NS(price=2.05), daily_bar=NS(high=2.2, low=1.95, vwap=2.0, close=2.05))})
    assert bought == []


def test_engine_buy_clock_unchanged():
    for hh, mm in ((9, 40), (15, 45)):
        bought = []
        t = at(hh, mm)
        eng = load_scan(S, {"EARLY": wave_bars(t)}, bought); eng.universe = ["EARLY"]
        for add in (0, 60):
            FakeDT._now = t + timedelta(seconds=add)
            eng.scan("REGULAR", {"EARLY": snap(2.06), "SPY": spy(500.5)})
        assert bought == [], (hh, mm)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); print("OK", name)
