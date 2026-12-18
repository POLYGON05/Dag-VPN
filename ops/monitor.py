#!/usr/bin/env python3
"""DAG VPN — сторож (systemd-таймер, каждые 5 минут).

Панель переехала на i5: проверяем её по Tailscale-мосту (socat 100.125.219.11:8001).
Ядро 8443 на Швеции теперь поднимает УЗЕЛ (marzban-node), а не панель.
Панель НЕ перезапускаем локально (контейнер панели на Швеции остановлен).
"""
import json
import os
import re
import subprocess
import time

import httpx

LOG = "/var/log/dag-monitor.log"
STATE_FILE = "/var/lib/dag-monitor/state.json"
BOT_BASE = os.environ.get("BOT_BASE_URL", "http://100.122.104.87:8081")  # бот живёт на Финляндии
NOTIFY_API = BOT_BASE + "/app/api/notify"
TOKEN = os.environ.get("WATCHDOG_TOKEN", "")

PANEL_URL = os.environ.get("PANEL_URL", "http://100.125.219.11:8001/")
EXPECTED_SOURCE_IP = os.environ.get("EXPECTED_SOURCE_IP", "45.15.152.206")
# Домен dagvpn.pro заблокирован 18.12.2026 (A-записи удалены из зоны REG.RU) —
# весь сервис переведён на доступ по IP 45.15.152.206. DNS-проверку выключаем:
# проверять нечего, домена больше нет.
DOMAINS = {}
# Выходы для проверки: "имя" (проверять локально) или "имя=хост" (по SSH).
# Задаётся через env EXITS, например: EXITS=finland  или  EXITS=finland,sweden=138.124.34.53
def _exits_from_env():
    raw = os.environ.get("EXITS", "")
    out = {}
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        if "=" in part:
            k, _, v = part.partition("=")
            out[k.strip()] = v.strip() or None
        else:
            out[part] = None
    return out

EXITS = _exits_from_env() or {"finland": None}
LOCAL_NODE_ADDR = os.environ.get("LOCAL_NODE_ADDR", "45.15.152.206")
NODE_ERROR_MIN = 10
EXIT_FAIL_RESTART = 2
CHECK_URL = "https://www.google.com/"
# Heartbeat бота: 401 на /api/me без авторизации — это нормальный ответ живого бота
BOT_URL = BOT_BASE + "/app/api/me"
BOT_FAIL_RESTART = 2


def log(msg):
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}"
    print(line, flush=True)
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def notify(text):
    try:
        httpx.post(NOTIFY_API, json={"text": text},
                   headers={"X-Watchdog-Token": TOKEN}, timeout=10)
    except Exception as e:
        log(f"notify failed: {e}")


def load_state():
    try:
        return json.load(open(STATE_FILE))
    except Exception:
        return {}


def save_state(s):
    try:
        os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
        json.dump(s, open(STATE_FILE, "w"))
    except Exception:
        pass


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


def marzban_token():
    env = env_of("/opt/dagbot/.env")
    url = env.get("MARZBAN_URL", "http://127.0.0.1:8000").rstrip("/")
    try:
        r = httpx.post(url + "/api/admin/token",
                       data={"username": env.get("MARZBAN_USER", "admin"),
                             "password": env.get("MARZBAN_PASS", "")}, timeout=10)
        return url, {"Authorization": "Bearer " + r.json()["access_token"]}
    except Exception:
        return None, None


def ssh(host, cmd, timeout=30):
    try:
        r = subprocess.run(
            ["ssh", "-i", "/root/.ssh/id_ed25519", "-o", "StrictHostKeyChecking=no",
             "-o", "ConnectTimeout=10", f"root@{host}", cmd],
            capture_output=True, text=True, timeout=timeout)
        return r.stdout.strip(), r.stderr.strip()
    except Exception as e:
        return "", str(e)


def check_panel_core():
    """Панель на i5 (через мост) + ядро узла 8443 на Швеции. Только алерт."""
    panel = subprocess.run(
        ["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}", "-m", "10", PANEL_URL],
        capture_output=True, text=True).stdout.strip()
    core = subprocess.run(["bash", "-c", "ss -tln | grep -c ':8443 '"],
                          capture_output=True, text=True).stdout.strip()
    state = load_state()
    ok = panel in ("200", "301", "302", "307", "308") and core and int(core) >= 1
    if ok:
        if state.pop("panel_down", None):
            notify("✅ Панель снова отвечает")
            save_state(state)
        log(f"panel={panel} core={core}")
        return
    since = state.get("panel_down")
    if since is None:
        state["panel_down"] = time.time()
        save_state(state)
        notify(f"⚠️ Панель не отвечает (i5 http={panel or 'timeout'}, ядро 8443={core}). "
               f"Проверьте: ssh на i5 → cd /opt/marzban && docker compose up -d")
    log(f"PANEL DOWN panel={panel} core={core}")


def check_nodes():
    url, h = marzban_token()
    if not url:
        return
    try:
        nodes = httpx.get(url + "/api/nodes", headers=h, timeout=10).json()
    except Exception as e:
        log(f"nodes api: {e}")
        return
    state = load_state()
    for n in nodes:
        nid = n.get("name") or n.get("id")
        status = n.get("status")
        addr = n.get("address")
        key = f"node_err_{nid}"
        if status in ("connected", "disabled"):
            if key in state:
                del state[key]
                notify(f"✅ Узел «{nid}» снова connected")
            continue
        since = state.get(key)
        if since is None:
            state[key] = time.time()
            notify(f"⚠️ Узел «{nid}» в статусе «{status}». Слежу, перезапущу при затяжном сбое.")
        elif time.time() - since > NODE_ERROR_MIN * 60:
            # Перезапускаем ТОЛЬКО локальную ноду. Раньше здесь сравнивался
            # захардкоженный IP Швеции: на Финляндии это приводило к тому, что
            # падение УДАЛЁННОГО узла перезапускало локальную ноду и рвало
            # клиентов каждые 15 минут. Чужой узел не трогаем — только алертим.
            if addr and addr == LOCAL_NODE_ADDR:
                log(f"node {nid} error > {NODE_ERROR_MIN}мин — рестарт локальной ноды")
                notify(f"🔄 Сторож: локальный узел «{nid}» в «error» дольше "
                       f"{NODE_ERROR_MIN} мин. Перезапускаю…")
                subprocess.run(["docker", "restart", "marzban-node"],
                               capture_output=True, timeout=120)
            else:
                # Чужой узел (например, упавший хостинг) не трогаем — только алерт,
                # и не чаще раза в 6 часов, иначе это превращается в спам в Telegram.
                alert_key = f"node_alert_{nid}"
                if time.time() - float(state.get(alert_key, 0)) > 6 * 3600:
                    log(f"node {nid} ({addr}) error > {NODE_ERROR_MIN}мин — удалённый, только алерт")
                    notify(f"⚠️ Узел «{nid}» ({addr}) не отвечает дольше {NODE_ERROR_MIN} мин. "
                           f"Скорее всего проблема на стороне хостера — проверьте сервер.")
                    state[alert_key] = time.time()
            state[key] = time.time()
    save_state(state)


def check_exits():
    """Проверка «клиент реально может выйти в интернет» через каждый выход.

    Это главный признак живой ноды: если выход не работает FAIL_RESTART раз
    подряд — перезапускаем ядро узла (health-check панели этого больше не делает).
    """
    state = load_state()
    for name, host in EXITS.items():
        if host:
            code, _ = ssh(host, f"curl -s -o /dev/null -w '%{{http_code}}' -m 12 {CHECK_URL}")
        else:
            code = subprocess.run(
                ["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}", "-m", "12", CHECK_URL],
                capture_output=True, text=True).stdout.strip()
        ok = code in ("200", "301", "302", "307", "308")
        log(f"exit {name}: {code}")
        key = f"exit_fail_{name}"
        if ok:
            if state.pop(key, None):
                notify(f"✅ Выход «{name}» снова работает")
            continue

        fails = state.get(key, 0) + 1
        state[key] = fails
        notify(f"⚠️ Выход «{name}» не открывает интернет ({CHECK_URL} → {code or 'timeout'}), "
               f"попытка {fails}/{EXIT_FAIL_RESTART}")
        if fails >= EXIT_FAIL_RESTART:
            log(f"exit {name}: рестарт ядра узла после {fails} сбоев")
            if host:
                ssh(host, "docker restart marzban-node")
            else:
                subprocess.run(["docker", "restart", "marzban-node"],
                               capture_output=True, timeout=180)
            state[key] = 0
            notify(f"🔄 Сторож: перезапустил ядро узла «{name}»")
    save_state(state)


def check_bot():
    """Heartbeat: жив ли сам бот. Падение бота = нет продаж, ключей и поддержки."""
    state = load_state()
    code = subprocess.run(
        ["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}", "-m", "8", BOT_URL],
        capture_output=True, text=True).stdout.strip()
    ok = code in ("200", "401", "403")
    key = "bot_down"
    if ok:
        if state.pop(key, None):
            notify("✅ Бот снова отвечает")
            save_state(state)
        log(f"bot: ok ({code})")
        return
    fails = state.get(key, 0) + 1
    state[key] = fails
    save_state(state)
    log(f"BOT DOWN code={code or 'timeout'} ({fails}/{BOT_FAIL_RESTART})")
    notify(f"⚠️ Бот не отвечает ({code or 'timeout'}), попытка {fails}/{BOT_FAIL_RESTART}")
    if fails >= BOT_FAIL_RESTART:
        subprocess.run(["systemctl", "restart", "dag-bot"], capture_output=True, timeout=120)
        state[key] = 0
        save_state(state)
        notify("🔄 Сторож: перезапустил бота (dag-bot)")


def _doh_a(dom):
    """A-записи через Google DoH. Локальный резолвер кэширует старый IP до суток
    (TTL 86400), из-за чего проверка ложно срабатывала после переключения DNS."""
    # Cloudflare DoH обновляется быстрее, чем Google (кэш Google держал старый IP до 6 ч)
    for url, hdrs in (
        ("https://cloudflare-dns.com/dns-query", {"accept": "application/dns-json"}),
        ("https://dns.google/resolve", {}),
    ):
        try:
            r = httpx.get(url, params={"name": dom, "type": "A"}, headers=hdrs, timeout=8)
            d = r.json()
            ans = [a.get("data", "") for a in (d.get("Answer") or []) if a.get("type") == 1]
            if ans:
                return ans
        except Exception:
            continue
    return None


def _zone_a(dom, ns="ns1.reg.ru"):
    """A-записи прямо с авторитетного сервера зоны. Кэши публичных резолверов
    расходятся (Google/Cloudflare держат старый IP до 6 ч), а конфигурация зоны
    видна здесь сразу."""
    try:
        out = subprocess.run(["dig", "+short", "+time=5", "+tries=1", "A", dom, "@" + ns],
                             capture_output=True, text=True, timeout=15).stdout
        ips = [l.strip() for l in out.splitlines() if re.match(r"^\d+\.\d+\.\d+\.\d+$", l.strip())]
        if ips:
            return ips
    except Exception:
        pass
    return None


def check_dns():
    for dom, expect in DOMAINS.items():
        ips = _zone_a(dom)
        if ips is None:  # dig недоступен — DoH
            ips = _doh_a(dom)
        if ips is None:  # и это не сработало — системный резолвер
            try:
                out = subprocess.run(["getent", "hosts", dom], capture_output=True, text=True).stdout.strip()
                ips = re.findall(r"\d+\.\d+\.\d+\.\d+", out)
            except Exception:
                ips = []
        if expect not in (ips or []):
            # алерт про DNS не чаще раза в 6 часов на домен, пока DNS не переключён
            key = f"dns_alert_{dom}"
            st = load_state()
            if time.time() - float(st.get(key, 0)) > 6 * 3600:
                notify(f"⚠️ DNS: {dom} → {ips or 'не резолвится'} (ожидал {expect})")
                st[key] = time.time()
                save_state(st)
            log(f"dns {dom}: НЕ СОВПАДАЕТ ({ips or 'не резолвится'})")
        else:
            log(f"dns {dom}: ok")


def check_site():
    """Сайт по IP + валидность IP-сертификата Let's Encrypt (shortlived, ~6 дней).
    Если сертификат не продлился — curl упадёт (000), и мы узнаем раньше клиентов."""
    try:
        out = subprocess.run(
            ["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}", "-m", "10",
             "https://45.15.152.206/"],
            capture_output=True, text=True).stdout.strip()
    except Exception:
        out = ""
    if out == "200":
        log("site https: ok")
        return
    st = load_state()
    key = "site_alert"
    if time.time() - float(st.get(key, 0)) > 6 * 3600:
        notify(f"⚠️ Сайт https://45.15.152.206/ не отвечает (код {out or 'нет'}) — "
               f"проверьте сертификат IP / Caddy")
        st[key] = time.time()
        save_state(st)
    log(f"site https: FAIL ({out or 'нет'})")


def check_source_ip():
    ip = subprocess.run(["curl", "-4", "-s", "-m", "8", "https://ifconfig.me"],
                        capture_output=True, text=True).stdout.strip()
    if ip != EXPECTED_SOURCE_IP:
        notify(f"⚠️ Исходящий IP сервера: {ip} (ожидал {EXPECTED_SOURCE_IP})")
    else:
        log(f"source ip: ok ({ip})")


if __name__ == "__main__":
    check_panel_core()
    check_nodes()
    check_exits()
    check_bot()
    check_dns()
    check_site()
    check_source_ip()
