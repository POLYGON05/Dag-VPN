# -*- coding: utf-8 -*-
"""Генератор SEO-страниц DAG VPN."""
import os

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "site")

PAGES = {
    "kupit-vpn": {
        "title": "Купить VPN — DAG VPN: тарифы и цены | 45.15.152.206",
        "h1": "Купить VPN в 2026 году",
        "blocks": [
            ("h2", "Сколько стоит VPN"),
            ("p", "DAG VPN — подписка от 119 ₽ в месяц. Пробный тариф 49 ₽ на 7 дней, дневной доступ — от 5 ₽. Оплата Telegram Stars или криптой (USDT TRC20 / TON)."),
            ("h2", "Тарифы DAG VPN"),
            ("ul", [
                "PLUS — 119 ₽/мес, 200 ГБ, 1 устройство",
                "PRO — 199 ₽/мес, 400 ГБ, 2 устройства",
                "ULTIMA — 299 ₽/мес, 600 ГБ, 3 устройства",
                "FAMILY — 499 ₽/мес, 2000 ГБ, до 10 устройств",
                "При оплате за 3 месяца — скидка 20%, за год — до 38%",
                "Пробный — 49 ₽ за 7 дней, дневной — 5 ₽/день",
            ]),
            ("h2", "Как купить"),
            ("p", "Откройте бота @dagvpnpro_bot, выберите тариф и период, нажмите «Оплатить». После оплаты доступ выдаётся автоматически — в личные сообщения придёт ссылка для подключения."),
            ("h2", "Что входит в подписку"),
            ("ul", [
                "Сервер в Швеции с каналом до 1 Гбит/с",
                "Скорость 100–300 Мбит/с на практике",
                "Работает на iPhone, Android, Windows и macOS",
                "Банки и Госуслуги идут напрямую — настраивать не нужно",
                "Без автопродления и без скрытых списаний",
                "Возврат в течение 14 дней",
            ]),
        ],
    },
    "vpn-telegram": {
        "title": "VPN для Telegram — быстрый и стабильный доступ | 45.15.152.206",
        "h1": "VPN для Telegram",
        "blocks": [
            ("h2", "Почему Telegram может работать медленно"),
            ("p", "Скорость мессенджера зависит от сети провайдера и текущей загрузки каналов связи. Подключение через VPN направляет трафик по стабильному маршруту через наш сервер."),
            ("h2", "Как подключить Telegram через DAG VPN"),
            ("ul", [
                "Установите приложение из списка на 45.15.152.206 (OneXray, Happ, Hiddify, Karing)",
                "Подключите подписку ссылкой из бота @dagvpnpro_bot",
                "Включите VPN и откройте Telegram",
            ]),
            ("p", "Звонки, голосовые и загрузка файлов работают на полной скорости — сервер до 1 Гбит/с."),
        ],
    },
    "vpn-youtube": {
        "title": "VPN для YouTube — смотрите видео без буферизации | 45.15.152.206",
        "h1": "VPN для YouTube",
        "blocks": [
            ("p", "DAG VPN подходит для просмотра видео в высоком качестве: канал сервера до 1 Гбит/с даёт скорость 100–300 Мбит/с у клиента — достаточно для 4K."),
            ("h2", "Как смотреть YouTube через VPN"),
            ("ul", [
                "Подключите подписку из бота @dagvpnpro_bot",
                "Включите VPN в приложении",
                "Откройте YouTube — всё работает как обычно",
            ]),
            ("p", "На тарифе PLUS — 200 ГБ трафика в месяц, ULTIMA — 600 ГБ, FAMILY — 2000 ГБ. Для ежедневного просмотра хватает тарифа PLUS."),
        ],
    },
    "skachat-vpn": {
        "title": "Скачать VPN — приложения для iPhone, Android, Windows, macOS | 45.15.152.206",
        "h1": "Скачать VPN-приложение",
        "blocks": [
            ("h2", "iPhone / iPad"),
            ("p", "OneXray (рекомендуем) или Karing — оба в App Store. После установки добавьте подписку из бота и включите VPN."),
            ("h2", "Android"),
            ("p", "Happ (happ.info), Hiddify или v2rayNG. Установите APK или из Google Play, добавьте ссылку из бота — готово."),
            ("h2", "Windows"),
            ("p", "Happ для Windows или Hiddify. Скачайте установщик с happ.info, откройте ссылку-подписку из бота."),
            ("h2", "macOS"),
            ("p", "OneXray или INCY. Добавьте подписку из бота и включите VPN."),
            ("p", "Все приложения бесплатны — оплачивается только подписка DAG VPN."),
        ],
    },
    "nastroyka-vpn": {
        "title": "Настройка VPN — инструкция за 3 шага | 45.15.152.206",
        "h1": "Настройка VPN за 3 шага",
        "blocks": [
            ("ol", [
                "Установите приложение: iPhone — OneXray, Android — Happ, Windows — Happ/Hiddify, macOS — OneXray",
                "Откройте бота @dagvpnpro_bot, нажмите «🚀 Открыть VPN» и следуйте мастеру: он покажет ссылку и объяснит, куда её вставить",
                "Включите VPN в приложении и откройте любой сайт",
            ]),
            ("h2", "Частые вопросы"),
            ("p", "Не подключается? Проверьте, что вставлена вся ссылка целиком, и попробуйте переподключиться. Если не помогло — напишите в поддержку в боте: поможем в течение 1–2 часов."),
        ],
    },
    "vpn-iphone": {
        "title": "VPN для iPhone — OneXray, Karing | 45.15.152.206",
        "h1": "VPN для iPhone",
        "blocks": [
            ("p", "На iPhone работают OneXray (рекомендуем) и Karing — оба в App Store."),
            ("h2", "Установка"),
            ("ol", [
                "Скачайте OneXray из App Store",
                "В боте @dagvpnpro_bot нажмите «Мои ключи» и скопируйте ссылку",
                "В приложении добавьте подписку из ссылки",
                "Включите VPN",
            ]),
            ("p", "Банки и Госуслуги на iPhone работают как обычно — маршрутизация уже настроена."),
        ],
    },
    "vpn-android": {
        "title": "VPN для Android — Happ, Hiddify, v2rayNG | 45.15.152.206",
        "h1": "VPN для Android",
        "blocks": [
            ("p", "Для Android подходят Happ (основной), Hiddify, v2rayNG и sing-box."),
            ("ol", [
                "Скачайте Happ с happ.info (или Hiddify из Google Play)",
                "Скопируйте ссылку-подписку из бота @dagvpnpro_bot",
                "Добавьте подписку в приложении",
                "Включите VPN",
            ]),
        ],
    },
    "vpn-windows": {
        "title": "VPN для Windows — Happ, Hiddify | 45.15.152.206",
        "h1": "VPN для Windows",
        "blocks": [
            ("ol", [
                "Скачайте Happ для Windows с happ.info",
                "В боте @dagvpnpro_bot откройте «Мои ключи»",
                "Добавьте подписку и включите VPN",
            ]),
            ("p", "Альтернатива — Hiddify. Настройка занимает около минуты."),
        ],
    },
    "vpn-mac": {
        "title": "VPN для macOS — OneXray, INCY | 45.15.152.206",
        "h1": "VPN для macOS",
        "blocks": [
            ("p", "На macOS работают OneXray и INCY."),
            ("ol", [
                "Установите OneXray",
                "Скопируйте ссылку из бота @dagvpnpro_bot",
                "Добавьте подписку и включите VPN",
            ]),
        ],
    },
    "luchshiy-vpn": {
        "title": "Лучший VPN 2026 — сравнение и критерии выбора | 45.15.152.206",
        "h1": "Как выбрать VPN в 2026",
        "blocks": [
            ("h2", "На что смотреть"),
            ("ul", [
                "Скорость: сервер с каналом не менее 1 Гбит/с",
                "Поддержка современных протоколов",
                "Работа на всех платформах: iPhone, Android, Windows, macOS",
                "Без автопродления и скрытых списаний",
                "Быстрая поддержка в Telegram",
            ]),
            ("h2", "Почему DAG VPN"),
            ("p", "Сервер в Швеции (канал до 1 Гбит/с), тарифы от 119 ₽/мес, пробный 49 ₽ на 7 дней, возврат 14 дней, бонус 100 ₽ новым пользователям и +50 ₽ за друга. Поддержка отвечает в боте в течение 1–2 часов."),
        ],
    },
}

TPL = """<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<meta name="description" content="{h1} — DAG VPN. Подписка от 119 ₽/мес, пробный 49 ₽ за 7 дней, без автопродления. Подключение за 3 шага через @dagvpnpro_bot.">
<style>
:root{{--bg:#0b0f14;--card:#111821;--line:#1f2a37;--text:#e6edf3;--muted:#8b98a5;--accent:#58a6ff}}
*{{box-sizing:border-box;margin:0;padding:0}}
body{{background:var(--bg);color:var(--text);font:16px/1.7 -apple-system,"Segoe UI",Roboto,sans-serif}}
main{{max-width:820px;margin:0 auto;padding:48px 20px 40px}}
h1{{font-size:34px;margin-bottom:8px}}
h2{{font-size:22px;margin:32px 0 12px;color:var(--accent)}}
p{{color:var(--muted);margin-bottom:12px}}
ul,ol{{margin:0 0 16px 22px;color:var(--muted)}}
li{{margin-bottom:6px}}
a{{color:var(--accent);text-decoration:none}}
.cta{{margin-top:36px;padding:22px;border:1px solid var(--line);border-radius:14px;background:var(--card);text-align:center}}
.btn{{display:inline-block;margin-top:12px;padding:12px 28px;border-radius:12px;background:linear-gradient(135deg,#4d96ff,#35b04a);color:#fff!important;font-weight:600}}
footer{{max-width:820px;margin:0 auto;padding:0 20px 48px;color:var(--muted);font-size:13px;border-top:1px solid var(--line);padding-top:20px}}
footer a{{margin:0 6px}}
</style>
</head>
<body>
<main>
<h1>{h1}</h1>
{body}
<div class="cta">
<p>Подключение занимает 3 минуты. Пробный тариф — 49 ₽ за 7 дней.</p>
<a class="btn" href="https://t.me/dagvpnpro_bot">Открыть бот @dagvpnpro_bot</a>
</div>
</main>
<footer>
© 2026 DAG VPN ·
<a href="/">Главная</a> ·
<a href="/terms.html">Пользовательское соглашение</a> ·
<a href="/privacy.html">Политика конфиденциальности</a>
</footer>
</body>
</html>
"""


def render_blocks(blocks):
    out = []
    for b in blocks:
        kind = b[0]
        if kind == "p":
            out.append(f"<p>{b[1]}</p>")
        elif kind == "h2":
            out.append(f"<h2>{b[1]}</h2>")
        elif kind == "ul":
            out.append("<ul>" + "".join(f"<li>{x}</li>" for x in b[1]) + "</ul>")
        elif kind == "ol":
            out.append("<ol>" + "".join(f"<li>{x}</li>" for x in b[1]) + "</ol>")
    return "\n".join(out)


def main():
    made = []
    for slug, page in PAGES.items():
        html = TPL.format(
            title=page["title"], h1=page["h1"], body=render_blocks(page["blocks"])
        )
        path = os.path.join(OUT, slug + ".html")
        with open(path, "w", encoding="utf-8") as f:
            f.write(html)
        made.append(slug)
    # sitemap
    urls = ["https://45.15.152.206"] + [f"https://45.15.152.206/{s}.html" for s in made]
    sm = ['<?xml version="1.0" encoding="UTF-8"?>',
          '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for u in urls:
        sm.append(f"<url><loc>{u}</loc><lastmod>2026-11-17</lastmod><changefreq>weekly</changefreq></url>")
    sm.append("</urlset>")
    with open(os.path.join(OUT, "sitemap.xml"), "w", encoding="utf-8") as f:
        f.write("\n".join(sm))
    # robots
    with open(os.path.join(OUT, "robots.txt"), "w", encoding="utf-8") as f:
        f.write("User-Agent: *\nAllow: /\nSitemap: https://45.15.152.206/sitemap.xml\n")
    print("generated:", ", ".join(made), "+ sitemap.xml + robots.txt")


if __name__ == "__main__":
    main()
