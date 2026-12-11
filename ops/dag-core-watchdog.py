#!/usr/bin/env python3
"""Сторож ядра на ноде: если Xray перестал слушать 8443 — перезапустить ноду.

Зачем нужен отдельно от панели:
  панель может остановить ядро (при переподключении она забирает управление:
  "Core control access was taken away" → "Xray core stopped") и не всегда поднимает
  его обратно. 11.12.2026 из-за этого узел отдавал трафик не ~11 минут.
  Нода может вылечить себя сама — решение принимается локально, по факту
  «ядро не слушает порт», без участия панели.

Логика:
  * каждую минуту проверяем, слушает ли ядро 8443;
  * 2 проверки подряд без ядра → docker restart marzban-node (ядро поднимается
    последним конфигом от панели);
  * кулдаун 15 минут, чтобы не устраивать цикл рестартов;
  * о действиях сообщаем в бота (если задан WATCHDOG_TOKEN).
"""
import json
import os
import subprocess
import time
import urllib.request

PORT = 8443
CONTAINER = 'marzban-node'
STATE_DIR = '/var/lib/dag-core-wd'
STATE = STATE_DIR + '/state.json'
LOG = '/var/log/dag-core-watchdog.log'
FAIL_LIMIT = 2
COOLDOWN = 900
BOT = os.environ.get('BOT_API', 'http://100.122.104.87:8081/app/api/notify')
TOKEN = os.environ.get('WATCHDOG_TOKEN', '')
NODE = os.environ.get('NODE_NAME', 'node')


def log(msg):
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}"
    print(line, flush=True)
    try:
        os.makedirs(STATE_DIR, exist_ok=True)
        with open(LOG, 'a', encoding='utf-8') as f:
            f.write(line + '\n')
    except Exception:
        pass


def load_state():
    try:
        return json.load(open(STATE))
    except Exception:
        return {}


def save_state(st):
    try:
        os.makedirs(STATE_DIR, exist_ok=True)
        json.dump(st, open(STATE, 'w'))
    except Exception:
        pass


def core_up():
    try:
        out = subprocess.run(['ss', '-tln'], capture_output=True, text=True, timeout=15).stdout
        return f':{PORT} ' in out
    except Exception as e:
        log(f'не смог проверить порт: {repr(e)[:80]}')
        return True  # не рестартим из-за собственной ошибки


def notify(text):
    if not TOKEN:
        return
    try:
        req = urllib.request.Request(
            BOT, data=json.dumps({'text': text}).encode(), method='POST',
            headers={'Content-Type': 'application/json', 'X-Watchdog-Token': TOKEN})
        urllib.request.urlopen(req, timeout=12).read()
    except Exception as e:
        log(f'уведомление не отправлено: {repr(e)[:80]}')


def main():
    st = load_state()

    if core_up():
        if st.pop('fails', None) is not None:
            save_state(st)
            log('ядро работает')
            notify(f"✅ Ядро на «{NODE}» снова работает, клиенты подключены")
        return

    fails = int(st.get('fails', 0)) + 1
    st['fails'] = fails
    save_state(st)
    log(f'ядро не слушает {PORT} ({fails}/{FAIL_LIMIT})')

    if fails < FAIL_LIMIT:
        return

    if time.time() - float(st.get('last_restart', 0)) < COOLDOWN:
        log('кулдаун активен — ждём')
        return

    log(f'ПЕРЕЗАПУСК {CONTAINER}: ядро не поднялось само')
    notify(f"⚠️ Ядро на «{NODE}» не работает — перезапускаю ноду")
    try:
        subprocess.run(['docker', 'restart', CONTAINER], capture_output=True, timeout=180)
    except Exception as e:
        log(f'рестарт не удался: {repr(e)[:100]}')
        return

    st['last_restart'] = time.time()
    st['fails'] = 0
    save_state(st)
    time.sleep(15)
    log('после перезапуска: ' + ('ядро слушает' if core_up() else 'ядро ВСЁ ЕЩЁ не слушает'))
    notify(f"🔄 «{NODE}»: нода перезапущена, ядро "
           + ('поднялось' if core_up() else 'не поднялось — нужна проверка'))


if __name__ == '__main__':
    main()
