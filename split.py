"""Découpe ../prices.json en petits fichiers par préfixe de set (d/LOB.json, d/RA01.json…) pour le scan en direct :
la page ne télécharge que les sets des cartes qu'elle voit. Relancer après build_prices.py :  python split.py
"""
import json, re, os, shutil, collections, zlib

P = json.load(open(os.path.join(os.path.dirname(__file__), "..", "prices.json"), encoding="utf-8"))


def ck(s):  # même clé que dans la page : LOB-FR001, LOB-EN001 et LOB-E001 -> LOB-001
    m = re.match(r"^([A-Z0-9]+)-([A-Z0-9]+)$", s.upper().replace(" ", ""))
    return m and m[1] + "-" + re.sub(r"^(EN|FR|DE|IT|SP|PT|AE|JP|KR)(?=.)|^[EFGISPAJK](?=\d)", "", m[2], count=1)


# --- matricules et raretés propres à chaque langue (langs.json, voir langs.py) ---
L = json.load(open(os.path.join(os.path.dirname(__file__), "langs.json"), encoding="utf-8"))
BIT, LANG, R1 = {"E": 1, "F": 2, "J": 4}, {"E": "EN", "F": "FR", "J": "JP"}, {"FR": "F"}
# la base source contient des raretés mal écrites, et d'autres qui n'en sont pas (« New », « Reprint »…)
RAR = {"Cr": "Collector's Rare", "Extra Secret": "Extra Secret Rare", "PLatinum Secret Rare": "Platinum Secret Rare", "Starfoil": "Starfoil Rare",
       "Duel Terminal Normal Rare Parallel Rare": "Duel Terminal Normal Parallel Rare"}
ABR = {"UR": "Ultra Rare", "StR": "Starlight Rare"}  # abréviations restées telles quelles chez Yugipedia
JUNK = {"2", "3", "New", "New artwork", "Reprint", "European debut", "Oceanian debut", "European & Oceanian debut", "force-SMW", ""}
canon = lambda r: "Common" if r in ("Short Print", "Super Short Print") else r  # une « Short Print » est une commune, notée ainsi d'un côté seulement


def loc(s, l):  # comme dans la page : matricule anglais de la base -> matricule imprimé dans cette langue
    return s if l == "EN" else re.sub(r"-E(?=\d)", "-" + R1.get(l, "E"), s.replace("-EN", "-" + l, 1), count=1)


def merge(base, rows):
    """base : [[code, rareté, bas, haut]] ; rows : [[langue, code, série, [raretés]]]
    -> [[code, rareté, bas, haut, langues, clé de prix si ce n'est pas « code|rareté »]] ; langues : 1 anglais + 2 français + 4 japonais"""
    out = []
    for code, r0, lo, hi in base:
        r = RAR.get(r0, r0)
        if r in JUNK and any(c == code and RAR.get(x, x) not in JUNK for c, x, *_ in base):
            continue  # « New », « Reprint »… à côté de vraies raretés pour ce matricule : un doublon, pas une rareté de plus
        if r in JUNK:  # la vraie rareté, si Yugipedia n'en donne qu'une pour ce matricule
            real = {x for g, c, _, rs in rows if g == "E" and c == code for x in rs}
            r = real.pop() if len(real) == 1 else "Rareté inconnue"
        if not any(p[0] == code and p[1] == r for p in out):
            out.append([code, r, lo, hi, 4 if "-JP" in code else 1 if rows else 7, *([code + "|" + r0] if r != r0 else [])])
    base = out[:]
    codes = collections.defaultdict(list)  # série -> matricules anglais de cette carte
    for g, code, s, _ in rows:
        if g == "E":
            codes[s].append(code)
    known = {c for cs in codes.values() for c in cs}
    for p in base:
        if p[0] not in known and "-JP" not in p[0]:  # réédition plus récente que langs.json : proposée dans toutes les langues
            p[4] = 7
    extra = {}
    for g, code, s, rs in rows:
        for r in rs or ["Rareté inconnue"]:
            hit = [p for p in base if loc(p[0], LANG[g]) == code and canon(p[1]) == canon(r)]
            for p in hit:
                p[4] |= BIT[g]
            if hit:
                continue
            # pas dans la base : prix de la même série et de la même rareté en anglais, s'il existe
            ref = next((p for p in base if canon(p[1]) == canon(r) and (p[0] in codes[s] or code and ck(p[0]) == ck(code))), None)
            key = (code or s, r)  # les toutes premières cartes japonaises n'ont pas de matricule : on affiche la série
            if key in extra:
                extra[key][4] |= BIT[g]
            else:
                extra[key] = [key[0], r, *(ref[2:4] if ref else (0, 0)), BIT[g], *([ref[5] if len(ref) > 5 else ref[0] + "|" + ref[1]] if ref else [])]
    return out + list(extra.values())


def fill(ps, cp):
    """Éditions sans prix (rareté française absente côté anglais, cartes japonaises…) : prix estimé d'après l'anglais, marqué par un 1 en 7e position.
    Dans l'ordre : prix médian des éditions de même rareté, sinon le même matricule dans une autre rareté, sinon l'édition la moins chère,
    sinon le prix de la carte chez YGOPRODeck (cp). Pas de clé de prix vers l'édition modèle : changer de langue doit retrouver la vraie édition."""
    priced = sorted((p for p in ps if p[2] > 0), key=lambda p: p[2])
    # le vrai prix d'une édition japonaise (« -JP » de la base, voir ajouts.py) ne sert pas de modèle aux autres : le marché n'est pas le même.
    # Il ne sert qu'en dernier, si même YGOPRODeck n'a pas de prix
    priced = [p for p in priced if "-JP" not in p[0] or len(p) > 5 and p[5]] or ([] if cp else priced)
    for p in ps:
        if p[2] > 0:
            continue
        same = [q for q in priced if canon(q[1]) == canon(p[1])]
        num = [q for q in priced if ck(q[0]) and ck(q[0]) == ck(p[0])]
        if p[1] == "Grand Master Rare" and not same:
            continue  # des centaines ou des milliers d'euros : le prix d'une autre rareté serait trompeur, mieux vaut aucun prix
        v = same[len(same) // 2][2] if same else num[0][2] if num else priced[0][2] if priced else cp
        if v:
            p[2:] = [v, v, p[4], p[5] if len(p) > 5 else 0, 1]
    return ps


assert fill([["A-FR1", "Rare", 0, 0, 2], ["A-EN1", "Super Rare", 9, 9, 1], ["B-EN2", "Rare", 2, 3, 1], ["C-EN3", "Rare", 5, 5, 1], ["D-EN4", "Rare", 7, 7, 1],
             ["A-FR5", "Ultra Rare", 0, 0, 2], ["A-EN5", "Common", 1, 1, 1], ["E-JP6", "Secret Rare", 0, 0, 4, "X|Y"]], 0) == [
    ["A-FR1", "Rare", 5, 5, 2, 0, 1], ["A-EN1", "Super Rare", 9, 9, 1], ["B-EN2", "Rare", 2, 3, 1], ["C-EN3", "Rare", 5, 5, 1], ["D-EN4", "Rare", 7, 7, 1],
    ["A-FR5", "Ultra Rare", 1, 1, 2, 0, 1], ["A-EN5", "Common", 1, 1, 1], ["E-JP6", "Secret Rare", 1, 1, 4, "X|Y", 1]]
assert fill([["Y-JP1", "Rare", 1, 1, 4], ["A-FR1", "Rare", 0, 0, 2], ["A-EN2", "Rare", 5, 5, 1]], 0)[1] == ["A-FR1", "Rare", 5, 5, 2, 0, 1]
assert [fill([["Y-JP1", "Rare", 1, 1, 4], ["A-FR1", "Rare", 0, 0, 2]], cp)[1][2] for cp in (4, 0)] == [4, 1]
assert fill([["B-1", "Grand Master Rare", 0, 0, 4], ["B-1", "Ultra Rare", 1, 1, 4]], 4)[0] == ["B-1", "Grand Master Rare", 0, 0, 4]
assert fill([["B-1", "Rare", 0, 0, 7]], 4) == [["B-1", "Rare", 4, 4, 7, 0, 1]] and fill([["B-1", "Rare", 0, 0, 7]], 0) == [["B-1", "Rare", 0, 0, 7]]


def mark(ps, unsure):
    """Après fill() : 2 en 7e position si le prix est réel mais sa version Cardmarket incertaine (« u » de build_prices.py). Une édition qui
    emprunte le prix d'une autre (française, japonaise…) suit la clé de prix qu'elle emprunte ; un prix estimé (1) reste estimé."""
    for p in ps:
        if p[2] > 0 and len(p) < 7 and (p[5] if len(p) > 5 else p[0] + "|" + p[1]) in unsure:
            p[5:] = [p[5] if len(p) > 5 else 0, 2]
    return ps


B = [["LOB-001", "Ultra Rare", 5, 9], ["SOD-EN001", "New", 1, 1]]
assert merge(B, [["E", "LOB-001", "Legend", ["Ultra Rare"]], ["E", "SOD-EN001", "Soul", ["Rare"]], ["F", "LDD-F001", "Legend", ["Ultra Rare"]],
                 ["F", "SOD-FR001", "Soul", ["Rare", "Ultimate Rare"]], ["J", "", "Starter Box", ["Ultra Rare"]]]) == [
    ["LOB-001", "Ultra Rare", 5, 9, 1], ["SOD-EN001", "Rare", 1, 1, 3, "SOD-EN001|New"], ["LDD-F001", "Ultra Rare", 5, 9, 2, "LOB-001|Ultra Rare"],
    ["SOD-FR001", "Ultimate Rare", 0, 0, 2], ["Starter Box", "Ultra Rare", 0, 0, 4]]

assert merge([["Y-JP071", "Secret Rare", 3, 3]], [["J", "Y-JP070", "Y", ["Secret Rare"]]]) == [["Y-JP071", "Secret Rare", 3, 3, 4], ["Y-JP070", "Secret Rare", 0, 0, 4]]
assert mark(fill(merge(B, [["E", "LOB-001", "Legend", ["Ultra Rare"]], ["E", "SOD-EN001", "Soul", ["Rare"]], ["F", "LDD-F001", "Legend", ["Ultra Rare"]],
                           ["F", "SOD-FR001", "Soul", ["Rare", "Ultimate Rare"]]]), 0), {"LOB-001|Ultra Rare", "SOD-EN001|New", "SOD-FR001|Ultimate Rare"}) == [
    ["LOB-001", "Ultra Rare", 5, 9, 1, 0, 2], ["SOD-EN001", "Rare", 1, 1, 3, "SOD-EN001|New", 2], ["LDD-F001", "Ultra Rare", 5, 9, 2, "LOB-001|Ultra Rare", 2],
    ["SOD-FR001", "Ultimate Rare", 1, 1, 2, 0, 1]]

nk = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())
UNSURE = set(P.get("u", []))
byid, exact, used, NAMES, ALL = {c[0]: c for c in L["c"] if c[0]}, {c[1]: c for c in L["c"]}, set(), [], {}
twice = collections.Counter(nk(c[1]) for c in L["c"])
near = {nk(c[1]): c for c in L["c"] if twice[nk(c[1])] == 1}  # « Rai-Mei » et « Raimei » sont deux cartes
full = lambda c: [[g, code, L["s"][s], [ABR.get(L["r"][r], L["r"][r]) for r in rs]] for g, code, s, rs in c[4]]
# cartes manga : Yugipedia ne donne que « Original Artwork Collection », sans numéro ni version ; ajouts.json a les quatre versions
MANGA = {a["s"] for a in json.load(open(os.path.join(os.path.dirname(__file__), "ajouts.json"), encoding="utf-8")) if "h" in a}
sans = lambda rows, printings: [x for x in rows if x[1] or x[2] != "Original Artwork Collection" or not any(p[0] in MANGA for p in printings)]
for cid, name, cp, printings, fr in P["c"]:
    c = exact.get(name) or byid.get(cid) or near.get(nk(name)) or [0, "", "", "", []]  # le nom d'abord : les deux sources n'ont pas toujours le même mot de passe
    used.add(c[1])
    ALL[cid] = (fr or c[2] or name, mark(fill(merge([[code, P["r"][r], lo, hi] for code, r, lo, hi in printings], sans(full(c), printings)), cp), UNSURE))
    NAMES.append([cid, ALL[cid][0], name, c[3]])
for c in L["c"]:  # cartes que la base des prix ne connaît pas : sans image ni prix, mais on peut les trouver par matricule ou par nom
    if c[0] and c[1] not in used and c[0] not in ALL:
        ALL[c[0]] = (c[2] or c[1], merge([], full(c)))
        NAMES.append([c[0], ALL[c[0]][0], c[1], c[3]])
        used.add(c[1])
# cartes sans mot de passe (jetons, compétences…) : un identifiant tiré du nom, le même à chaque fois. Seulement avec leurs matricules qui
# ne mènent encore à aucune carte : les deux sources n'écrivent pas toujours un nom pareil, et la carte serait proposée deux fois.
# ponytail: le jour où YGOPRODeck connaît la carte, elle change d'identifiant ; une ligne déjà enregistrée garde son nom et son prix, pas ses choix d'édition
deja = {ck(p[0]) for _, ps in ALL.values() for p in ps} - {None}
for c in L["c"]:
    rows = [r for r in full(c) if ck(r[1]) not in deja]
    if not c[0] and c[1] not in used and any(ck(r[1]) for r in rows):
        cid = 900000000 + zlib.crc32(c[1].encode("utf-8")) % 100000000
        assert cid not in ALL, c[1]
        ALL[cid] = (c[2] or c[1], merge([], rows))
        NAMES.append([cid, ALL[cid][0], c[1], c[3]])

sets = collections.defaultdict(lambda: collections.defaultdict(list))
for cid, (name, ps) in ALL.items():
    for code, r, lo, hi, *more in ps:
        k = ck(code)
        if k:  # [nom affiché, code, rareté, prix bas, prix haut, identifiant de la carte, langues, clé de prix, 1 si prix estimé ou 2 si version incertaine]
            sets[k.split("-")[0]][k].append([name, code, r, lo, hi, cid, *more])

out = os.path.join(os.path.dirname(__file__), "d")
shutil.rmtree(out, ignore_errors=True)
os.makedirs(out)
for prefix, keys in sets.items():
    raw = json.dumps(keys, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    open(os.path.join(out, prefix + ".json"), "wb").write(raw)
# cartes par paquets (c/0.json … c/511.json) : identifiant -> [nom, [[code, rareté, prix bas, prix haut, langues, clé de prix, 1 si prix estimé ou 2 si version incertaine], …]],
# pour proposer les éditions d'une carte reconnue par son illustration
cards = collections.defaultdict(dict)
for cid, (name, ps) in ALL.items():
    cards[cid % 512][cid] = [name, ps]
outc = os.path.join(os.path.dirname(__file__), "c")
shutil.rmtree(outc, ignore_errors=True)
os.makedirs(outc)
for b, cs in cards.items():
    raw = json.dumps(cs, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    open(os.path.join(outc, f"{b}.json"), "wb").write(raw)
# type et attribut de carte, pour trier et filtrer la collection : {"k": [libellés dans l'ordre du tri], "i": [[identifiants de ce type], …], "a": {attribut: [identifiants]}}
KINDS = ["Monstre normal", "Monstre à effet", "Monstre rituel", "Monstre fusion", "Monstre synchro", "Monstre Xyz", "Monstre pendule", "Monstre lien",
         "Magie normale", "Magie jeu-rapide", "Magie continue", "Magie d'équipement", "Magie de terrain", "Magie rituelle",
         "Piège normal", "Piège continu", "Contre-piège", "Jeton", "Compétence"]


def kind(t):
    typ, _, race = t.partition("|")
    if typ == "Spell Card":
        return {"Quick-Play": 9, "Continuous": 10, "Equip": 11, "Field": 12, "Ritual": 13}.get(race, 8)
    if typ == "Trap Card":
        return {"Continuous": 15, "Counter": 16}.get(race, 14)
    if typ in ("Token", "Skill Card"):
        return 17 if typ == "Token" else 18
    for w, i in (("Pendulum", 6), ("Link", 7), ("XYZ", 5), ("Synchro", 4), ("Fusion", 3), ("Ritual", 2)):
        if w in typ:
            return i
    return 0 if typ.startswith("Normal") else 1


assert [kind(t) for t in ("Normal Tuner Monster", "Pendulum Effect Fusion Monster", "Spell Card|Field", "Trap Card|Normal", "Flip Effect Monster")] == [0, 6, 12, 14, 1]
byk = [[] for _ in KINDS]
for cid, t in P.get("t", {}).items():
    byk[kind(t)].append(int(cid))
assert sum(map(len, byk)) > 10000, "types de cartes absents de prices.json : relancer build_prices.py"
bya = collections.defaultdict(list)  # attribut des monstres : {"FIRE": [identifiants], …}
for cid, a in P.get("a", {}).items():
    bya[a].append(int(cid))
assert len(bya) >= 6, "attributs absents de prices.json : relancer build_prices.py"
json.dump({"k": KINDS, "i": [sorted(x) for x in byk], "a": {a: sorted(x) for a, x in sorted(bya.items())}}, open(os.path.join(os.path.dirname(__file__), "t.json"), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
# recherche par nom : [[identifiant, nom affiché, nom anglais s'il est différent, nom japonais], …]
open(os.path.join(os.path.dirname(__file__), "n.json"), "wb").write(
    json.dumps([[i, a, "" if a == b else b, j] for i, a, b, j in NAMES], ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
json.dump({"d": P["d"], "p": sorted(sets), "x": P.get("x", {})}, open(os.path.join(out, "_index.json"), "w"), separators=(",", ":"))  # x : série -> extension Cardmarket
assert len(sets) > 500
print(len(sets), "sets ->", out)
