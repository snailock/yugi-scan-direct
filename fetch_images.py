"""Télécharge les petites images de cartes YGOPRODeck (une fois, débit limité) dans un dossier.
usage: python fetch_images.py all.json dossier [nombre_max]"""
import json, os, sys, time, random, urllib.request
from concurrent.futures import ThreadPoolExecutor

src, out = sys.argv[1], sys.argv[2]
limit = int(sys.argv[3]) if len(sys.argv) > 3 else None
ids = [i["id"] for c in json.load(open(src, encoding="utf-8"))["data"] for i in c["card_images"]]
if limit:
    random.seed(1); ids = random.sample(ids, limit)
todo = [i for i in ids if not os.path.exists(os.path.join(out, f"{i}.jpg"))]
print(len(ids), "images,", len(todo), "à télécharger", flush=True)

def get(i):
    url = f"https://images.ygoprodeck.com/images/cards_small/{i}.jpg"
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            data = urllib.request.urlopen(req, timeout=30).read()
            if data[:2] != b"\xff\xd8":  # pas un JPEG : on n'enregistre pas
                return 0
            tmp = os.path.join(out, f"{i}.part")
            open(tmp, "wb").write(data); os.replace(tmp, os.path.join(out, f"{i}.jpg"))
            time.sleep(0.3)  # 10 fils, ~8 images/s au total : sous la limite de 20 requêtes/s du site
            return 1
        except Exception:
            time.sleep(2 + attempt * 3)
    return 0

ok = 0
with ThreadPoolExecutor(10) as ex:
    for n, r in enumerate(ex.map(get, todo), 1):
        ok += r
        if n % 500 == 0:
            print(n, "/", len(todo), flush=True)
print("fini :", ok, "téléchargées,", len(todo) - ok, "échecs", flush=True)
