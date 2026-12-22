"""Construit prices.json dans le dossier courant : cartes + éditions (YGOPRODeck) avec prix par édition en euros
(guide de prix public Cardmarket). À lancer depuis le dossier parent de scan-direct/, où split.py et history.py le lisent :
  python scan-direct/build_prices.py   puis   python scan-direct/split.py   et   python scan-direct/history.py add
Refaire un relevé passé à partir de fichiers déjà téléchargés (ygo.json, fr.json, prod.json, guide.json) :
  python -I scan-direct/build_prices.py <dossier> <date AAAA-MM-JJ>
"""
import json, re, os, sys, glob, math, statistics, datetime, collections, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.append(HERE)  # python -I ne l'ajoute pas
from versions import Choix, groupes, proches
CACHE, DAY = sys.argv[1:3] if len(sys.argv) > 2 else ("", datetime.date.today().isoformat())


def get(url, name):
    if CACHE:
        return json.load(open(os.path.join(CACHE, name), encoding="utf-8"))
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    return json.load(urllib.request.urlopen(req))


CM = "https://downloads.s3.cardmarket.com/productCatalog/"
ygo = get("https://db.ygoprodeck.com/api/v7/cardinfo.php", "ygo.json")["data"]
fr = {c["id"]: c["name"] for c in get("https://db.ygoprodeck.com/api/v7/cardinfo.php?language=fr", "fr.json")["data"]}  # noms français
prod = get(CM + "productList/products_singles_3.json", "prod.json")["products"]
guide = {p["idProduct"]: p for p in get(CM + "priceGuide/price_guide_3.json", "guide.json")["priceGuides"]}

nk = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())


def price(p):  # médiane de la tendance et des moyennes sur 7 et 30 jours : une tendance cassée (0,02 € pour une carte à 5 €) ne compte plus
    vs = [v for v in (p.get("trend"), p.get("avg7"), p.get("avg30")) if v]
    return round(statistics.median(vs), 2) if vs else p.get("avg") or p.get("low") or 0


assert price({"trend": 0.02, "avg7": 5.85, "avg30": 13.23}) == 5.85 and price({"trend": 3, "avg": 2}) == 3 and price({"low": 1}) == 1

# Quelle version Cardmarket pour quelle édition : voir versions.py. p/_cm.json garde d'une semaine à l'autre le n° de produit choisi pour chaque
# édition, et l'extension choisie pour chaque set (« @nom du set »). Sans lui, une petite variation de prix ferait changer de version, et la courbe
# sauter. L'effacer (ou l'abîmer) fait seulement tout choisir à nouveau.
CM_IDS = os.path.join(HERE, "p", "_cm.json")


def souvenir(f):
    try:
        d = json.load(open(f, encoding="utf-8"))
        return {k: i for k, i in d.items() if type(i) is int}
    except (OSError, ValueError, AttributeError) as e:  # absent, illisible, ou pas un dictionnaire
        print("p/_cm.json inutilisable, toutes les versions sont choisies à nouveau :", e)
        return {}


old = souvenir(CM_IDS)
# tirés de l'historique p/ : le dernier prix TCGplayer (dollars) de chaque édition, qui dit laquelle des versions Cardmarket est la bonne,
# et son dernier prix en euros
usd, dernier = {}, {}
for f in glob.glob(os.path.join(HERE, "p", "[!_]*.json")):
    for k, v in json.load(open(f, encoding="utf-8")).items():
        dernier[k] = v[3][-1] / 100
        s = [x for x in v[1] if x]
        if s:
            usd[k] = max(s[-1] - 25, 2) / 100  # sans les 25 centimes que clean() (history.py) ajoute pour calmer la courbe


def combler(prix, old, dernier):
    """Un produit retenu la semaine dernière et sans prix cette semaine garde son dernier prix : sinon l'édition prendrait le prix d'une autre
    version, et la garderait une fois le vrai prix revenu. Un produit retiré par Cardmarket, lui, n'est plus dans prix : on choisit à nouveau."""
    return {**prix, **{i: dernier[k] for k, i in old.items() if prix.get(i) == 0 and k in dernier}}


assert combler({1: 0, 2: 5, 3: 0}, {"A": 1, "B": 2, "C": 3, "D": 4}, {"A": 9, "B": 9, "D": 9}) == {1: 9, 2: 5, 3: 0}
# Cardmarket : extension -> {nom: [prix des versions]}
exp = collections.defaultdict(lambda: collections.defaultdict(list))
prix = combler({p["idProduct"]: price(guide.get(p["idProduct"], {})) for p in prod}, old, dernier)
for p in prod:
    if prix[p["idProduct"]]:
        exp[p["idExpansion"]][nk(p["name"])].append(prix[p["idProduct"]])
has = collections.defaultdict(set)
for e, names in exp.items():
    for n in names:
        has[n].add(e)

# YGOPRODeck : nom de set -> noms de cartes, puis set -> extension Cardmarket qui lui ressemble le plus
sets = collections.defaultdict(set)
for c in ygo:
    for s in c.get("card_sets", []):
        sets[s["set_name"]].add(nk(c["name"]))


def extension(notes, avant=None):
    """notes : {extension: ressemblance avec le set, de 0 à 1} ; avant : l'extension de la semaine dernière -> extension, ou None"""
    # à égalité parfaite (une série et ses rééditions ont les mêmes cartes) : l'extension la plus ancienne chez Cardmarket,
    # celle des tirages européens. Sans cette règle le choix changeait d'un lancement à l'autre, et les prix avec.
    e = max(notes, key=lambda e: (notes[e], -e))
    if notes.get(avant, 0) >= 0.5 and notes[avant] > notes[e] - 0.1:
        e = avant  # une seule carte sans prix, ou une réédition toute neuve, ne doit pas faire changer tout le set
    return e if notes[e] >= 0.5 else None


assert extension({7: 1, 3: 1}) == 3 and extension({7: .99, 3: 1}, 7) == extension({7: 1, 3: 1}, 7) == 7  # à peu près à égalité : on ne change pas…
assert extension({7: .6, 3: 1}, 7) == extension({3: 1}, 7) == 3 and extension({7: .4, 3: .45}, 7) is None  # … mais une bien meilleure l'emporte
set2exp = {}
for sn, names in sets.items():
    votes = collections.Counter(e for n in names for e in has.get(n, ()))
    if votes:
        e = extension({e: k / len(names | set(exp[e])) for e, k in votes.items()}, old.get("@" + sn))
        if e:
            set2exp[sn] = e
# Séries rattachées à une extension de 2023 qui a les mêmes cartes à quelques-unes près (Invasion of Chaos : 5344, la réédition du 25e anniversaire) :
# l'extension d'origine, à la main. Pas de règle « toujours la plus ancienne » : elle casserait RA01, dont la bonne extension est la récente.
for sn, e in {"Invasion of Chaos": 1028, "Dark Beginning 2": 1029, "Dark Revelation Volume 1": 1020}.items():
    if sn in set2exp and e in exp:
        set2exp[sn] = e

# extension Cardmarket de chaque série (« LOB »…) : « Voir sur Cardmarket » y limite sa recherche, le pare-feu de Cardmarket bloquant
# les liens directs vers un produit (split.py la met dans d/_index.json)
xp = collections.defaultdict(collections.Counter)
for c in ygo:
    for s in c.get("card_sets", []):
        if s["set_name"] in set2exp:
            xp[s["set_code"].split("-")[0]][set2exp[s["set_name"]]] += 1
xp = {k: v.most_common(1)[0][0] for k, v in xp.items()}

RANK = ["Common", "Short Print", "Super Short Print", "Starfoil Rare", "Mosaic Rare", "Shatterfoil Rare", "Rare", "Super Rare", "Ultra Rare",
        "Ultra Rare (Pharaoh's Rare)", "Secret Rare", "Ultimate Rare", "Gold Rare", "Ghost Rare", "Platinum Secret Rare", "Prismatic Secret Rare",
        "Collector's Rare", "Quarter Century Secret Rare", "Starlight Rare", "Grand Master Rare"]
ALIAS = {"Cr": "Collector's Rare", "Extra Secret": "Extra Secret Rare", "PLatinum Secret Rare": "Platinum Secret Rare", "Starfoil": "Starfoil Rare"}
JUNK = {"2", "3", "New", "New artwork", "Reprint", "European debut", "Oceanian debut", "European & Oceanian debut", "force-SMW", ""}  # pas des raretés
rank = lambda r: RANK.index(ALIAS.get(r, r)) if ALIAS.get(r, r) in RANK else RANK.index("Ultra Rare")


def pick(vs, ps, s):
    """Prix d'une édition s parmi les versions Cardmarket vs (triées) de sa carte dans son extension ; ps : les éditions de la carte dans ce set.
    Le fichier Cardmarket ne dit pas quelle version est laquelle : on prend celle dont le prix est le plus proche du prix américain
    de l'édition ; sans prix américain, « plus rare = plus cher » : les versions sont réparties dans l'ordre des raretés."""
    if not vs:
        return 0
    ref = usd.get(s["set_code"] + "|" + s["set_rarity"]) or float(s.get("set_price") or 0)
    if ref:
        return min(vs, key=lambda v: abs(math.log(v / (ref * 0.93))))  # dollars -> euros, à peu près : seul l'ordre de grandeur compte
    ranks = sorted(rank(x["set_rarity"]) for x in ps if x["set_rarity"] not in JUNK) or [0]
    pos = [i for i, r in enumerate(ranks) if r == rank(s["set_rarity"])] or [0]
    return vs[round(statistics.mean(pos) / max(len(ranks) - 1, 1) * (len(vs) - 1))]


S = lambda c, r, p=0: {"set_code": c, "set_rarity": r, "set_price": p}
assert pick([1, 50, 900], [S("A-1", "Ultra Rare", 60)], S("A-1", "Ultra Rare", 60)) == 50  # le prix américain choisit
three = [S("B-1", "Ultra Rare"), S("B-1", "Grand Master Rare"), S("B-1", "New"), S("B-1", "Starlight Rare")]
assert [pick([0.2, 40, 3000], three, s) for s in three] == [0.2, 3000, 0.2, 40]  # sans prix américain : dans l'ordre des raretés

best, ids, unsure = {}, {"@" + sn: e for sn, e in set2exp.items()}, set()
G = groupes(ygo, prod, prix, set2exp, usd, nk, ALIAS, JUNK)
choix = Choix(G, rank)
for g in G:
    m, doute = choix(g, {case: old[k] for case, k in g["keys"] if k in old})
    for case, k in g["keys"]:
        v = best[g["id"], k] = prix[m[case]]
        if g["n"] > 1 and v:
            ids[k] = m[case]
        if doute[case] and (g["n"] > 1 or len(g["R"]) > 1) or not v:  # sans prix pour la version choisie, pick() en prend une autre
            unsure.add(k)
bouge = [k for k, i in ids.items() if old.get(k, i) != i]
print(f"{len(ids) - len(set2exp)} versions Cardmarket choisies, {sum(k[0] != '@' for k in bouge)} changées depuis la dernière fois ;",
      f"{len(set2exp)} sets rattachés, changés :", [k[1:] for k in bouge if k[0] == "@"])

rar, cards, priced, total = [], [], 0, 0
for c in ygo:
    by_set = collections.defaultdict(list)
    for s in c.get("card_sets", []):
        by_set[s["set_name"]].append(s)
    out = []
    for sn, ps in by_set.items():
        vs = sorted(exp[set2exp[sn]].get(nk(c["name"]), [])) if sn in set2exp else []
        for s in ps:
            k = s["set_code"] + "|" + s["set_rarity"]
            v = best.get((c["id"], k))  # un seul prix (bas = haut) : plus de fourchette de la version la moins chère à la plus chère
            if not v:
                v = pick(vs, ps, s)
                if v and not proches(vs[0], vs[-1]):  # rareté inconnue (« New »…) : rien ne dit laquelle de ces versions c'est
                    unsure.add(k)
            if s["set_rarity"] not in rar:
                rar.append(s["set_rarity"])
            out.append([s["set_code"], rar.index(s["set_rarity"]), v, v])
            lo = v
            total += 1
            priced += lo > 0
    cards.append([c["id"], c["name"], float(c["card_prices"][0]["cardmarket_price"] or 0), out, fr.get(c["id"], "")])

# éditions absentes de YGOPRODeck, avec leur produit Cardmarket choisi à la main (YAC1 : JP001 à JP026 et cartes manga, voir ajouts.py)
par_id, par_nom, ou = {c[0]: c for c in cards}, {c[1]: c for c in reversed(cards)}, {p["idProduct"]: p["idExpansion"] for p in prod}
neuves = []  # cartes que YGOPRODeck ne connaît pas (t et a dans ajouts.json)
for a in json.load(open(os.path.join(HERE, "ajouts.json"), encoding="utf-8")):
    c = par_id.get(a["id"]) or par_nom.get(a["n"])
    if not c:
        c = [a["id"], a["n"], 0, [], ""]
        cards.append(c)
    if "t" in a:  # inconnue de YGOPRODeck : si elle y arrive un jour, elle garde l'identifiant déjà enregistré dans les collections
        c[0] = a["id"]
        neuves.append(a)
    c[3][:] = [p for p in c[3] if p[0] != a["s"]]  # ajouts.json a le dernier mot sur ce matricule
    for r, i in a["v"].items():
        v, k = prix.get(i, 0), a["s"] + "|" + r
        if r not in rar:
            rar.append(r)
        c[3].append([a["s"], rar.index(r), v, v])
        total, priced = total + 1, priced + (v > 0)
        if i in ou:
            ids[k] = i  # pour garder son dernier prix une semaine où Cardmarket n'en donne pas (combler)
            xp[a["s"].split("-")[0]] = ou[i]
        (unsure.add if r in a.get("?", ()) else unsure.discard)(k)  # l'avis d'ici, pas celui du choix automatique

assert len(cards) > 10000 and priced > total * 0.8, f"données anormales : {len(cards)} cartes, {priced}/{total} éditions avec prix"
# type de chaque carte (« Spell Card|Quick-Play »…), pour trier la collection : split.py en tire t.json
kinds = {c["id"]: c["type"] + ("|" + c.get("race", "") if c["type"] in ("Spell Card", "Trap Card") else "") for c in ygo}
attrs = {c["id"]: c["attribute"] for c in ygo if c.get("attribute")}  # FIRE, WATER… (monstres seulement)
for a in neuves:
    kinds[a["id"]], attrs[a["id"]] = a["t"], a["a"]
assert len(xp) > 300, f"extensions Cardmarket anormales : {len(xp)} séries"
json.dump({"d": DAY, "r": rar, "c": cards, "t": kinds, "a": attrs, "x": xp, "u": sorted(unsure)},  # u : éditions dont la version est incertaine
          open("prices.json", "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
json.dump(ids, open(CM_IDS, "w", encoding="utf-8"), separators=(",", ":"))
print(f"{len(cards)} cartes, {priced}/{total} éditions avec prix, {len(unsure)} incertaines -> prices.json")
