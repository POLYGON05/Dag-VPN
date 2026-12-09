#!/usr/bin/env python3
"""Ежедневный дайджест DAG VPN — отправляет в бот сводку раз в сутки."""
import os
import re
import sqlite3
import time

import httpx

BOT_BASE = os.environ.get("BOT_BASE_URL", "http://100.122.104.87:8081")  # бот живёт на Финляндии
NOTIFY_API = BOT_BASE + "/app/api/notify"
TOKEN = os.environ.get("WATCHDOG_TOKEN", "")


def env_of(path):
    d = {}
    try:
        for line in open(path, encoding="utf-8"):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                d[k.strip()] = v.strip().strip('"')
    except Exception:
        pass
    return d


def notify(text):
    httpx.post(NOTIFY_API, json={"text": text},
               headers={"X-Watchdog-Token": TOKEN}, timeout=10)


env = env_of("/opt/dagbot/.env")
url = env.get("MARZBAN_URL", "http://127.0.0.1:8000").rstrip("/")
r = httpx.post(url + "/api/admin/token",
               data={"username": env.get("MARZBAN_USER", "admin"),
                     "password": env.get("MARZBAN_PASS", "")}, timeout=15)
h = {"Authorization": "Bearer " + r.json()["access_token"]}

users = httpx.get(url + "/api/users?limit=1000", headers=h, timeout=20).json()
ul = users.get("users", users)
active = [u for u in ul if u.get("status") == "active"]
expire_soon = [u for u in active if 0 < (int(u.get("expire") or 0) - time.time()) < 3 * 86400]
total_tb = round(sum(int(u.get("used_traffic") or 0) for u in ul) / 1024**4, 2)

nodes = httpx.get(url + "/api/nodes", headers=h, timeout=15).json()
node_lines = "\n".join(f"• {n.get('name')}: {n.get('status')}" for n in nodes)

# Устройства: у кого сейчас подключено больше, чем допускает тариф
dev_lines = ""
try:
    db = sqlite3.connect("/opt/dagbot/bot.db")
    rows = db.execute(
        "SELECT username, COUNT(DISTINCT ip) AS n FROM user_devices "
        "WHERE last_seen >= ? GROUP BY username HAVING n > 1 ORDER BY n DESC LIMIT 8",
        (int(time.time()) - 900,)).fetchall()
    db.close()
    if rows:
        dev_lines = "\n🖥 Много устройств (проверьте): " + ", ".join(
            f"{u} — {n}" for u, n in rows) + "\n"
except Exception:
    pass

text = (
    "📊 <b>DAG VPN — суточный дайджест</b>\n\n"
    f"👥 Клиенты: <b>{len(ul)}</b> всего, <b>{len(active)}</b> активных\n"
    f"📦 Трафик: <b>{total_tb} ТБ</b> суммарно\n"
    f"⏳ Заканчиваются (&lt;3 дней): <b>{len(expire_soon)}</b>\n"
    f"{dev_lines}\n"
    f"🖥 Узлы:\n{node_lines}\n\n"
    f"Проверки (панель/ядро/выходы/DNS/source IP) — каждые 5 мин. "
    f"Сбои приходят отдельными алертами."
)
notify(text)
print("digest sent")
