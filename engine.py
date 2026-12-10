"""
المحرك الموحد — يحل محل screener.py و trading_bot.py و data_stream.py.
دورة واحدة كل SCAN_INTERVAL_SEC:
  1) تحديد مرحلة السوق من ساعة Alpaca
  2) مطابقة المراكز + إلغاء أوامر الشراء المتأخرة
  3) إدارة الخروج: وقف ثابت ثم وقف متحرك بعد ربح TRAIL_ACTIVATE_PCT
  4) البحث عن فرص جديدة بطلبات مجمعة لكل الأسهم

قواعد منع البيع المبكر:
- فحص الخروج على متوسط السعر (mid) وليس سعر الطلب (bid) الذي يهبط لحظيًا.
- لا خروج محلي إذا كان السبريد أوسع من MAX_SPREAD_EXIT_PCT (هبوط وهمي).
- الوقف المتحرك لا ينزل أبدًا: بعد التفعيل أسوأ نتيجة هي التعادل.
"""
import logging
import time
from dataclasses import replace
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import alerts
import broker
import state
import strategy
from config import settings

log = logging.getLogger("engine")


class Engine:
    def __init__(self, orders):
        self.orders = orders
        self.running = True
        self.universe = list(settings.watchlist)
        self._movers_at = 0.0
        self._stops_synced = False
        # إشارات تنتظر التأكيد: {symbol: (وقت الإشارة, الإشارة)} — في الذاكرة فقط
        self._pending = {}

    def refresh_universe(self):
        """القائمة الثابتة + الأكثر صعودًا/نشاطًا لحظيًا. عند فشل Alpaca تبقى القائمة الثابتة."""
        if not settings.scan_movers:
            self.universe = list(settings.watchlist)
            return
        if time.time() - self._movers_at < settings.movers_refresh_sec:
            return
        self._movers_at = time.time()
        gainers, actives = broker.top_movers(settings.movers_top)
        new = strategy.merge_universe(settings.watchlist, gainers, actives, settings)
        added = [s for s in new if s not in settings.watchlist]
        if added:
            log.info("movers added: %s", ",".join(added))
        self.universe = new

    def manage_exits(self, phase: str, snaps):
        for row in state.active():
            if row["state"] != "OPEN":
                continue
            symbol = row["symbol"]
            snap = snaps.get(symbol)
            if not snap or not snap.latest_quote:
                continue
            q = snap.latest_quote
            if phase == "EXTENDED":
                stamp = getattr(q, "timestamp", None)
                if not isinstance(stamp, datetime) or stamp.tzinfo is None:
                    continue
                age = (datetime.now(timezone.utc) - stamp).total_seconds()
                if age < -5 or age > 60:
                    continue  # Never trade on a previous-session quote.
            bid = float(q.bid_price or 0)
            ask = float(q.ask_price or 0)
            if bid <= 0 or ask <= 0:
                continue
            # سبريد واسع = أسعار غير موثوقة؛ لا نبيع على هبوط وهمي
            if strategy.spread_pct(bid, ask) > settings.max_spread_exit_pct:
                continue
            mid = (bid + ask) / 2
            entry = float(row["entry_price"] or 0)
            if entry <= 0:
                continue

            # تتبع أعلى سعر وصله السهم منذ الدخول
            peak = max(float(row.get("peak_price") or 0), mid)
            if peak != float(row.get("peak_price") or 0):
                state.upsert(symbol, peak_price=peak)

            # 1) الوقف الثابت الأصلي — الحماية الأولى قبل التفعيل
            if not row.get("trailing") and mid <= float(row.get("stop") or 0):
                change = (mid - entry) / entry * 100
                reason = f"وقف خسارة ({change:.2f}%)"
                log.info("exit %s: %s", symbol, reason)
                self.orders.sell(symbol, reason, ref_price=mid, phase=phase)
                continue

            # 2) جني ربح جزئي: بيع نصف الكمية عند PARTIAL_TP_PCT ثم وقف متحرك للباقي
            gain = (peak - entry) / entry * 100
            if (not row.get("trailing") and not row.get("partial_done") and phase == "REGULAR"
                    and strategy.partial_qty(row.get("qty") or 0, settings) > 0
                    and gain >= settings.partial_tp_pct):
                self.orders.activate_trailing(symbol, partial=True)
                continue

            # 3) تفعيل الوقف المتحرك عند بلوغ ربح TRAIL_ACTIVATE_PCT (الكمية لا تقبل التقسيم)
            if not row.get("trailing"):
                # بعد بيع جزئي بلا وقف ناجح: نضع الوقف فورًا للباقي
                if row.get("partial_done") or strategy.trailing_stop_level(entry, peak, settings) is not None:
                    if phase == "REGULAR":
                        # يستبدل الـ Bracket بأمر Stop محفوظ لدى Alpaca عند التعادل
                        self.orders.activate_trailing(symbol)
                    else:
                        # الممتد: لا أوامر Stop لدى Alpaca — تتبع محلي فقط
                        state.upsert(symbol, trailing=1)
                continue

            # 4) الوقف المتحرك بعد التفعيل — بلا سقف للربح
            tstop = strategy.trailing_stop_level(entry, peak, settings, active=True)
            if tstop is None:
                continue
            if mid <= tstop:
                change = (mid - entry) / entry * 100
                reason = f"وقف متحرك ({change:+.2f}%)"
                log.info("exit %s: %s", symbol, reason)
                self.orders.sell(symbol, reason, ref_price=mid, phase=phase)
            elif phase == "REGULAR":
                # رفع أمر الوقف المحفوظ لدى Alpaca مع صعود السعر
                self.orders.update_trailing(symbol, tstop)

    @staticmethod
    def entry_window_open(now_et=None) -> bool:
        """الجلسة الرسمية فقط: لا شراء أول SKIP_OPEN_MIN ولا آخر NO_ENTRY_BEFORE_CLOSE_MIN دقيقة."""
        now_et = now_et or datetime.now(ZoneInfo("America/New_York"))
        m = now_et.hour * 60 + now_et.minute
        start = 9 * 60 + 30 + settings.skip_open_min
        end = 16 * 60 - settings.no_entry_before_close_min
        return start <= m < end

    @staticmethod
    def market_ok(snaps) -> bool:
        """حالة السوق من مؤشر MARKET_SYMBOL. بيانات ناقصة = لا نمنع الشراء."""
        snap = snaps.get(settings.market_symbol) if settings.market_symbol else None
        day = getattr(snap, "daily_bar", None)
        trade = getattr(snap, "latest_trade", None)
        price = getattr(trade, "price", None) or getattr(day, "close", None)
        return strategy.market_ok(price, getattr(day, "vwap", None), settings)

    def scan(self, phase: str, snaps):
        if phase == "REGULAR" and not self.entry_window_open():
            return
        if state.active_count() >= settings.max_open_positions:
            return
        guard = strategy.guard_on(settings)
        weak = guard and not self.market_ok(snaps)
        if weak != getattr(self, "_market_weak", False):
            self._market_weak = weak
            log.info("guard: market %s", "weak -> no new buys" if weak else "ok -> buys allowed")
        if weak:
            # سوق ضعيف: لا شراء جديد، والإشارات المنتظرة تُهمل
            if self._pending:
                log.info("guard: market weak, dropped pending %s", ",".join(self._pending))
                self._pending = {}
            return
        candidates = [s for s in self.universe
                      if state.state_of(s) == "NONE" and not state.in_cooldown(s)
                      and s != (settings.market_symbol if guard else None)]
        mode = settings.entry_mode
        use_early = mode in ("early", "both")
        use_breakout = mode != "early"  # أي قيمة غير معروفة = الطريقة القديمة
        bars = broker.minute_bars(candidates, minutes=settings.early_lookback_min if use_early else 15)
        now = datetime.now(timezone.utc)
        signals = []
        if guard:
            # تنظيف: إشارات قديمة أو أسهم خرجت من المراقبة
            self._pending = {k: v for k, v in self._pending.items() if k in candidates
                             and (now - v[0]).total_seconds() <= max(settings.confirm_min_sec, settings.confirm_max_sec)}
        for sym in candidates:
            b = bars.get(sym) or []
            snap = snaps.get(sym)
            if not b or not snap or not snap.latest_quote:
                continue
            q = snap.latest_quote
            bid, ask = float(q.bid_price or 0), float(q.ask_price or 0)
            day_high = float(snap.daily_bar.high) if getattr(snap, "daily_bar", None) else None
            sig = None
            if guard and sym in self._pending:
                # إشارة سابقة تنتظر التأكيد: لا نشتري إلا إذا صمد السعر
                first_at, first = self._pending[sym]
                mid = (bid + ask) / 2 if strategy.spread_pct(bid, ask) <= settings.max_spread_pct else None
                verdict = strategy.confirm_signal(first.price, (now - first_at).total_seconds(), mid, settings)
                if verdict == "wait":
                    continue
                del self._pending[sym]
                if verdict == "buy":
                    signals.append(replace(first, price=mid, bid=bid, ask=ask))
                else:
                    log.info("guard: %s not confirmed (signal %.4f, now %s) -> skipped", sym, first.price, mid)
                continue
            if use_early:
                # لا إشارة مبكرة على شمعة قديمة: آخر شمعة يجب أن تكون خلال 3 دقائق
                stamp = getattr(b[-1], "timestamp", None)
                if isinstance(stamp, datetime) and stamp.tzinfo is not None \
                        and (now - stamp).total_seconds() <= 180:
                    sig = strategy.evaluate_early(
                        sym, [x.close for x in b], [x.high for x in b], [x.low for x in b],
                        [int(x.volume) for x in b], bid, ask, settings, day_high=day_high)
            if sig is None and use_breakout:
                # الطريقة القديمة كما هي: آخر 15 دقيقة فقط
                old = b if not use_early else [
                    x for x in b if isinstance(getattr(x, "timestamp", None), datetime)
                    and x.timestamp.tzinfo is not None
                    and (now - x.timestamp).total_seconds() <= 17 * 60]
                sig = strategy.evaluate(sym, [x.close for x in old], [int(x.volume) for x in old],
                                        bid, ask, settings, day_high=day_high)
            if sig and guard:
                low = getattr(getattr(snap, "daily_bar", None), "low", None)
                if not strategy.day_range_ok(sig.price, day_high, low, settings):
                    log.info("guard: %s day range too small -> skipped", sym)
                    continue
                if settings.confirm_min_sec > 0:
                    self._pending[sym] = (now, sig)
                    log.info("guard: %s signal at %.4f, waiting for confirmation", sym, sig.price)
                    continue
            if sig:
                signals.append(sig)
        # الإشارات المبكرة أولاً (الأقوى تزايدًا في السيولة)، ثم الأقوى زخمًا
        for sig in sorted(signals, key=lambda x: (x.strength > 0, x.strength, x.momentum_pct), reverse=True):
            res = self.orders.buy(sig.symbol, sig.price, sig.ask, phase, strength=sig.strength)
            log.info("signal %s %s +%.2f%% vol=%s -> %s", sig.symbol,
                     "early" if sig.strength > 0 else "breakout", sig.momentum_pct, sig.volume_10m, res)
            if state.active_count() >= settings.max_open_positions:
                break

    def tick(self):
        # Before local exits or new entries; also runs when the market is closed.
        if not self._stops_synced:
            if not self.orders.sync_existing_stops():
                raise RuntimeError("تعذر تحديث وقف الصفقات القديمة؛ إعادة المحاولة دون إلغاء الأوامر")
            self._stops_synced = True
        phase = broker.market_phase()
        sell_phase = broker.sell_market_phase()
        if phase == "CLOSED" and sell_phase == "CLOSED":
            return "CLOSED"
        self.orders.reconcile()
        self.orders.cancel_stale_entries()
        if phase != "CLOSED":
            self.refresh_universe()
        symbols = list({*self.universe, *[r["symbol"] for r in state.active()]})
        market = getattr(settings, "market_symbol", "")
        if getattr(settings, "signal_guard", "off") == "on" and market and market not in symbols:
            symbols.append(market)  # مؤشر السوق للفحص فقط، لا يُشترى
        snaps = broker.snapshots(symbols)
        if sell_phase != "CLOSED":
            self.manage_exits(sell_phase, snaps)
        if phase != "CLOSED":
            self.scan(phase, snaps)  # Original buy phase and filters, unchanged.
        return sell_phase if phase == "CLOSED" else phase

    def run_forever(self):
        alerts.system(f"بدء التشغيل ({'تجريبي' if settings.paper else 'حقيقي'}، بيانات {settings.data_feed.upper()})")
        errors = 0
        while self.running:
            try:
                phase = self.tick()
                errors = 0
                time.sleep(settings.scan_interval_sec if phase != "CLOSED" else 300)
            except Exception as e:
                errors += 1
                log.exception("tick error: %s", e)
                if errors in (3, 20):
                    alerts.system(f"أخطاء متكررة في المحرك: {e}")
                time.sleep(min(60, 5 * errors))
