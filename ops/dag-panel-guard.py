#!/usr/bin/env python3
"""Предохранитель панели Marzban (i5).

Зачем: узел может застрять в `connecting`/`error` — ядро узла не поднимается.

История: раньше при любом застрявшем узле перезапускалась ПАНЕЛЬ. На практике это
делало хуже: новая панель забирала управление ядром у старого соединения, ядро
останавливалось ("Xray core stopped"), и клиенты отваливались. 11.12.2026 такой
цикл дал два перезапуска подряд и ~11 минут без service на узле.

Теперь:
  1. панель не отвечает по HTTP      → перезапуск панели (как раньше);
  2. узел застрял                    → сначала POST /api/node/{id}/reconnect;
  3. застрял дольше RESTART_MIN (12 мин) после переподключений → перезапуск панели;
  4. кулдаун на перезапуск, отдельный лимит на переподключения.

Статусы узлов читаем прямо из БД (без токена, только чтение). Токен нужен только
для переподключения — берём из /opt/marzban/.env.
"""
import json
import os
import sqlite3
import subprocess
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone

DB = '/var/lib/marzban/db.sqlite3'
PANEL = 'http://127.0.0.1:8000/'
CONTAINER = 'marzban-marzban-1'
STATE = '/var/lib/dag-guard/state.json'
LOG = '/var/log/dag-panel-guard.log'
ENV_FILE = '/opt/marzban/.env'
CREDS_FILE = '/etc/dag-guard.env'   # PANEL_USER / PANEL_PASS, chmod 600
ERROR_MIN = 3          # через сколько минут «не connected» начинаем переподключать
RESTART_MIN = 12       # через сколько минут перезапускаем панель
COOLDOWN = 600         # не чаще перезапуска раз в 10 минут
RECONNECT_EVERY = 90   # не чаще переподключения раз в 90 секунд на узел


def log(msg):
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}"
    print(line, flush=True)
    try:
        with open(LOG, 'a', encoding='utf-8') as f:
            f.write(line + '\n')
    except Exception:
        pass


def load_state():
    try:
        return json.load(open(STATE))
    except Exception:
        return {}


def save_state(s):
    try:
        os.makedirs(os.path.dirname(STATE), exist_ok=True)
        json.dump(s, open(STATE, 'w'))
    except Exception:
        pass


def panel_http_ok():
    try:
        with urllib.request.urlopen(PANEL, timeout=8) as r:
            return r.status in (200, 301, 302, 401, 403)
    except Exception:
        return False


def node_rows():
    """[(id, name, status, epoch_последнего_изменения), ...]"""
    out = []
    try:
        c = sqlite3.connect(f'file:{DB}?mode=ro', uri=True, timeout=10)
        for nid, name, status, changed in c.execute(
                'select id, name, status, last_status_change from nodes'):
            ts = 0.0
            if changed:
                try:
                    ts = datetime.strptime(str(changed)[:19], '%Y-%m-%d %H:%M:%S') \
                        .replace(tzinfo=timezone.utc).timestamp()
                except Exception:
                    ts = 0.0
            out.append((nid, name, status, ts))
        c.close()
    except Exception as e:
        log(f'БД недоступна: {e}')
    return out


def env_val(key, path=ENV_FILE):
    try:
        for line in open(path, encoding='utf-8'):
            line = line.strip()
            if line.startswith(key + '='):
                return line.split('=', 1)[1].strip().strip('"').strip("'")
    except Exception:
        pass
    return ''


def panel_creds():
    """Логин/пароль админа панели.

    Приоритет: /etc/dag-guard.env (PANEL_USER/PANEL_PASS, chmod 600) — так как в
    /opt/marzban/.env панели этих ключей нет; затем SUDO_USERNAME/SUDO_PASSWORD.
    """
    u = env_val('PANEL_USER', CREDS_FILE) or env_val('SUDO_USERNAME')
    p = env_val('PANEL_PASS', CREDS_FILE) or env_val('SUDO_PASSWORD')
    return u, p


def api_token():
    user, pwd = panel_creds()
    if not user or not pwd:
        return ''
    try:
        body = urllib.parse.urlencode({'username': user, 'password': pwd}).encode()
        with urllib.request.urlopen(PANEL + 'api/admin/token', data=body, timeout=12) as r:
            return json.load(r).get('access_token', '')
    except Exception as e:
        log(f'  токен панели не получен: {repr(e)[:90]}')
        return ''


def api_post(path, token, timeout=20):
    try:
        req = urllib.request.Request(PANEL + path.lstrip('/'), data=b'', method='POST',
                                     headers={'Authorization': 'Bearer ' + token})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status in (200, 201, 204)
    except Exception as e:
        log(f'  {path}: {repr(e)[:90]}')
        return False


def restart(reason):
    log(f'ПЕРЕЗАПУСК ПАНЕЛИ: {reason}')
    subprocess.run(['docker', 'restart', CONTAINER], capture_output=True, timeout=180)
    time.sleep(20)
    for _nid, name, status, _ts in node_rows():
        log(f'  после рестарта: {name}={status}')


def main():
    st = load_state()
    now = time.time()

    # 1. Панель не отвечает — тут перезапуск оправдан
    if not panel_http_ok():
        if now - st.get('last_restart', 0) < COOLDOWN:
            log('панель не отвечает, кулдаун активен — ждём')
        else:
            restart('панель не отвечает по HTTP')
            st['last_restart'] = now
            save_state(st)
        return

    # 2. Панель жива — смотрим узлы
    stuck = []
    for nid, name, status, ts in node_rows():
        if status == 'connected' or not ts:
            continue
        mins = (now - ts) / 60.0
        if mins >= ERROR_MIN:
            stuck.append((nid, name, status, mins))

    if not stuck:
        if st.pop('stuck_since', None):
            save_state(st)
        log('ok')
        return

    desc = ', '.join(f'{n}={s} {m:.0f}мин' for _i, n, s, m in stuck)

    # 3. Сначала пробуем переподключить узлы — это не рвёт клиентов
    tok = api_token()
    reconnects = st.get('reconnects', {})
    tried = False
    if tok:
        for nid, name, _status, _mins in stuck:
            if now - reconnects.get(str(nid), 0) < RECONNECT_EVERY:
                continue
            log(f'ПЕРЕПОДКЛЮЧЕНИЕ узла {name}')
            api_post(f'api/node/{nid}/reconnect', tok)
            reconnects[str(nid)] = now
            tried = True
        st['reconnects'] = reconnects
        save_state(st)

    # 4. Если висит слишком долго — перезапускаем панель
    since = st.get('stuck_since') or now
    st['stuck_since'] = since
    save_state(st)
    stuck_mins = (now - since) / 60.0

    if stuck_mins < RESTART_MIN:
        log(f'застряли ({desc}){", переподключение отправлено" if tried else ""} — ждём, '
            f'{stuck_mins:.0f}/{RESTART_MIN} мин')
        return

    if now - st.get('last_restart', 0) < COOLDOWN:
        log(f'застряли ({desc}) {stuck_mins:.0f}мин, кулдаун активен')
        return

    restart(f'узлы застряли {stuck_mins:.0f} мин: ' + desc)
    st['last_restart'] = now
    st.pop('stuck_since', None)
    save_state(st)


if __name__ == '__main__':
    main()
