# Генерация логотипа DAG для BotFather/канала (512x512 PNG)
from PIL import Image, ImageDraw, ImageFont
import os

SIZE = 512
BG = (13, 17, 23)          # #0d1117
ACCENT = (88, 166, 255)    # #58a6ff
GREEN = (63, 185, 80)      # #3fb950
TEXT = (230, 237, 243)     # #e6edf3
MUTED = (139, 148, 158)    # #8b949e

img = Image.new("RGB", (SIZE, SIZE), BG)
d = ImageDraw.Draw(img)

# Рамка со скруглением
d.rounded_rectangle([20, 20, SIZE - 20, SIZE - 20], radius=90, outline=ACCENT, width=10)

# Молния-акцент над текстом (упрощённый болт)
bolt = [(280, 92), (226, 212), (262, 212), (236, 320), (302, 196), (264, 196)]
d.polygon(bolt, fill=ACCENT)

# Шрифты по приоритету
fonts = [
    r"C:\Windows\Fonts\segoeuibl.ttf",   # Segoe UI Black
    r"C:\Windows\Fonts\segoeuib.ttf",    # Segoe UI Bold
    r"C:\Windows\Fonts\arialbd.ttf",
]
font_path = next((f for f in fonts if os.path.exists(f)), None)

def load(size):
    if font_path:
        try:
            return ImageFont.truetype(font_path, size)
        except Exception:
            pass
    return ImageFont.load_default()

# Основной текст
f_main = load(180)
text = "DAG"
bbox = d.textbbox((0, 0), text, font=f_main)
w = bbox[2] - bbox[0]
h = bbox[3] - bbox[1]
x = (SIZE - w) / 2
y = (SIZE - h) / 2 - 14
d.text((x - bbox[0], y - bbox[1]), text, font=f_main, fill=TEXT)

# Подпись
f_sub = load(64)
sub = "VPN"
bbox2 = d.textbbox((0, 0), sub, font=f_sub)
w2 = bbox2[2] - bbox2[0]
d.text(((SIZE - w2) / 2 - bbox2[0], y + h + 30 - bbox2[1]), sub, font=f_sub, fill=MUTED)

# Зелёная «линия скорости» под подписью
d.rounded_rectangle([156, 428, 356, 438], radius=5, fill=GREEN)

out = r"C:\Users\Ideal\Documents\ВПН\logo-dag-512.png"
img.save(out, "PNG")
print("SAVED", out)
