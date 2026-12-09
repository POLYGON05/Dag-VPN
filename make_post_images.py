# -*- coding: utf-8 -*-
"""DAG channel images v2 — gradient bg, glow, clean cards. 1280x720."""
import os
from PIL import Image, ImageDraw, ImageFont, ImageFilter

W, H = 1280, 720
BG_TOP = (10, 14, 22)
BG_BOT = (27, 36, 50)
CARD = (20, 26, 36)
CARD_EDGE = (48, 58, 72)
BLUE = (88, 166, 255)
GREEN = (63, 185, 80)
YELLOW = (210, 153, 34)
GREY = (139, 148, 158)
WHITE = (230, 237, 243)
DARK_TEXT = (13, 17, 23)

FONT_DIR = r"C:\Windows\Fonts"
def load_font(size, bold=True):
    for name in ("segoeuib.ttf", "segoeuibl.ttf", "arialbd.ttf", "arial.ttf"):
        p = os.path.join(FONT_DIR, name)
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    return ImageFont.load_default()

def canvas():
    # vertical gradient
    base = Image.new("RGB", (1, H))
    bd = ImageDraw.Draw(base)
    for y in range(H):
        t = y / (H - 1)
        c = tuple(int(a + (b - a) * t) for a, b in zip(BG_TOP, BG_BOT))
        bd.point((0, y), fill=c)
    img = base.resize((W, H))
    # soft glow blobs
    glow = Image.new("RGB", (W, H), (0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse([-220, -260, 480, 440], fill=(30, 60, 100))
    gd.ellipse([900, 420, 1560, 1080], fill=(20, 50, 60))
    glow = glow.filter(ImageFilter.GaussianBlur(120))
    img = Image.blend(img, glow, 0.55)
    return img, ImageDraw.Draw(img)

def bolt(d, cx, cy, s, color):
    pts = [
        (cx + 0.10*s, cy - 1.05*s), (cx - 0.30*s, cy + 0.05*s), (cx - 0.05*s, cy + 0.10*s),
        (cx - 0.12*s, cy + 1.05*s), (cx + 0.32*s, cy - 0.15*s), (cx + 0.06*s, cy - 0.18*s),
    ]
    d.polygon(pts, fill=color)

def rounded(d, box, radius, **kw):
    d.rounded_rectangle(box, radius=radius, **kw)

def pill_btn(d, cx, y, text, fg, bg):
    f = load_font(30)
    w = d.textlength(text, font=f) + 88
    box = [cx - w/2, y, cx + w/2, y + 76]
    d.rounded_rectangle(box, radius=38, fill=bg)
    d.text((cx - d.textlength(text, font=f)/2, y + 18), text, font=f, fill=fg)
    return box

# ============================================================ img1: hero
img, d = canvas()
# logo mark: rounded square + bolt
rounded(d, [478, 120, 802, 444], radius=48, fill=(17, 22, 31), outline=BLUE, width=3)
bolt(d, 640, 282, 120, BLUE)
d.text((640 - d.textlength("DAG VPN", font=load_font(104))/2, 500), "DAG VPN", font=load_font(104), fill=WHITE)
d.text((640 - d.textlength("Быстрый и стабильный доступ", font=load_font(36))/2, 636), "Быстрый и стабильный доступ", font=load_font(36), fill=GREY)
img.save(r"C:\Users\Ideal\Documents\ВПН\channel-img1.png")

# ============================================================ img2: 3 шага
img, d = canvas()
t = load_font(52)
d.text((60, 44), "Подключение за 3 шага", font=t, fill=WHITE)
d.text((62, 116), "Занимает меньше минуты", font=load_font(26, False), fill=GREY)
steps = [
    ("1", "Напишите боту", "@dagvpnpro_bot\nвыберите тариф", BLUE),
    ("2", "Оплатите", "Звёзды · USDT · TON\nбот пришлёт ссылку", YELLOW),
    ("3", "Клиент + ссылка", "OneXray · Happ\nвставьте ссылку", GREEN),
]
cw, gap, y0, x = 352, 52, 200, 60
for num, t1, t2, color in steps:
    rounded(d, [x, y0, x+cw, y0+420], 24, fill=CARD, outline=CARD_EDGE, width=2)
    d.ellipse([x+34, y0+34, x+142, y0+142], fill=color)
    nf = load_font(46)
    d.text((x+88 - d.textlength(num, font=nf)/2, y0+66), num, font=nf, fill=DARK_TEXT)
    d.text((x+30, y0+176), t1, font=load_font(30), fill=WHITE)
    yy = y0+232
    for line in t2.split("\n"):
        d.text((x+30, yy), line, font=load_font(24, False), fill=GREY)
        yy += 40
    x += cw + gap
pill_btn(d, W//2, 660 - 38, "@dagvpnpro_bot", DARK_TEXT, GREEN)
img.save(r"C:\Users\Ideal\Documents\ВПН\channel-img2.png")

# ============================================================ img3: тарифы
img, d = canvas()
d.text((60, 40), "Тарифы", font=load_font(52), fill=WHITE)
d.text((62, 110), "Простые цены без сюрпризов", font=load_font(26, False), fill=GREY)
rows = [
    ("Пробный", "49 ₽ / 7 дней", BLUE, False),
    ("PLUS", "119 ₽/мес · 200 ГБ · 1 устройство", WHITE, False),
    ("PRO", "199 ₽/мес · 400 ГБ · 2 устройства", WHITE, False),
    ("ULTIMA", "299 ₽/мес · 600 ГБ · 3 устройства", GREEN, True),
    ("FAMILY", "499 ₽/мес · 2000 ГБ · 10 устройств", WHITE, False),
    ("По дням", "от 5 ₽/день", YELLOW, False),
]
y = 168
for name, desc, color, hit in rows:
    edge = GREEN if hit else CARD_EDGE
    rounded(d, [60, y, 1220, y+66], 16, fill=CARD, outline=edge, width=3 if hit else 2)
    nf = load_font(26)
    d.text((84, y+15), name, font=nf, fill=color)
    d.text((300, y+16), desc, font=load_font(25, False), fill=WHITE)
    if hit:
        bf = load_font(20)
        d.rounded_rectangle([1122, y+18, 1198, y+48], radius=8, fill=GREEN)
        d.text((1130, y+21), "ХИТ", font=bf, fill=DARK_TEXT)
    y += 80
f = load_font(24, False)
d.text((60, y+6), "Бонус 100 ₽ на первый заказ · +50 ₽ за друга · Возврат 14 дней", font=f, fill=GREEN)
img.save(r"C:\Users\Ideal\Documents\ВПН\channel-img3.png")

print("OK: channel-img1/2/3.png")
