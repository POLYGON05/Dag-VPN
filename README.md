# Свой VPN на продажу — файлы проекта

## Статус

**День 1 закрыт (VPN работает), день 2 закрыт (домен + HTTPS-подписки), день 3 закрыт (бот @dagvpnpro_bot в проде), плюс резервный РФ-мост** — 18.11.2026:

- Сервер и туннель: 138.124.103.18, Marzban + VLESS Reality (8443 main, 9443 alt), ядро xray 26.5.9, юзер test1.
- **Резервный вход из РФ: 200.169.182.112** (TimeWeb Москва) — Reality 443 → мост в Швецию; в подписке как «Bridge RU», в JSON-подписке как outbound `vless-bridge` с авто-переключением.
- **iPhone: OneXray** (App Store, Yuan Dev LLC) — подтверждено, работает; Karing — запасной.
- **Бот:** новые кнопки «Мои ключи», «Установить приложения», «Мои устройства», «Резервный вход»; возврат — 7 дней.
- **ПК: C:\DAG\start.bat** (ручной, системный прокси 127.0.0.1:10811) — работает; автозапуск по просьбе выключен.
- **Домен dagvpn.pro + Caddy**: панель https://panel.dagvpn.pro:8443/dashboard/,
  подписки https://panel.dagvpn.pro:8443/sub/... (Let's Encrypt), http://dagvpn.pro — тестовая страница.

Фактическое состояние и все ключи — [server-facts.md](server-facts.md). Следующий шаг — день 3:
бот @BotFather + оплата ([bot/day3-quickstart.md](bot/day3-quickstart.md)).
Резервный протокол на случай DPI — [hysteria2-fallback.md](hysteria2-fallback.md).

## Карта файлов

| Файл | Что это |
|---|---|
| [vpn-plan.md](vpn-plan.md) | Главный план: цены, юнит-экономика, стек, платежи, право, план 7 дней, рост до 100 клиентов |
| [server-setup.md](server-setup.md) | Пошаговая установка: покупка VPS → Marzban + Reality → домен/Caddy → защита → Hysteria2 → мониторинг |
| [server-facts.md](server-facts.md) | Фактическое состояние боевого сервера: параметры, ключи, установленное ПО, правильные команды, уроки песочницы |
| [day1-quickstart.md](day1-quickstart.md) | Отчёт дня 1 (фактически): что сделано, отличия от гайда, проверка с телефона |
| [day2-quickstart.md](day2-quickstart.md) | День 2 за один присест: домен + HTTPS-панель + красивые ссылки-подписки |
| [bot/day3-quickstart.md](bot/day3-quickstart.md) | День 3 за один присест: бот, .env, тест-продажа себе, автозапуск |
| [preflight.sh](preflight.sh) | Экспресс-проверка сервера перед установкой (запустить на VPS: `sudo bash preflight.sh`) |
| [backup-marzban.sh](backup-marzban.sh) | Скрипт автобэкапа Marzban (на сервере уже стоит в /root + cron ежедневно 03:15) |
| [configs/](configs/) | Готовые к вставке файлы для установки: reality-inbound.json, docker-compose.yml, Caddyfile, env.append |
| [client-payment-guide.md](client-payment-guide.md) | Текст для клиентов: оплата (USDT/TON/Stars) + подключение за 60 секунд |
| [wallet-setup-guide.md](wallet-setup-guide.md) | Ваша внутренняя инструкция: кошельки, проверка txid, курс, вывод, безопасность |
| [sales-bot-spec.md](sales-bot-spec.md) | Спецификация бота продаж (сценарии, Marzban API, ручной режим) |
| [bot/](bot/) | Готовый бот продаж (aiogram + Marzban API + звёзды + крипта + рефералы + бонусы + Mini App API) |
| [site/](site/) | Сайт dagvpn.pro: index.html + 10 SEO-страниц + sitemap.xml + robots.txt + terms/privacy + Mini App (app/index.html) |
| [make_seo.py](make_seo.py) | Генератор SEO-страниц сайта (10 страниц + sitemap + robots) — перегенерировать после правок |
| [landing.html](landing.html) | Витрина (открыть в браузере; залить на GitHub/Cloudflare Pages) |
| [knowledge-base.md](knowledge-base.md) | База знаний клиента: установка, «не работает», FAQ |
| [tg-channel-posts.md](tg-channel-posts.md) | 5 готовых постов для Telegram-канала |
| [tg-channel-setup.md](tg-channel-setup.md) | Настройка Telegram-витрины: канал + бот + поддержка + чего не писать (штрафы ст. 13.48 КоАП) |
| [tester-checklist.md](tester-checklist.md) | Программа Дня 5: 10 тестеров, форма отзыва, приоритеты багов |
| [launch-checklist.md](launch-checklist.md) | Runbook запуска: от готового сервера до первых продаж (фазы A–E, гейты, внештатные ситуации) |
| [hysteria2-fallback.md](hysteria2-fallback.md) | Резервный протокол Hysteria2 (UDP 8443): когда включать, готовый config.yaml, systemd, клиентская ссылка |
| [competitor-blackvpn.md](competitor-blackvpn.md) | Полный разбор BlackVPN: тарифы, услуги, схема работы, что взять для DAG |
| [competitor-teardown.md](competitor-teardown.md) | Разбор конкурента zro net: как устроены бот, подписка Happ, HWID-ключи, «Bridge»-конфиг, роутинг — что позаимствовать |
| [competitor-iconnect.md](competitor-iconnect.md) | Разбор iconnect.lol: веб-кабинет с входом без пароля, внутренний баланс, автопродление, PWA — что взять |
| [referral-partner-program.md](referral-partner-program.md) | Рефералка «+1 месяц» и партнёрка 30–40% |
| [service-terms.md](service-terms.md) | Правила сервиса для лендинга/бота (показать юристу при росте) |
| [logo-dag-512.png](logo-dag-512.png) | Логотип DAG 512×512 — загрузить в BotFather (/setuserpic) и как аватар канала |
| [main-qr.png](main-qr.png) | QR-код для тестового подключения test1 (сгенерирован на сервере qrencode) |

## Порядок действий

1. Проверить VPN с телефона (ссылка test1 выдана в чате) — на мобильном интернете РФ.
2. Купить домен (~200 ₽) → A-запись panel.домен → IP 138.124.103.18; Caddy по [day2-quickstart.md](day2-quickstart.md).
3. Зарегистрировать бота в @BotFather по [bot/botfather-setup.md](bot/botfather-setup.md) → токен в `bot/.env`.
4. Завести кошельки (wallet-setup-guide.md), вставить адреса вместо
   `ПАСТА_АДРЕС_USDT/TON` (bot/bot.py).
5. Запустить бота (bot/), дать 10 тестерам (tester-checklist.md).
6. Мягкий запуск (день 6 плана): первые 5 платящих со скидкой 50%.

## Напоминания из плана

- Не продавать, пока 3 человека не прошли онбординг сами.
- Платежи: крипта + Stars на старте; ЮMoney/карты РФ — нет.
- Открытую рекламу VPN в РФ не покупать (ст. 13.48 КоАП).
- Каждый новый IP сервера проверять на доступность из РФ с мобильного интернета.
