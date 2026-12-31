import os
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

# ---------------- Theme ----------------
BG = "#0a1310"
SIDEBAR = "#0e1b17"
CARD = "#12211c"
CARD_BORDER = "#1d3329"
INPUT_BG = "#0d1914"
TEXT = "#e8f1ed"
MUTED = "#8aa39a"
GREEN = "#22e59a"
GREEN_DIM = "#2f7d63"
GOLD = "#e0b13a"
RED = "#ff6b5e"
ORANGE = "#ff9d4d"
FONT = "Segoe UI"

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "sigorta.db")
POLICY_TYPES = ["Kasko", "Trafik", "Konut", "DASK", "Hayat", "Sağlık", "İşyeri", "Seyahat", "Diğer"]
PAYMENT_METHODS = ["Nakit", "Havale/EFT", "Kredi Kartı", "Diğer"]
PAYMENT_CHANNELS = ["Acente Tahsilatı", "Sigorta Şirketine Ödeme"]
QUOTE_STATUSES = ["Bekliyor", "Müşteriye Sunuldu", "Kabul Edildi", "Reddedildi", "Süresi Doldu"]
COMPANY_SEEDS = [
    "AXA Sigorta", "Allianz Sigorta", "Sompo Sigorta", "Koru Sigorta",
    "Doğa Sigorta", "Anadolu Sigorta", "Türkiye Sigorta", "Quick Sigorta",
    "Groupama Sigorta", "Türk Nippon Sigorta", "Unico Sigorta", "Ray Sigorta",
    "Neova Sigorta", "Ankara Sigorta"
]
RENEWAL_WINDOW_DAYS = 30


# ---------------- Formatting and validation ----------------
def money(value, decimals=None):
    try:
        value = Decimal(str(value or 0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError, TypeError):
        value = Decimal("0.00")
    if decimals is None:
        decimals = 2 if value != value.to_integral_value() else 0
    s = f"{value:,.{decimals}f}"
    s = s.replace(",", "X").replace(".", ",").replace("X", ".")
    if decimals == 0:
        s = s.split(",")[0]
    return f"{s} ₺"


def fmt_date(iso):
    if not iso:
        return ""
    try:
        return datetime.strptime(iso, "%Y-%m-%d").strftime("%d.%m.%Y")
    except (ValueError, TypeError):
        return str(iso)


def parse_date(text, field):
    try:
        return datetime.strptime(text.strip(), "%d.%m.%Y").date().isoformat()
    except (ValueError, AttributeError):
        raise ValueError(f"{field} GG.AA.YYYY biçiminde olmalı (örn. 15.03.2026).")


def parse_number(text, field):
    """Parses Turkish and common international number formats safely.

    Examples: 30.000 -> 30000, 1.250,50 -> 1250.50, 1250.50 -> 1250.50.
    """
    raw = str(text or "").strip().replace("₺", "").replace("TL", "").replace("tl", "")
    raw = raw.replace(" ", "")
    if not raw:
        raise ValueError(f"{field} boş olamaz.")
    try:
        if "," in raw:
            # Turkish decimal separator; dots are thousands separators.
            normalized = raw.replace(".", "").replace(",", ".")
        elif raw.count(".") > 1:
            # Multiple dots are treated as thousands separators.
            normalized = raw.replace(".", "")
        elif raw.count(".") == 1:
            left, right = raw.split(".")
            # A one- or two-digit suffix is treated as decimal; otherwise thousands.
            normalized = raw if len(right) in (1, 2) else left + right
        else:
            normalized = raw
        number = Decimal(normalized)
        if not number.is_finite():
            raise InvalidOperation
        return float(number.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
    except (InvalidOperation, ValueError):
        raise ValueError(f"{field} geçerli bir sayı olmalı.")


def status_of(end_iso, renewal_status=0):
    if renewal_status == 1:
        return "Yenilendi", "yenilendi"
    if renewal_status == 2:
        return "Yenilenmedi", "yenilenmedi"
    end = datetime.strptime(end_iso, "%Y-%m-%d").date()
    today = date.today()
    if end < today:
        return "Süresi Doldu", "bitti"
    if end <= today + timedelta(days=RENEWAL_WINDOW_DAYS):
        return "Yenileme", "yenileme"
    return "Aktif", "aktif"


def add_year(d):
    try:
        return d.replace(year=d.year + 1)
    except ValueError:
        return d.replace(year=d.year + 1, day=28)


def urgency(end_iso):
    days = (datetime.strptime(end_iso, "%Y-%m-%d").date() - date.today()).days
    if days < 0:
        return "Gecikmiş", "bitti", days
    if days <= 7:
        return "Acil", "acil", days
    if days <= RENEWAL_WINDOW_DAYS:
        return "Yaklaşıyor", "yenileme", days
    return "Planlı", "aktif", days


def days_text(days):
    if days < 0:
        return f"{-days} gün gecikti"
    if days == 0:
        return "Bugün"
    return f"{days} gün"


def combo_map(rows, label_fn):
    """Create a display-label to database-id mapping for comboboxes."""
    return {label_fn(row): row["id"] for row in rows}
