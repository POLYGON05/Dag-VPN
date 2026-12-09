#!/bin/sh
# Preflight-проверка сервера перед установкой Marzban (Ubuntu 22.04/24.04)
# Запуск на сервере:  sudo bash preflight.sh
# Ничего не меняет, только проверяет. Вывод пришлите мне при сомнениях.

echo "=== DAG VPN: проверка сервера ==="
fail=0

# 1. Права
if [ "$(id -u)" -ne 0 ]; then
    echo "[FAIL] запустите от root: sudo bash preflight.sh"
    exit 1
fi
echo "[OK] права root"

# 2. ОС
if [ -f /etc/os-release ]; then . /etc/os-release; else NAME=unknown; VERSION_ID=unknown; fi
case "$VERSION_ID" in
    22.04|24.04) echo "[OK] Ubuntu $VERSION_ID" ;;
    *) echo "[WARN] ОС: $NAME $VERSION_ID — гайд написан под Ubuntu 22.04/24.04"; fail=1 ;;
esac

# 3. Архитектура
arch=$(uname -m)
case "$arch" in
    x86_64|amd64) echo "[OK] архитектура $arch" ;;
    *) echo "[WARN] архитектура $arch (ожидается x86_64)"; fail=1 ;;
esac

# 4. CPU и RAM
cpus=$(grep -c ^processor /proc/cpuinfo)
mem_mb=$(awk '/MemTotal/{printf "%d", $2/1024}' /proc/meminfo)
echo "[OK] ядер: $cpus, RAM: ${mem_mb} МБ"
if [ "$mem_mb" -lt 900 ]; then echo "[WARN] RAM меньше 1 ГБ — работать будет, но без запаса"; fi

# 5. Диск
disk_kb=$(df -k / | awk 'NR==2{print $4}')
disk_gb=$((disk_kb / 1024 / 1024))
echo "[OK] свободно на диске: ${disk_gb} ГБ"
if [ "$disk_kb" -lt 3000000 ]; then
    echo "[WARN] свободно меньше 3 ГБ — для Docker+Marzban маловато (нужно ~6 ГБ)"
    fail=1
fi

# 6. AES-NI (скорость шифрования)
if grep -qw aes /proc/cpuinfo; then
    echo "[OK] AES-NI есть"
else
    echo "[WARN] AES-NI не найден — Reality будет заметно медленнее"
fi

# 7. Время (Reality чувствителен к рассинхронизации часов)
if timedatectl show -p NTPSynchronized --value 2>/dev/null | grep -q yes; then
    echo "[OK] время синхронизировано (NTP)"
else
    echo "[WARN] NTP не подтверждён — проверьте командой timedatectl"
fi

# 8. Порты свободны (Reality займёт 8443, Caddy — 80/443; 22 — это SSH, он занят всегда)
for p in 80 443 8443; do
    if ss -tln 2>/dev/null | grep -q ":$p "; then
        echo "[WARN] порт $p уже занят"
        fail=1
    else
        echo "[OK] порт $p свободен"
    fi
done

# 9. Инструменты
for c in curl tar systemctl; do
    if command -v "$c" >/dev/null 2>&1; then
        echo "[OK] $c есть"
    else
        echo "[WARN] $c не найден"
        fail=1
    fi
done
if command -v docker >/dev/null 2>&1; then
    echo "[OK] docker уже установлен"
else
    echo "[INFO] docker не установлен — нормально, поставим в Части 2"
fi

echo "=== Проверка завершена ==="
if [ "$fail" -eq 0 ]; then
    echo "Сервер готов. Переходим к server-setup.md, Часть 1."
else
    echo "Есть предупреждения — пришлите мне этот вывод."
fi
