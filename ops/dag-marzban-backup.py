#!/usr/bin/env python3
"""Бэкап БД и конфигов панели Marzban (запускается системд-таймером на i5)."""
import glob
import os
import shutil
import sqlite3
import subprocess
import time

SRC_DB = '/var/lib/marzban/db.sqlite3'
DST = '/var/backups/dag-marzban'
KEEP_DAYS = 14

stamp = time.strftime('%Y%m%d-%H%M%S')
os.makedirs(DST, exist_ok=True)

# консистентный снапшот sqlite (панель работает и пишет)
tmp = f'{DST}/db-{stamp}.sqlite3'
src = sqlite3.connect(SRC_DB)
dst = sqlite3.connect(tmp)
with dst:
    src.backup(dst)
dst.close()
src.close()
subprocess.run(['gzip', '-f', tmp], check=True)

for src_path, name in (('/var/lib/marzban/xray_config.json', f'xray-{stamp}.json'),
                       ('/opt/marzban/.env', f'env-{stamp}.env')):
    if os.path.exists(src_path):
        out = os.path.join(DST, name)
        shutil.copy(src_path, out)
        os.chmod(out, 0o600)

cut = time.time() - KEEP_DAYS * 86400
for f in glob.glob(DST + '/*'):
    if os.path.getmtime(f) < cut:
        os.remove(f)

total = sum(os.path.getsize(f) for f in glob.glob(DST + '/*'))
print(f'backup ok {stamp}, файлов {len(glob.glob(DST + "/*"))}, {total // 1024} КБ')
