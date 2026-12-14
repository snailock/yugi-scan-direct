"""Évalue la reconnaissance d'illustration sur des photos simulées, avec la base complète h.bin.
usage : python -I eval.py <dossier scan-direct> <dossier images> <all.json> [n]"""
import sys, os, io, json, random
sys.path.insert(0, sys.argv[1])
import numpy as np
from PIL import Image, ImageFilter, ImageEnhance, ImageDraw
from hashdb import integral, hash_at, CW, CH

MX, MY = 24, 35
JITS = {"27": [(s, ox, oy) for s in (.94, 1, 1.06) for ox in (-.04, 0, .04) for oy in (-.04, 0, .04)],
        "75": [(s, ox, oy) for s in (.94, 1, 1.06) for ox in (-.05, -.025, 0, .025, .05) for oy in (-.05, -.025, 0, .025, .05)]}
raw = np.fromfile(os.path.join(sys.argv[1], "h.bin"), dtype="<u4").reshape(-1, 9)
ids = raw[:, 0]; db = raw[:, 1:].copy().view(np.uint8)
POP = np.array([bin(i).count("1") for i in range(256)], dtype=np.uint16)
print(len(ids), "empreintes,", len(set(ids.tolist())), "cartes")
cards = json.load(open(sys.argv[3], encoding="utf-8"))["data"]
art2card = {i["id"]: c["id"] for c in cards for i in c["card_images"]}; name = {c["id"]: c["name"] for c in cards}

def camera(img, rng, shift=.04):
    w, h = img.size; W, H = int(w*1.6), int(h*1.6)
    bg = Image.new("RGB", (W, H), tuple(rng.randint(20, 120) for _ in range(3)))
    s = rng.uniform(0.94, 1.06); ang = rng.uniform(-3, 3)
    card = img.resize((int(w*s), int(h*s)), Image.BILINEAR).rotate(ang, expand=True, fillcolor=bg.getpixel((0, 0)))
    sx, sy = rng.uniform(-shift, shift), rng.uniform(-shift, shift)
    bg.paste(card, ((W-card.width)//2 + int(sx*w), (H-card.height)//2 + int(sy*h)))
    bg = ImageEnhance.Brightness(bg).enhance(rng.uniform(0.65, 1.35))
    bg = ImageEnhance.Contrast(bg).enhance(rng.uniform(0.7, 1.3))
    bg = ImageEnhance.Color(bg).enhance(rng.uniform(0.6, 1.3))
    g = Image.new("L", (W, H), 0); d = ImageDraw.Draw(g)
    cx, cy, r = rng.randint(0, W), rng.randint(0, H), rng.randint(W//6, W//3)
    d.ellipse((cx-r, cy-r, cx+r, cy+r), fill=rng.randint(60, 150)); g = g.filter(ImageFilter.GaussianBlur(r/3))
    bg = Image.composite(Image.new("RGB", (W, H), (255, 255, 255)), bg, g).filter(ImageFilter.GaussianBlur(rng.uniform(0.5, 1.8)))
    buf = io.BytesIO(); bg.save(buf, "JPEG", quality=55)
    return Image.open(buf).convert("RGB"), ((W-w)//2, (H-h)//2, w, h)

def look(frame, rect, jit):
    """comme la page : carte + 10 % de marge ramenée à 288x420, découpes décalées, meilleure carte et meilleure AUTRE carte"""
    x, y, w, h = rect
    box = (x - w*MX/CW, y - h*MY/CH, x + w + w*MX/CW, y + h + h*MY/CH)
    g = np.asarray(frame.crop(box).resize((CW+2*MX, CH+2*MY), Image.BILINEAR).convert("L"), dtype=np.float64)
    I = integral(g); dm = None
    for s, ox, oy in jit:
        h8 = np.array(hash_at(I, MX + (CW-CW*s)/2 + ox*CW, MY + (CH-CH*s)/2 + oy*CH, CW*s, CH*s), dtype="<u4").view(np.uint8)
        d = POP[db ^ h8].sum(1); dm = d if dm is None else np.minimum(dm, d)
    b = int(np.argmin(dm)); other = dm[ids != ids[b]]
    return int(ids[b]), int(dm[b]), int(other.min())

files = [f for f in sorted(os.listdir(sys.argv[2])) if f.endswith(".jpg")]
n = int(sys.argv[4]) if len(sys.argv) > 4 else 300
for jn, jit in JITS.items():
    rng = random.Random(3); pos, far, noi, bad = [], [], [], []
    for f in rng.sample(files, n):
        img = Image.open(os.path.join(sys.argv[2], f)).convert("RGB"); cid = art2card.get(int(f[:-4]))
        fr, rect = camera(img, rng); i, d, d2 = look(fr, rect, jit); pos.append((i == cid, d, d2 - d))
        if i != cid: bad.append("%s attendu %s, trouvé %s (%d/%d)" % (f, name.get(cid), name.get(i), d, d2))
        fr, rect = camera(img, rng, shift=.45); i, d, d2 = look(fr, rect, jit); far.append((i == cid, d, d2 - d))   # carte très mal placée
        noise = Image.effect_noise((img.width, img.height), rng.uniform(10, 60)).convert("RGB").filter(ImageFilter.GaussianBlur(rng.uniform(0, 6)))
        fr, rect = camera(noise, rng); i, d, d2 = look(fr, rect, jit); noi.append((0, d, d2 - d))                    # pas de carte du tout
    pos, far, noi = np.array(pos), np.array(far), np.array(noi)
    print("\n== %s découpes : bonne carte en tête %d/%d" % (jn, pos[:, 0].sum(), n))
    if jn == "27": print("\n".join(bad[:12]))
    print("vraie carte : distance médiane %d, 90%% %d ; avance médiane %d, 10%% %d" % (np.median(pos[:, 1]), np.percentile(pos[:, 1], 90), np.median(pos[:, 2]), np.percentile(pos[:, 2], 10)))
    for td in (70, 80, 90):
        for tm in (10, 14, 18):
            ok = lambda a: (a[:, 1] <= td) & (a[:, 2] >= tm)
            print("TD %d TM %d : acceptées %3d%%, fausses %d ; mal placée : fausses %d ; sans carte : fausses %d" % (td, tm, 100*ok(pos).mean(), (ok(pos) & (pos[:, 0] == 0)).sum(), (ok(far) & (far[:, 0] == 0)).sum(), ok(noi).sum()))
