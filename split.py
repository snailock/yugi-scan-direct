"""Découpe ../prices.json en petits fichiers par préfixe de set (d/LOB.json, d/RA01.json…) pour le scan en direct :
la page ne télécharge que les sets des cartes qu'elle voit. Relancer après build_prices.py :  python split.py
"""
import json, re, gzip, os, shutil, collections

P = json.load(open(os.path.join(os.path.dirname(__file__), "..", "prices.json"), encoding="utf-8"))


def ck(s):  # même clé que dans la page : LOB-FR001, LOB-EN001 et LOB-E001 -> LOB-001
    m = re.match(r"^([A-Z0-9]+)-([A-Z0-9]+)$", s.upper().replace(" ", ""))
    return m and m[1] + "-" + re.sub(r"^(EN|FR|DE|IT|SP|PT|AE|JP|KR)(?=.)|^[EFGISPAJK](?=\d)", "", m[2], count=1)


sets = collections.defaultdict(lambda: collections.defaultdict(list))
for cid, name, _, printings, fr in P["c"]:
    for code, r, lo, hi in printings:
        k = ck(code)
        if k:  # [nom affiché, code, rareté, prix bas, prix haut, identifiant de la carte]
            sets[k.split("-")[0]][k].append([fr or name, code, P["r"][r], lo, hi, cid])

out = os.path.join(os.path.dirname(__file__), "d")
shutil.rmtree(out, ignore_errors=True)
os.makedirs(out)
for prefix, keys in sets.items():
    raw = json.dumps(keys, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    open(os.path.join(out, prefix + ".json"), "wb").write(raw)
    open(os.path.join(out, prefix + ".json.gz"), "wb").write(gzip.compress(raw, 9))
# cartes par paquets (c/0.json … c/511.json) : identifiant -> [nom, [[code, rareté, prix bas, prix haut], …]],
# pour proposer les éditions d'une carte reconnue par son illustration
cards = collections.defaultdict(dict)
for cid, name, _, printings, fr in P["c"]:
    cards[cid % 512][cid] = [fr or name, [[code, P["r"][r], lo, hi] for code, r, lo, hi in printings]]
outc = os.path.join(os.path.dirname(__file__), "c")
shutil.rmtree(outc, ignore_errors=True)
os.makedirs(outc)
for b, cs in cards.items():
    raw = json.dumps(cs, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    open(os.path.join(outc, f"{b}.json"), "wb").write(raw)
    open(os.path.join(outc, f"{b}.json.gz"), "wb").write(gzip.compress(raw, 9))
json.dump({"d": P["d"], "p": sorted(sets)}, open(os.path.join(out, "_index.json"), "w"), separators=(",", ":"))
assert len(sets) > 500
print(len(sets), "sets ->", out)
