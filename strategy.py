"""Pure signal calculations; shared exit levels for sizing and local exits."""
from dataclasses import dataclass, replace
from decimal import Decimal, ROUND_FLOOR, ROUND_CEILING
from math import isfinite
from typing import Optional, Sequence

from config import Settings

MIN_STOP_PCT = 25.0
MIN_REWARD_RISK = 2.0
# هامش فوق سعر الدخول عند رفع الوقف للتعادل (يغطي الرسوم والانزلاق)
BREAKEVEN_BUFFER = 1.002


@dataclass
class Signal:
    symbol: str
    price: float
    momentum_pct: float
    volume_10m: int
    bid: float
    ask: float
    strength: float = 0.0


def spread_pct(bid: float, ask: float) -> float:
    if not isfinite(bid) or not isfinite(ask) or bid <= 0 or ask <= 0 or ask < bid:
        return float("inf")
    return (ask - bid) / ((bid + ask) / 2) * 100


def evaluate(symbol: str, closes: Sequence[float], volumes: Sequence[int],
             bid: float, ask: float, s: Settings,
             day_high: Optional[float] = None) -> Optional[Signal]:
    """One-minute bars, oldest first. No ATR/daily-change data supplied here."""
    w = s.momentum_window_min
    if w < 1 or len(closes) < max(w + 1, 10) or len(volumes) != len(closes):
        return None
    if any(not isfinite(float(x)) or float(x) <= 0 for x in closes):
        return None
    if any(not isfinite(float(v)) or v < 0 for v in volumes):
        return None
    price = float(closes[-1])
    if not (s.min_price <= price <= s.max_price):
        return None
    ref = float(closes[-1 - w])
    momentum = (price - ref) / ref * 100
    vol10 = int(sum(volumes[-10:]))
    if momentum < s.min_momentum_pct or vol10 < s.min_volume_10m:
        return None
    # اختراق عند القمة: لا نشتري سهمًا تراجع من موجته
    recent_high = max(float(x) for x in closes[-15:])
    if price < recent_high * (1 - s.near_high_pct / 100):
        return None
    # طفرة سيولة: حجم آخر شمعة أعلى بوضوح من متوسط ما قبلها
    prev = [int(v) for v in volumes[-11:-1]]
    avg_prev = sum(prev) / len(prev) if prev else 0
    if avg_prev > 0 and volumes[-1] < avg_prev * s.volume_surge_mult:
        return None
    # اختراق قمة اليوم (High of Day): لا نشتري سهمًا بعيدًا عن أعلى سعر يومي
    if day_high is not None and isfinite(float(day_high)) and day_high > 0:
        if price < float(day_high) * (1 - s.near_hod_pct / 100):
            return None
    if spread_pct(bid, ask) > s.max_spread_pct:
        return None
    return Signal(symbol, price, round(momentum, 2), vol10, bid, ask)


def evaluate_early(symbol: str, closes: Sequence[float], highs: Sequence[float],
                   lows: Sequence[float], volumes: Sequence[int],
                   bid: float, ask: float, s: Settings,
                   day_high: Optional[float] = None) -> Optional[Signal]:
    """شراء مبكر: يلتقط بداية الصعود قبل أن يصل السهم إلى القمة.

    شموع الدقيقة من الأقدم للأحدث. هذه إشارة احتمال وليست ضمانًا للصعود.
    """
    n = len(closes)
    w = s.momentum_window_min
    if w < 1 or n < max(w + 1, 15) or not (len(highs) == len(lows) == len(volumes) == n):
        return None
    try:
        closes = [float(x) for x in closes]
        highs = [float(x) for x in highs]
        lows = [float(x) for x in lows]
        volumes = [float(v) for v in volumes]
    except (TypeError, ValueError):
        return None
    if any(not isfinite(x) or x <= 0 for x in closes + highs + lows):
        return None
    if any(not isfinite(v) or v < 0 for v in volumes):
        return None
    price = closes[-1]
    if not (s.min_price <= price <= s.max_price):
        return None
    # 1) صعود بدأ للتو: ليس ضعيفًا وليس قفزة انتهت
    momentum = (price - closes[-1 - w]) / closes[-1 - w] * 100
    if not (s.early_min_momentum_pct <= momentum <= s.early_max_momentum_pct):
        return None
    # 2) سيولة كافية وتتزايد
    vol10 = int(sum(volumes[-10:]))
    if vol10 < s.min_volume_10m:
        return None
    base = volumes[-13:-3]
    avg_base = sum(base) / len(base) if base else 0
    if avg_base <= 0:
        return None
    ratio = (sum(volumes[-3:]) / 3) / avg_base
    if ratio < s.early_volume_mult:
        return None
    # 3) قيعان صاعدة: المشترون يرفعون السعر شمعة بعد شمعة
    if not (lows[-1] >= lows[-2] >= lows[-3]) or closes[-1] <= closes[-3]:
        return None
    # 4) فوق متوسط السعر المرجّح بالحجم لكن غير بعيد عنه
    total_vol = sum(volumes)
    if total_vol <= 0:
        return None
    vwap = sum((h + l + c) / 3 * v for h, l, c, v in zip(highs, lows, closes, volumes)) / total_vol
    if price <= vwap or price > vwap * (1 + s.early_max_above_vwap_pct / 100):
        return None
    # 5) الموجة لم تقطع شوطًا طويلًا بعد
    base_low = min(lows)
    if (price - base_low) / base_low * 100 > s.early_max_run_pct:
        return None
    # 6) ليس سهمًا منهارًا من قمة اليوم
    if day_high is not None and isfinite(float(day_high)) and day_high > 0:
        if price < float(day_high) * (1 - s.early_max_below_hod_pct / 100):
            return None
    if spread_pct(bid, ask) > s.max_spread_pct:
        return None
    return Signal(symbol, price, round(momentum, 2), vol10, bid, ask, round(ratio, 2))


# ---------- تفادي الإشارات الكاذبة (فحوص إضافية قبل الشراء فقط) ----------
def guard_on(s: Settings) -> bool:
    """أي قيمة غير on = الشراء كما كان قبل هذه الفحوص."""
    return getattr(s, "signal_guard", "off") == "on"


def _num(x) -> Optional[float]:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if isfinite(v) and v > 0 else None


def market_ok(price, vwap, s: Settings) -> bool:
    """السوق العام: لا شراء والمؤشر أدنى من متوسط سعره اليومي. بيانات ناقصة = لا نمنع."""
    p, v = _num(price), _num(vwap)
    if not getattr(s, "market_symbol", "") or p is None or v is None:
        return True
    return (p / v - 1) * 100 >= s.market_min_vs_vwap_pct


def day_range_ok(price, day_high, day_low, s: Settings) -> bool:
    """سهم لم يتحرك اليوم بما يكفي يندر أن يبلغ هدف الربح. بيانات ناقصة = لا نمنع."""
    need = getattr(s, "min_day_range_pct", 0)
    p, h, l = _num(price), _num(day_high), _num(day_low)
    if need <= 0 or p is None or h is None or l is None or h < l:
        return True
    return (h - l) / p * 100 >= need


def confirm_signal(first_price, age_sec, now_price, s: Settings) -> str:
    """تأكيد الإشارة: buy = اشترِ الآن | wait = انتظر | drop = إشارة كاذبة تُهمل.

    بعد CONFIRM_MIN_SEC من ظهور الإشارة يجب ألا يكون السعر أدنى من سعر الإشارة.
    """
    need = getattr(s, "confirm_min_sec", 0)
    if need <= 0:
        return "buy"
    f, n = _num(first_price), _num(now_price)
    try:
        age = float(age_sec)
    except (TypeError, ValueError):
        return "drop"
    if f is None or not isfinite(age) or age < 0 or age > max(need, s.confirm_max_sec):
        return "drop"
    if age < need or n is None:
        return "wait"
    return "buy" if n >= f else "drop"


def exit_levels(entry: float, s: Settings):
    """Return (target, stop). Round outward to preserve >=25% stop and >=2R.

    Existing callers remain compatible. These are planned price levels, not
    a guarantee on realized losses: gaps, slippage and fees can exceed them.
    """
    values = (entry, s.stop_loss_pct, s.take_profit_pct)
    if any(not isfinite(float(v)) for v in values) or entry <= 0:
        raise ValueError("Entry and exit settings must be finite; entry must be positive")
    if s.stop_loss_pct <= 0 or s.stop_loss_pct >= 100 or s.take_profit_pct < 0:
        raise ValueError("Invalid exit percentages")
    e = Decimal(str(entry))
    stop_pct = Decimal(str(max(MIN_STOP_PCT, s.stop_loss_pct)))
    tick = Decimal("0.01") if e >= 1 else Decimal("0.0001")
    stop = (e * (1 - stop_pct / 100)).quantize(tick, rounding=ROUND_FLOOR)
    if stop <= 0 or stop >= e:
        raise ValueError("No valid positive stop at this price precision")
    distance = e - stop
    target = max(e * (1 + Decimal(str(s.take_profit_pct)) / 100),
                 e + Decimal(str(MIN_REWARD_RISK)) * distance)
    target = target.quantize(tick, rounding=ROUND_CEILING)
    return float(target), float(stop)


def position_qty(price: float, buying_power: float, s: Settings) -> int:
    """Whole shares limited by budget AND actual rounded stop distance."""
    values = (price, buying_power, s.trade_budget_usd, s.min_budget_usd,
              s.risk_per_trade_usd)
    if any(not isfinite(float(v)) for v in values):
        return 0
    if price <= 0 or buying_power <= 0 or s.trade_budget_usd <= 0 or s.risk_per_trade_usd <= 0:
        return 0
    budget = min(s.trade_budget_usd, buying_power)
    if budget < s.min_budget_usd:
        return 0
    try:
        _, stop = exit_levels(price, s)
    except ValueError:
        return 0
    e = Decimal(str(price))
    distance = e - Decimal(str(stop))
    by_budget = int(Decimal(str(budget)) // e)
    by_risk = int(Decimal(str(s.risk_per_trade_usd)) // distance)
    return max(0, min(by_budget, by_risk))


def sized_settings(equity: float, strength: float, s: Settings) -> Settings:
    """حجم الصفقة حسب رصيد الحساب وقوة الإشارة. لا ينزل أبدًا عن المبالغ الثابتة.

    يعيد نسخة من الإعدادات بحد خسارة وميزانية محسوبين لهذه الصفقة فقط.
    أي قيمة غير سليمة = المبالغ الثابتة كما هي.
    """
    if getattr(s, "size_mode", "fixed") != "auto":
        return s
    try:
        equity = float(equity); strength = float(strength or 0)
    except (TypeError, ValueError):
        return s
    vals = (equity, strength, s.risk_pct_equity, s.budget_pct_equity,
            s.strong_signal_mult, s.strong_signal_volume)
    if any(not isfinite(float(v)) for v in vals) or equity <= 0:
        return s
    if not (0 < s.risk_pct_equity <= 5) or not (0 < s.budget_pct_equity <= 50):
        return s
    risk = max(s.risk_per_trade_usd, equity * s.risk_pct_equity / 100)
    budget = max(s.trade_budget_usd, equity * s.budget_pct_equity / 100)
    if s.strong_signal_volume > 0 and strength >= s.strong_signal_volume:
        risk *= min(2.0, max(1.0, s.strong_signal_mult))
    return replace(s, risk_per_trade_usd=risk, trade_budget_usd=budget)


def partial_qty(qty: float, s: Settings) -> int:
    """عدد الأسهم التي تُباع عند جني الربح الجزئي. 0 = الكمية لا تقبل التقسيم."""
    try:
        q = int(float(qty))
    except (TypeError, ValueError):
        return 0
    if q < 2 or not (0 < s.partial_sell_pct < 100):
        return 0
    return max(1, min(q - 1, int(q * s.partial_sell_pct / 100)))


def merge_universe(watchlist, gainers, actives, s: Settings):
    """يدمج القائمة الثابتة مع الأكثر صعودًا والأكثر نشاطًا.

    gainers: [(symbol, percent_change, price)] | actives: [symbol]
    الطريقة القديمة: الأكثر نشاطًا يُضاف فقط إذا كان أيضًا في قائمة الأكثر صعودًا.
    الشراء المبكر: يُضاف الأكثر نشاطًا أيضًا (نصف المقاعد) ليُلتقط قبل أن يصعد كثيرًا.
    """
    out = [x.upper() for x in watchlist]
    seen = set(out)
    picked = []
    for sym, chg, px in sorted(gainers, key=lambda g: g[1], reverse=True):
        sym = (sym or "").upper()
        if not sym.isalpha() or sym in seen:
            continue
        if chg is None or chg < s.min_day_change_pct:
            continue
        if px is None or not (s.min_price <= px <= s.max_price):
            continue
        picked.append(sym); seen.add(sym)
    n_gain = len(picked)
    early = getattr(s, "entry_mode", "breakout") in ("early", "both")
    gain_set = {g[0].upper() for g in gainers if g[1] is not None and g[1] >= s.min_day_change_pct}
    for sym in actives:
        sym = (sym or "").upper()
        # الشراء المبكر: الأكثر نشاطًا يدخل المراقبة قبل أن يظهر في قائمة الأكثر صعودًا
        if (early or sym in gain_set) and sym not in seen and sym.isalpha():
            picked.append(sym); seen.add(sym)
    cap = max(0, s.movers_max_symbols)
    if early:
        # نصف المقاعد للأكثر نشاطًا حتى لا تملأها الأسهم التي صعدت كثيرًا
        g, a = picked[:n_gain], picked[n_gain:]
        keep_a = min(len(a), cap // 2)
        return out + (g[: cap - keep_a] + a[:keep_a])[:cap]
    return out + picked[:cap]


def trailing_stop_level(entry: float, peak: float, s: Settings,
                        active: bool = False) -> Optional[float]:
    """مستوى الوقف المتحرك: None قبل التفعيل، وبعده لا ينزل أبدًا عن التعادل.

    التفعيل عندما يبلغ أعلى سعر (peak) ربح TRAIL_ACTIVATE_PCT.
    بعدها الوقف = الأعلى بين (التعادل + هامش) و (peak - TRAIL_BACK_PCT).
    """
    if not isfinite(entry) or not isfinite(peak) or entry <= 0 or peak <= 0:
        return None
    # active=True: الوقف المتحرك مفعّل مسبقًا (مثلًا بعد جني الربح الجزئي)
    if not active and peak < entry * (1 + s.trail_activate_pct / 100):
        return None
    return max(entry * BREAKEVEN_BUFFER, peak * (1 - s.trail_back_pct / 100))


def should_exit(entry: float, current: float, s: Settings) -> Optional[str]:
    """الفحص المحلي للوقف الثابت والهدف (يُستخدم قبل تفعيل الوقف المتحرك).

    بعد تفعيل الوقف المتحرك يستخدم المحرك trailing_stop_level بدلًا من هذا.
    """
    if not isfinite(entry) or not isfinite(current) or entry <= 0 or current <= 0:
        return None
    target, stop = exit_levels(entry, s)
    change = (current - entry) / entry * 100
    if current >= target:
        return f"جني أرباح (+{change:.2f}%)"
    if current <= stop:
        return f"وقف خسارة ({change:.2f}%)"
    return None
