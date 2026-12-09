#!/usr/bin/env python3
"""Агент ноды: считает устройства (уникальные IP) по каждому пользователю из access-лога Xray
и отправляет сводку боту.

Запуск по таймеру каждые 5 минут. Логи читаются только на чтение, ничего не меняем.
"""
import json
import os
import re
import subprocess
import time
import urllib.request

LOG = '/var/lib/marzban-node/logs/access.log'
BOT = os.environ.get('DEVICES_BOT_URL', 'http://100.122.104.87:8081/app/api/node-devices')
TOKEN = os.environ.get('WATCHDOG_TOKEN', '')
NODE = os.environ.get('DEVICES_NODE', 'unknown')
WINDOW = int(os.environ.get('DEVICES_WINDOW', '900'))     # окно актуальности, сек
TAIL_BYTES = 8 * 1024 * 1024                              # сколько читать с конца файла

# 2026/12/09 16:44:51.148300 from 185.78.114.137:51326 accepted tcp:... email: 2.u6538563471
LINE = re.compile(
    r'^(\d{4}/\d\d/\d\d \d\d:\d\d:\d\d)\.\d+\s+from\s+([0-9a-fA-F.:]+):\d+\s+.*email:\s*(\S+)')

# Локальные/служебные адреса не считаем устройством
SKIP = ('127.', '10.', '192.168.', '172.16.', '172.17.', '172.18.', '172.19.',
        '172.2', '172.30.', '172.31.', '::1', 'fd', 'fe80')


def read_tail(path, nbytes):
    try:
        size = os.path.getsize(path)
        with open(path, 'rb') as f:
            if size > nbytes:
                f.seek(size - nbytes)
                f.readline()          # отбросить обрезанную строку
            return f.read().decode('utf-8', errors='replace')
    except Exception as e:
        print('read log failed:', repr(e), flush=True)
        return ''


def main():
    if not TOKEN:
        print('WATCHDOG_TOKEN не задан — отправка невозможна', flush=True)
        return
    raw = read_tail(LOG, TAIL_BYTES)
    if not raw:
        print('лог пуст или недоступен:', LOG, flush=True)
        return

    cutoff = time.time() - WINDOW
    users = {}
    lines = 0
    for line in raw.splitlines():
        m = LINE.match(line)
        if not m:
            continue
        stamp, ip, email = m.groups()
        try:
            ts = time.mktime(time.strptime(stamp, '%Y/%m/%d %H:%M:%S'))
        except Exception:
            continue
        if ts < cutoff:
            continue
        if ip.startswith(SKIP):
            continue
        # email вида "2.u6538563471" -> username после точки
        uname = email.split('.', 1)[1] if '.' in email else email
        users.setdefault(uname, set()).add(ip)
        lines += 1

    payload = {
        'node': NODE,
        'window': WINDOW,
        'users': {u: sorted(ips) for u, ips in users.items()},
    }
    body = json.dumps(payload).encode()
    req = urllib.request.Request(BOT, data=body, method='POST',
                                 headers={'Content-Type': 'application/json',
                                          'X-Watchdog-Token': TOKEN})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            resp = r.read().decode(errors='replace')[:120]
        print(f'ok: строк {lines}, пользователей {len(users)} → {resp}', flush=True)
    except Exception as e:
        print('send failed:', repr(e), flush=True)


if __name__ == '__main__':
    main()
