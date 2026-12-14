"""Petites copies des images de cartes (i/<id carte>.webp) affichées par le scan quand une carte est reconnue.
usage : python -I thumbs.py <cardinfo.json de YGOPRODeck> <dossier des images cards_small> [dossier de sortie]"""
import json, os, sys
from PIL import Image

info, imgs = sys.argv[1], sys.argv[2]
out = sys.argv[3] if len(sys.argv) > 3 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "i")
os.makedirs(out, exist_ok=True)
n = size = 0
for c in json.load(open(info, encoding="utf-8"))["data"]:
    src = os.path.join(imgs, "%d.jpg" % c["card_images"][0]["id"])   # l'illustration principale de la carte
    if os.path.exists(src):
        dst = os.path.join(out, "%d.webp" % c["id"])
        Image.open(src).convert("RGB").resize((180, 262), Image.LANCZOS).save(dst, "WEBP", quality=50, method=4)
        n += 1; size += os.path.getsize(dst)
print(n, "vignettes,", round(size / 1e6), "Mo ->", out)
