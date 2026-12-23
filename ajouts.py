"""Éditions que ni YGOPRODeck ni Yugipedia ne décrivent assez, écrites à la main dans ajouts.json : dans YAC1 (Original Artwork Collection,
japonais), JP001 à JP070 et les 30 cartes manga. Chez Cardmarket, dans l'ordre des numéros de produit (V.1, V.2…), JP001 à JP010 sont : Ultra,
Secret, Ultra Overframe, « Starlight » (la Prismatic Secret japonaise), Grand Master numérotée de 001 à 100 (souvent un prix demandé, pas une
vente) ; JP011 à JP025 : Ultra, Secret, « Starlight » ;
JP026 à JP070 : Super, Secret, puis selon la carte Ultimate ou Collector's, puis « Starlight ». Les cartes manga n'ont aucun numéro imprimé : JP071 à JP100 est la suite que leur donnent les
boutiques japonaises. Seul leur dessin les fait reconnaître, et il existe en noir et blanc et en couleur : deux empreintes par carte.

Une entrée d'ajouts.json : {id: carte, n: nom anglais, s: matricule, v: {rareté: n° de produit Cardmarket}, "?": [raretés dont le
prix est à vérifier], h: {n: empreinte noir et blanc, c: empreinte couleur}, t et a: type et attribut d'une carte inconnue de YGOPRODeck}

python -I ajouts.py <dossier>   refait les empreintes (ajouts.json, h.bin) et les vignettes (i/<id>-n.webp, i/<id>-c.webp) d'après les images
                                <Nom>-YAC1-JP-UR-MangaStyle-Monochrome.png et -Color.png de Yugipedia ; Nom : n sans espace ni signe
"""
import json, os, re, struct, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.append(HERE)  # python -I ne l'ajoute pas
JS = os.path.join(HERE, "ajouts.json")
# les deux bits du haut de l'identifiant, toujours à 0 pour une vraie carte, disent à la page quelle version elle a reconnue
BIT = {"n": 1 << 30, "c": 2 << 30}


def empreintes():
    return b"".join(struct.pack("<9I", a["id"] | BIT[v], *struct.unpack(">8I", bytes.fromhex(h)))
                    for a in json.load(open(JS, encoding="utf-8")) for v, h in a.get("h", {}).items())


def refaire(imgs):
    from PIL import Image
    from hashdb import card_hash
    A = json.load(open(JS, encoding="utf-8"))
    for a in A:
        if "h" in a:
            for v, mot in (("n", "Monochrome"), ("c", "Color")):
                f = os.path.join(imgs, f"{re.sub('[^A-Za-z0-9]', '', a['n'])}-YAC1-JP-UR-MangaStyle-{mot}.png")
                a["h"][v] = struct.pack(">8I", *card_hash(f)).hex()
                # un peu plus grande que les autres vignettes : pas d'image pleine taille chez YGOPRODeck pour la remplacer
                Image.open(f).convert("RGB").resize((300, 436), Image.LANCZOS).save(os.path.join(HERE, "i", f"{a['id']}-{v}.webp"), "WEBP", quality=60, method=6)
    with open(JS, "w", encoding="utf-8", newline="\n") as f:  # une entrée par ligne
        f.write("[\n" + ",\n".join(json.dumps(a, ensure_ascii=False) for a in A) + "\n]\n")
    b = open(os.path.join(HERE, "h.bin"), "rb").read()
    b = b"".join(b[i:i + 36] for i in range(0, len(b), 36) if not struct.unpack_from("<I", b, i)[0] >> 30)
    open(os.path.join(HERE, "h.bin"), "wb").write(b + empreintes())
    print(len(b) // 36, "empreintes +", len(empreintes()) // 36, "de cartes manga")


if __name__ == "__main__":
    refaire(sys.argv[1])
