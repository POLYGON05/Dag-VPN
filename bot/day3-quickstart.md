# День 3: бот, оплата, первый тест-платёж (~2 часа)

Сжатая версия [bot/README.md](bot/README.md) + [bot/botfather-setup.md](bot/botfather-setup.md)
+ Фаза B из [launch-checklist.md](launch-checklist.md).

## Шаг 0. Что нужно иметь

- Бот зарегистрирован в BotFather ([bot/botfather-setup.md](bot/botfather-setup.md)) —
  есть токен вида `123456:ABC...` (храните в тайне).
- Панель Marzban работает (день 1) и есть **токен панели**:
  Панель → (профиль) → API Tokens → создать (или использовать токен админа).
- Ваш Telegram ID — узнать у @userinfobot (число вида `123456789`).
- Адреса кошельков USDT TRC20 и TON ([wallet-setup-guide.md](wallet-setup-guide.md)).
- Ссылка-подписка с телефона работает (день 1, шаг 7).

## Шаг 1. Python на машине бота

Бот должен работать **24/7** — идеально отдельная дешёвая VPS (можно тот же
провайдер, ~250 ₽/мес), для теста сойдёт ваш Windows-ПК (он должен быть включён).
**Не ставьте бота на сервер Marzban** (компрометация бота не должна дать доступ к панели).

- Windows: [python.org](https://www.python.org) → Python 3.12+ → галочка «Add to PATH».
- Linux VPS: `python3` уже есть.

## Шаг 2. Скопировать бота и установить зависимости

Скопируйте папку `bot` на машину бота (по сети/флешке/через `scp`), затем:

```powershell
cd bot
python -m venv .venv
.venv\Scripts\activate        # Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env        # Linux: cp .env.example .env
```

## Шаг 3. Заполнить .env

```
BOT_TOKEN=123456:ABC...          # от BotFather
ADMIN_ID=123456789               # ваш Telegram ID
MARZBAN_URL=https://panel.вашдомен.ru   # из дня 2 (или http://IP:8000, если домена ещё нет)
MARZBAN_TOKEN=токен_из_панели
USDT_ADDRESS=ВАШ_АДРЕС_USDT
TON_ADDRESS=ВАШ_АДРЕС_TON
DATA_LIMIT_GB=300
INBOUND_TAG=VLESS TCP REALITY
USDT_PRICES=trial:0.5,month:3.5,quarter:8.8,year:28.5
TON_PRICES=trial:0.1,month:0.7,quarter:1.8,year:5.7
# TRON_VERIFY=1                  # включить автопроверку USDT (после ручного теста)
```

## Шаг 4. Смоук-тест и запуск

```powershell
$env:BOT_TOKEN="1:TEST"; $env:ADMIN_ID="1"; $env:MARZBAN_URL="http://127.0.0.1:8000"; $env:MARZBAN_TOKEN="x"
python -c "import bot; print('IMPORT OK')"
```

Увидели `IMPORT OK` → `python bot.py` и держите окно открытым.

## Шаг 5. Тест-продажа себе (обязательно, Фаза B)

1. В Telegram: `/start` → кнопки → тарифы → **Триал** → оплата звёздами.
2. Бот должен: принять платёж → создать пользователя в Marzban → прислать ссылку.
3. Проверьте в панели Marzban: появился юзер `uВАШ_ID`, лимит 20 ГБ, 7 дней.
4. Вставьте ссылку в Happ на телефоне → подключилось → **бот рабочий**.
5. Второй тест — USDT: «Месяц» → адрес+сумма → с другого кошелька переведите
   ровно сумму → txid боту → вам придёт кнопка «Подтвердить» → жмёте → ссылка у
   клиента. (Либо включите `TRON_VERIFY=1` и проверьте, что сработала автопроверка.)
6. Купите ещё раз триал тем же аккаунтом → срок продлился, счётчик трафика сброшен.
7. `/admin` — платежи в журнале; `/mysub` — статус.

## Шаг 6. Автозапуск

- Windows: [start-bot.bat](start-bot.bat) + Планировщик заданий («При входе в систему»).
- Linux VPS: готовый [dag-bot.service](dag-bot.service) — 6 команд из
  [bot/README.md](README.md), раздел «Автозапуск».

## Итог дня

Бот продаёт сам: звёзды — мгновенно, крипта — по кнопке/автопроверке. Дальше:
10 тестеров ([tester-checklist.md](../tester-checklist.md)) и мягкий запуск
([launch-checklist.md](../launch-checklist.md), Фазы C–D).
