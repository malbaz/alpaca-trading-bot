"""حجم الصفقة حسب رصيد الحساب وقوة الإشارة (v11) — محلي فقط، بلا اتصال بـAlpaca."""
import os
import sys
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("ALPACA_API_KEY", "test")
os.environ.setdefault("ALPACA_SECRET_KEY", "test")
for k in ("SIZE_MODE", "RISK_PCT_EQUITY", "BUDGET_PCT_EQUITY"):
    os.environ.pop(k, None)

from config import Settings  # noqa: E402
import strategy  # noqa: E402

S = Settings()


def qty(equity, strength=0.0, price=2.00, s=S, bp=None):
    sized = strategy.sized_settings(equity, strength, s)
    return strategy.position_qty(price, equity if bp is None else bp, sized)


def test_small_account_is_not_smaller_than_today():
    assert qty(70.60) == strategy.position_qty(2.00, 70.60, S) == 2


def test_size_grows_with_account_balance():
    # 70$ + 3000 ريال (~800$) = 870$ → خسارة قصوى 1.5% = 13.05$ → 26 سهمًا عند 2$ (وقف 0.50$)
    assert qty(870.0) == 26
    assert qty(870.0) > qty(300.0) > qty(70.60)


def test_strong_signal_gets_bigger_size_than_normal_one():
    assert qty(870.0, strength=3.0) == 39       # 13.05$ × 1.5 = 19.57$
    assert qty(870.0, strength=2.9) == qty(870.0, strength=0.0) == 26
    assert qty(70.60, strength=3.0) == 3


def test_max_loss_per_trade_stays_within_limit():
    for equity in (70.6, 300.0, 870.0, 5000.0):
        for strength in (0.0, 5.0):
            _, stop = strategy.exit_levels(2.00, S)
            loss = qty(equity, strength) * (2.00 - stop)
            limit = max(1.0, equity * 0.015) * (1.5 if strength >= 3 else 1.0)
            assert loss <= limit + 1e-9, (equity, strength, loss)


def test_trade_cost_capped_by_share_of_account_and_buying_power():
    # سهم بوقف ضيق نسبيًا لا يتجاوز 10% من الرصيد
    assert qty(870.0, price=15.0) * 15.0 <= 87.0
    assert qty(870.0, bp=20.0) * 2.00 <= 20.0


def test_fixed_mode_keeps_old_amounts():
    fixed = replace(S, size_mode="fixed")
    assert strategy.sized_settings(870.0, 5.0, fixed) is fixed
    assert qty(870.0, 5.0, s=fixed) == 2


def test_bad_values_fall_back_to_fixed_amounts():
    for bad in (0, -5, float("nan"), float("inf"), None, "x"):
        assert strategy.sized_settings(bad, 0, S) is S
    wild = replace(S, risk_pct_equity=50.0)      # نسبة مخاطرة غير معقولة تُرفض
    assert strategy.sized_settings(870.0, 0, wild) is wild
    assert qty(870.0, s=wild) == 2


def test_stop_and_target_do_not_depend_on_size():
    sized = strategy.sized_settings(870.0, 5.0, S)
    assert strategy.exit_levels(2.00, sized) == strategy.exit_levels(2.00, S)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); print("OK", name)
