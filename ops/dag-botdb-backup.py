#!/usr/bin/env python3
"""Бэкап БД бота (пользователи, балансы, платежи, рефералка).

Раньше не бэкапилась вообще. Консистентный снапшот через sqlite3.backup():
бот продолжает работать и писать, копия при этом целая.
"""
import glob
import os
import shutil
import sqlite3
import subprocess
import time

SRC = '/opt/dagbot/bot.db'
ENV = '/opt/dagbot/.env'
DST = '/var/backups/dag-botdb'
KEEP_DAYS = 14

stamp = time.strftime('%Y%m%d-%H%M%S')
os.makedirs(DST, exist_ok=True)

tmp = f'{DST}/bot-{stamp}.sqlite3'
src = sqlite3.connect(SRC)
dst = sqlite3.connect(tmp)
with dst:
    src.backup(dst)
dst.close()
src.close()
subprocess.run(['gzip', '-f', tmp], check=True)

# .env нужен для восстановления (токен, доступ к панели) — только локально, chmod 600
if os.path.exists(ENV):
    out = os.path.join(DST, f'env-{stamp}.env')
    shutil.copy(ENV, out)
    os.chmod(out, 0o600)

cut = time.time() - KEEP_DAYS * 86400
for f in glob.glob(DST + '/*'):
    if os.path.getmtime(f) < cut:
        os.remove(f)

files = glob.glob(DST + '/*')
total = sum(os.path.getsize(f) for f in files)
print(f'botdb backup ok {stamp}, файлов {len(files)}, {total // 1024} КБ')
