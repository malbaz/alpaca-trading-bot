"""
config.py — الإعدادات المركزية للبوت (المصدر الوحيد لكل الأرقام)
كل القيم تُقرأ من متغيرات البيئة (Railway Variables).
لا تكتب أي مفتاح سري داخل هذا الملف أبدًا.

اسم الحقل هنا = الاسم الذي تستخدمه بقية الملفات (strategy / risk_engine /
order_manager / engine / alerts / webhook_server / main).
"""
import os
from dataclasses import dataclass, field
from typing import List

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass


# ================= قراءات آمنة من متغيرات البيئة =================
def _env_str(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def _env_bool(name: str, default: bool = False) -> bool:
    val = os.environ.get(name)
    if val is None:
        return default
    return val.strip().lower() in ("1", "true", "yes", "on")


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


def _env_int(name: str, default: int) -> int:
    try:
        return int(float(os.environ.get(name, default)))
    except (TypeError, ValueError):
        return default


def _env_list(name: str, default: List[str]) -> List[str]:
    raw = os.environ.get(name)
    if not raw:
        return list(default)
    return [item.strip().upper() for item in raw.split(",") if item.strip()]


# ================= قائمة المراقبة الافتراضية =================
# عدّلها من متغير WATCHLIST في Railway (مفصولة بفواصل).
DEFAULT_WATCHLIST = [
    "BOOM", "BRBR", "BNED", "BOF", "BLZE", "BKKT", "BIAF", "AXIL",
    "AYTU", "AVO", "AVPT", "AMOD", "NSTR", "AIXI", "CYCU", "PMI",
    "AMPL", "AMPX", "ABSI", "AMBO", "AEYE", "AIOT", "AENT", "ADTN",
    "ABEO", "EEIQ", "HSCS", "CVM", "EFOI", "CSAI",
    "LONA", "AZ", "JDZG", "RTB", "LNZA", "MTNB", "IDAI", "AIRG",
    "BMHL", "PICS", "RGC", "HYLN", "FISN", "CJMB", "BTLN", "INTS",
    "DFNS", "OSG", "EP", "CTNT", "DDD", "RXT", "SOC", "CUVL",
    "SOTK", "KOPN", "SHIM", "INDP", "ATRA",
    "ABLV", "WVVI", "SDEV", "GOW", "NNBR", "NAUT", "ICU",
    "REBN", "NEOV", "FEAM", "SSM", "IMC", "CELU", "ONCY", "ABVC",
    "TLSI", "AMIX", "DAIC", "VEEA", "FTFT", "SOUN", "BBAI",
    "LUNR", "SERV", "BZFD", "QNST", "SHIP", "CWCO", "BNAI", "AISP",
    "KULR", "GTEC", "PDSB", "GRML", "BFLY", "EAF", "IPDN", "WFCF", "MOBX",
]


@dataclass
class Settings:
    # === مفاتيح Alpaca (تُضبط في Railway فقط) ===
    api_key: str = field(default_factory=lambda: _env_str("ALPACA_API_KEY"))
    secret_key: str = field(default_factory=lambda: _env_str("ALPACA_SECRET_KEY"))

    # === وضع التشغيل ===
    # true = حساب تجريبي (paper) | false = حساب حقيقي
    # ⚠️ المفاتيح يجب أن تكون من نفس البيئة
    paper: bool = field(default_factory=lambda: _env_bool("PAPER_TRADING", True))

    # مصدر البيانات: "iex" مجاني | "sip" اشتراك مدفوع
    data_feed: str = field(default_factory=lambda: _env_str("DATA_FEED", "iex").lower())

    # === قائمة المراقبة ===
    watchlist: List[str] = field(default_factory=lambda: _env_list(
        "WATCHLIST", DEFAULT_WATCHLIST))

    # === الماسح اللحظي (Top Gainers + Most Active من Alpaca) ===
    # true = يضيف الأسهم الأكثر صعودًا ونشاطًا لحظيًا إلى قائمة المراقبة
    scan_movers: bool = field(default_factory=lambda: _env_bool("SCAN_MOVERS", True))
    # عدد الأسهم المطلوبة من كل قائمة (حتى 50)
    movers_top: int = field(default_factory=lambda: _env_int("MOVERS_TOP", 50))
    # أقل ارتفاع يومي حتى يُضاف السهم من قائمة الأكثر صعودًا (٪)
    min_day_change_pct: float = field(default_factory=lambda: _env_float("MIN_DAY_CHANGE_PCT", 5.0))
    # تحديث قائمة الأكثر صعودًا كل N ثانية
    movers_refresh_sec: int = field(default_factory=lambda: _env_int("MOVERS_REFRESH_SEC", 60))
    # أقصى عدد أسهم تُضاف من الماسح (حماية من كثرة الطلبات)
    movers_max_symbols: int = field(default_factory=lambda: _env_int("MOVERS_MAX_SYMBOLS", 40))
    # السعر يجب أن يكون ضمن هذه النسبة من أعلى سعر في اليوم (High of Day)
    near_hod_pct: float = field(default_factory=lambda: _env_float("NEAR_HOD_PCT", 1.5))

    # === فلترة الأسهم (معايير الدخول) ===
    min_price: float = field(default_factory=lambda: _env_float("MIN_PRICE", 1.50))
    max_price: float = field(default_factory=lambda: _env_float("MAX_PRICE", 16.00))
    # نافذة حساب الزخم بالدقائق
    momentum_window_min: int = field(default_factory=lambda: _env_int("MOMENTUM_WINDOW_MIN", 5))
    # أقل ارتفاع مطلوب خلال النافذة (٪)
    min_momentum_pct: float = field(default_factory=lambda: _env_float("MIN_MOMENTUM_PCT", 3.0))
    # حجم آخر 10 دقائق. على بيانات iex المجانية ابقِه صغيرًا (ترى 2-3٪ من السوق)
    min_volume_10m: int = field(default_factory=lambda: _env_int("MIN_VOLUME_10M", 20000))
    # أقصى فرق بين العرض والطلب (٪) عند الدخول
    max_spread_pct: float = field(default_factory=lambda: _env_float("MAX_SPREAD_PCT", 0.60))

    # === الحجم والمخاطرة ===
    # ميزانية الصفقة الواحدة بالدولار
    trade_budget_usd: float = field(default_factory=lambda: _env_float("TRADE_BUDGET_USD", 25.0))
    # لا صفقة أقل من هذا المبلغ
    min_budget_usd: float = field(default_factory=lambda: _env_float("MIN_BUDGET_USD", 10.0))
    # أقصى خسارة مقبولة بالدولار في الصفقة الواحدة
    risk_per_trade_usd: float = field(default_factory=lambda: _env_float("RISK_PER_TRADE_USD", 1.0))
    max_open_positions: int = field(default_factory=lambda: _env_int("MAX_OPEN_POSITIONS", 2))
    # حد الخسارة اليومية (٪) الذي يفعّل الإيقاف الطارئ
    max_daily_loss_pct: float = field(default_factory=lambda: _env_float("MAX_DAILY_LOSS_PCT", 2.0))
    # أقصى عدد صفقات شراء في اليوم
    max_trades_per_day: int = field(default_factory=lambda: _env_int("MAX_TRADES_PER_DAY", 6))
    # فترة الانتظار بعد البيع قبل إعادة شراء نفس السهم (دقائق)
    symbol_cooldown_min: int = field(default_factory=lambda: _env_int("SYMBOL_COOLDOWN_MIN", 60))

    # === الخروج ===
    take_profit_pct: float = field(default_factory=lambda: _env_float("TAKE_PROFIT_PCT", 12.0))
    stop_loss_pct: float = field(default_factory=lambda: _env_float("STOP_LOSS_PCT", 25.0))
    # أوامر الشراء المعلّقة التي لم تُنفَّذ تُلغى بعد هذه المدة (ثوانٍ)
    entry_timeout_sec: int = field(default_factory=lambda: _env_int("ENTRY_TIMEOUT_SEC", 90))

    # === جني الربح الجزئي ===
    # عند ربح هذه النسبة يُباع جزء من الكمية فورًا لتأمين مكسب نقدي
    partial_tp_pct: float = field(default_factory=lambda: _env_float("PARTIAL_TP_PCT", 3.5))
    # نسبة الكمية التي تُباع عند جني الربح الجزئي (٪)
    partial_sell_pct: float = field(default_factory=lambda: _env_float("PARTIAL_SELL_PCT", 50.0))

    # === الوقف المتحرك (حماية المكاسب) ===
    # عند وصول الربح إلى هذه النسبة يُرفع الوقف إلى سعر الدخول (تعادل) ويبدأ التتبع
    trail_activate_pct: float = field(default_factory=lambda: _env_float("TRAIL_ACTIVATE_PCT", 4.5))
    # المسافة التي يتراجع عنها الوقف المتحرك تحت أعلى سعر وصله السهم (٪)
    trail_back_pct: float = field(default_factory=lambda: _env_float("TRAIL_BACK_PCT", 3.0))
    # لا يُنفَّذ أي خروج محلي إذا كان السبريد أوسع من هذه النسبة (هبوط وهمي)
    max_spread_exit_pct: float = field(default_factory=lambda: _env_float("MAX_SPREAD_EXIT_PCT", 1.0))

    # === نوافذ الدخول (بتوقيت نيويورك) ===
    # لا شراء في أول N دقيقة بعد الافتتاح (فوضى الافتتاح)
    skip_open_min: int = field(default_factory=lambda: _env_int("SKIP_OPEN_MIN", 15))
    # لا شراء في آخر N دقيقة قبل الإغلاق (تجنب الاحتفاظ طوال الليل)
    no_entry_before_close_min: int = field(default_factory=lambda: _env_int("NO_ENTRY_BEFORE_CLOSE_MIN", 30))
    # طفرة السيولة: حجم آخر شمعة >= هذا المضاعف من متوسط الشموع السابقة
    volume_surge_mult: float = field(default_factory=lambda: _env_float("VOLUME_SURGE_MULT", 2.0))
    # السعر يجب أن يكون ضمن هذه النسبة من أعلى سعر في آخر 15 دقيقة (اختراق لا تراجع)
    near_high_pct: float = field(default_factory=lambda: _env_float("NEAR_HIGH_PCT", 1.0))

    # === حجم الصفقة ===
    # auto = الحجم يتبع رصيد الحساب وقوة الإشارة | fixed = المبالغ الثابتة أعلاه فقط
    size_mode: str = field(default_factory=lambda: _env_str("SIZE_MODE", "auto").lower())
    # أقصى خسارة في الصفقة كنسبة من رصيد الحساب (٪) — لا تقل عن RISK_PER_TRADE_USD
    risk_pct_equity: float = field(default_factory=lambda: _env_float("RISK_PCT_EQUITY", 1.5))
    # أقصى مبلغ للصفقة كنسبة من رصيد الحساب (٪) — لا يقل عن TRADE_BUDGET_USD
    budget_pct_equity: float = field(default_factory=lambda: _env_float("BUDGET_PCT_EQUITY", 10.0))
    # إشارة قوية (السيولة تضاعفت بهذا القدر أو أكثر) تأخذ حجمًا أكبر بهذا المضاعف
    strong_signal_volume: float = field(default_factory=lambda: _env_float("STRONG_SIGNAL_VOLUME", 3.0))
    strong_signal_mult: float = field(default_factory=lambda: _env_float("STRONG_SIGNAL_MULT", 1.5))

    # === طريقة الدخول ===
    # both = شراء مبكر مع بداية الصعود، وإن لم توجد إشارة مبكرة تُستخدم الطريقة القديمة
    # early = الشراء المبكر فقط | breakout = الطريقة القديمة فقط (عند قمة اليوم)
    entry_mode: str = field(default_factory=lambda: _env_str("ENTRY_MODE", "both").lower())
    # الشراء المبكر: صعود آخر MOMENTUM_WINDOW_MIN دقائق يجب أن يكون بين هذين الحدين (٪)
    early_min_momentum_pct: float = field(default_factory=lambda: _env_float("EARLY_MIN_MOMENTUM_PCT", 1.0))
    early_max_momentum_pct: float = field(default_factory=lambda: _env_float("EARLY_MAX_MOMENTUM_PCT", 3.5))
    # متوسط حجم آخر 3 شموع >= هذا المضاعف من متوسط الـ10 شموع قبلها (سيولة تتزايد)
    early_volume_mult: float = field(default_factory=lambda: _env_float("EARLY_VOLUME_MULT", 1.5))
    # لا شراء إذا ابتعد السعر عن متوسط السعر المرجّح بالحجم أكثر من هذه النسبة (٪)
    early_max_above_vwap_pct: float = field(default_factory=lambda: _env_float("EARLY_MAX_ABOVE_VWAP_PCT", 3.0))
    # لا شراء إذا صعد السهم أكثر من هذه النسبة عن قاع آخر نصف ساعة (الموجة قطعت شوطًا)
    early_max_run_pct: float = field(default_factory=lambda: _env_float("EARLY_MAX_RUN_PCT", 6.0))
    # لا شراء إذا كان السعر أدنى من قمة اليوم بأكثر من هذه النسبة (سهم منهار يرتد)
    early_max_below_hod_pct: float = field(default_factory=lambda: _env_float("EARLY_MAX_BELOW_HOD_PCT", 12.0))
    # عدد دقائق الشموع المطلوبة للتحليل المبكر
    early_lookback_min: int = field(default_factory=lambda: _env_int("EARLY_LOOKBACK_MIN", 30))

    # === تفادي الإشارات الكاذبة ===
    # on = ثلاثة فحوص إضافية قبل أي شراء | off = الشراء كما كان قبل هذا التحديث
    signal_guard: str = field(default_factory=lambda: _env_str("SIGNAL_GUARD", "on").lower())
    # 1) حالة السوق: لا شراء إذا كان مؤشر السوق أدنى من متوسط سعره اليومي بأكثر من هذه النسبة (٪)
    #    اترك MARKET_SYMBOL فارغًا لإلغاء هذا الفحص وحده
    market_symbol: str = field(default_factory=lambda: _env_str("MARKET_SYMBOL", "SPY").upper())
    market_min_vs_vwap_pct: float = field(default_factory=lambda: _env_float("MARKET_MIN_VS_VWAP_PCT", -0.1))
    # 2) سهم قادر على الحركة: الفرق بين أعلى وأدنى سعر اليوم >= هذه النسبة من السعر (0 = إلغاء الفحص)
    min_day_range_pct: float = field(default_factory=lambda: _env_float("MIN_DAY_RANGE_PCT", 5.0))
    # 3) تأكيد الإشارة: ننتظر هذه الثواني ثم نشتري فقط إذا لم ينزل السعر عن سعر الإشارة (0 = إلغاء الفحص)
    confirm_min_sec: int = field(default_factory=lambda: _env_int("CONFIRM_MIN_SEC", 55))
    # إشارة لم تتأكد خلال هذه المدة تُهمل
    confirm_max_sec: int = field(default_factory=lambda: _env_int("CONFIRM_MAX_SEC", 180))

    # === المحرك ===
    scan_interval_sec: int = field(default_factory=lambda: _env_int("SCAN_INTERVAL_SEC", 30))
    # التداول الممتد معطّل افتراضيًا: لا أوامر وقف لدى Alpaca وسبريد واسع = بيع مبكر
    trade_extended_hours: bool = field(default_factory=lambda: _env_bool("TRADE_EXTENDED_HOURS", False))

    # === قاعدة البيانات ===
    # على Railway ضع: /data/bot_state.db (بعد إضافة Volume)
    db_path: str = field(default_factory=lambda: _env_str("DB_PATH", "bot_state.db"))

    # === تليجرام ===
    telegram_token: str = field(default_factory=lambda: _env_str("TELEGRAM_BOT_TOKEN"))
    telegram_chat_id: str = field(default_factory=lambda: _env_str("TELEGRAM_CHAT_ID"))

    # === Webhook (TradingView) ===
    # لا قيمة افتراضية: بدونها يرفض البوت كل الأوامر
    webhook_passphrase: str = field(default_factory=lambda: _env_str("WEBHOOK_PASSPHRASE"))
    # Railway يحدّد PORT تلقائيًا
    port: int = field(default_factory=lambda: _env_int("PORT", 8080))

    def get_base_url(self) -> str:
        """رابط Alpaca حسب وضع التشغيل."""
        if self.paper:
            return "https://paper-api.alpaca.markets"
        return "https://api.alpaca.markets"


def validate_settings(s: "Settings" = None) -> List[str]:
    """يفحص الإعدادات ويرجع قائمة الأخطاء (فارغة = كل شيء سليم)."""
    s = s or settings
    errors: List[str] = []
    if not s.api_key:
        errors.append("ALPACA_API_KEY غير موجود في متغيرات البيئة")
    if not s.secret_key:
        errors.append("ALPACA_SECRET_KEY غير موجود في متغيرات البيئة")
    if not s.webhook_passphrase:
        errors.append("WEBHOOK_PASSPHRASE غير موجود — خادم Webhook سيكون معطّلاً")
    if s.data_feed not in ("iex", "sip"):
        errors.append(f"DATA_FEED يجب أن يكون iex أو sip (الحالي: {s.data_feed})")
    if s.min_price >= s.max_price:
        errors.append("MIN_PRICE يجب أن يكون أقل من MAX_PRICE")
    if s.stop_loss_pct <= 0 or s.take_profit_pct <= 0:
        errors.append("نسب وقف الخسارة وجني الربح يجب أن تكون أكبر من صفر")
    if s.max_spread_pct <= 0:
        errors.append("MAX_SPREAD_PCT يجب أن يكون أكبر من صفر")
    if s.trail_activate_pct <= 0 or s.trail_back_pct <= 0:
        errors.append("نسب الوقف المتحرك يجب أن تكون أكبر من صفر")
    if s.trail_back_pct >= s.trail_activate_pct:
        errors.append("TRAIL_BACK_PCT يجب أن يكون أصغر من TRAIL_ACTIVATE_PCT")
    if not s.watchlist:
        errors.append("قائمة المراقبة WATCHLIST فارغة")
    if s.max_open_positions < 1:
        errors.append("MAX_OPEN_POSITIONS يجب أن يكون 1 أو أكثر")
    return errors


# نسخة واحدة تُستخدم في كل الملفات
settings = Settings()
