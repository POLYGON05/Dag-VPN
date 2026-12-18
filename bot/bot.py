# Бот продаж: минимальная рабочая версия (ручной режим платежей)
#
# Что умеет:
#  - тарифы и оплата звёздами Telegram (XTR) — активация сразу;
#  - оплата USDT/TON — клиент присылает txid, админ подтверждает вручную
#    (USDT TRC20 можно перевести на автопроверку флагом TRON_VERIFY=1);
#  - создание пользователя в Marzban через API и выдача ссылки-подписки;
#  - «Моя подписка» — статус и остаток дней;
#  - поддержка: сообщения клиента пересылаются админу, ответ через /reply.
#
# Запуск: см. README.md рядом. Не запускайте на сервере с панелью Marzban.

import asyncio
import base64
import hashlib
import hmac
import json
import os
import re
import sqlite3
import time
import uuid
from urllib.parse import quote, unquote, urlparse, parse_qs

import httpx
from aiogram import Bot, Dispatcher, F, Router
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    LabeledPrice,
    MenuButtonWebApp,
    Message,
    PreCheckoutQuery,
    ReplyKeyboardMarkup,
    WebAppInfo,
)

import troncheck  # автопроверка TRC20 USDT (чистые функции в troncheck.py)

# ----------------------------- Конфигурация -----------------------------

BOT_TOKEN = os.environ["BOT_TOKEN"]
ADMIN_ID = int(os.environ["ADMIN_ID"])
MARZBAN_URL = os.environ["MARZBAN_URL"].rstrip("/")
MARZBAN_TOKEN = os.environ["MARZBAN_TOKEN"]
USDT_ADDRESS = os.environ.get("USDT_ADDRESS", "ПАСТА_АДРЕС_USDT")
TON_ADDRESS = os.environ.get("TON_ADDRESS", "ПАСТА_АДРЕС_TON")


def _wallet_ok(addr: str) -> bool:
    a = str(addr or "").strip()
    return bool(a) and "ПАСТА" not in a.upper() and "PASTA" not in a.upper() and "ADDRESS" not in a.upper()


# Показывать крипто-оплату только если кошелёк реально настроен,
# иначе клиент увидит заглушку и не сможет заплатить.
CRYPTO_ENABLED = _wallet_ok(USDT_ADDRESS) or _wallet_ok(TON_ADDRESS)
CHANNEL = os.environ.get("CHANNEL", "")  # "@username" канала с обязательной подпиской (пусто = гейт выключен)

# Platega: карты РФ / СБП (ключи выдаёт платёжка; пусто = оплата картой выключена)
PLATEGA_MERCHANT = os.environ.get("PLATEGA_MERCHANT", "")
PLATEGA_SECRET = os.environ.get("PLATEGA_SECRET", "")

# Почта: отправка ключей и восстановление доступа (SMTP, аккаунт транзакционной почты)
SMTP_HOST = os.environ.get("SMTP_HOST", "")
SMTP_PORT = int(os.environ.get("SMTP_PORT", "587") or 587)
SMTP_USER = os.environ.get("SMTP_USER", "")
SMTP_PASS = os.environ.get("SMTP_PASS", "")
SMTP_FROM = os.environ.get("SMTP_FROM", "") or SMTP_USER
SMTP_SENDER_NAME = os.environ.get("SMTP_SENDER_NAME", "DAG VPN")
PLATEGA_URL = "https://app.platega.io"


async def channel_joined(bot, uid) -> bool:
    """Проверка подписки на канал (если CHANNEL задан)."""
    if not CHANNEL:
        return True
    try:
        m = await bot.get_chat_member(CHANNEL, uid)
        return m.status in ("member", "administrator", "creator")
    except Exception:
        return True
DATA_LIMIT_GB = int(os.environ.get("DATA_LIMIT_GB", "300"))  # дефолт для тарифов без "gb"
INBOUND_TAG = os.environ.get("INBOUND_TAG", "VLESS TCP REALITY")
# Все входы, на которые подписываем клиента (Main + ALT; gRPC не выдаём)
INBOUND_TAGS = [t.strip() for t in os.environ.get(
    "INBOUND_TAGS", "VLESS TCP REALITY,VLESS TCP REALITY ALT").split(",") if t.strip()]

# Автопроверка USDT TRC20 через TronScan: "1" — включить.
# При "0" (по умолчанию) все крипто-платежи подтверждает админ вручную.
TRON_VERIFY = os.environ.get("TRON_VERIFY", "0") == "1"


def _parse_prices(raw):
    """'trial:0.5,month:3.5,quarter:8.8,year:28.5' -> dict."""
    out = {}
    for part in raw.split(","):
        if ":" in part:
            key, val = part.split(":", 1)
            try:
                out[key.strip()] = float(val.strip())
            except ValueError:
                pass
    return out


# Суммы к оплате в крипте. Значения по умолчанию — из расчёта ~90 ₽/USDT
# и ~$5/TON с запасом 5–8%; обновляйте через env (USDT_PRICES/TON_PRICES)
# при изменении курса, иначе клиенты недоплачивают или переплачивают.
USDT_PRICES = _parse_prices(os.environ.get("USDT_PRICES", "")) or {
    "trial": 0.5, "month": 3.5, "quarter": 8.8, "year": 28.5,
}
TON_PRICES = _parse_prices(os.environ.get("TON_PRICES", "")) or {
    "trial": 0.1, "month": 0.7, "quarter": 1.8, "year": 5.7,
}

# Тарифная сетка в духе Black VPN: 4 уровня × 3 периода.
# Цены за период (руб), лимит трафика и число устройств — по уровням.
TIERS = {
    "plus": {
        "name": "PLUS",
        "gb": 200,
        "devices": 1,
        "prices": {"1": 119, "3": 288, "12": 900},
    },
    "pro": {
        "name": "PRO",
        "gb": 400,
        "devices": 2,
        "prices": {"1": 199, "3": 498, "12": 1500},
    },
    "ultima": {
        "name": "ULTIMA",
        "gb": 600,
        "devices": 3,
        "prices": {"1": 299, "3": 747, "12": 2292},
    },
    "family": {
        "name": "FAMILY",
        "gb": 2000,
        "devices": 10,
        "prices": {"1": 499, "3": 1191, "12": 3696},
    },
}
PERIODS = {"1": ("1 месяц", 30), "3": ("3 месяца", 90), "12": ("12 месяцев", 365)}


def _stars_for(rub: int) -> int:
    """Примерный пересчёт рублей в звёзды с запасом ~30% на комиссию."""
    return max(1, round(rub * 4 / 3))


TARIFFS = {
    "trial": {"title": "Пробный · 7 дней", "days": 7, "gb": 20, "rub": 49,
              "stars": 70, "devices": 1, "tier": "trial"},
    "day": {"title": "День", "days": 1, "gb": 50, "rub": 5,
            "stars": 7, "devices": 1, "tier": "day"},
}
for _tier, _cfg in TIERS.items():
    for _pz, (_pname, _days) in PERIODS.items():
        _rub = _cfg["prices"][_pz]
        TARIFFS[f"{_tier}_{_pz}"] = {
            "title": f"{_cfg['name']} · {_pname}",
            "days": _days,
            "gb": _cfg["gb"],
            "rub": _rub,
            "stars": _stars_for(_rub),
            "devices": _cfg["devices"],
            "tier": _tier,
        }

DATA_LIMIT_BYTES = DATA_LIMIT_GB * 1024 * 1024 * 1024  # фолбэк на случай тарифа без "gb"

# ----------------------------- База (SQLite) -----------------------------

DB = sqlite3.connect("bot.db")
DB.execute(
    """CREATE TABLE IF NOT EXISTS payments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        tg_id INTEGER, username TEXT, tariff TEXT, method TEXT,
        amount TEXT, txid TEXT, status TEXT DEFAULT 'pending',
        marzban_user TEXT, created_at INTEGER
    )"""
)
DB.commit()

# Таблица рефералов (создаётся при старте — раньше создавалась только при первом ref-переходе,
# из-за чего награда падала с «no such table: referrals»)
DB.execute(
    """CREATE TABLE IF NOT EXISTS referrals (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        referrer_tg_id INTEGER, referee_tg_id INTEGER,
        status TEXT DEFAULT 'pending', created_at INTEGER
    )"""
)
DB.commit()


def add_payment(tg_id, username, tariff, method, amount, txid=""):
    """Запись платежа. Идемпотентно по непустому txid:
    повторная запись того же txid не создаёт дубль, а возвращает id существующей."""
    try:
        cur = DB.execute(
            "INSERT INTO payments (tg_id, username, tariff, method, amount, txid, created_at) "
            "VALUES (?,?,?,?,?,?,?)",
            (tg_id, username, tariff, method, amount, txid, int(time.time())),
        )
        DB.commit()
        return cur.lastrowid
    except sqlite3.IntegrityError:
        # такой txid уже есть (partial UNIQUE на payments.txid)
        DB.rollback()
        row = DB.execute("SELECT id FROM payments WHERE txid=?", (txid,)).fetchone()
        print("add_payment: дубль txid", txid, "→ существующий id", row[0] if row else None, flush=True)
        return row[0] if row else None


# ----------------------------- Пользователи и бонус -----------------------------

DB.execute(
    """CREATE TABLE IF NOT EXISTS users (
        tg_id INTEGER PRIMARY KEY,
        created_at INTEGER,
        bonus_used INTEGER DEFAULT 0,
        referral_balance INTEGER DEFAULT 0
    )"""
)
DB.commit()

# Миграции для баз, созданных до появления балансов
_cols = [row[1] for row in DB.execute("PRAGMA table_info(users)").fetchall()]
if "referral_balance" not in _cols:
    DB.execute("ALTER TABLE users ADD COLUMN referral_balance INTEGER DEFAULT 0")
    DB.commit()
if "balance" not in _cols:
    DB.execute("ALTER TABLE users ADD COLUMN balance INTEGER DEFAULT 0")
    DB.commit()
if "free_trial_at" not in _cols:
    DB.execute("ALTER TABLE users ADD COLUMN free_trial_at INTEGER DEFAULT 0")
    DB.commit()

# Миграция: referee_bonus в referrals (бонус другу за первую активацию)
try:
    _ref_cols = [row[1] for row in DB.execute("PRAGMA table_info(referrals)").fetchall()]
    if _ref_cols and "referee_bonus" not in _ref_cols:
        DB.execute("ALTER TABLE referrals ADD COLUMN referee_bonus INTEGER DEFAULT 0")
        DB.commit()
except Exception:
    pass

# Защита от накрутки: у одного друга — только одна привязка.
# Сначала подчищаем возможные дубли (оставляем самую раннюю), затем ставим уникальный индекс.
try:
    DB.execute(
        "DELETE FROM referrals WHERE id NOT IN "
        "(SELECT MIN(id) FROM referrals GROUP BY referee_tg_id)"
    )
    DB.commit()
except Exception:
    pass
try:
    DB.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_referrals_referee "
               "ON referrals(referee_tg_id)")
    DB.commit()
except Exception:
    pass

# Идемпотентность платежей на уровне БД: один непустой txid — одна запись.
# Пустые txid (крипта, звёзды, пробный) намеренно не ограничиваем.
try:
    DB.execute(
        "DELETE FROM payments WHERE txid IS NOT NULL AND txid != '' AND id NOT IN "
        "(SELECT MIN(id) FROM payments WHERE txid IS NOT NULL AND txid != '' GROUP BY txid)"
    )
    DB.commit()
except Exception:
    pass
try:
    DB.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_payments_txid ON payments(txid) "
               "WHERE txid IS NOT NULL AND txid != ''")
    DB.commit()
except Exception:
    pass

# Клики по реферальным ссылкам (для статистики в «Пригласить друга»)
DB.execute(
    """CREATE TABLE IF NOT EXISTS ref_clicks (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        referrer_tg_id INTEGER, created_at INTEGER
    )"""
)
DB.commit()

# События воронки мини-аппа: open / view_tarifs / click_buy / click_trial / paid ...
DB.execute(
    """CREATE TABLE IF NOT EXISTS events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        tg_id INTEGER, ev TEXT, payload TEXT, ts INTEGER
    )"""
)
DB.commit()


def track_event(tg_id, ev, payload=""):
    try:
        DB.execute(
            "INSERT INTO events (tg_id, ev, payload, ts) VALUES (?,?,?,?)",
            (int(tg_id), ev, str(payload)[:120], int(time.time())),
        )
        DB.commit()
    except Exception:
        pass


# ----------------------------- Platega (карты РФ / СБП) -----------------------------

DB.execute(
    """CREATE TABLE IF NOT EXISTS platega_tx (
        txid TEXT PRIMARY KEY, tg_id INTEGER, tariff TEXT, ts INTEGER
    )"""
)
DB.commit()


def platega_headers():
    return {"Content-Type": "application/json",
            "X-MerchantId": PLATEGA_MERCHANT, "X-Secret": PLATEGA_SECRET}


def _platega_client():
    # local_address=0.0.0.0 форсирует IPv4 — на сервере IPv6 к платёжке может виснуть
    return httpx.Client(timeout=12, transport=httpx.HTTPTransport(local_address="0.0.0.0"))


def platega_create(amount_rub, tg_id, tariff, description, method=2, return_url=None):
    """Создаёт платёж (2=СБП/QR, 10=карта МИР, 12=международные).

    return_url — куда вернуть браузер после оплаты (для веб-кассы; по умолчанию бот).
    """
    tx = str(uuid.uuid4())
    back = return_url or "https://t.me/dagvpnpro_bot"
    body = {
        "paymentMethod": method,
        "id": tx,
        "paymentDetails": {"amount": int(amount_rub), "currency": "RUB"},
        "description": description,
        "return": back,
        "failedUrl": back,
        "payload": f"{tg_id}:{tariff}",
    }
    last_err = None
    for _attempt in (1, 2):  # одна ретрая на случай сетевого сбоя
        try:
            with _platega_client() as client:
                r = client.post(f"{PLATEGA_URL}/transaction/process", json=body,
                                headers=platega_headers())
            if r.status_code == 200:
                DB.execute(
                    "INSERT OR REPLACE INTO platega_tx (txid, tg_id, tariff, ts) VALUES (?,?,?,?)",
                    (tx, tg_id, tariff, int(time.time())),
                )
                DB.commit()
                return tx, r
            last_err = f"HTTP {r.status_code}"
        except Exception as e:
            last_err = repr(e)
    print("platega create err:", last_err, flush=True)
    return tx, None


def platega_status(tx):
    try:
        with _platega_client() as client:
            r = client.get(f"{PLATEGA_URL}/transaction/{tx}", headers=platega_headers())
        return r.json()
    except Exception as e:
        print("platega status err:", repr(e), flush=True)
        return {}


def platega_lookup(tx):
    row = DB.execute("SELECT tg_id, tariff FROM platega_tx WHERE txid=?", (tx,)).fetchone()
    return row


# ----------------------------- Собственная подписка (все протоколы) -----------------------------

HY2_PASSWORD = os.environ.get("HY2_PASSWORD", "")
HY2_OBFS_PASSWORD = os.environ.get("HY2_OBFS_PASSWORD", "")

HY2_SUB_LINKS = [
    f"hysteria2://{HY2_PASSWORD}@200.169.182.112:2053?obfs=salamander&obfs-password={HY2_OBFS_PASSWORD}&sni=www.yandex.ru&insecure=1#HY2-RU",
]

# Routing-профиль (INCY-формат) отдаём ТОЛЬКО клиентам из этого списка.
# INCY включён: профиль без geosite-тегов (только явные домены), банки и RU-сервисы идут напрямую.
ROUTING_UAS = ["incy"]  # ключевые слова User-Agent

VPN_UA_KEYWORDS = ("v2ray", "clash", "shadowrocket", "streisand", "sing-box",
                   "happ", "incy", "onexray", "karing", "hiddify", "sub-store",
                   "foxray", "v2box", "wrabbit", "curl", "wget", "okhttp", "dart")


def sub_token(uid: int) -> str:
    raw = str(uid)
    sig = hmac.new(BOT_TOKEN.encode(), raw.encode(), hashlib.sha256).hexdigest()[:16]
    return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=") + "." + sig


def check_sub_token(token: str):
    try:
        raw, sig = token.rsplit(".", 1)
        uid = base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)).decode()
        expect = hmac.new(BOT_TOKEN.encode(), uid.encode(), hashlib.sha256).hexdigest()[:16]
        return int(uid) if hmac.compare_digest(sig, expect) else None
    except Exception:
        return None


def sub_url(uid: int) -> str:
    return f"https://45.15.152.206/api/sub/{sub_token(uid)}"


def deeplinks(sub_url: str) -> list:
    """Deeplink-ссылки «подключить в один клик» для популярных клиентов.
    Формат: (название приложения, платформа, ссылка)."""
    q = quote(sub_url, safe="")
    return [
        ("Happ", "iOS / Android", f"happ://add/{sub_url}"),
        ("v2rayNG", "Android", f"v2rayng://install-sub?url={q}&name=DAG"),
        ("Hiddify", "все платформы", f"hiddify://install-config/?url={q}"),
        ("Streisand", "iOS", f"streisand://import/{sub_url}#DAG"),
        ("Shadowrocket", "iOS", f"sub://{sub_url}"),
        ("sing-box", "все платформы", f"sing-box://import-remote-profile?url={q}#DAG"),
    ]


def _clean_vless_link(l: str) -> str:
    """Убирает пустые query-параметры (headerType=&path=&host=) — их не принимают
    строгие парсеры (например, ядро INCY Connect)."""
    if not l.startswith("vless://"):
        return l
    frag = ""
    if "#" in l:
        l, _, frag = l.partition("#")
    base, _, qs = l.partition("?")
    if qs:
        kept = [p for p in qs.split("&") if p and "=" in p and p.split("=", 1)[1] != ""]
        l = base + ("?" + "&".join(kept) if kept else "")
    return l + ("#" + frag if frag else "")


def build_sub(uid: int, with_hy2: bool = True):
    return build_sub_for(f"u{uid}", with_hy2)


def build_sub_for(username: str, with_hy2: bool = True):
    """Подписка для произвольного пользователя Marzban (телеграм или веб)."""
    info = mb_get_user(username)
    if not info:
        return None
    links = [_clean_vless_link(l) for l in (info.get("links") or []) if l.startswith("vless://")]
    if not links:
        return None
    # Порядок: сначала основные входы (8443 и белый список), затем ВСЕ резервы (9443)
    # вниз списка: Финляндия · резерв, Франкфурт · резерв, Швеция · резерв
    order_keys = (
        "@45.15.152.206:8443",
        "@200.169.182.112:",
        "@89.127.210.7:8443",
        "@89.127.201.9:8443",
        "@45.15.152.206:9443",
        "@89.127.210.7:9443",
        "@89.127.201.9:9443",
    )
    ordered = []
    for key in order_keys:
        for l in links:
            if key in l and l not in ordered:
                ordered.append(l)
                break
    # любые ссылки, не попавшие в порядок, добавляем в конец
    for l in links:
        if l not in ordered:
            ordered.append(l)

    def rename(l):
        base = l.rsplit("#", 1)[0]
        if "200.169.182.112" in l:
            return base + "#" + quote("Белый список")
        if "45.15.152.206" in l:
            return base + "#" + quote("Финляндия" if ":8443" in l else "Финляндия · резерв")
        if "89.127.210.7" in l:
            return base + "#" + quote("Франкфурт" if ":8443" in l else "Франкфурт · резерв")
        if "89.127.201.9" in l:
            return base + "#" + quote("Швеция" if ":8443" in l else "Швеция · резерв")
        return l

    content = "\n".join([rename(l) for l in ordered] + (HY2_SUB_LINKS if with_hy2 else []))
    return base64.b64encode(content.encode()).decode()


def _load_routing_profile():
    """INCY-формат routing-профиля (base64url) из файла, если он есть."""
    try:
        with open("/opt/dagbot/routing-b64.txt", encoding="utf-8") as f:
            return f.read().strip()
    except Exception:
        return ""


def _sub_html(uid: int, sub_url: str, content: str):
    """HTML-страница подписки: QR, список серверов, инструкция."""
    rows = []
    for line in content.splitlines():
        if not line.strip():
            continue
        proto = line.split(":", 1)[0]
        frag = ""
        if "#" in line:
            frag = unquote(line.rsplit("#", 1)[1])
        host_port = ""
        if "@" in line:
            host_port = line.split("@", 1)[1].split("?", 1)[0]
        rows.append(f"<tr><td>{frag}</td><td>{host_port}</td><td>{proto}</td></tr>")
    qr = ("https://api.qrserver.com/v1/create-qr-code/?size=320x320&margin=8&data="
          + quote(sub_url, safe=""))
    dl_html = "".join(
        f'<a class="btn" href="{url}">{name}<span class="p">{platform}</span></a>'
        for name, platform, url in deeplinks(sub_url)
    )
    return f"""<!DOCTYPE html>
<html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>DAG VPN — подписка</title>
<style>
body{{background:#05070c;color:#eaf1f8;font:16px/1.5 -apple-system,Segoe UI,Roboto,sans-serif;
  padding:28px 18px;max-width:560px;margin:0 auto}}
h1{{font-size:22px;margin:0 0 4px}} .s{{color:#8ea3ba;font-size:13px;margin-bottom:18px}}
.card{{background:linear-gradient(165deg,#162132,#0a101a);border:1px solid rgba(125,165,215,.14);
  border-radius:20px;padding:18px;margin-bottom:16px}}
img{{display:block;margin:0 auto;border-radius:14px}}
table{{width:100%;border-collapse:collapse;font-size:14px}}
td{{padding:9px 4px;border-bottom:1px solid rgba(125,165,215,.1)}}
td:last-child{{color:#7cc4ff;text-align:right}}
code{{word-break:break-all;font-size:12px;color:#7cc4ff}}
.step{{margin:10px 0;color:#c9d8ea;font-size:14.5px}}
.dl{{display:flex;flex-wrap:wrap;gap:8px;margin-top:10px}}
.btn{{display:inline-block;background:#0d1826;border:1px solid rgba(125,165,215,.25);
  border-radius:12px;padding:10px 14px;color:#eaf1f8;text-decoration:none;font-size:14px;line-height:1.2}}
.btn .p{{display:block;color:#8ea3ba;font-size:11px;margin-top:2px}}
.btn:active{{background:#16263c}}
</style></head><body>
<h1>⚡ DAG VPN</h1>
<div class="s">Ваша подписка — подключите в один клик или отсканируйте QR</div>
<div class="card">
<b>🔌 Подключить в один клик</b>
<div class="step">Нажмите на ваше приложение — подписка импортируется автоматически:</div>
<div class="dl">{dl_html}</div>
</div>
<div class="card"><img src="{qr}" alt="QR"></div>
<div class="card">
<b>Серверы в подписке</b>
<table>{''.join(rows)}</table>
</div>
<div class="card">
<b>Как подключить</b>
<div class="step">1. Поставьте приложение: iPhone — INCY (US App Store) или OneXray; Android/Windows — Happ (happ.info).</div>
<div class="step">2. В приложении: «Добавить подписку» → отсканируйте QR или вставьте ссылку.</div>
<div class="step">3. Выберите сервер «Основной». По мобильной сети не работает — включите «HY2-443» или «HY2-obfs».</div>
</div>
<div class="card">Ссылка:<br><code>{sub_url}</code></div>
</body></html>"""


async def api_sub(request):
    """Наша подписка: vless-серверы Marzban + резервные HY2 одной строкой."""
    token = request.match_info.get("token", "")
    uid = check_sub_token(token)
    if not uid:
        return web.json_response({"ok": False}, status=404)
    ua = (request.headers.get("User-Agent") or "").lower()
    print("sub fetch:", uid, "| UA:", (request.headers.get("User-Agent") or "")[:120], flush=True)
    # Сначала проверяем лимит (иначе сам запрос засчитается как новое устройство)
    allow, d_used, d_limit = sub_gate(f"u{uid}", request)
    if not allow:
        print("sub refused (device limit):", uid, d_used, "/", d_limit, flush=True)
        asyncio.create_task(notify_device_refused(request.app["bot"], f"u{uid}", d_used, d_limit))
        return device_limit_response(d_used, d_limit)
    note_device_ua(f"u{uid}", request)
    note_hwid(f"u{uid}", request)
    # INCY/INCY Connect: отдаём только VLESS и без routing-профиля —
    # их ядро отклоняло подписку с hysteria2-ссылками («ядро не приняло параметры конфигурации»).
    # Вернуть HY2/routing можно будет, когда выясним, какой именно элемент ломает импорт.
    xray_only = "incy" in ua
    body = build_sub(uid, with_hy2=not xray_only)
    if not body:
        return web.json_response({"ok": False}, status=404)
    headers = {
        "Content-Type": "text/plain; charset=utf-8",
        "Profile-Title": "base64:" + base64.b64encode("DAG VPN".encode()).decode(),
        "Cache-Control": "no-store",
    }
    if ROUTING_UAS and not xray_only:
        profile = _load_routing_profile()
        if profile and any(k in ua for k in ROUTING_UAS):
            headers["routing"] = profile
    # Браузер → HTML-страница с QR; приложения/скрипты → base64
    if ("mozilla" in ua or "applewebkit" in ua) and not any(k in ua for k in VPN_UA_KEYWORDS):
        try:
            content = base64.b64decode(body).decode()
        except Exception:
            content = ""
        return web.Response(text=_sub_html(uid, sub_url(uid), content),
                            content_type="text/html", charset="utf-8",
                            headers={"Cache-Control": "no-store"})
    return web.Response(text=body, headers=headers)


def free_trial_used(tg_id) -> bool:
    row = DB.execute("SELECT free_trial_at FROM users WHERE tg_id=?", (tg_id,)).fetchone()
    return bool(row and row[0])


def mark_free_trial(tg_id):
    DB.execute("UPDATE users SET free_trial_at=? WHERE tg_id=?", (int(time.time()), tg_id))
    DB.commit()


def add_ref_click(referrer_tg_id):
    DB.execute(
        "INSERT INTO ref_clicks (referrer_tg_id, created_at) VALUES (?,?)",
        (referrer_tg_id, int(time.time())),
    )
    DB.commit()


def ref_stats(tg_id):
    clicks = DB.execute(
        "SELECT COUNT(*) FROM ref_clicks WHERE referrer_tg_id=?", (tg_id,)
    ).fetchone()[0]
    paid = DB.execute(
        "SELECT COUNT(*) FROM referrals WHERE referrer_tg_id=? AND status='paid'", (tg_id,)
    ).fetchone()[0]
    return int(clicks), int(paid)


def ensure_user(tg_id) -> bool:
    """Регистрирует пользователя при первом входе. True — если он новый."""
    cur = DB.execute("SELECT 1 FROM users WHERE tg_id=?", (tg_id,))
    if cur.fetchone():
        return False
    DB.execute(
        "INSERT INTO users (tg_id, created_at, bonus_used, referral_balance) VALUES (?,?,0,0)",
        (tg_id, int(time.time())),
    )
    DB.commit()
    return True


def has_bonus(tg_id) -> bool:
    cur = DB.execute("SELECT bonus_used FROM users WHERE tg_id=?", (tg_id,))
    row = cur.fetchone()
    return bool(row and not row[0])


def mark_bonus_used(tg_id):
    DB.execute("UPDATE users SET bonus_used=1 WHERE tg_id=?", (tg_id,))
    DB.commit()


# Бонус за приглашённого друга: начисляется после его первой оплаты.
REFERRAL_BONUS_RUB = 50
REFERRAL_BONUS_DAYS = 5
# Защита от накрутки: награда пригласившему — только если друг реально заплатил
# за нормальный тариф (не за «день» 5 ₽ и не за пробный), иначе это арбитраж.
REFERRAL_MIN_RUB = 90


def get_ref_balance(tg_id) -> int:
    row = DB.execute(
        "SELECT COALESCE(referral_balance,0) FROM users WHERE tg_id=?", (tg_id,)
    ).fetchone()
    return int(row[0]) if row else 0


def add_ref_balance(tg_id, rub: int):
    DB.execute(
        "UPDATE users SET referral_balance=COALESCE(referral_balance,0)+? WHERE tg_id=?",
        (int(rub), tg_id),
    )
    DB.commit()


def spend_ref_balance(tg_id, rub: int):
    if rub <= 0:
        return
    DB.execute(
        "UPDATE users SET referral_balance=MAX(COALESCE(referral_balance,0)-?,0) WHERE tg_id=?",
        (int(rub), tg_id),
    )
    DB.commit()


# Внутренний баланс (рубли): пополняется криптой через подтверждение админа,
# списывается при оплате тарифа кнопкой «Оплатить с баланса».
def get_balance(tg_id) -> int:
    row = DB.execute(
        "SELECT COALESCE(balance,0) FROM users WHERE tg_id=?", (tg_id,)
    ).fetchone()
    return int(row[0]) if row else 0


def add_balance(tg_id, rub: int):
    DB.execute(
        "UPDATE users SET balance=COALESCE(balance,0)+? WHERE tg_id=?",
        (int(rub), tg_id),
    )
    DB.commit()


def spend_balance(tg_id, rub: int):
    if rub <= 0:
        return
    DB.execute(
        "UPDATE users SET balance=MAX(COALESCE(balance,0)-?,0) WHERE tg_id=?",
        (int(rub), tg_id),
    )
    DB.commit()


def calc_discount(tariff_key, tg_id):
    """(0, за_друзей, всего) в рублях для конкретного тарифа.

    Приветственного бонуса больше нет — остаётся только баланс за друзей.
    """
    rub = TARIFFS[tariff_key].get("rub", 0)
    if not rub:
        return 0, 0, 0
    ref = min(get_ref_balance(tg_id), max(0, rub - 1))
    return 0, ref, ref


def price_with_bonus(tariff_key, tg_id, method):
    """(цена, размер скидки, цена без скидки) с учётом бонусов.

    Скидка — только баланс за приглашённых друзей (приветственного бонуса нет).
    Для звёзд и крипты скидка пересчитывается пропорционально рублёвой цене.
    """
    t = TARIFFS[tariff_key]
    rub = t.get("rub", 0)
    stars = t.get("stars", 0)
    _w, _r, disc = calc_discount(tariff_key, tg_id)
    if method == "rub":
        return max(1, rub - disc) if disc else rub, disc, rub
    if method == "stars":
        if disc:
            price = max(1, round(stars * max(1, rub - disc) / rub))
            return price, disc, stars
        return stars, 0, stars
    table = USDT_PRICES if method == "usdt" else TON_PRICES
    base = table.get(tariff_key)
    if base is None:  # нет явной цены в env — считаем по курсу ~90 ₽/USDT и ~430 ₽/TON
        base = round(rub / 90, 2) if method == "usdt" else round(rub / 430, 3)
    if disc:
        return round(base * max(1, rub - disc) / rub, 2 if base > 1 else 3), disc, base
    return base, 0, base


def set_payment_status(pid, status, marzban_user=""):
    DB.execute(
        "UPDATE payments SET status=?, marzban_user=? WHERE id=?",
        (status, marzban_user, pid),
    )
    DB.commit()


# ----------------------------- Рефералка («+1 месяц обоим») -----------------------------

def add_referral(referrer_tg_id, referee_tg_id):
    """Привязка «кто кого пригласил».

    Защита от накрутки: один и тот же друг привязывается максимум один раз
    и только к одному человеку; себя пригласить нельзя.
    """
    DB.execute(
        """CREATE TABLE IF NOT EXISTS referrals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            referrer_tg_id INTEGER, referee_tg_id INTEGER,
            status TEXT DEFAULT 'pending', referee_bonus INTEGER DEFAULT 0, created_at INTEGER
        )"""
    )
    if not referrer_tg_id or not referee_tg_id or referrer_tg_id == referee_tg_id:
        return False
    if DB.execute("SELECT 1 FROM referrals WHERE referee_tg_id=?",
                  (referee_tg_id,)).fetchone():
        return False  # этот друг уже привязан (к этому или другому пригласившему)
    try:
        DB.execute(
            "INSERT INTO referrals (referrer_tg_id, referee_tg_id, created_at) VALUES (?,?,?)",
            (referrer_tg_id, referee_tg_id, int(time.time())),
        )
        DB.commit()
        return True
    except Exception:
        return False


def grant_referee_bonus(referee_tg_id):
    """Другу +5 дней за первую активацию по реферальной ссылке (разово, даже за пробный)."""
    row = DB.execute(
        "SELECT id FROM referrals WHERE referee_tg_id=? AND status='pending' "
        "ORDER BY id DESC LIMIT 1",
        (referee_tg_id,),
    ).fetchone()
    if not row:
        return False
    rid = row[0]
    if DB.execute("SELECT referee_bonus FROM referrals WHERE id=?", (rid,)).fetchone()[0]:
        return False
    try:
        u = mb_get_user(f"u{referee_tg_id}")
        if u and u.get("expire"):
            httpx.put(
                f"{MARZBAN_URL}/api/user/u{referee_tg_id}",
                json={"expire": max(int(u["expire"]), int(time.time())) + REFERRAL_BONUS_DAYS * 86400,
                      "status": "active"},
                headers=HEADERS,
                timeout=20,
            )
    except Exception:
        pass
    DB.execute("UPDATE referrals SET referee_bonus=1 WHERE id=?", (rid,))
    DB.commit()
    return True


def get_pending_referrer(referee_tg_id):
    row = DB.execute(
        "SELECT referrer_tg_id FROM referrals "
        "WHERE referee_tg_id=? AND status='pending' ORDER BY id DESC LIMIT 1",
        (referee_tg_id,),
    ).fetchone()
    return row[0] if row else None


def mark_referral_done(referee_tg_id):
    """Переводит привязку в 'paid'. Возвращает True только если реально был переход
    из 'pending' → 'paid' (чтобы награда не начислялась повторно)."""
    cur = DB.execute(
        "UPDATE referrals SET status='paid' WHERE referee_tg_id=? AND status='pending'",
        (referee_tg_id,),
    )
    DB.commit()
    return (cur.rowcount or 0) > 0


async def reward_referrer(referrer_tg_id, bot=None):
    """Рефереру +5 дней к подписке после первой оплаты приглашённого.
    Если своей подписки нет — +50 ₽ на баланс."""
    try:
        ensure_user(referrer_tg_id)
        u = None
        try:
            u = mb_get_user(f"u{referrer_tg_id}")
        except Exception:
            u = None
        if u and u.get("expire"):
            new_expire = max(int(u["expire"]), int(time.time())) + REFERRAL_BONUS_DAYS * 86400
            httpx.put(
                f"{MARZBAN_URL}/api/user/u{referrer_tg_id}",
                json={"expire": new_expire, "status": "active"},
                headers=HEADERS,
                timeout=20,
            )
            if bot:
                try:
                    await bot.send_message(
                        referrer_tg_id,
                        f"🎁 Ваш друг оплатил подписку — начислили "
                        f"+{REFERRAL_BONUS_DAYS} дней к вашей подписке!",
                    )
                except Exception:
                    pass
        else:
            add_ref_balance(referrer_tg_id, REFERRAL_BONUS_RUB)
            if bot:
                try:
                    await bot.send_message(
                        referrer_tg_id,
                        f"🎁 Ваш друг оплатил подписку — начислили "
                        f"{REFERRAL_BONUS_RUB} ₽ на баланс!",
                    )
                except Exception:
                    pass
        return True
    except Exception:
        return False


# ----------------------------- Marzban API -----------------------------

HEADERS = {"Authorization": f"Bearer {MARZBAN_TOKEN}"}

MARZBAN_USER = os.environ.get("MARZBAN_USER", "admin")
MARZBAN_PASS = os.environ.get("MARZBAN_PASS", "")


def refresh_marzban_token():
    """Токен панели живёт 24 часа — перевыпускаем по логину/паролю.
    HEADERS меняем на месте, поэтому все вызовы подхватывают новый токен."""
    if not MARZBAN_PASS:
        return False
    try:
        r = httpx.post(
            f"{MARZBAN_URL}/api/admin/token",
            data={"username": MARZBAN_USER, "password": MARZBAN_PASS},
            timeout=20,
        )
        if r.status_code == 200:
            HEADERS["Authorization"] = "Bearer " + r.json()["access_token"]
            return True
    except Exception:
        pass
    return False


async def token_refresher():
    """Обновляет токен сразу при старте и далее каждые 6 часов."""
    while True:
        ok = refresh_marzban_token()
        print("marzban token refresh:", "ok" if ok else "failed", flush=True)
        await asyncio.sleep(6 * 3600)


# Токен сторожа: только из окружения. Пустой = приём уведомлений выключен
# (иначе пустой токен совпал бы с отсутствующим заголовком и открыл эндпоинт).
WATCHDOG_TOKEN = os.environ.get("WATCHDOG_TOKEN", "")


CHECK_INTERVAL = 15 * 60       # сек между проверками
ALERT_AFTER_FAILURES = 2       # сколько проверок подряд сервер должен быть недоступен, прежде чем слать алерт
                               # (2 × 15 мин = 30 мин) — короткие отключения игнорируются


async def health_monitor(bot):
    """Каждые 15 минут проверяет доступность всех входов.
    Алёрт — только если сервер недоступен несколько проверок подряд (защита от
    кратковременных отключений). «Снова доступен» — только если до этого был алёрт."""
    st = {}  # sid -> {"fail": int, "alerted": bool}
    while True:
        for sid, name, host, port, city in SERVER_NODES:
            ok, ms = await _tcp_ping(host, port, timeout=6)
            s = st.setdefault(sid, {"fail": 0, "alerted": False})
            if ok:
                if s["alerted"]:
                    text = f"✅ Сервер «{name}» ({city}, {host}:{port}) снова доступен"
                    if ms is not None:
                        text += f" · {ms} мс"
                    try:
                        await bot.send_message(ADMIN_ID, text)
                    except Exception:
                        pass
                s["fail"] = 0
                s["alerted"] = False
            else:
                s["fail"] += 1
                if s["fail"] >= ALERT_AFTER_FAILURES and not s["alerted"]:
                    s["alerted"] = True
                    mins = s["fail"] * (CHECK_INTERVAL // 60)
                    text = f"⚠️ Сервер «{name}» ({city}, {host}:{port}) НЕДОСТУПЕН уже ~{mins} мин"
                    try:
                        await bot.send_message(ADMIN_ID, text)
                    except Exception:
                        pass
        await asyncio.sleep(CHECK_INTERVAL)


def mb_create_user(username, days, limit_gb=None):
    """Создать пользователя; если есть — продлить. Вернуть ссылку-подписку.
    limit_gb — лимит трафика на период (None = DATA_LIMIT_GB из env)."""
    now = int(time.time())
    expire = now + days * 86400
    limit_bytes = (limit_gb if limit_gb else DATA_LIMIT_GB) * 1024**3
    payload = {
        "username": username,
        "proxies": {"vless": {}},
        "inbounds": {"vless": INBOUND_TAGS},
        "expire": expire,
        "data_limit": limit_bytes,
        "data_limit_reset_strategy": "month",
        "status": "active",
    }
    r = httpx.post(f"{MARZBAN_URL}/api/user", json=payload, headers=HEADERS, timeout=20)
    if r.status_code == 409:  # уже существует — продлеваем
        old = httpx.get(f"{MARZBAN_URL}/api/user/{username}", headers=HEADERS, timeout=20)
        old = old.json()
        new_expire = max(int(old.get("expire") or 0), now) + days * 86400
        new_limit = max(int(old.get("data_limit") or 0), limit_bytes)  # не занижаем лимит
        upd = httpx.put(
            f"{MARZBAN_URL}/api/user/{username}",
            json={"expire": new_expire, "status": "active", "data_limit": new_limit},
            headers=HEADERS,
            timeout=20,
        )
        if upd.status_code not in (200, 201):
            raise RuntimeError(f"Marzban extend failed: {upd.status_code} {upd.text[:200]}")
        # Сброс трафика: продление = новый лимит сразу (API: /user/{username}/reset)
        try:
            httpx.post(
                f"{MARZBAN_URL}/api/user/{username}/reset",
                headers=HEADERS,
                timeout=20,
            ).raise_for_status()
        except httpx.HTTPError:
            pass  # сброс не критичен — при strategy "month" трафик сбросится сам в начале месяца
        return upd.json().get("subscription_url", "")
    if r.status_code == 400:
        raise RuntimeError(
            f"Marzban: протокол/инбаунд не найден ({r.text[:200]}). "
            f"Проверьте INBOUND_TAG={INBOUND_TAG!r} в панели (настройки ядра)."
        )
    if r.status_code not in (200, 201):
        raise RuntimeError(f"Marzban create failed: {r.status_code} {r.text[:200]}")
    return r.json().get("subscription_url", "")


def mb_get_user(username):
    r = httpx.get(f"{MARZBAN_URL}/api/user/{username}", headers=HEADERS, timeout=20)
    return r.json() if r.status_code == 200 else None


# ----------------------------- Клавиатуры -----------------------------

def nav_row():
    """Нижняя навигация: Главная · Тарифы · Приложение · Профиль."""
    return [
        InlineKeyboardButton(text="🏠 Главная", callback_data="menu"),
        InlineKeyboardButton(text="💰 Тарифы", callback_data="tariffs"),
        InlineKeyboardButton(text="📲 Приложение", callback_data="apps"),
        InlineKeyboardButton(text="👤 Профиль", callback_data="profile"),
    ]


def trial_available(tg_id) -> bool:
    """Показывать ли «14 дней бесплатно»: акция идёт и аккаунт её ещё не использовал."""
    try:
        return time.time() <= FREE_TRIAL_UNTIL and not free_trial_used(tg_id)
    except Exception:
        return False


def main_kb(uid=None):
    rows = [
        [InlineKeyboardButton(text="🚀 Открыть VPN", web_app=WebAppInfo(url="https://45.15.152.206/app/?v=3"), style="primary")],
    ]
    if uid and trial_available(uid):
        rows.append([InlineKeyboardButton(text="🎁 14 дней бесплатно", callback_data="freetrial", style="success")])
    rows.append(nav_row())
    return InlineKeyboardMarkup(inline_keyboard=rows)


def reply_kb():
    """Постоянная клавиатура внизу (как в приложении)."""
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="👤 Личный кабинет"), KeyboardButton(text="🎁 14 дней бесплатно")],
            [KeyboardButton(text="💰 Купить VPN"), KeyboardButton(text="🔑 Мои ключи")],
            [KeyboardButton(text="📲 Установить приложения"), KeyboardButton(text="📱 Мои устройства")],
            [KeyboardButton(text="👥 Пригласить друга"), KeyboardButton(text="🆘 Помощь")],
        ],
        resize_keyboard=True,
        is_persistent=True,
    )


def profile_kb():
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="🔑 Мои ключи", callback_data="mykeys"),
                InlineKeyboardButton(text="👛 Баланс", callback_data="balance"),
            ],
            [
                InlineKeyboardButton(text="🖥 Мои устройства", callback_data="devices"),
                InlineKeyboardButton(text="🎁 Пригласить друга", callback_data="invite"),
            ],
            [
                InlineKeyboardButton(text="🆘 Поддержка", callback_data="support"),
                InlineKeyboardButton(text="❓ FAQ", callback_data="faq"),
            ],
            [
                InlineKeyboardButton(text="📣 Наш канал", url="https://t.me/dagvpn"),
                InlineKeyboardButton(text="ℹ️ Информация", callback_data="info"),
            ],
            [
                InlineKeyboardButton(text="🔐 Резервный вход", callback_data="backup", style="danger"),
            ],
            nav_row(),
        ]
    )


def sub_header(tg_id: int) -> str:
    """Шапка меню: статус подписки, дни и трафик (как у конкурентов, но лучше)."""
    head = ["<b>DAG VPN</b> — быстрый и стабильный доступ", ""]
    info = None
    try:
        info = mb_get_user(f"u{tg_id}")
    except Exception:
        info = None
    if not info:
        head.append("👤 Подписка: <b>нет</b> — оформите за минуту")
        head.append("")
        head.append("Выберите действие:")
        return "\n".join(head)
    status = info.get("status") or "unknown"
    expire = int(info.get("expire") or 0)
    days = max(0, (expire - int(time.time())) // 86400) if expire else 0
    used = int(info.get("used_traffic") or 0) / 1024**3
    limit = int(info.get("data_limit") or 0) / 1024**3
    if status == "active" and days > 0:
        head.append(f"👤 Подписка: ✅ активна · осталось <b>{days} дн.</b>")
    elif status == "limited":
        head.append("👤 Подписка: ⚠️ лимит трафика исчерпан — продлите")
    elif status == "expired" or (expire and days == 0):
        head.append("👤 Подписка: ⏳ истекла — продлите")
    else:
        head.append(f"👤 Подписка: {status}")
    if limit:
        head.append(f"📦 Трафик: {used:.1f} / {limit:.0f} ГБ")
    else:
        head.append(f"📦 Трафик: {used:.1f} ГБ")
    head.append("")
    head.append("Выберите действие:")
    return "\n".join(head)


BACK_BTN = InlineKeyboardMarkup(
    inline_keyboard=[[InlineKeyboardButton(text="← Назад", callback_data="menu")]]
)

APPS_KB = InlineKeyboardMarkup(inline_keyboard=[
    [InlineKeyboardButton(text="🌍 Как сменить регион на США", callback_data="region")],
    nav_row(),
])

CFG_FILE = None


def tariffs_kb(uid=None):
    rows = []
    for tier, cfg in TIERS.items():
        m1 = cfg["prices"]["1"]
        m12 = cfg["prices"]["12"]
        save = round((1 - m12 / (m1 * 12)) * 100)
        rows.append([
            InlineKeyboardButton(
                text=f"{cfg['name']} · {m1} ₽/мес · {cfg['gb']} ГБ · до {cfg['devices']} устр."
                     + (f" · −{save}% за год" if save > 0 else ""),
                callback_data=f"tier:{tier}",
            )
        ])
    if uid and trial_available(uid):
        rows.append([
            InlineKeyboardButton(text="🎁 14 дней бесплатно", callback_data="freetrial", style="success")
        ])
    rows.append([
        InlineKeyboardButton(text="⚡ Пробный · 7 дней — 49 ₽", callback_data="tariff:trial")
    ])
    rows.append([
        InlineKeyboardButton(text="🕐 Оплата по дням — от 5 ₽", callback_data="tariff:day")
    ])
    rows.append([InlineKeyboardButton(text="← Назад", callback_data="menu")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def tier_kb(tier, uid=None):
    cfg = TIERS[tier]
    base = cfg["prices"]["1"]
    rows = []
    for pz, (pname, days) in PERIODS.items():
        rub = cfg["prices"][pz]
        per_month = round(rub / (days / 30))
        months = max(1, round(days / 30))
        save = round((1 - rub / (base * months)) * 100)
        tail = f" · −{save}%" if save > 0 else ""
        rows.append([
            InlineKeyboardButton(
                text=f"{pname} — {rub} ₽ ({per_month} ₽/мес{tail})",
                callback_data=f"tariff:{tier}_{pz}",
            )
        ])
    if uid and trial_available(uid):
        rows.append([InlineKeyboardButton(text="🎁 14 дней бесплатно", callback_data="freetrial", style="success")])
    rows.append([InlineKeyboardButton(text="← К тарифам", callback_data="tariffs")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def pay_kb(tariff):
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="👛 Оплатить с баланса", callback_data=f"pay:balance:{tariff}")],
            [InlineKeyboardButton(text="⭐ Оплатить звёздами", callback_data=f"pay:stars:{tariff}")],
            [InlineKeyboardButton(text="💳 Карта / СБП", callback_data=f"pay:card:{tariff}")],
            [InlineKeyboardButton(text="💵 USDT (TRC20)", callback_data=f"pay:usdt:{tariff}")],
            [InlineKeyboardButton(text="💎 TON", callback_data=f"pay:ton:{tariff}")],
            [InlineKeyboardButton(text="← Назад", callback_data="tariffs")],
        ]
    )


# ----------------------------- FSM -----------------------------

class Txid(StatesGroup):
    waiting = State()

# ----------------------------- Обработчики -----------------------------

router = Router()
dp = Dispatcher(storage=MemoryStorage())


@router.message(CommandStart())
async def start(msg: Message, command: CommandObject):
    args = (command.args or "").strip()
    if args and not args.startswith("ref"):
        track_event(msg.from_user.id, "start_param", args)
    is_new = ensure_user(msg.from_user.id)
    if args.startswith("ref"):
        try:
            referrer = int(args[3:])
        except ValueError:
            referrer = None
        # Защита от накрутки: привязываем только НОВОГО пользователя,
        # только один раз и не самого себя.
        if referrer and referrer != msg.from_user.id and is_new:
            if add_referral(referrer, msg.from_user.id):  # награда — после первой оплаты
                add_ref_click(referrer)
    if not await channel_joined(msg.bot, msg.from_user.id):
        await msg.answer(
            "📣 <b>Пожалуйста, подпишитесь на канал, чтобы продолжить:</b>\n"
            "Там новости сервиса, резервные входы и статусы.",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="📣 Наш канал", url=f"https://t.me/{CHANNEL.lstrip('@')}")],
                [InlineKeyboardButton(text="✅ Проверить подписку", callback_data="checkchannel")],
            ]),
        )
        return
    name = (msg.from_user.first_name or "друг").strip()
    await msg.answer(welcome_text(msg.from_user.id, name), parse_mode="HTML", reply_markup=main_kb(msg.from_user.id))
    await msg.answer("Меню всегда под рукой 👇", reply_markup=reply_kb())
    # Deep-link из сайта/мини-аппа:
    # start=plus|pro|ultima|family → выбор периода; start=<plan_key> (plus_1 и т.п.) → сразу оплата
    if args.endswith("_stars") and args[:-6] in TARIFFS:
        # start=ultima_1_stars → сразу счёт звёздами (из мини-аппа)
        key = args[:-6]
        t = TARIFFS[key]
        price, bonus, base = price_with_bonus(key, msg.from_user.id, "stars")
        await msg.answer_invoice(
            title="Доступ к серверам",
            description=t["title"] + (f" · бонус −{bonus} ₽" if bonus else ""),
            payload=f"tariff:{key}",
            currency="XTR",
            prices=[LabeledPrice(label=t["title"], amount=int(price))],
            provider_token="",  # звёзды — пустой токен
        )
    elif args in TIERS:
        await msg.answer(
            f"<b>{TIERS[args]['name']}</b> — выберите период:",
            parse_mode="HTML",
            reply_markup=tier_kb(args, msg.from_user.id),
        )
    elif args in TARIFFS:
        await msg.answer(
            f"Тариф «{TARIFFS[args]['title']}» — способ оплаты:",
            parse_mode="HTML",
            reply_markup=pay_kb(args),
        )
    elif args == "topup":
        bal = get_balance(msg.from_user.id)
        await msg.answer(
            f"👛 <b>Баланс: {bal} ₽</b>\n\nПополнение — криптой (USDT/TON):",
            parse_mode="HTML",
            reply_markup=topup_kb(),
        )


@router.callback_query(F.data == "checkchannel")
async def checkchannel(cb: CallbackQuery):
    if not await channel_joined(cb.bot, cb.from_user.id):
        await cb.answer("Ещё не подписались на канал", show_alert=True)
        return
    is_new = ensure_user(cb.from_user.id)
    name = (cb.from_user.first_name or "друг").strip()
    await cb.message.answer(welcome_text(cb.from_user.id, name), parse_mode="HTML", reply_markup=main_kb(cb.from_user.id))
    try:
        await cb.message.delete()
    except Exception:
        pass
    await cb.answer()


FREE_TRIAL_DAYS = 14
FREE_TRIAL_GB = 200
# Акция «14 дней бесплатно» — до 19.12.2026 23:59 MSK
FREE_TRIAL_UNTIL = 1797713940
FREE_TRIAL_OFFER = "до 19 декабря"


async def give_free_trial(tg_id):
    """Сутки бесплатно — один раз на аккаунт. Возвращает (ok, ссылка_или_причина)."""
    ensure_user(tg_id)
    if time.time() > FREE_TRIAL_UNTIL:
        return False, "Акция «14 дней бесплатно» закончилась — выберите тариф.", 0
    if free_trial_used(tg_id):
        return False, "Пробный период уже использован — выберите тариф.", 0
    info = None
    try:
        info = mb_get_user(f"u{tg_id}")
    except Exception:
        info = None
    if info and info.get("status") == "active" and int(info.get("expire") or 0) > time.time():
        return False, "У вас уже есть активная подписка.", 0
    try:
        mb_create_user(f"u{tg_id}", FREE_TRIAL_DAYS, FREE_TRIAL_GB)
        sub_url = sub_url(tg_id)
    except Exception as e:
        print("free trial error:", repr(e), flush=True)
        return False, "Не удалось выдать пробный доступ — напишите в поддержку.", 0
    mark_free_trial(tg_id)
    ref_bonus = grant_referee_bonus(tg_id)
    pid = add_payment(tg_id, "-", "trial24", "free", "0 RUB")
    set_payment_status(pid, "paid")
    return True, sub_url, ref_bonus


async def send_free_trial(chat_target):
    """chat_target: Message или CallbackQuery — отвечаем в тот же чат."""
    user = chat_target.from_user
    ok, res, ref_bonus = await give_free_trial(user.id)
    msg = chat_target.message if isinstance(chat_target, CallbackQuery) else chat_target
    if not ok:
        await msg.answer(f"⚠️ {res}")
        return
    await msg.answer(
        "🎁 <b>14 дней бесплатно активированы</b>\n\n"
        f"🔗 Ссылка-подписка:\n<code>{res}</code>\n\n"
        "Вставьте её в приложение: «+» → «Добавить подписку» → подключиться.\n"
        f"Пробный доступ: {FREE_TRIAL_DAYS} дней, {FREE_TRIAL_GB} ГБ.\n"
        f"Акция действует {FREE_TRIAL_OFFER}."
        + (f"\n\n🎉 Вам начислены +{REFERRAL_BONUS_DAYS} дней за приглашение — уже добавлены." if ref_bonus else ""),
        parse_mode="HTML",
    )


@router.callback_query(F.data == "freetrial")
async def freetrial(cb: CallbackQuery):
    await send_free_trial(cb)
    await cb.answer()


def keys_payload(tg_id):
    """Текст и клавиатура экрана «Мои ключи»."""
    u = mb_get_user(f"u{tg_id}")
    if not u:
        rows = []
        if trial_available(tg_id):
            rows.append([InlineKeyboardButton(text="🎁 14 дней бесплатно", callback_data="freetrial", style="success")])
        rows.append([InlineKeyboardButton(text="💰 Тарифы", callback_data="tariffs")])
        kb = InlineKeyboardMarkup(inline_keyboard=rows)
        hint = ("Возьмите 14 дней бесплатно или выберите тариф." if trial_available(tg_id)
                else "Выберите тариф, чтобы подключиться.")
        return (
            "🔑 <b>Мои ключи</b>\n\nАктивной подписки пока нет.\n" + hint,
            kb,
        )
    sub = sub_url(tg_id)
    days_left = int(max(0, (u.get("expire") or 0) - time.time()) // 86400)
    used_gb = round((u.get("used_traffic") or 0) / (1024 ** 3), 2)
    limit_gb = round((u.get("data_limit") or 0) / (1024 ** 3), 1) if u.get("data_limit") else "∞"
    text = (
        "🔑 <b>Ваши ключи</b>\n\n"
        f"Ссылка-подписка (внутри все серверы: Основной · Резервный · Белый список · Финляндия · HY2):\n"
        f"<code>{sub}</code>\n\n"
        f"📊 Дней осталось: <b>{days_left}</b> · Трафик: <b>{used_gb} / {limit_gb} ГБ</b>\n\n"
        "Нажмите кнопку своего приложения ниже — подписка импортируется в один клик.\n"
        "Или вручную: «+» → «Добавить подписку» → вставьте ссылку.\n"
        "Если по мобильной сети не работает — выберите в списке сервер «HY2-443»."
    )
    dl = deeplinks(sub)
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"🔌 {name}", url=url) for name, _, url in dl[:3]],
        [InlineKeyboardButton(text=f"🔌 {name}", url=url) for name, _, url in dl[3:]],
        [InlineKeyboardButton(text="← Назад", callback_data="menu")],
    ])
    return text, kb


def invite_payload(tg_id, uname):
    clicks, paid = ref_stats(tg_id)
    if uname:
        link = f"https://t.me/{uname}?start=ref{tg_id}"
    else:
        link = "попросите друга открыть бота и написать «Меня пригласил @ваш_ник»"
    text = (
        "👥 <b>Пригласить друга</b>\n\n"
        f"Друг получает <b>+{REFERRAL_BONUS_DAYS} дней</b> сразу после первой активации по вашей ссылке. "
        f"Вы получите <b>+{REFERRAL_BONUS_DAYS} дней</b> только после того, как друг пополнит баланс "
        f"(оплатит подписку).\n\n"
        f"Ваша ссылка:\n<code>{link}</code>\n\n"
        f"📊 Статистика: перешли по ссылке — <b>{clicks}</b>, оплатили — <b>{paid}</b>"
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📤 Поделиться ссылкой", url=f"https://t.me/share/url?url={link}")],
        [InlineKeyboardButton(text="← Назад", callback_data="menu")],
    ])
    return text, kb


def welcome_text(tg_id, name="друг"):
    """Приветствие по /start — как у конкурентов: польза, оффер, призыв."""
    lines = [f"Привет, <b>{name}</b>! 🚀", ""]
    lines.append("DAG VPN — быстрый доступ к YouTube, Telegram, Instagram и любым сайтам. "
                 "Серверы в Финляндии, Швеции и Франкфурте, канал до 1 Гбит/с, без логов.")
    lines.append("")
    info = None
    try:
        info = mb_get_user(f"u{tg_id}")
    except Exception:
        info = None
    active = bool(info and info.get("status") == "active"
                  and int(info.get("expire") or 0) > time.time())
    if active:
        days = int((int(info["expire"]) - time.time()) // 86400)
        used = int(info.get("used_traffic") or 0) / 1024**3
        limit = int(info.get("data_limit") or 0) / 1024**3
        lines.append(f"👤 Подписка активна: осталось <b>{days} дн.</b>, трафик "
                     f"<b>{used:.1f} / {limit:.0f} ГБ</b>")
        lines.append("")
        lines.append("Подключение: «🔑 Мои ключи» → скопируйте ссылку → вставьте в приложение "
                     "(INCY, OneXray или Happ).")
    else:
        if trial_available(tg_id):
            lines.append(f"🎁 <b>Первые 14 дней — бесплатно</b> ({FREE_TRIAL_OFFER}):")
            lines.append("— 200 ГБ трафика на две недели;")
            lines.append("— полный доступ ко всем трём серверам;")
            lines.append("— без ограничения скорости.")
            lines.append("")
            lines.append("Нажмите «🎁 14 дней бесплатно» внизу — и подключитесь за минуту.")
        else:
            lines.append("🎁 Пробный период уже использован — выберите тариф, чтобы продолжить.")
            lines.append("Оплата по дням — от 5 ₽, без обязательств.")
    lines.append("")
    lines.append("🛟 Поддержка — кнопка «Помощь» в меню, отвечаем 1–2 часа.")
    return "\n".join(lines)


# ---------- Постоянная клавиатура (текстовые кнопки) ----------

@router.message(F.text == "👤 Личный кабинет")
async def rk_cabinet(msg: Message):
    await msg.answer(sub_header(msg.from_user.id), parse_mode="HTML", reply_markup=main_kb(msg.from_user.id))


@router.message(F.text == "🎁 14 дней бесплатно")
async def rk_trial(msg: Message):
    await send_free_trial(msg)


@router.message(F.text == "💰 Купить VPN")
async def rk_buy(msg: Message):
    await msg.answer(
        "💰 <b>Тарифы</b>\n\nЧем длиннее план — тем дешевле месяц. Выберите уровень:",
        parse_mode="HTML",
        reply_markup=tariffs_kb(msg.from_user.id),
    )


@router.message(F.text == "🔑 Мои ключи")
async def rk_keys(msg: Message):
    text, kb = keys_payload(msg.from_user.id)
    await msg.answer(text, parse_mode="HTML", reply_markup=kb)


@router.message(F.text == "📲 Установить приложения")
async def rk_apps(msg: Message):
    await msg.answer(APPS_TEXT, parse_mode="HTML", reply_markup=APPS_KB)


@router.message(F.text == "📱 Мои устройства")
async def rk_devices(msg: Message):
    await msg.answer(DEVICES_TEXT, parse_mode="HTML", reply_markup=BACK_BTN)


@router.message(F.text == "👥 Пригласить друга")
async def rk_invite(msg: Message):
    try:
        me = await msg.bot.get_me()
        uname = me.username
    except Exception:
        uname = ""
    text, kb = invite_payload(msg.from_user.id, uname)
    await msg.answer(text, parse_mode="HTML", reply_markup=kb)


@router.message(F.text == "🆘 Помощь")
async def rk_help(msg: Message):
    await msg.answer(
        "🆘 <b>Помощь</b>\n\nНапишите вопрос следующим сообщением — передам в поддержку, "
        "ответим в течение 1–2 часов.\n\n"
        "Частые вопросы: «📲 Установить приложения», «🔑 Мои ключи», «💰 Купить VPN».",
        parse_mode="HTML",
    )


@router.callback_query(F.data == "invite")
async def invite(cb: CallbackQuery):
    try:
        me = await cb.bot.get_me()
        uname = me.username
    except Exception:
        uname = ""
    text, kb = invite_payload(cb.from_user.id, uname)
    await cb.message.edit_text(text, parse_mode="HTML", reply_markup=kb)
    await cb.answer()


APPS_TEXT = (
    "📲 <b>Установка приложения</b>\n\n"
    "🍏 <b>iPhone / iPad — INCY</b> (главное приложение):\n"
    "https://apps.apple.com/us/app/incy/id6756943388\n"
    "Он в US App Store — нужен зарубежный Apple ID (США/Турция).\n"
    "Запасные: OneXray — https://apps.apple.com/ru/app/onexray/id6745748773\n"
    "и Karing — https://apps.apple.com/ru/app/karing/id6472431552\n\n"
    "🤖 <b>Android</b> — Happ:\n"
    "APK с сайта: https://happ.info/\n"
    "или Google Play: https://play.google.com/store/apps/details?id=com.happproxy\n"
    "Запасные — v2rayTun / Hiddify / v2rayNG\n\n"
    "🪟 <b>Windows</b> — Happ:\n"
    "https://github.com/Happ-proxy/happ-desktop/releases/latest/download/setup-Happ.x64.exe\n\n"
    "🍎 <b>Mac</b> — INCY (US App Store) или OneXray (iOS-приложение на Apple Silicon).\n\n"
    "После установки: «+» → «Добавить подписку» → вставьте ссылку из «🔑 Мои ключи» → «Подключить»."
)

REGION_TEXT = (
    "🌍 <b>Как сменить регион App Store на США</b>\n\n"
    "INCY есть только в американском App Store — без US-аккаунта его не скачать. Два пути.\n\n"
    "<b>Способ 1 — новый US-аккаунт (проще и безопаснее)</b>\n"
    "1. Настройки → App Store → нажмите на свой Apple ID → «Выйти».\n"
    "2. Нажмите «Войти» → «Создать новый Apple ID».\n"
    "3. Страна: Соединённые Штаты. E-mail: любой свободный (gmail/mail.ru подойдёт).\n"
    "4. Способ оплаты: «Нет». Адрес — любой реальный в США, например:\n"
    "   1209 Orange St, Wilmington, Delaware 19801-1120\n"
    "   Телефон в формате США: 302 555 0142 (проверять его не будут).\n"
    "5. Подтвердите e-mail по ссылке из письма Apple.\n"
    "6. Откройте INCY и нажмите «Загрузить»:\n"
    "https://apps.apple.com/us/app/incy/id6756943388\n"
    "7. После установки вернитесь в свой российский Apple ID — INCY останется на телефоне.\n\n"
    "<b>Способ 2 — сменить регион текущего аккаунта</b>\n"
    "Настройки → ваше имя → «Медиаматериалы и покупки» → «Просмотреть аккаунт» → "
    "«Страна/регион» → «Изменить» → США.\n"
    "Не сработает, пока есть активные подписки (Apple Music, iCloud+), непотраченный баланс "
    "или незавершённые заказы — их нужно отменить или потратить.\n\n"
    "⚠️ После смены региона купленное в российском App Store может перестать скачиваться. "
    "Поэтому способ 1 надёжнее: основной аккаунт остаётся нетронутым."
)

DEVICES_TEXT = (
    "🖥 <b>Мои устройства</b>\n\n"
    "Подписка одна на аккаунт: на всех устройствах вставляется одна и та же ссылка. "
    "Одновременных подключений — по количеству устройств в вашем тарифе.\n\n"
    "Добавить новое устройство: установите приложение (кнопка «📲 Установить приложения»), "
    "затем вставьте ту же ссылку-подписку.\n\n"
    "Нужно больше одновременных устройств — напишите в поддержку."
)

BACKUP_TEXT = (
    "🔐 <b>Резервный вход</b>\n\n"
    "Если панель или адрес перестали открываться, используйте запасные варианты — "
    "ваш доступ продолжает работать, меняется только способ подключения.\n\n"
    "1️⃣ Мини-приложение: https://45.15.152.206/app/\n"
    "2️⃣ Панель/подписки: https://45.15.152.206:8444\n"
    "3️⃣ Прямой IP сервера: <code>45.15.152.206</code> (порт 8443, протокол VLESS/Reality — "
    "это то, что уже стоит в вашем профиле).\n"
    "4️⃣ Резервный профиль без DNS (упрощённый вариант):\n"
    "https://45.15.152.206/v2.json — добавьте как вторую подписку.\n\n"
    "Если что-то пойдёт не так — напишите в поддержку."
)


@router.callback_query(F.data == "menu")
async def back_to_menu(cb: CallbackQuery):
    try:
        await cb.message.edit_text(
            sub_header(cb.from_user.id), parse_mode="HTML", reply_markup=main_kb(cb.from_user.id)
        )
    except Exception:
        await cb.message.answer(
            sub_header(cb.from_user.id), parse_mode="HTML", reply_markup=main_kb(cb.from_user.id)
        )
    await cb.answer()


@router.callback_query(F.data == "profile")
async def show_profile(cb: CallbackQuery):
    await cb.message.edit_text(
        sub_header(cb.from_user.id), parse_mode="HTML", reply_markup=profile_kb()
    )
    await cb.answer()


@router.callback_query(F.data == "tariffs")
async def show_tariffs(cb: CallbackQuery):
    kb = InlineKeyboardMarkup(inline_keyboard=tariffs_kb(cb.from_user.id).inline_keyboard + [nav_row()])
    await cb.message.edit_text(
        "💰 <b>Тарифы</b>\n\n"
        "Выберите уровень — внутри 3 периода (1/3/12 месяцев). "
        "Трафик обнуляется каждый месяц.",
        parse_mode="HTML",
        reply_markup=kb,
    )
    await cb.answer()


# ----------------------------- Баланс -----------------------------

TOPUP_AMOUNTS = (100, 300, 500, 1000)


def topup_kb():
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text=f"➕ {n} ₽", callback_data=f"topup:{n}")
                for n in TOPUP_AMOUNTS[:2]
            ],
            [
                InlineKeyboardButton(text=f"➕ {n} ₽", callback_data=f"topup:{n}")
                for n in TOPUP_AMOUNTS[2:]
            ],
            [InlineKeyboardButton(text="← Назад", callback_data="menu")],
        ]
    )


@router.callback_query(F.data == "balance")
async def show_balance(cb: CallbackQuery):
    bal = get_balance(cb.from_user.id)
    ref = get_ref_balance(cb.from_user.id)
    text = [f"👛 <b>Баланс: {bal} ₽</b>"]
    if ref:
        text.append(f"🎁 Бонус за друзей: {ref} ₽ (применится при оплате)")
    text.append("")
    text.append("Пополнение — криптой (USDT/TON), зачисление 1–5 минут:")
    await cb.message.edit_text(
        "\n".join(text),
        parse_mode="HTML",
        reply_markup=topup_kb(),
    )
    await cb.answer()


@router.callback_query(F.data.startswith("topup:"))
async def topup_amount(cb: CallbackQuery):
    rub = int(cb.data.split(":", 1)[1])
    await cb.message.edit_text(
        f"Пополнение на <b>{rub} ₽</b> — выберите способ:",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="💵 USDT (TRC20)", callback_data=f"topup_m:usdt:{rub}")],
                [InlineKeyboardButton(text="💎 TON", callback_data=f"topup_m:ton:{rub}")],
                [InlineKeyboardButton(text="← Назад", callback_data="balance")],
            ]
        ),
    )
    await cb.answer()


@router.callback_query(F.data.startswith("topup_m:"))
async def topup_method(cb: CallbackQuery, state: FSMContext):
    _, method, rub = cb.data.split(":")
    rub = int(rub)
    if method == "usdt":
        addr, net, price = USDT_ADDRESS, "TRC20 (Tron)", round(rub / 90, 2)
    else:
        addr, net, price = TON_ADDRESS, "TON", round(rub / 430, 3)
    await state.update_data(kind="topup", rub=rub, method=method, price=price)
    await state.set_state(Txid.waiting)
    await cb.message.answer(
        f"💵 Пополнение <b>{rub} ₽</b> = <b>{price} {method.upper()}</b>\n"
        f"Сеть: {net}\n"
        f"Адрес:\n<code>{addr}</code>\n\n"
        f"После оплаты пришлите сюда <b>txid</b> — зачислим на баланс.",
        parse_mode="HTML",
    )
    await cb.answer()


@router.callback_query(F.data.startswith("tier:"))
async def show_tier(cb: CallbackQuery):
    tier = cb.data.split(":", 1)[1]
    cfg = TIERS[tier]
    await cb.message.edit_text(
        f"<b>{cfg['name']}</b>\n\n"
        f"📦 {cfg['gb']} ГБ в месяц\n"
        f"📱 до {cfg['devices']} устройств одновременно\n"
        f"🛡 Kill Switch и исключения — в настройках клиента\n\n"
        f"Выберите период:",
        parse_mode="HTML",
        reply_markup=tier_kb(tier, cb.from_user.id),
    )
    await cb.answer()


@router.callback_query(F.data.startswith("tariff:"))
async def choose_tariff(cb: CallbackQuery):
    key = cb.data.split(":", 1)[1]
    t = TARIFFS[key]
    rub, bonus, base = price_with_bonus(key, cb.from_user.id, "rub")
    price_line = f"Цена: <b>{rub} ₽</b>"
    if bonus:
        price_line += f" (было {base} ₽, скидка {bonus} ₽)"
    await cb.message.edit_text(
        f"Тариф «{t['title']}»\n"
        f"📦 {t['gb']} ГБ · 📱 до {t['devices']} устр.\n"
        f"{price_line}\n\n"
        f"Способ оплаты:",
        parse_mode="HTML",
        reply_markup=pay_kb(key),
    )
    await cb.answer()


@router.callback_query(F.data == "apps")
async def apps(cb: CallbackQuery):
    await cb.message.edit_text(APPS_TEXT, parse_mode="HTML", reply_markup=APPS_KB)
    await cb.answer()


@router.callback_query(F.data == "region")
async def region_help(cb: CallbackQuery):
    await cb.message.answer(REGION_TEXT, parse_mode="HTML", reply_markup=APPS_KB)
    await cb.answer()


@router.callback_query(F.data == "devices")
async def devices(cb: CallbackQuery):
    username = f"u{cb.from_user.id}"
    used = devices_used(username)
    limit = devices_limit_for(username)
    rows = devices_list(username)
    lines = []
    for d in rows[:6]:
        ua = (d.get("ua") or "").strip()
        kind = ua.split(" ")[0][:18] if ua else "—"
        lines.append(f"• <code>{d['ip']}</code> — {kind}")
    body = "\n".join(lines) if lines else "пока нет данных (обновляется каждые 5 минут)"
    text = (
        f"🖥 <b>Устройства</b>\n\n"
        f"Подключено: <b>{used} из {limit}</b>\n"
        f"{body}\n\n"
        f"Устройство считается по IP за последние 15 минут — мобильный оператор может менять IP.\n\n"
        f"Если подключено больше, чем нужно: отключите лишнее в приложении "
        f"или сбросьте список кнопкой ниже."
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔄 Сбросить список устройств", callback_data="devreset")],
        [InlineKeyboardButton(text="‹ Назад", callback_data="menu")],
    ])
    await cb.message.edit_text(text, parse_mode="HTML", reply_markup=kb)
    await cb.answer()


@router.callback_query(F.data == "devreset")
async def devreset(cb: CallbackQuery):
    username = f"u{cb.from_user.id}"
    key = f"reset:{username}"
    now = int(time.time())
    last = _DEVICE_REFUSE_NOTICE.get(key, 0)
    if last and now - last < 3600:
        await cb.answer("Сбросить можно раз в час", show_alert=True)
        return
    _DEVICE_REFUSE_NOTICE[key] = now
    DB.execute("DELETE FROM user_devices WHERE username=?", (username,))
    DB.execute("DELETE FROM hwid_devices WHERE username=?", (username,))
    DB.commit()
    print("devices reset (bot):", username, flush=True)
    await cb.answer("Список устройств сброшен")
    try:
        await devices(cb)
    except Exception:
        pass


@router.callback_query(F.data == "backup")
async def backup(cb: CallbackQuery):
    await cb.message.edit_text(BACKUP_TEXT, parse_mode="HTML", reply_markup=BACK_BTN)
    await cb.answer()


@router.callback_query(F.data == "mykeys")
async def mykeys(cb: CallbackQuery):
    text, kb = keys_payload(cb.from_user.id)
    await cb.message.edit_text(text, parse_mode="HTML", reply_markup=kb)
    await cb.answer()


@router.callback_query(F.data == "faq")
async def faq(cb: CallbackQuery):
    await cb.message.edit_text(
        "❓ FAQ\n\n"
        "• Сколько устройств? — зависит от тарифа (одна подписка на все ваши устройства).\n"
        "• Какое приложение? — iPhone: INCY (главное, US App Store), запасные OneXray/Karing; Android/ПК: Happ (happ.info).\n"
        "• Вернёте деньги? — да, в течение 14 дней, если не заработает.\n"
        "• «Happ Plus» — это вы? — нет, приложение бесплатно, мы продаём только доступ.",
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[[InlineKeyboardButton(text="← Назад", callback_data="menu")]]
        ),
    )
    await cb.answer()


@router.callback_query(F.data == "support")
async def support(cb: CallbackQuery):
    await cb.message.edit_text(
        "🆘 Напишите ваш вопрос следующим сообщением — передам его поддержке.",
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[[InlineKeyboardButton(text="← Назад", callback_data="menu")]]
        ),
    )
    await cb.answer()


@router.callback_query(F.data == "info")
async def info(cb: CallbackQuery):
    await cb.message.edit_text(
        "ℹ️ <b>Информация</b>\n\n"
        "📄 <a href=\"https://45.15.152.206/terms.html\">Пользовательское соглашение</a> (ред. 17.11.2026)\n"
        "🔒 <a href=\"https://45.15.152.206/privacy.html\">Политика конфиденциальности</a> (ред. 17.11.2026)\n"
        "💳 Тарифы и цены: кнопка «💰 Тарифы»\n"
        "🆘 Поддержка: @dagvpnpro_bot или daga333@list.ru\n\n"
        "Оплата: Звёзды Telegram, USDT (TRC20), TON. Карта/СБП — подключаем.",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[[InlineKeyboardButton(text="← Назад", callback_data="menu")]]
        ),
    )
    await cb.answer()


@router.callback_query(F.data.startswith("platega_check:"))
async def platega_check(cb: CallbackQuery):
    await cb.answer()  # мгновенный отклик кнопки
    _, tx, tariff = cb.data.split(":")
    st = platega_status(tx) if PLATEGA_MERCHANT else {}
    status = st.get("status")
    if status == "CONFIRMED":
        if not DB.execute("SELECT 1 FROM payments WHERE txid=?", (tx,)).fetchone():
            t = TARIFFS[tariff]
            try:
                await do_activate(cb.from_user.id, tariff, t, cb.bot)
                add_payment(cb.from_user.id, cb.from_user.username or "-", tariff,
                            "platega", t["rub"], tx)
            except Exception as e:
                print("platega activate error:", repr(e), flush=True)
                await cb.answer("Ошибка активации — напишите в поддержку", show_alert=True)
                return
        await cb.message.edit_text("✅ Оплата подтверждена! Подписка активирована — ссылка в «🔑 Мои ключи».")
        await cb.answer("✅ Оплата получена")
        return
    if status in ("PENDING", "") or not status:
        await cb.answer("Платёж ещё не виден системе. Подождите 1–2 минуты и нажмите ещё раз.",
                        show_alert=True)
        return
    await cb.answer(f"Статус платежа: {status or 'не найден'}. Напишите в поддержку.", show_alert=True)


@router.callback_query(F.data.startswith("pay:"))
async def pay(cb: CallbackQuery, state: FSMContext):
    _, method, tariff = cb.data.split(":")
    t = TARIFFS[tariff]

    if method == "card":
        await cb.answer()  # отвечаем сразу — кнопка не должна «виснуть», пока идёт запрос к платёжке
        if not PLATEGA_MERCHANT or not PLATEGA_SECRET:
            await cb.message.answer("Оплата картой временно недоступна")
            return
        price, _bonus, _base = price_with_bonus(tariff, cb.from_user.id, "rub")
        tx, r = platega_create(price, cb.from_user.id, tariff, f"DAG VPN — {t['title']}")
        d = {}
        if r is not None:
            try:
                d = r.json()
            except Exception:
                d = {}
        if not d.get("redirect"):
            print("platega create:", r.status_code if r is not None else "none",
                  (r.text[:200] if r is not None else ""), flush=True)
            await cb.message.answer("💳 Платёжная система не ответила — попробуйте через минуту.")
            return
        text = (
            f"💳 <b>Оплата {t['title']} — {int(price)} ₽</b>\n\n"
            "Способы: СБП (QR) или карта МИР.\n"
            "1. Нажмите «Перейти к оплате».\n"
            "2. Оплатите и вернитесь в этот чат.\n"
            "3. Нажмите «✅ Я оплатил» — подписка активируется автоматически.\n"
            "⏱ Платёж виден системе 15 минут."
        )
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="💳 Перейти к оплате", url=d["redirect"])],
            [InlineKeyboardButton(text="✅ Я оплатил", callback_data=f"platega_check:{tx}:{tariff}")],
            [InlineKeyboardButton(text="← Назад", callback_data="tariffs")],
        ])
        try:
            await cb.message.edit_text(text, parse_mode="HTML", reply_markup=kb)
        except Exception:
            await cb.message.answer(text, parse_mode="HTML", reply_markup=kb)
        return

    if method == "balance":
        price_rub, disc, base_rub = price_with_bonus(tariff, cb.from_user.id, "rub")
        bal = get_balance(cb.from_user.id)
        if bal < price_rub:
            await cb.answer(
                f"Недостаточно на балансе: {bal} ₽ из {price_rub} ₽. "
                "Пополните в «👛 Баланс».",
                show_alert=True,
            )
            return
        spend_balance(cb.from_user.id, price_rub)
        pid = add_payment(
            cb.from_user.id, cb.from_user.username or "-", tariff, "balance",
            f"{price_rub} RUB",
        )
        try:
            await do_activate(cb.from_user.id, tariff, t, cb.bot)
        except Exception as e:
            print("activate(balance) error:", repr(e), flush=True)
            add_balance(cb.from_user.id, price_rub)  # вернуть деньги
            set_payment_status(pid, "failed")
            await cb.message.answer(f"⚠️ Ошибка активации, средства возвращены. ({e})")
            await cb.answer("Ошибка API", show_alert=True)
            return
        set_payment_status(pid, "paid")
        await cb.answer("✅ Оплачено с баланса")
        return

    price, bonus, base = price_with_bonus(tariff, cb.from_user.id, method)
    _w, r, _d = calc_discount(tariff, cb.from_user.id)
    parts = []
    if r:
        parts.append(f"за друзей −{r} ₽")
    bonus_line = (
        f"\n🎁 Скидка: {' + '.join(parts)} (было {base:.2f} "
        f"{'⭐' if method == 'stars' else method.upper()})"
        if bonus else ""
    )

    if method == "stars":
        prices = [LabeledPrice(label=t["title"], amount=int(price))]
        await cb.message.answer_invoice(
            title="Доступ к серверам",
            description=t["title"] + (f" · бонус −{bonus} ₽" if bonus else ""),
            payload=f"tariff:{tariff}",
            currency="XTR",
            prices=prices,
            provider_token="",  # звёзды — пустой токен
        )
        await cb.answer()
        return

    if method == "usdt":
        addr = USDT_ADDRESS
        net = "TRC20 (Tron)"
    else:
        addr = TON_ADDRESS
        net = "TON"

    await state.update_data(tariff=tariff, method=method, price=price)
    await state.set_state(Txid.waiting)
    await cb.message.answer(
        f"💵 Тариф «{t['title']}»\n\n"
        f"Сумма к оплате: <b>{price} {method.upper()}</b>{bonus_line}\n"
        f"Сеть: {net}\n"
        f"Адрес:\n<code>{addr}</code>\n\n"
        f"После оплаты пришлите сюда <b>ссылку на транзакцию</b> (txid).\n"
        f"Доступ придёт после проверки (обычно 1–5 минут).",
        parse_mode="HTML",
    )
    await cb.answer()


async def do_activate(tg_id, tariff_key, t, bot):
    """Общее ядро активации: создать юзера в Marzban, списать бонусы, выдать ссылку."""
    username = f"u{tg_id}"
    mb_create_user(username, t["days"], t.get("gb"))
    sub_link = sub_url(tg_id)
    # Списываем скидки, которыми клиент воспользовался при оплате
    _w, _r, _d = calc_discount(tariff_key, tg_id)
    if _w:
        mark_bonus_used(tg_id)
    spend_ref_balance(tg_id, _r)
    referrer = None
    try:
        referrer = get_pending_referrer(tg_id)
    except Exception:
        pass
    bonus_line = ""
    if referrer:
        # Приглашённый получает бонусные дни сразу после первой активации
        try:
            u = mb_get_user(username)
            if u and u.get("expire"):
                httpx.put(
                    f"{MARZBAN_URL}/api/user/{username}",
                    json={"expire": int(u["expire"]) + REFERRAL_BONUS_DAYS * 86400},
                    headers=HEADERS,
                    timeout=20,
                )
                bonus_line = f"\n🎁 Вам +{REFERRAL_BONUS_DAYS} дней за приглашение — уже добавлены.\n"
        except Exception:
            pass
        was_pending = mark_referral_done(tg_id)
        # Награду пригласившему даём один раз и только за нормальный тариф
        if was_pending and int(t.get("rub") or 0) >= REFERRAL_MIN_RUB:
            try:
                await reward_referrer(referrer, bot)
            except Exception:
                pass  # награда не критична — платёж уже обработан
    try:
        await bot.send_message(
            tg_id,
            f"✅ Оплата получена! Ваш VPN активен.\n"
            f"{bonus_line}\n"
            f"🔗 Ссылка-подписка (одна для всех устройств, никому не передавайте):\n"
            f"<code>{sub_link}</code>\n\n"
            f"📱 Подключение за 60 секунд:\n"
            f"1. Поставьте клиент: iPhone — INCY (главное, US App Store) или OneXray; "
            f"Android/Windows — Happ (happ.info).\n"
            f"2. «Добавить подписку» → вставьте ссылку → «Подключить».\n"
            f"3. На странице ссылки есть QR-код — можно просто навести камеру телефона.\n\n"
            f"Не подключается? Жмите 🆘 Поддержка — разберёмся.",
            parse_mode="HTML",
        )
    except Exception as e:
        print("notify error:", repr(e), flush=True)  # уведомление не критично — платёж обработан
    return sub_link


async def do_approve(pid, tg_id, tariff_key, t, bot):
    """Крипто-платёж подтверждён: выдать доступ и пометить платёж."""
    sub_url = await do_activate(tg_id, tariff_key, t, bot)
    set_payment_status(pid, "paid", f"u{tg_id}")
    return sub_url


async def auto_check(pid, txid, tg_id, tariff_key, t, price, bot):
    """Фоновая автопроверка USDT TRC20. При неудаче платёж остаётся
    админу на ручное подтверждение (как раньше)."""
    try:
        data = await troncheck.fetch_tx(txid)
    except Exception:
        return
    ok, reason, amount = troncheck.trc20_ok(data, USDT_ADDRESS, price)
    if not ok:
        return
    try:
        await do_approve(pid, tg_id, tariff_key, t, bot)
    except Exception:
        return
    await bot.send_message(
        ADMIN_ID,
        f"🤖 Автопроверка: платёж #{pid} ({amount} USDT, {tariff_key}) — доступ выдан.",
    )


@router.message(Txid.waiting)
async def got_txid(msg: Message, state: FSMContext):
    data = await state.get_data()

    if data.get("kind") == "topup":
        rub, method, price = int(data["rub"]), data["method"], data["price"]
        txid = msg.text.strip()[:200]
        pid = add_payment(
            msg.from_user.id, msg.from_user.username or "-", "topup", method,
            f"{rub} RUB", txid,
        )
        await state.clear()
        await msg.answer("✅ Хеш получен. Проверяю… Обычно это занимает пару минут.")
        admin_kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(text="✅ Подтвердить", callback_data=f"approve:{pid}"),
                    InlineKeyboardButton(text="❌ Отклонить", callback_data=f"reject:{pid}"),
                ]
            ]
        )
        await msg.bot.send_message(
            ADMIN_ID,
            f"💸 Пополнение #{pid}\nКлиент: @{msg.from_user.username or msg.from_user.id} "
            f"({msg.from_user.id})\nСумма: {rub} ₽ ({price} {method.upper()})\nTxid: {txid}",
            reply_markup=admin_kb,
        )
        return

    tariff, method, price = data["tariff"], data["method"], data["price"]
    t = TARIFFS[tariff]
    txid = msg.text.strip()[:200]
    pid = add_payment(
        msg.from_user.id, msg.from_user.username or "-", tariff, method,
        f"{price} {method.upper()}", txid,
    )
    await state.clear()
    auto = TRON_VERIFY and method == "usdt"
    await msg.answer(
        "✅ Хеш получен. "
        + ("Проверяю автоматически…" if auto else "Проверяю… Обычно это занимает пару минут.")
    )

    if auto:
        asyncio.create_task(auto_check(pid, txid, msg.from_user.id, tariff, t, price, msg.bot))

    admin_kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ Подтвердить", callback_data=f"approve:{pid}"),
                InlineKeyboardButton(text="❌ Отклонить", callback_data=f"reject:{pid}"),
            ]
        ]
    )
    await msg.bot.send_message(
        ADMIN_ID,
        f"💸 Платёж #{pid}\nКлиент: @{msg.from_user.username or msg.from_user.id} "
        f"({msg.from_user.id})\nТариф: {t['title']} ({tariff})\nСпособ: {method}\n"
        f"Сумма: {price} {method.upper()}\nTxid: {txid}",
        reply_markup=admin_kb,
    )


@router.callback_query(F.data.startswith(("approve:", "reject:")))
async def admin_decision(cb: CallbackQuery):
    if cb.from_user.id != ADMIN_ID:
        await cb.answer("Только для админа", show_alert=True)
        return
    action, pid = cb.data.split(":")
    pid = int(pid)
    row = DB.execute("SELECT * FROM payments WHERE id=?", (pid,)).fetchone()
    if not row:
        await cb.answer("Не найдено", show_alert=True)
        return
    tg_id, tariff, method = row[1], row[3], row[4]
    t = TARIFFS.get(tariff)

    # Покупка с сайта (без Telegram): username = "web:<token>"
    uname_row = str(row[2] or "")
    if action == "approve" and uname_row.startswith("web:"):
        token = uname_row.split(":", 1)[1]
        ok = activate_web_order(token)
        set_payment_status(pid, "paid" if ok else "rejected")
        if ok:
            asyncio.create_task(send_order_email(token))
            asyncio.create_task(notify_web_purchase(request.app["bot"], token))
        await cb.message.edit_text(
            cb.message.text + ("\n\n✅ Подтверждено" if ok
                               else "\n\n⚠️ Не удалось активировать (смотри лог)"))
        await cb.answer()
        return

    if action == "approve" and tariff == "topup":
        rub = int(float(str(row[5]).split()[0]))
        add_balance(tg_id, rub)
        set_payment_status(pid, "paid")
        await cb.message.edit_text(cb.message.text + "\n\n✅ Подтверждено")
        await cb.bot.send_message(
            tg_id,
            f"👛 Баланс пополнен на <b>{rub} ₽</b>.\n"
            f"Теперь можно оплатить тариф с баланса: «💰 Тарифы» → «👛 Оплатить с баланса».",
            parse_mode="HTML",
        )
    elif action == "approve" and t:
        try:
            await do_approve(pid, tg_id, tariff, t, cb.bot)
        except Exception as e:
            await cb.message.reply(f"Ошибка Marzban: {e}")
            await cb.answer("Ошибка API", show_alert=True)
            return
        await cb.message.edit_text(cb.message.text + "\n\n✅ Подтверждено")
    else:
        set_payment_status(pid, "rejected")
        await cb.message.edit_text(cb.message.text + "\n\n❌ Отклонено")
        await cb.bot.send_message(tg_id, "❌ Оплата не подтверждена. Проверьте сеть и адрес и попробуйте ещё раз.")
    await cb.answer()


@router.pre_checkout_query()
async def pre_checkout(query: PreCheckoutQuery):
    await query.answer(ok=True)


@router.message(F.successful_payment)
async def stars_paid(msg: Message):
    payload = msg.successful_payment.invoice_payload  # "tariff:month"
    tariff = payload.split(":", 1)[1]
    t = TARIFFS[tariff]
    track_event(msg.from_user.id, "paid", tariff)
    username = f"u{msg.from_user.id}"
    try:
        mb_create_user(username, t["days"], t.get("gb"))
        sub_url = sub_url(msg.from_user.id)
    except Exception as e:
        print("activate(stars) error:", repr(e), flush=True)
        await msg.answer(f"⚠️ Ошибка активации, напишите в поддержку. ({e})")
        return
    add_payment(msg.from_user.id, msg.from_user.username or "-", tariff, "stars", t["title"])
    _w, _r, _d = calc_discount(tariff, msg.from_user.id)
    if _w:
        mark_bonus_used(msg.from_user.id)
    spend_ref_balance(msg.from_user.id, _r)
    referrer = None
    try:
        referrer = get_pending_referrer(msg.from_user.id)
    except Exception:
        pass
    if referrer:
        was_pending = mark_referral_done(msg.from_user.id)
        if was_pending and int(t.get("rub") or 0) >= REFERRAL_MIN_RUB:
            try:
                await reward_referrer(referrer, msg.bot)
            except Exception:
                pass  # награда не критична — платёж уже обработан
    await msg.answer(
        f"⭐ Спасибо! Ваш VPN активен.\n\n"
        f"🔗 Ссылка-подписка (одна для всех устройств, никому не передавайте):\n"
        f"<code>{sub_url}</code>\n\n"
        f"📱 Подключение за 60 секунд:\n"
        f"1. Поставьте клиент: Android/Windows — Happ (happ.info); iPhone — OneXray из App Store (запасной — Karing).\n"
        f"2. «Добавить подписку» → вставьте ссылку → «Подключить».\n"
        f"3. На странице ссылки есть QR-код — можно просто навести камеру телефона.\n\n"
        f"Не подключается? Жмите 🆘 Поддержка — разберёмся.",
        parse_mode="HTML",
    )


@router.callback_query(F.data == "openvpn")
async def openvpn(cb: CallbackQuery):
    info = None
    try:
        info = mb_get_user(f"u{cb.from_user.id}")
    except Exception:
        info = None
    if not info:
        await cb.message.edit_text(
            "👤 У вас пока нет подписки.\n\nВыберите тариф — подключение займёт минуту.",
            reply_markup=tariffs_kb(msg.from_user.id),
        )
        await cb.answer()
        return
    sub = sub_url(cb.from_user.id)
    await cb.message.edit_text(
        "🚀 <b>Ваш VPN</b>\n\n"
        f"Ссылка-подписка:\n<code>{sub}</code>\n\n"
        "Как подключить:\n"
        "1. Android/Windows — Happ (happ.info), iPhone — OneXray (App Store).\n"
        "2. «Добавить подписку» → вставьте ссылку → «Подключить».\n"
        "3. QR-код есть на странице ссылки (откройте её в браузере).\n\n"
        "Не подключается? Жмите 🆘 Поддержка.",
        parse_mode="HTML",
        reply_markup=BACK_BTN,
    )
    await cb.answer()


@router.callback_query(F.data == "mysub")
async def mysub(cb: CallbackQuery):
    username = f"u{cb.from_user.id}"
    try:
        info = mb_get_user(username)
    except Exception:
        info = None
    if not info:
        await cb.message.edit_text(
            "У вас пока нет активной подписки.", reply_markup=main_kb(msg.from_user.id)
        )
        await cb.answer()
        return
    expire = int(info.get("expire") or 0)
    days = max(0, (expire - int(time.time())) // 86400)
    used = int(info.get("used_traffic") or 0) / 1024**3
    limit = int(info.get("data_limit") or 0) / 1024**3
    status = "активна" if info.get("status") == "active" else "неактивна"
    await cb.message.edit_text(
        f"📊 Подписка: {status}\nДней осталось: {days}\n"
        f"Трафик: {used:.0f} / {limit:.0f} ГБ (в этом месяце)\n\n"
        f"Продлить: выберите тариф в меню.",
        reply_markup=main_kb(msg.from_user.id),
    )
    await cb.answer()


@router.message(Command("admin"))
async def admin_cmd(msg: Message):
    if msg.from_user.id != ADMIN_ID:
        return
    rows = DB.execute(
        "SELECT id, username, tariff, method, txid, status FROM payments ORDER BY id DESC LIMIT 10"
    ).fetchall()
    text = "Последние платежи:\n" + "\n".join(
        f"#{r[0]} @{r[1]} {r[2]} ({r[3]}) — {r[5]}" for r in rows
    ) or "Пусто."
    await msg.answer(text[:4000])


@router.message(Command("stats"))
async def stats_cmd(msg: Message):
    if msg.from_user.id != ADMIN_ID:
        return
    s = funnel_stats()
    order = ["start_param", "open", "view_tarifs", "click_buy", "click_trial", "paid"]
    lines = ["📊 <b>Воронка за 7 дней</b>", ""]
    for ev in order:
        lines.append(f"{ev}: <b>{s['events'].get(ev, 0)}</b>")
    other = {k: v for k, v in s["events"].items() if k not in order}
    if other:
        lines.append("прочее: " + ", ".join(f"{k}={v}" for k, v in sorted(other.items())))
    lines.append("")
    lines.append(f"Всего юзеров в базе: <b>{s['users_total']}</b>")
    await msg.answer("\n".join(lines), parse_mode="HTML")


@router.message(Command("reply"))
async def reply_cmd(msg: Message):
    if msg.from_user.id != ADMIN_ID:
        return
    parts = msg.text.split(maxsplit=2)
    if len(parts) < 3:
        await msg.answer("Формат: /reply <tg_id> <текст>")
        return
    tg_id, text = int(parts[1]), parts[2]
    await msg.bot.send_message(tg_id, f"💬 Поддержка: {text}")
    await msg.answer("Отправлено.")


@router.message(F.text, ~F.text.startswith("/"))
async def support_msg(msg: Message):
    """Сообщение клиента в не-состоянии считаем обращением в поддержку."""
    await msg.bot.send_message(
        ADMIN_ID,
        f"🆘 От @{msg.from_user.username or msg.from_user.id} ({msg.from_user.id}):\n"
        f"{msg.text}\n\nОтветить: /reply {msg.from_user.id} <текст>",
    )
    await msg.answer("Передал в поддержку — ответим в течение дня.")


# ----------------------------- API для Mini App -----------------------------

import hashlib
import hmac
import json as _json
from urllib.parse import parse_qsl

from aiohttp import web


def validate_init_data(init_data: str):
    """Проверка подписи initData из Telegram WebApp. Возвращает user_id или None."""
    if not init_data:
        return None
    try:
        pairs = dict(parse_qsl(init_data, keep_blank_values=True))
        h = pairs.pop("hash", "")
        if not h:
            return None
        dcs = "\n".join(f"{k}={pairs[k]}" for k in sorted(pairs))
        secret = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
        calc = hmac.new(secret, dcs.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(calc, h):
            return None
        user = _json.loads(pairs.get("user", "{}"))
        return user.get("id")
    except Exception:
        return None


async def api_me(request):
    uid = validate_init_data(request.headers.get("X-Tg-Init-Data", ""))
    if not uid:
        return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
    info = None
    try:
        info = mb_get_user(f"u{uid}")
    except Exception:
        info = None
    bal = {"welcome": 0, "referral": 0, "balance": 0}
    try:
        cur = DB.execute("SELECT bonus_used, referral_balance, balance FROM users WHERE tg_id=?", (uid,))
        row = cur.fetchone()
        if row:
            bal["welcome"] = 0  # приветственный бонус отменён
            bal["referral"] = int(row[1] or 0)
            bal["balance"] = int(row[2] or 0)
    except Exception:
        pass
    if not info:
        return web.json_response({"ok": True, "sub": None, "balance": bal,
                                  "trial_available": trial_available(uid)})
    expire = int(info.get("expire") or 0)
    days = max(0, (expire - int(time.time())) // 86400) if expire else 0
    limit_gb = round(int(info.get("data_limit") or 0) / 1024**3)
    devices = devices_limit_for(f"u{uid}")  # учитывает персональное исключение
    return web.json_response({
        "ok": True,
        "balance": bal,
        "trial_available": trial_available(uid),
        "sub": {
            "status": info.get("status"),
            "days": days,
            "used_gb": round(int(info.get("used_traffic") or 0) / 1024**3, 2),
            "limit_gb": limit_gb,
            "devices": devices,
            "devices_used": devices_used(f"u{uid}"),
            "url": sub_url(uid),
        },
    })


async def api_invoice(request):
    """Создаёт счёт для оплаты звёздами прямо из Mini App (openInvoice)."""
    uid = validate_init_data(request.headers.get("X-Tg-Init-Data", ""))
    if not uid:
        return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
    try:
        data = await request.json()
    except Exception:
        data = {}
    key = str(data.get("plan", ""))
    if key not in TARIFFS:
        return web.json_response({"ok": False, "error": "unknown plan"}, status=400)
    t = TARIFFS[key]
    price, bonus, base = price_with_bonus(key, uid, "stars")
    desc = f"DAG VPN — {t['title']}. {t['gb']} ГБ, {t['devices']} устр."
    if bonus > 0:
        desc += f" (бонус −{bonus} ₽)"
    try:
        url = await request.app["bot"].create_invoice_link(
            title=f"DAG VPN · {t['title']}",
            description=desc[:255],
            payload=f"tariff:{key}",
            currency="XTR",
            prices=[LabeledPrice(label=t["title"], amount=int(price))],
            provider_token="",
        )
    except Exception as e:
        return web.json_response({"ok": False, "error": str(e)}, status=500)
    return web.json_response({"ok": True, "url": url, "price": int(price)})


async def api_track(request):
    """Событие воронки из мини-аппа: открытие, просмотр тарифов, нажатия."""
    uid = validate_init_data(request.headers.get("X-Tg-Init-Data", ""))
    if not uid:
        return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
    try:
        body = await request.json()
    except Exception:
        body = {}
    ev = str(body.get("ev") or "unknown")[:40]
    payload = str(body.get("payload") or "")[:120]
    track_event(uid, ev, payload)
    return web.json_response({"ok": True})


def funnel_stats(hours=24 * 7):
    since = int(time.time()) - hours * 3600
    rows = DB.execute(
        "SELECT ev, COUNT(*) FROM events WHERE ts>=? GROUP BY ev", (since,)
    ).fetchall()
    counts = {ev: n for ev, n in rows}
    users_total = DB.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    return {"hours": hours, "events": counts, "users_total": users_total}


async def api_stats(request):
    """Сводка воронки (только владелец)."""
    uid = validate_init_data(request.headers.get("X-Tg-Init-Data", ""))
    if not uid or uid != ADMIN_ID:
        return web.json_response({"ok": False, "error": "forbidden"}, status=403)
    return web.json_response({"ok": True, "stats": funnel_stats()})


async def api_platega_callback(request):
    """Колбэк Platega: CONFIRMED → активация подписки. URL задаётся в кабинете платёжки."""
    if not PLATEGA_MERCHANT or not PLATEGA_SECRET:
        return web.json_response({"ok": False}, status=503)
    # Сравнение подписи в постоянном времени (устойчиво к тайминг-атаке)
    got_mid = request.headers.get("X-MerchantId") or ""
    got_sec = request.headers.get("X-Secret") or ""
    if not (hmac.compare_digest(got_mid, PLATEGA_MERCHANT)
            and hmac.compare_digest(got_sec, PLATEGA_SECRET)):
        return web.json_response({"ok": False}, status=401)
    try:
        body = await request.json()
    except Exception:
        return web.json_response({"ok": False}, status=400)
    if body.get("status") != "CONFIRMED":
        return web.json_response({"ok": True})
    txid = str(body.get("id") or "")
    row = platega_lookup(txid)
    if not row:
        return web.json_response({"ok": True})
    tg_id, tariff = int(row[0]), row[1]
    # Покупка на сайте: активируем веб-заказ
    if str(tariff).startswith("web:"):
        token = str(tariff).split(":", 1)[1]
        if not activate_web_order(token):
            return web.json_response({"ok": False}, status=500)
        asyncio.create_task(send_order_email(token))
        asyncio.create_task(notify_web_purchase(request.app["bot"], token))
        return web.json_response({"ok": True})
    # Пополнение баланса картой: тариф хранится как "topup:<сумма>"
    if str(tariff).startswith("topup"):
        try:
            rub = int(str(tariff).split(":", 1)[1])
        except Exception:
            rub = 0
        if rub > 0:
            add_balance(tg_id, rub)
            add_payment(tg_id, "-", "topup", "platega", f"{rub} RUB", txid)
            track_event(tg_id, "topup", "platega")
        return web.json_response({"ok": True})
    t = TARIFFS.get(tariff)
    if not t:
        return web.json_response({"ok": True})
    if DB.execute("SELECT 1 FROM payments WHERE txid=?", (txid,)).fetchone():
        return web.json_response({"ok": True})  # повторный колбэк — уже обработан
    if not claim_tx(txid):
        return web.json_response({"ok": True})  # опрос успел раньше
    try:
        await do_activate(tg_id, tariff, t, request.app["bot"])
    except Exception as e:
        release_tx(txid)
        print("platega callback activate error:", repr(e), flush=True)
        return web.json_response({"ok": False}, status=500)
    add_payment(tg_id, "-", tariff, "platega", t["rub"], txid)
    track_event(tg_id, "paid", tariff)
    return web.json_response({"ok": True})


async def api_platega_pay(request):
    """Мини-апп: создать платёж СБП/картой, вернуть ссылку на оплату."""
    uid = validate_init_data(request.headers.get("X-Tg-Init-Data", ""))
    if not uid:
        return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
    if not PLATEGA_MERCHANT or not PLATEGA_SECRET:
        return web.json_response({"ok": False, "error": "Оплата картой временно недоступна"}, status=503)
    try:
        body = await request.json()
    except Exception:
        body = {}
    plan = str(body.get("plan") or "")
    if plan == "topup":
        try:
            rub = int(body.get("rub") or 0)
        except Exception:
            rub = 0
        if rub not in (100, 300, 500, 1000):
            return web.json_response({"ok": False, "error": "Недопустимая сумма"}, status=400)
        tx, r = platega_create(rub, uid, f"topup:{rub}", f"DAG VPN — пополнение баланса {rub} ₽")
    else:
        t = TARIFFS.get(plan)
        if not t:
            return web.json_response({"ok": False, "error": "Неизвестный тариф"}, status=400)
        price, _b, _base = price_with_bonus(plan, uid, "rub")
        tx, r = platega_create(price, uid, plan, f"DAG VPN — {t['title']}")
    d = {}
    if r is not None:
        try:
            d = r.json()
        except Exception:
            d = {}
    if not d.get("redirect"):
        return web.json_response({"ok": False, "error": "Платёжная система не ответила, попробуйте позже"}, status=502)
    return web.json_response({"ok": True, "tx": tx, "redirect": d["redirect"]})


async def api_platega_check(request):
    """Мини-апп: «Я оплатил» — проверка статуса и активация."""
    uid = validate_init_data(request.headers.get("X-Tg-Init-Data", ""))
    if not uid:
        return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
    try:
        body = await request.json()
    except Exception:
        body = {}
    tx = str(body.get("tx") or "")
    row = platega_lookup(tx)
    if not row or int(row[0]) != uid:
        return web.json_response({"ok": False, "error": "Платёж не найден"}, status=404)
    st = platega_status(tx)
    if st.get("status") != "CONFIRMED":
        return web.json_response(
            {"ok": False, "error": "Платёж ещё не виден системе, подождите 1–2 минуты"}, status=425)
    tariff = row[1]
    if str(tariff).startswith("web:"):
        token = str(tariff).split(":", 1)[1]
        if not activate_web_order(token):
            return web.json_response({"ok": False, "error": "Не удалось активировать"}, status=500)
        asyncio.create_task(send_order_email(token))
        asyncio.create_task(notify_web_purchase(request.app["bot"], token))
        return web.json_response({"ok": True, "status": "paid", "sub_url": subw_url(token)})
    # Пополнение баланса картой: тариф хранится как "topup:<сумма>"
    if str(tariff).startswith("topup"):
        try:
            rub = int(str(tariff).split(":", 1)[1])
        except Exception:
            rub = 0
        if rub <= 0:
            return web.json_response({"ok": False, "error": "Сумма не найдена"}, status=400)
        if not DB.execute("SELECT 1 FROM payments WHERE txid=?", (tx,)).fetchone():
            add_balance(uid, rub)
            add_payment(uid, "-", "topup", "platega", f"{rub} RUB", tx)
            track_event(uid, "topup", "platega")
        return web.json_response({"ok": True, "topup": rub})
    t = TARIFFS.get(tariff)
    if not t:
        return web.json_response({"ok": False, "error": "Тариф не найден"}, status=400)
    if not DB.execute("SELECT 1 FROM payments WHERE txid=?", (tx,)).fetchone():
        if not claim_tx(tx):
            return web.json_response({"ok": True, "status": "paid"})  # уже активировано параллельно
        try:
            await do_activate(uid, tariff, t, request.app["bot"])
        except Exception as e:
            release_tx(tx)
            print("platega check activate error:", repr(e), flush=True)
            return web.json_response({"ok": False, "error": "Ошибка активации, напишите в поддержку"}, status=500)
        add_payment(uid, "-", tariff, "platega", t["rub"], tx)
        track_event(uid, "paid", tariff)
    return web.json_response({"ok": True})


SERVER_NODES = [
    ("lte", "Белый список", "200.169.182.112", 443, "Москва"),
    ("fi", "Финляндия", "45.15.152.206", 8443, "Хельсинки"),
    ("de", "Франкфурт", "89.127.210.7", 8443, "Франкфурт"),
    ("se", "Швеция", "89.127.201.9", 8443, "Фалкенберг"),
]


async def _tcp_ping(host, port, timeout=3.0):
    t0 = time.perf_counter()
    try:
        reader, writer = await asyncio.wait_for(asyncio.open_connection(host, port), timeout)
        ms = int((time.perf_counter() - t0) * 1000)
        writer.close()
        try:
            await writer.wait_closed()
        except Exception:
            pass
        return True, ms
    except Exception:
        return False, None


async def api_notify(request):
    """Уведомление владельцу от сторожевого скрипта на сервере (systemd timer)."""
    if not WATCHDOG_TOKEN:
        return web.json_response({"ok": False}, status=401)
    if not hmac.compare_digest(request.headers.get("X-Watchdog-Token") or "", WATCHDOG_TOKEN):
        return web.json_response({"ok": False}, status=401)
    try:
        body = await request.json()
    except Exception:
        body = {}
    text = str(body.get("text") or "")[:1500]
    if not text:
        return web.json_response({"ok": False, "error": "empty"}, status=400)
    try:
        await request.app["bot"].send_message(ADMIN_ID, text)
    except Exception as e:
        print("notify error:", repr(e), flush=True)
        return web.json_response({"ok": False}, status=500)
    return web.json_response({"ok": True})


async def api_servers(request):
    """Статус трёх выходов с задержкой — для экрана «Серверы» в мини-аппе."""
    uid = validate_init_data(request.headers.get("X-Tg-Init-Data", ""))
    if not uid:
        return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
    results = await asyncio.gather(*[_tcp_ping(h, p) for _, _, h, p, _ in SERVER_NODES])
    out = []
    for (sid, name, host, port, city), (ok, ms) in zip(SERVER_NODES, results):
        out.append({"id": sid, "name": name, "city": city, "port": port,
                    "ok": ok, "ms": ms})
    return web.json_response({"ok": True, "servers": out,
                              "hy2_url": (HY2_SUB_LINKS[0] if HY2_SUB_LINKS else ""),
                              "crypto": CRYPTO_ENABLED})


async def api_free_trial(request):
    """Бесплатные сутки из мини-аппа."""
    uid = validate_init_data(request.headers.get("X-Tg-Init-Data", ""))
    if not uid:
        return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
    ok, res, ref_bonus = await give_free_trial(uid)
    if not ok:
        return web.json_response({"ok": False, "error": res}, status=400)
    return web.json_response({"ok": True, "sub_url": res, "ref_bonus": ref_bonus})


async def api_ref(request):
    """Статистика приглашений для мини-аппа."""
    uid = validate_init_data(request.headers.get("X-Tg-Init-Data", ""))
    if not uid:
        return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
    uname = ""
    try:
        me = await request.app["bot"].get_me()
        uname = me.username or ""
    except Exception:
        uname = ""
    link = f"https://t.me/{uname}?start=ref{uid}" if uname else ""
    clicks, paid = ref_stats(uid)
    return web.json_response({
        "ok": True,
        "link": link,
        "clicks": clicks,
        "paid": paid,
        "days": paid * REFERRAL_BONUS_DAYS,
    })


async def api_wallets(request):
    uid = validate_init_data(request.headers.get("X-Tg-Init-Data", ""))
    if not uid:
        return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
    return web.json_response({
        "ok": True,
        "usdt": {"address": USDT_ADDRESS, "network": "TRC20 (Tron)", "rate": 90},
        "ton": {"address": TON_ADDRESS, "network": "TON", "rate": 430},
    })


async def api_topup(request):
    uid = validate_init_data(request.headers.get("X-Tg-Init-Data", ""))
    if not uid:
        return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
    try:
        data = await request.json()
    except Exception:
        data = {}
    method = str(data.get("method", ""))
    txid = str(data.get("txid", "")).strip()[:200]
    rub = int(data.get("rub") or 0)
    if method not in ("usdt", "ton"):
        return web.json_response({"ok": False, "error": "bad method"}, status=400)
    if rub not in (100, 300, 500, 1000):
        return web.json_response({"ok": False, "error": "bad amount"}, status=400)
    if not txid:
        return web.json_response({"ok": False, "error": "empty txid"}, status=400)
    price = round(rub / 90, 2) if method == "usdt" else round(rub / 430, 3)
    bot = request.app["bot"]
    try:
        me = await bot.get_chat(uid)
        uname = f"@{me.username}" if getattr(me, "username", None) else str(uid)
    except Exception:
        uname = str(uid)
    pid = add_payment(uid, uname, "topup", method, f"{rub} RUB", txid)
    admin_kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ Подтвердить", callback_data=f"approve:{pid}"),
                InlineKeyboardButton(text="❌ Отклонить", callback_data=f"reject:{pid}"),
            ]
        ]
    )
    try:
        await bot.send_message(
            ADMIN_ID,
            f"💸 Пополнение #{pid}\nКлиент: {uname} ({uid})\n"
            f"Сумма: {rub} ₽ ({price} {method.upper()})\nTxid: {txid}",
            reply_markup=admin_kb,
        )
    except Exception:
        pass
    return web.json_response({"ok": True, "pid": pid})


async def api_price(request):
    uid = validate_init_data(request.headers.get("X-Tg-Init-Data", ""))
    if not uid:
        return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
    plan = request.query.get("plan", "")
    method = request.query.get("method", "usdt")
    if plan not in TARIFFS:
        return web.json_response({"ok": False, "error": "unknown plan"}, status=400)
    if method not in ("usdt", "ton"):
        return web.json_response({"ok": False, "error": "bad method"}, status=400)
    price, bonus, base = price_with_bonus(plan, uid, method)
    return web.json_response({"ok": True, "price": price, "bonus": bonus, "base": base, "title": TARIFFS[plan]["title"]})


async def api_pay_balance(request):
    uid = validate_init_data(request.headers.get("X-Tg-Init-Data", ""))
    if not uid:
        return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
    try:
        data = await request.json()
    except Exception:
        data = {}
    plan = str(data.get("plan", ""))
    if plan not in TARIFFS:
        return web.json_response({"ok": False, "error": "unknown plan"}, status=400)
    t = TARIFFS[plan]
    price_rub, _d, _b = price_with_bonus(plan, uid, "rub")
    bal = get_balance(uid)
    if bal < price_rub:
        return web.json_response({"ok": False, "error": f"На балансе {bal} ₽ из {price_rub} ₽ — пополните баланс", "balance": bal, "price": price_rub})
    spend_balance(uid, price_rub)
    pid = add_payment(uid, "-", plan, "balance", f"{price_rub} RUB")
    bot = request.app["bot"]
    try:
        sub_url = await do_activate(uid, plan, t, bot)
    except Exception as e:
        add_balance(uid, price_rub)
        set_payment_status(pid, "failed")
        return web.json_response({"ok": False, "error": f"activation failed: {e}"}, status=500)
    set_payment_status(pid, "paid")
    return web.json_response({"ok": True, "sub_url": sub_url})


async def api_crypto_pay(request):
    uid = validate_init_data(request.headers.get("X-Tg-Init-Data", ""))
    if not uid:
        return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
    try:
        data = await request.json()
    except Exception:
        data = {}
    plan = str(data.get("plan", ""))
    method = str(data.get("method", ""))
    txid = str(data.get("txid", "")).strip()[:200]
    if plan not in TARIFFS:
        return web.json_response({"ok": False, "error": "unknown plan"}, status=400)
    if method not in ("usdt", "ton"):
        return web.json_response({"ok": False, "error": "bad method"}, status=400)
    if not txid:
        return web.json_response({"ok": False, "error": "empty txid"}, status=400)
    t = TARIFFS[plan]
    price, bonus, base = price_with_bonus(plan, uid, method)
    bot = request.app["bot"]
    try:
        me = await bot.get_chat(uid)
        uname = f"@{me.username}" if getattr(me, "username", None) else str(uid)
    except Exception:
        uname = str(uid)
    pid = add_payment(uid, uname, plan, method, f"{price} {method.upper()}", txid)
    admin_kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ Подтвердить", callback_data=f"approve:{pid}"),
                InlineKeyboardButton(text="❌ Отклонить", callback_data=f"reject:{pid}"),
            ]
        ]
    )
    try:
        await bot.send_message(
            ADMIN_ID,
            f"💰 Покупка #{pid} (из мини-аппа)\nКлиент: {uname} ({uid})\n"
            f"Тариф: {t['title']} ({plan})\n"
            f"Сумма: {price} {method.upper()}" + (f" (базовая {base})" if bonus else "") + f"\nTxid: {txid}",
            reply_markup=admin_kb,
        )
    except Exception:
        pass
    return web.json_response({"ok": True, "pid": pid})


# ==================== ВЕБ-КАССА (покупка с сайта, без Telegram) ====================

DB.execute(
    """CREATE TABLE IF NOT EXISTS web_orders (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        token TEXT UNIQUE,
        plan TEXT,
        method TEXT,
        tx TEXT,
        status TEXT DEFAULT 'pending',
        mz_user TEXT,
        amount_rub INTEGER,
        created_at INTEGER,
        paid_at INTEGER
    )"""
)
DB.commit()
try:
    DB.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_web_orders_tx ON web_orders(tx) "
               "WHERE tx IS NOT NULL AND tx != ''")
    DB.commit()
except Exception:
    pass

# email для восстановления доступа + флаг «письмо уже отправлено»
try:
    _wc = [r[1] for r in DB.execute("PRAGMA table_info(web_orders)").fetchall()]
    if _wc and "email" not in _wc:
        DB.execute("ALTER TABLE web_orders ADD COLUMN email TEXT")
    if _wc and "emailed" not in _wc:
        DB.execute("ALTER TABLE web_orders ADD COLUMN emailed INTEGER DEFAULT 0")
    DB.commit()
except Exception:
    pass

EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,186}\.[A-Za-z]{2,}$")
_RECOVER_HITS = {}


def validate_email(value) -> str:
    v = str(value or "").strip().lower()[:190]
    return v if EMAIL_RE.match(v) else ""


def _smtp_send_sync(to_addr, subject, text_body, html_body):
    import smtplib
    from email.message import EmailMessage

    msg = EmailMessage()
    msg["From"] = f"{SMTP_SENDER_NAME} <{SMTP_FROM}>"
    msg["To"] = to_addr
    msg["Subject"] = subject
    msg.set_content(text_body)
    msg.add_alternative(html_body, subtype="html")

    if SMTP_PORT == 465:
        with smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, timeout=20) as s:
            if SMTP_USER:
                s.login(SMTP_USER, SMTP_PASS)
            s.send_message(msg)
    else:
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=20) as s:
            s.ehlo()
            if s.has_extn("starttls"):
                s.starttls()
                s.ehlo()
            if SMTP_USER:
                s.login(SMTP_USER, SMTP_PASS)
            s.send_message(msg)


async def send_mail(to_addr, subject, text_body, html_body):
    """Отправка письма без блокировки event loop. Без SMTP-конфига — тихо логируем."""
    if not SMTP_HOST or not SMTP_FROM:
        print("smtp не настроен — письмо не отправлено:", to_addr, flush=True)
        return False
    try:
        await asyncio.to_thread(_smtp_send_sync, to_addr, subject, text_body, html_body)
        print("mail sent:", to_addr, flush=True)
        return True
    except Exception as e:
        print("smtp error:", repr(e), flush=True)
        return False


def order_email(token):
    o = web_order(token)
    if not o:
        return None, None, None
    sub = subw_url(token)
    page = f"https://45.15.152.206/kupit.html?t={token}"
    title = (TARIFFS.get(o["plan"]) or {}).get("title", o["plan"])
    text = (
        f"Спасибо за покупку DAG VPN!\n\n"
        f"Тариф: {title}\n\n"
        f"Ссылка-подписка (скопируйте в приложение):\n{sub}\n\n"
        f"Страница вашего заказа (сохраните в закладки):\n{page}\n\n"
        f"Как подключиться:\n"
        f"1. Установите приложение: iPhone — Happ или INCY; Android/ПК — Happ (happ.info).\n"
        f"2. В приложении: «+» → «Добавить подписку» → вставьте ссылку.\n"
        f"3. Нажмите «Подключить» и разрешите VPN.\n\n"
        f"Поддержка: https://t.me/dagvpnpro_bot\n"
    )
    html = (
        f"<p>Спасибо за покупку <b>DAG VPN</b>!</p>"
        f"<p>Тариф: <b>{title}</b></p>"
        f"<p>Ссылка-подписка:</p>"
        f"<p style='font-family:monospace;word-break:break-all'>{sub}</p>"
        f"<p><a href='{page}'>Страница вашего заказа</a> — сохраните её в закладки.</p>"
        f"<p><b>Как подключиться</b></p>"
        f"<ol><li>Установите приложение: iPhone — Happ или INCY; Android/ПК — Happ (happ.info).</li>"
        f"<li>«+» → «Добавить подписку» → вставьте ссылку.</li>"
        f"<li>Нажмите «Подключить» и разрешите VPN.</li></ol>"
        f"<p>Поддержка: <a href='https://t.me/dagvpnpro_bot'>@dagvpnpro_bot</a></p>"
    )
    return o, text, html


async def send_order_email(token, force=False):
    """Письмо с ключом. force=True — при восстановлении доступа (переотправка)."""
    o, text, html = order_email(token)
    if not o or not o.get("email"):
        return False
    if not force:
        row = DB.execute("SELECT emailed FROM web_orders WHERE token=?", (token,)).fetchone()
        if row and row[0]:
            return False
    ok = await send_mail(o["email"], "Ваш ключ DAG VPN", text, html)
    if ok:
        DB.execute("UPDATE web_orders SET emailed=1 WHERE token=?", (token,))
        DB.commit()
    return ok


async def notify_web_purchase(bot, token):
    """Сообщение владельцу о покупке с сайта (о карточных раньше не было слышно вовсе)."""
    try:
        o = web_order(token)
        if not o:
            return
        t = TARIFFS.get(o["plan"]) or {}
        kind = "продление" if o["mz_user"] and not o["mz_user"].startswith("w") else "новый ключ"
        await bot.send_message(
            ADMIN_ID,
            f"💰 Покупка с сайта\n"
            f"Тариф: {t.get('title', o['plan'])} — {o['amount_rub']} ₽\n"
            f"Почта: {o.get('email') or '—'}\n"
            f"Способ: {'карта/СБП' if o.get('method') == 'card' else o.get('method')}\n"
            f"Пользователь: {o['mz_user'] or '—'} ({kind})",
        )
    except Exception as e:
        print("web notify error:", repr(e), flush=True)


async def api_web_recover(request):
    """Восстановление доступа: письмо со ссылкой на заказ. Ничего не раскрываем."""
    try:
        data = await request.json()
    except Exception:
        data = {}
    email = validate_email(data.get("email"))
    if not email:
        return web.json_response({"ok": True})
    now = time.time()
    hits = [t for t in _RECOVER_HITS.get(email, []) if now - t < 3600]
    if len(hits) >= 3:
        return web.json_response({"ok": True})  # лимит — тихо игнорируем
    hits.append(now)
    _RECOVER_HITS[email] = hits
    for (tk,) in DB.execute(
            "SELECT token FROM web_orders WHERE lower(email)=? AND status='paid' "
            "ORDER BY id DESC LIMIT 3", (email,)).fetchall():
        asyncio.create_task(send_order_email(tk, force=True))
    return web.json_response({"ok": True})


def web_new_token():
    return base64.urlsafe_b64encode(os.urandom(16)).decode().rstrip("=")


def web_order(token):
    row = DB.execute(
        "SELECT token, plan, method, tx, status, mz_user, amount_rub, email "
        "FROM web_orders WHERE token=?",
        (token,),
    ).fetchone()
    if not row:
        return None
    return dict(zip(("token", "plan", "method", "tx", "status", "mz_user",
                     "amount_rub", "email"), row))


def subw_url(token):
    return f"https://45.15.152.206/api/subw/{token}"


def web_known_user(o):
    """Продление: если на этот e-mail уже есть оплаченный заказ — тот же пользователь Marzban.

    Иначе повторная покупка с сайта создавала бы ВТОРУЮ подписку вместо продления.
    """
    email = (o.get("email") or "").strip().lower()
    if not email:
        return None
    row = DB.execute(
        "SELECT mz_user FROM web_orders WHERE lower(email)=? AND status='paid' "
        "AND mz_user IS NOT NULL AND mz_user != '' ORDER BY id DESC LIMIT 1",
        (email,)).fetchone()
    return row[0] if row and row[0] else None


def activate_web_order(token):
    """Оплата подтверждена → создаём/продлеваем пользователя в Marzban строго один раз.

    Повторный вызов для уже оплаченного заказа — это успех (True), а не ошибка:
    иначе платёжка, повторив webhook, получала бы 500 и ретраила бесконечно.
    """
    o = web_order(token)
    if not o:
        return False
    if o["status"] == "paid":
        return True
    t = TARIFFS.get(o["plan"])
    if not t:
        return False
    username = o["mz_user"] or web_known_user(o) or ("w" + token[:14])
    try:
        mb_create_user(username, t["days"], t.get("gb"))
    except Exception as e:
        print("web activate error:", repr(e), flush=True)
        return False
    DB.execute("UPDATE web_orders SET status='paid', mz_user=?, paid_at=? WHERE token=?",
               (username, int(time.time()), token))
    DB.commit()

    # Карточные покупки с сайта раньше не попадали в payments — выручка была не видна
    if (o.get("method") or "card") == "card":
        add_payment(0, (o.get("email") or "") or f"web:{token}", o["plan"], "platega",
                    o["amount_rub"], o.get("tx") or "")
    track_event(0, "paid", f"web:{o['plan']}")
    return True


async def api_web_tariffs(request):
    out = []
    for key, t in TARIFFS.items():
        out.append({
            "key": key, "title": t["title"], "days": t["days"], "gb": t.get("gb"),
            "rub": t["rub"], "devices": t.get("devices"), "tier": t.get("tier"),
            "usdt": round(t["rub"] / 90, 2),
            "ton": round(t["rub"] / 430, 3),
        })
    out.sort(key=lambda r: (r["rub"], r["days"]))
    return web.json_response({"ok": True, "tariffs": out, "crypto": CRYPTO_ENABLED,
                              "email_ready": bool(SMTP_HOST and SMTP_FROM)})


async def api_web_order(request):
    try:
        data = await request.json()
    except Exception:
        data = {}
    plan = str(data.get("plan") or "")
    method = str(data.get("method") or "card")
    email = validate_email(data.get("email"))
    if plan not in TARIFFS:
        return web.json_response({"ok": False, "error": "Неизвестный тариф"}, status=400)
    if not email:
        return web.json_response(
            {"ok": False,
             "error": "Укажите e-mail — на него придёт ключ, и по нему можно восстановить доступ"},
            status=400)
    t = TARIFFS[plan]
    token = web_new_token()
    rub = int(t["rub"])
    if method == "card":
        if not PLATEGA_MERCHANT or not PLATEGA_SECRET:
            return web.json_response({"ok": False, "error": "Оплата картой временно недоступна"}, status=503)
        tx, r = platega_create(rub, 0, f"web:{token}", f"DAG VPN — {t['title']}",
                               return_url=f"https://45.15.152.206/kupit.html?t={token}")
        d = {}
        if r is not None:
            try:
                d = r.json()
            except Exception:
                d = {}
        if not d.get("redirect"):
            return web.json_response({"ok": False, "error": "Платёжная система не ответила"}, status=502)
        DB.execute("INSERT INTO web_orders (token, plan, method, tx, amount_rub, created_at, email) "
                   "VALUES (?,?,?,?,?,?,?)",
                   (token, plan, method, tx, rub, int(time.time()), email))
        DB.commit()
        return web.json_response({"ok": True, "token": token, "redirect": d["redirect"]})
    if method == "crypto":
        if not CRYPTO_ENABLED:
            return web.json_response(
                {"ok": False, "error": "Оплата криптой пока недоступна"}, status=503)
        DB.execute("INSERT INTO web_orders (token, plan, method, amount_rub, created_at, email) "
                   "VALUES (?,?,?,?,?,?)",
                   (token, plan, method, rub, int(time.time()), email))
        DB.commit()
        return web.json_response({
            "ok": True, "token": token,
            "usdt": {"address": USDT_ADDRESS, "amount": round(rub / 90, 2)},
            "ton": {"address": TON_ADDRESS, "amount": round(rub / 430, 3)},
        })
    return web.json_response({"ok": False, "error": "Неизвестный способ оплаты"}, status=400)


async def api_web_crypto_tx(request):
    try:
        data = await request.json()
    except Exception:
        data = {}
    token = str(data.get("token") or "")
    method = str(data.get("method") or "")
    txid = str(data.get("txid") or "").strip()[:200]
    o = web_order(token)
    if not o:
        return web.json_response({"ok": False, "error": "Заказ не найден"}, status=404)
    if o["status"] == "paid":
        return web.json_response({"ok": True, "status": "paid", "sub_url": subw_url(token)})
    if method not in ("usdt", "ton"):
        return web.json_response({"ok": False, "error": "Выберите способ оплаты"}, status=400)
    if not txid:
        return web.json_response({"ok": False, "error": "Вставьте хеш транзакции"}, status=400)
    t = TARIFFS.get(o["plan"]) or {}
    price = round(o["amount_rub"] / 90, 2) if method == "usdt" else round(o["amount_rub"] / 430, 3)
    pid = add_payment(0, f"web:{token}", o["plan"], method, f"{price} {method.upper()}", txid)
    bot = request.app["bot"]
    admin_kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="✅ Подтвердить", callback_data=f"approve:{pid}"),
        InlineKeyboardButton(text="❌ Отклонить", callback_data=f"reject:{pid}"),
    ]])
    try:
        await bot.send_message(
            ADMIN_ID,
            f"💰 Покупка с сайта #{pid}\nЗаказ: {token}\n"
            f"Тариф: {t.get('title', o['plan'])} ({o['plan']})\n"
            f"Сумма: {price} {method.upper()}\nTxid: {txid}\n"
            f"Страница клиента: https://45.15.152.206/kupit.html?t={token}",
            reply_markup=admin_kb,
        )
    except Exception:
        pass
    return web.json_response({"ok": True, "status": "review"})


async def api_web_status(request):
    token = request.query.get("t", "")
    o = web_order(token)
    if not o:
        return web.json_response({"ok": False, "error": "Заказ не найден"}, status=404)
    t = TARIFFS.get(o["plan"]) or {}
    return web.json_response({
        "ok": True, "status": o["status"], "plan": o["plan"],
        "title": t.get("title"), "days": t.get("days"), "gb": t.get("gb"),
        "sub_url": subw_url(token) if o["status"] == "paid" else None,
    })


async def api_web_qr(request):
    token = request.query.get("t", "")
    o = web_order(token)
    if not o or o["status"] != "paid":
        return web.json_response({"ok": False}, status=404)
    try:
        import io
        import qrcode
        img = qrcode.make(subw_url(token))
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return web.Response(body=buf.getvalue(), content_type="image/png",
                            headers={"Cache-Control": "no-store"})
    except Exception as e:
        print("qr error:", repr(e), flush=True)
        return web.json_response({"ok": False, "error": "qr unavailable"}, status=500)


async def api_subw(request):
    """Подписка для клиента, купившего на сайте (без Telegram)."""
    token = request.match_info.get("token", "")
    o = web_order(token)
    if not o or o["status"] != "paid" or not o["mz_user"]:
        return web.json_response({"ok": False}, status=404)
    allow, d_used, d_limit = sub_gate(o["mz_user"], request)
    if not allow:
        return device_limit_response(d_used, d_limit)
    note_device_ua(o["mz_user"], request)
    note_hwid(o["mz_user"], request)
    body = build_sub_for(o["mz_user"], with_hy2=True)
    if not body:
        return web.json_response({"ok": False}, status=404)
    return web.Response(text=body, headers={
        "Content-Type": "text/plain; charset=utf-8",
        "Profile-Title": "base64:" + base64.b64encode("DAG VPN".encode()).decode(),
        "Cache-Control": "no-store",
    })


# ==================== УСТРОЙСТВА (сколько устройств реально подключено) ====================
# Источник: access-логи Xray на нодах. Оттуда видно "from <IP> ... email: 2.<username>".
# Устройство считается по уникальному IP за окно DEVICE_WINDOW (мобильные сети меняют IP —
# поэтому это «устройства за последние минуты», а не строгий инвентарь).

DEVICE_WINDOW = 900  # окно актуальности, сек

DB.execute(
    """CREATE TABLE IF NOT EXISTS user_devices (
        username TEXT NOT NULL,
        ip TEXT NOT NULL,
        node TEXT,
        last_seen INTEGER,
        ua TEXT,
        PRIMARY KEY (username, ip)
    )"""
)
DB.commit()
try:
    _dc = [r[1] for r in DB.execute("PRAGMA table_info(user_devices)").fetchall()]
    if _dc and "ua" not in _dc:
        DB.execute("ALTER TABLE user_devices ADD COLUMN ua TEXT")
        DB.commit()
except Exception:
    pass


def device_client_ip(request):
    """Реальный IP клиента: Caddy прокидывает X-Forwarded-For."""
    xff = (request.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
    return (xff or request.remote or "")[:45]


def note_device_ua(username, request):
    """Запоминаем тип устройства (User-Agent), когда клиент забирает подписку."""
    try:
        ip = device_client_ip(request)
        ua = (request.headers.get("User-Agent") or "")[:80]
        if not ip or not ua:
            return
        now = int(time.time())
        DB.execute(
            "INSERT INTO user_devices (username, ip, node, last_seen, ua) VALUES (?,?,?,?,?) "
            "ON CONFLICT(username, ip) DO UPDATE SET last_seen=excluded.last_seen, ua=excluded.ua",
            (username, ip, "sub", now, ua))
        DB.commit()
    except Exception:
        pass


def devices_used(username, window=DEVICE_WINDOW):
    """Сколько устройств сейчас. Если клиент присылает HWID — считаем точнее по нему."""
    try:
        h = hwid_used(username)
        if h:
            return h
    except Exception:
        pass
    try:
        row = DB.execute(
            "SELECT COUNT(DISTINCT ip) FROM user_devices WHERE username=? AND last_seen>=?",
            (username, int(time.time()) - window)).fetchone()
        return int(row[0] or 0) if row else 0
    except Exception:
        return 0


def devices_list(username, window=DEVICE_WINDOW):
    try:
        hw = DB.execute(
            "SELECT hwid, os, model, last_seen FROM hwid_devices WHERE username=? AND last_seen>=? "
            "ORDER BY last_seen DESC LIMIT 20",
            (username, int(time.time()) - HWID_ALIVE)).fetchall()
        if hw:
            return [{"ip": (r[2] or r[1] or "устройство"),
                     "node": "hwid", "seen": r[3], "ua": (r[1] or ""),
                     "hwid": (r[0] or "")[:8]} for r in hw]
        return [{"ip": r[0], "node": r[1], "seen": r[2], "ua": r[3]} for r in DB.execute(
            "SELECT ip, node, last_seen, ua FROM user_devices WHERE username=? AND last_seen>=? "
            "ORDER BY last_seen DESC LIMIT 20",
            (username, int(time.time()) - window)).fetchall()]
    except Exception:
        return []


def devices_limit_for(username):
    """Лимит устройств по тарифу: определяем тариф по объёму (ГБ) в Marzban.
    Кэшируем на час — иначе на каждой сводке дёргаем панель по каждому пользователю."""
    now = int(time.time())
    hit = _LIMIT_CACHE.get(username)
    if hit and now - hit[1] < 3600:
        return hit[0]
    limit = 1
    try:
        # Персональное исключение важнее тарифа
        ov = DB.execute("SELECT lim FROM device_limits WHERE username=?", (username,)).fetchone()
        if ov and int(ov[0] or 0) > 0:
            limit = int(ov[0])
            _LIMIT_CACHE[username] = (limit, now)
            return limit
        info = mb_get_user(username) or {}
        gb = int(round(int(info.get("data_limit") or 0) / 1024 ** 3))
        for cfg in TIERS.values():
            if cfg["gb"] == gb:
                limit = int(cfg["devices"])
                break
    except Exception:
        pass
    _LIMIT_CACHE[username] = (limit, now)
    return limit


_LIMIT_CACHE = {}
DEVICE_ALERT_COOLDOWN = 86400  # не чаще раза в сутки на пользователя

# Персональные лимиты устройств: переопределяют значение из тарифа
# (нужно для своих аккаунтов, поддержки и бонусов — без смены тарифа).
DB.execute(
    """CREATE TABLE IF NOT EXISTS device_limits (
        username TEXT PRIMARY KEY,
        lim INTEGER NOT NULL,
        note TEXT,
        updated_at INTEGER
    )"""
)
DB.commit()

DB.execute(
    """CREATE TABLE IF NOT EXISTS device_notices (
        username TEXT PRIMARY KEY,
        last_sent INTEGER,
        used INTEGER
    )"""
)
DB.commit()


async def notify_user_devices(bot, username, used, limit):
    """Мягкое предупреждение клиенту: превышение лимита устройств."""
    if not username.startswith("u"):
        return  # веб-клиенту письмо не шлём: SMTP не у всех настроен
    try:
        tg_id = int(username[1:])
    except ValueError:
        return
    try:
        await bot.send_message(
            tg_id,
            f"🖥 По подписке сейчас подключено {used} устройств(а), а тариф допускает {limit}.\n\n"
            f"Отключите лишние: в приложении нажмите «Отключить» или удалите подписку "
            f"на ненужном устройстве.\n\n"
            f"Если устройств действительно не больше — ничего делать не нужно: "
            f"мобильный оператор мог сменить IP, и счётчик посчитал его как новое устройство.",
        )
    except Exception as e:
        print("device notice error:", repr(e), flush=True)


async def check_device_limits(bot, usernames):
    """Возвращает список превышений и предупреждает клиентов (без блокировок)."""
    now = int(time.time())
    over = []
    for uname in usernames:
        try:
            used = devices_used(uname)
            if used <= 1:
                continue
            limit = devices_limit_for(uname)
        except Exception:
            continue
        if used <= limit:
            continue
        over.append({"username": uname, "used": used, "limit": limit})
        row = DB.execute("SELECT last_sent FROM device_notices WHERE username=?", (uname,)).fetchone()
        if row and now - int(row[0] or 0) < DEVICE_ALERT_COOLDOWN:
            continue
        DB.execute(
            "INSERT INTO device_notices (username, last_sent, used) VALUES (?,?,?) "
            "ON CONFLICT(username) DO UPDATE SET last_sent=excluded.last_sent, used=excluded.used",
            (uname, now, used))
        DB.commit()
        await notify_user_devices(bot, uname, used, limit)
    return over


async def api_node_devices(request):
    """Приём сводки от агента ноды: {node, users: {username: [ip, ...]}}."""
    if not WATCHDOG_TOKEN:
        return web.json_response({"ok": False}, status=401)
    if not hmac.compare_digest(request.headers.get("X-Watchdog-Token") or "", WATCHDOG_TOKEN):
        return web.json_response({"ok": False}, status=401)
    try:
        data = await request.json()
    except Exception:
        return web.json_response({"ok": False, "error": "bad json"}, status=400)
    node = str(data.get("node") or "")[:24]
    users = data.get("users") or {}
    now = int(time.time())
    added = 0
    for uname, ips in list(users.items())[:500]:
        if not isinstance(ips, list):
            continue
        for ip in ips[:50]:
            ip = str(ip)[:45]
            if not ip:
                continue
            DB.execute(
                "INSERT INTO user_devices (username, ip, node, last_seen) VALUES (?,?,?,?) "
                "ON CONFLICT(username, ip) DO UPDATE SET last_seen=excluded.last_seen, "
                "node=excluded.node", (str(uname)[:64], ip, node, now))
            added += 1
    DB.execute("DELETE FROM user_devices WHERE last_seen < ?", (now - 6 * 3600,))
    DB.commit()
    over = []
    try:
        over = await check_device_limits(request.app["bot"], list(users.keys()))
    except Exception as e:
        print("device limits check error:", repr(e), flush=True)
    return web.json_response({"ok": True, "saved": added, "over": over})


async def api_web_devices(request):
    """Сколько устройств подключено по веб-заказу (для страницы заказа)."""
    token = request.query.get("t", "")
    o = web_order(token)
    if not o or not o.get("mz_user"):
        return web.json_response({"ok": False}, status=404)
    return web.json_response({
        "ok": True,
        "limit": devices_limit_for(o["mz_user"]),
        "used": devices_used(o["mz_user"]),
        "list": devices_list(o["mz_user"]),
    })


DEVICE_RESET_COOLDOWN = 3600   # сброс списка устройств не чаще раза в час
_DEVICE_REFUSE_NOTICE = {}     # чтобы не спамить клиенту при каждой попытке


def sub_gate(username, request):
    """Проверка лимита при ВЫДАЧЕ подписки.

    Если клиент присылает HWID — считаем по hardware-id (точно). Иначе по IP за 15 минут.
    Известному устройству подписка обновляется всегда, новому — только при свободном месте.
    """
    try:
        limit = devices_limit_for(username)
        hwid = request_hwid(request)
        if hwid:
            cnt = hwid_used(username)
            known = DB.execute(
                "SELECT 1 FROM hwid_devices WHERE username=? AND hwid=?",
                (username, hwid)).fetchone()
            return (True, cnt, limit) if (known or cnt < limit) else (False, cnt, limit)
        # без HWID: считаем только по IP
        used = int(DB.execute(
            "SELECT COUNT(DISTINCT ip) FROM user_devices WHERE username=? AND last_seen>=?",
            (username, int(time.time()) - DEVICE_WINDOW)).fetchone()[0] or 0)
        if used < limit:
            return True, used, limit
        ip = device_client_ip(request)
        if not ip:
            return True, used, limit
        known = DB.execute(
            "SELECT 1 FROM user_devices WHERE username=? AND ip=? AND last_seen>=?",
            (username, ip, int(time.time()) - DEVICE_WINDOW)).fetchone()
        return (bool(known), used, limit)
    except Exception as e:
        print("sub_gate error:", repr(e), flush=True)
        return True, 0, 1


def device_limit_response(used, limit):
    """Ответ клиенту, когда лимит исчерпан: клиент покажет ошибку подписки."""
    msg = (
        f"DAG VPN: достигнут лимит устройств ({used} из {limit}).\n"
        f"Отключите лишнее устройство в приложении или сбросьте список устройств в боте.\n"
        f"Тариф можно повысить — в боте или на сайте 45.15.152.206/kupit.html\n"
    )
    return web.Response(text=msg, status=403,
                        content_type="text/plain", charset="utf-8",
                        headers={"Cache-Control": "no-store"})


async def notify_device_refused(bot, username, used, limit):
    """Говорим клиенту в Telegram, почему новое устройство не подключилось (не чаще раза в час)."""
    if not username.startswith("u"):
        return
    now = int(time.time())
    if now - _DEVICE_REFUSE_NOTICE.get(username, 0) < 3600:
        return
    _DEVICE_REFUSE_NOTICE[username] = now
    try:
        tg_id = int(username[1:])
        await bot.send_message(
            tg_id,
            f"🚫 Новое устройство не подключилось: достигнут лимит по тарифу ({used} из {limit}).\n\n"
            f"Что сделать:\n"
            f"• отключите подписку на ненужном устройстве;\n"
            f"• или сбросьте список устройств в боте (кнопка «Устройства»);\n"
            f"• или смените тариф — на старших больше устройств.",
        )
    except Exception as e:
        print("device refuse notice error:", repr(e), flush=True)


async def api_devices_reset(request):
    """Сброс списка устройств (нужен, если оператор сменил IP и старые записи мешают)."""
    uid = validate_init_data(request.headers.get("X-Tg-Init-Data", ""))
    if not uid:
        return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
    username = f"u{uid}"
    now = int(time.time())
    row = DB.execute("SELECT last_sent FROM device_notices WHERE username=?", (username,)).fetchone()
    last = int(row[0] or 0) if row else 0
    key = f"reset:{username}"
    last_reset = _DEVICE_REFUSE_NOTICE.get(key, 0)
    if now - last_reset < 3600 and last_reset:
        return web.json_response({"ok": False, "error": "Сбросить можно раз в час"}, status=429)
    _DEVICE_REFUSE_NOTICE[key] = now
    DB.execute("DELETE FROM user_devices WHERE username=?", (username,))
    DB.execute("DELETE FROM hwid_devices WHERE username=?", (username,))
    DB.commit()
    print("devices reset:", username, flush=True)
    return web.json_response({"ok": True, "limit": devices_limit_for(username)})


# Атомарный захват платежа: гарантирует ровно одну активацию, даже если webhook
# и опрос мини-аппа придут одновременно (иначе клиент получил бы две подписки и два сообщения).
DB.execute("""CREATE TABLE IF NOT EXISTS pay_claims (
    tx TEXT PRIMARY KEY,
    ts INTEGER
)""")
DB.commit()


def claim_tx(tx):
    if not tx:
        return True
    try:
        DB.execute("INSERT INTO pay_claims (tx, ts) VALUES (?,?)", (str(tx)[:120], int(time.time())))
        DB.commit()
        return True
    except sqlite3.IntegrityError:
        DB.rollback()
        return False


def release_tx(tx):
    try:
        DB.execute("DELETE FROM pay_claims WHERE tx=?", (str(tx)[:120],))
        DB.commit()
    except Exception:
        pass


# ---- HWID: точный учёт устройств, если клиент присылает hardware-id ----
DB.execute("""CREATE TABLE IF NOT EXISTS hwid_devices (
    username TEXT NOT NULL,
    hwid TEXT NOT NULL,
    os TEXT,
    model TEXT,
    last_seen INTEGER,
    PRIMARY KEY (username, hwid)
)""")
DB.commit()

HWID_ALIVE = 30 * 86400  # устройство считаем «своим», если появлялось за 30 дней


def request_hwid(request):
    for name in ("X-Hwid", "X-HWID", "X-Device-Id"):
        v = (request.headers.get(name) or "").strip()
        if v:
            return v[:64]
    return ""


def note_hwid(username, request):
    hwid = request_hwid(request)
    if not hwid:
        return
    try:
        os_ = (request.headers.get("X-Ver-OS") or request.headers.get("X-Device-OS") or "")[:32]
        model = (request.headers.get("X-Device-Model") or "")[:40]
        DB.execute(
            "INSERT INTO hwid_devices (username, hwid, os, model, last_seen) VALUES (?,?,?,?,?) "
            "ON CONFLICT(username, hwid) DO UPDATE SET last_seen=excluded.last_seen, "
            "os=COALESCE(NULLIF(excluded.os,''), hwid_devices.os), "
            "model=COALESCE(NULLIF(excluded.model,''), hwid_devices.model)",
            (username, hwid, os_, model, int(time.time())))
        DB.commit()
        print("hwid:", username, (model or os_ or "-"), flush=True)
    except Exception as e:
        print("note_hwid error:", repr(e), flush=True)


def hwid_used(username):
    try:
        row = DB.execute("SELECT COUNT(*) FROM hwid_devices WHERE username=? AND last_seen>=?",
                         (username, int(time.time()) - HWID_ALIVE)).fetchone()
        return int(row[0] or 0) if row else 0
    except Exception:
        return 0


async def start_api(bot):
    app = web.Application()
    app["bot"] = bot
    app.router.add_get("/app/api/me", api_me)
    app.router.add_post("/app/api/invoice", api_invoice)
    app.router.add_post("/app/api/free-trial", api_free_trial)
    app.router.add_get("/app/api/ref", api_ref)
    app.router.add_get("/app/api/servers", api_servers)
    app.router.add_post("/app/api/track", api_track)
    app.router.add_get("/app/api/stats", api_stats)
    app.router.add_post("/app/api/platega/callback", api_platega_callback)
    app.router.add_post("/app/api/platega-pay", api_platega_pay)
    app.router.add_post("/app/api/platega-check", api_platega_check)
    app.router.add_get("/app/api/sub/{token}", api_sub)
    app.router.add_get("/app/api/subw/{token}", api_subw)
    app.router.add_get("/app/api/web/tariffs", api_web_tariffs)
    app.router.add_post("/app/api/web/order", api_web_order)
    app.router.add_post("/app/api/web/crypto-tx", api_web_crypto_tx)
    app.router.add_get("/app/api/web/status", api_web_status)
    app.router.add_get("/app/api/web/qr", api_web_qr)
    app.router.add_post("/app/api/web/recover", api_web_recover)
    app.router.add_post("/app/api/node-devices", api_node_devices)
    app.router.add_get("/app/api/web/devices", api_web_devices)
    app.router.add_post("/app/api/devices/reset", api_devices_reset)
    app.router.add_post("/app/api/notify", api_notify)
    app.router.add_get("/app/api/wallets", api_wallets)
    app.router.add_post("/app/api/topup", api_topup)
    app.router.add_get("/app/api/price", api_price)
    app.router.add_post("/app/api/pay-balance", api_pay_balance)
    app.router.add_post("/app/api/crypto-pay", api_crypto_pay)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, os.environ.get("BOT_HOST", "127.0.0.1"), 8081)
    await site.start()


async def main():
    bot = Bot(token=BOT_TOKEN)
    dp.include_router(router)
    await start_api(bot)
    # Кнопка «Приложение» слева от поля ввода (как у конкурентов)
    try:
        await bot.set_chat_menu_button(
            menu_button=MenuButtonWebApp(
                text="Приложение",
                web_app=WebAppInfo(url="https://45.15.152.206/app/?v=3"),
            )
        )
        print("menu button set", flush=True)
    except Exception as e:
        print("menu button error:", repr(e), flush=True)
    asyncio.create_task(token_refresher())
    asyncio.create_task(health_monitor(bot))
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
