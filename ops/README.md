# ops — эксплуатация DAG VPN

Скрипты и юниты для мониторинга и обслуживания.

## Что здесь

| Файл | Назначение |
|---|---|
| `monitor.py` | Сторож: панель, ядро узла, статусы узлов, доступность выходов, DNS, source IP. Запуск каждые 5 минут. |
| `digest.py` | Ежедневный дайджест в Telegram: клиенты, трафик, истекающие, статусы узлов. |
| `systemd/dag-monitor.*` | Юнит и таймер сторожа. |
| `systemd/dag-digest.*` | Юнит и таймер дайджеста (10:00). |
| `systemd/dag-panel-bridge.service` | Мост `socat` с Tailscale-адреса на `127.0.0.1:8000` (панель на i5). |

## Установка

```bash
# скрипты
install -m 755 ops/monitor.py /opt/dagbot/monitor.py
install -m 755 ops/digest.py  /opt/dagbot/digest.py

# юниты (замените CHANGE_ME на WATCHDOG_TOKEN из окружения бота)
install -m 644 ops/systemd/dag-monitor.service /etc/systemd/system/
install -m 644 ops/systemd/dag-monitor.timer   /etc/systemd/system/
install -m 644 ops/systemd/dag-digest.service  /etc/systemd/system/
install -m 644 ops/systemd/dag-digest.timer    /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now dag-monitor.timer dag-digest.timer
```

## Что проверяет сторож

| Проверка | Реакция |
|---|---|
| Панель (`PANEL_URL`) + ядро 8443 | алерт (без авто-рестарта: панель на другой машине) |
| Статусы узлов (API Marzban) | авто-рестарт узла после 10 минут в `error` |
| Доступность выходов (curl google) | алерт |
| DNS доменов | алерт |
| Исходящий IP сервера | алерт |

Состояние (дебаунс) — `/var/lib/dag-monitor/state.json`, лог — `/var/log/dag-monitor.log`.

## Заметки

- Уведомления идут в бот через `/app/api/notify` с заголовком `X-Watchdog-Token`.
- Токен в репозиторий не кладём — задавайте через `Environment=` в юните.
- `dag-panel-bridge` нужен, потому что Marzban без SSL намеренно биндится на `127.0.0.1`.

## Бэкапы и логи

| Файл | Назначение |
|---|---|
| dag-marzban-backup.py | Консистентный снапшот БД (sqlite3 .backup), копия xray_config.json и .env. Хранение 14 дней в /var/backups/dag-marzban. |
| systemd/logrotate.d-dag | Ротация логов xray/узла/сторожа: daily, 7 копий, gzip, copytruncate. |

Установка бэкапа на i5:

`ash
install -m 755 ops/dag-marzban-backup.py /usr/local/bin/dag-marzban-backup.py
install -m 644 ops/systemd/dag-backup.service /etc/systemd/system/
install -m 644 ops/systemd/dag-backup.timer   /etc/systemd/system/
systemctl daemon-reload && systemctl enable --now dag-backup.timer
`

Тест: python3 /usr/local/bin/dag-marzban-backup.py → файлы в /var/backups/dag-marzban.

Логи (на всех серверах):

`ash
install -m 644 ops/systemd/logrotate.d-dag /etc/logrotate.d/dag
logrotate -d /etc/logrotate.d/dag   # проверка
`
