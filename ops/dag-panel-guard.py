#!/usr/bin/env python3
"""Предохранитель панели Marzban (i5).

Проблема: если health-check панели залипает или узел застревает в error,
ядро узла не поднимается, и лечится это перезапуском ПАНЕЛИ (не узла).

Раз в 2 минуты:
  * статусы узлов читаем прямо из БД (без токена, только чтение);
  * узел не `connected` дольше ERROR_MIN минут → перезапуск панели;
  * панель не отвечает по HTTP → перезапуск панели;
  * кулдаун, чтобы не устраивать цикл рестартов.
"""
import json
import os
import sqlite3
import subprocess
import time
import urllib.request
from datetime import datetime, timezone

DB = '/var/lib/marzban/db.sqlite3'
PANEL = 'http://127.0.0.1:8000/'
CONTAINER = 'marzban-marzban-1'
STATE = '/var/lib/dag-guard/state.json'
LOG = '/var/log/dag-panel-guard.log'
ERROR_MIN = 3
COOLDOWN = 600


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
    """[(name, status, epoch_последнего_изменения), ...]"""
    out = []
    try:
        c = sqlite3.connect(f'file:{DB}?mode=ro', uri=True, timeout=10)
        for name, status, changed in c.execute(
                'select name, status, last_status_change from nodes'):
            ts = 0.0
            if changed:
                try:
                    ts = datetime.strptime(str(changed)[:19], '%Y-%m-%d %H:%M:%S') \
                        .replace(tzinfo=timezone.utc).timestamp()
                except Exception:
                    ts = 0.0
            out.append((name, status, ts))
        c.close()
    except Exception as e:
        log(f'БД недоступна: {e}')
    return out


def restart(reason):
    log(f'ПЕРЕЗАПУСК ПАНЕЛИ: {reason}')
    subprocess.run(['docker', 'restart', CONTAINER], capture_output=True, timeout=180)
    time.sleep(20)
    for name, status, _ in node_rows():
        log(f'  после рестарта: {name}={status}')


def main():
    st = load_state()
    now = time.time()

    if not panel_http_ok():
        if now - st.get('last_restart', 0) < COOLDOWN:
            log('панель не отвечает, кулдаун активен — ждём')
        else:
            restart('панель не отвечает по HTTP')
            st['last_restart'] = now
            save_state(st)
        return

    stuck = []
    for name, status, ts in node_rows():
        if status == 'connected' or not ts:
            continue
        mins = (now - ts) / 60.0
        if mins >= ERROR_MIN:
            stuck.append(f'{name}={status} {mins:.0f}мин')

    if not stuck:
        log('ok')
        return

    if now - st.get('last_restart', 0) < COOLDOWN:
        log(f'застряли ({", ".join(stuck)}), кулдаун активен')
        return

    restart('узлы застряли: ' + ', '.join(stuck))
    st['last_restart'] = now
    save_state(st)


if __name__ == '__main__':
    main()
