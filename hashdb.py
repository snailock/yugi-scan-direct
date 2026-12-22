"""Calcule l'empreinte de l'illustration de chaque carte (dHash 16x16 = 256 bits) -> h.bin, lu par le scan en direct.
usage : python -I hashdb.py <cardinfo.json de YGOPRODeck> <dossier des images cards_small> [h.bin]
La page (index.html, fonction hashAt) refait exactement le même calcul sur l'image de la caméra : garder les deux identiques.
"""
import json, math, os, struct, sys
import numpy as np
from PIL import Image

CW, CH = 240, 350                   # carte ramenée à cette taille avant calcul
REG = (0.14, 0.86, 0.20, 0.68)      # zone de l'illustration : x0, x1, y0, y1 en fraction de la carte


def integral(gray):
    I = np.zeros((gray.shape[0] + 1, gray.shape[1] + 1))
    I[1:, 1:] = gray.cumsum(0).cumsum(1)
    return I


def hash_at(I, cx, cy, cw, ch):
    """256 bits : sur une grille 17x16 de sommes de gris, chaque case est-elle plus claire que sa voisine de gauche ?
    Les bords des cases tombent entre les pixels : S() interpole l'image cumulée, ce qui donne la somme exacte."""
    H, W = I.shape[0] - 1, I.shape[1] - 1
    x0, x1, y0, y1 = cx + REG[0] * cw, cx + REG[1] * cw, cy + REG[2] * ch, cy + REG[3] * ch

    def S(x, y):
        x = min(W, max(0, x)); y = min(H, max(0, y))
        xa = min(int(x), W - 1); ya = min(int(y), H - 1); fx = x - xa; fy = y - ya
        return I[ya, xa] * (1 - fx) * (1 - fy) + I[ya, xa + 1] * fx * (1 - fy) + I[ya + 1, xa] * (1 - fx) * fy + I[ya + 1, xa + 1] * fx * fy

    G = [[S(x0 + (x1 - x0) * c / 17, y0 + (y1 - y0) * r / 16) for c in range(18)] for r in range(17)]
    words = [0] * 8
    bit = 0
    for r in range(16):
        m = [G[r + 1][c + 1] - G[r][c + 1] - G[r + 1][c] + G[r][c] for c in range(17)]
        for c in range(16):
            if m[c + 1] > m[c]:
                words[bit >> 5] |= 1 << (bit & 31)
            bit += 1
    return words


def card_hash(path):
    g = np.asarray(Image.open(path).convert("RGB").resize((CW, CH), Image.BILINEAR).convert("L"), dtype=np.float64)
    return hash_at(integral(g), 0, 0, CW, CH)


if __name__ == "__main__":
    info, imgs = sys.argv[1], sys.argv[2]
    out = sys.argv[3] if len(sys.argv) > 3 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "h.bin")
    # sans les cartes Compétence (Speed Duel) : elles reprennent l'illustration d'une vraie carte et la feraient confondre
    art2card = {i["id"]: c["id"] for c in json.load(open(info, encoding="utf-8"))["data"] if c["type"] != "Skill Card" for i in c["card_images"]}
    sys.path.append(os.path.dirname(os.path.abspath(__file__)))  # python -I ne l'ajoute pas
    from ajouts import empreintes
    manga = empreintes()  # cartes manga : leurs dessins ne sont pas chez YGOPRODeck
    n = 0
    with open(out, "wb") as f:  # par illustration : identifiant de la carte (uint32) + 8 mots de 32 bits
        for name in sorted(os.listdir(imgs)):
            art = int(name.split(".")[0]) if name.endswith(".jpg") else None
            if art in art2card:
                try:
                    f.write(struct.pack("<9I", art2card[art], *card_hash(os.path.join(imgs, name))))
                    n += 1
                except Exception as e:
                    print("ignorée", name, e)
        f.write(manga)
    print(n, "empreintes ->", out)
