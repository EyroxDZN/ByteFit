import os
from PIL import Image

os.makedirs("assets", exist_ok=True)
img = Image.open("assets/logo.png").convert("RGBA")

# 1. Recadre au carré central pour éviter toute déformation
w, h = img.size
side = min(w, h)
left = (w - side) // 2
top = (h - side) // 2
img = img.crop((left, top, left + side, top + side))

# 2. Zoome légèrement sur le carré arrondi du logo
margin = int(img.width * 0.13)
img = img.crop((margin, margin, img.width - margin, img.height - margin))

# 3. Exporte au format icône Windows multi-tailles
img.save(
    "assets/icon.ico",
    format="ICO",
    sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)],
)
print("Icône créée avec succès : assets/icon.ico")