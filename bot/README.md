# Бот продаж (минимальная версия)

Рабочая реализация [sales-bot-spec.md](../sales-bot-spec.md) в ручном режиме платежей.

## Возможности

- Тарифы из плана (триал/месяц/3 мес/год), цены в звёздах с запасом ~30% на
  комиссию Apple/Google. Лимиты трафика по плану: триал 20 ГБ, платные 300 ГБ/мес
  (зашиты в `TARIFFS`; `DATA_LIMIT_GB` в .env — фолбэк).
- ⭐ Звёзды Telegram — активация сразу после оплаты (безопасно, без подделок).
- 💵 USDT/TON — клиенту показывается адрес и **сумма к оплате** (из `USDT_PRICES`/
  `TON_PRICES` в .env), клиент шлёт txid → вам приходит кнопка
  «Подтвердить/Отклонить» → бот создаёт пользователя в Marzban и шлёт клиенту
  ссылку-подписку.
- 🤖 Опциональная автопроверка USDT TRC20: при `TRON_VERIFY=1` бот сам проверяет
  txid через TronScan (подтверждена, адрес = ваш, токен = USDT, сумма ≥ ожидаемой
  с допуском 2%) и выдаёт доступ без вашего участия; сомнительные и сетевые сбои
  остаются на ручную кнопку. Парсинг покрыт офлайн-тестами
  (`python test_troncheck.py`).
- «Моя подписка» (дни и трафик из Marzban), FAQ, пересылка вопросов вам + `/reply`.
- 📱 После оплаты клиент получает мини-инструкцию: клиенты по ОС, QR-код на
  странице подписки, предупреждение «ссылку никому не передавать», кнопка поддержки.
- 🎁 Рефералка «+1 месяц пригласившему» (по referral-partner-program.md): кнопка
  «Пригласить друга» даёт ссылку `t.me/БОТ?start=ref{ID}`; при первой оплате друга
  рефереру автоматически +30 дней (только если он уже клиент — никого бот сам не
  создаёт) и сообщение «🎁 ваш друг оплатил — вам +1 месяц».
- 🔁 При продлении (повторная оплата) бот продлевает срок и **сбрасывает счётчик
  трафика** через `POST /api/user/{username}/reset` — новый период = новый лимит.
- `/admin` — последние платежи. Журнал — SQLite `bot.db`.

## Запуск

```bash
# Python 3.10+
cd bot
python -m venv .venv && .venv\Scripts\activate   # Windows; на Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env        # и заполните .env
python bot.py
```

Для постоянной работы — systemd (Linux) или запуск на отдельной дешёвой VPS.

## Автозапуск

**Linux (systemd)** — файл `dag-bot.service` уже готов:

```bash
sudo useradd -m dagbot
sudo mkdir -p /opt/dagbot && sudo chown dagbot /opt/dagbot
# скопировать bot.py, requirements.txt, .env в /opt/dagbot
sudo -u dagbot python3 -m venv /opt/dagbot/.venv
sudo -u dagbot /opt/dagbot/.venv/bin/pip install -r /opt/dagbot/requirements.txt
sudo cp dag-bot.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now dag-bot
systemctl status dag-bot        # должен быть active (running)
journalctl -u dag-bot -f        # логи
```

**Windows** — `start-bot.bat` + Планировщик заданий: «При входе в систему» → запуск
программы → путь к `start-bot.bat` (папка `bot` как рабочая). Либо просто держите
консоль открытой, пока тестируете.

## Смоук-тест перед первым запуском

На машине бота, после `pip install -r requirements.txt` (переменные можно dummy):

```bash
# Linux/macOS
BOT_TOKEN=1:TEST ADMIN_ID=1 MARZBAN_URL=http://127.0.0.1:8000 MARZBAN_TOKEN=x \
  python -c "import bot; print('IMPORT OK')"

# Windows PowerShell
$env:BOT_TOKEN="1:TEST"; $env:ADMIN_ID="1"; $env:MARZBAN_URL="http://127.0.0.1:8000"; $env:MARZBAN_TOKEN="x"
python -c "import bot; print('IMPORT OK')"
```

Должно напечататься `IMPORT OK` (создаст пустой `bot.db`). Импорт-тест с реальным
aiogram прогнали на машине развёртывания — на этой рабочей станции pip изолирован
песочницей и установить aiogram для теста нельзя.

## Важно

- **Проверено по исходникам Marzban (master, 13.11.2026, app/routers/user.py +
  app/models/user.py):** `POST /api/user` возвращает 409 «User already exists» и
  400 «Protocol … is disabled on your server» при неверном инбаунде (бот это
  обрабатывает с подсказкой про INBOUND_TAG); `PUT /api/user/{username}` модифицирует
  (пустые поля = без изменений); `POST /api/user/{username}/reset` сбрасывает
  использованный трафик (бот зовёт его при продлении); ответ содержит
  `subscription_url`; стратегия сброса трафика — `month` (не «monthly»).
  Синтаксис bot.py проверен (`py_compile`). Полный прогон — после поднятия Marzban.
- **Не ставьте бота на сервер Marzban** (см. sales-bot-spec.md, раздел 3):
  компрометация бота не должна давать доступ к панели.
- Проверку txid делаете вы вручную по tronscan.org / tonscan.org
  (см. [wallet-setup-guide.md](../wallet-setup-guide.md)) и жмёте «Подтвердить».
- Проверьте, что в Marzban имя входящего совпадает с `INBOUND_TAG` (по умолчанию
  «VLESS TCP REALITY» — из server-setup.md).
- Перед первым клиентом: оплатите сами себе 1 звёздой и один USDT-платёж — прогоните
  весь сценарий.

## Что добавить позже (из спецификации)

Автопроверка TON (нужен API-ключ tonapi/toncenter), партнёрские коды с процентом
(сейчас рефералка — только +1 месяц пригласившему), напоминание об окончании подписки
за 7 дней, кнопка продления.
