"""Construit prices.json dans le dossier courant : cartes + éditions (YGOPRODeck) avec prix par édition en euros
(guide de prix public Cardmarket). À lancer depuis le dossier parent de scan-direct/, où split.py et history.py le lisent :
  python scan-direct/build_prices.py   puis   python scan-direct/split.py   et   python scan-direct/history.py add
Refaire un relevé passé à partir de fichiers déjà téléchargés (ygo.json, fr.json, prod.json, guide.json) :
  python -I scan-direct/build_prices.py <dossier> <date AAAA-MM-JJ>
"""
import json, re, os, sys, glob, math, statistics, datetime, collections, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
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

# dernier prix TCGplayer (dollars) de chaque édition, tiré de l'historique p/ : il dit laquelle des versions Cardmarket est la bonne
usd = {}
for f in glob.glob(os.path.join(HERE, "p", "[!_]*.json")):
    for k, v in json.load(open(f, encoding="utf-8")).items():
        s = [x for x in v[1] if x]
        if s:
            usd[k] = s[-1] / 100

# Cardmarket : extension -> {nom: [prix des versions]}
exp = collections.defaultdict(lambda: collections.defaultdict(list))
for p in prod:
    v = price(guide.get(p["idProduct"], {}))
    if v:
        exp[p["idExpansion"]][nk(p["name"])].append(v)
has = collections.defaultdict(set)
for e, names in exp.items():
    for n in names:
        has[n].add(e)

# YGOPRODeck : nom de set -> noms de cartes, puis set -> extension Cardmarket qui lui ressemble le plus
sets = collections.defaultdict(set)
for c in ygo:
    for s in c.get("card_sets", []):
        sets[s["set_name"]].add(nk(c["name"]))
set2exp = {}
for sn, names in sets.items():
    votes = collections.Counter(e for n in names for e in has.get(n, ()))
    if votes:
        # à égalité parfaite (une série et ses rééditions ont les mêmes cartes) : l'extension la plus ancienne chez Cardmarket,
        # celle des tirages européens. Sans cette règle le choix changeait d'un lancement à l'autre, et les prix avec.
        e, j = max(((e, k / len(names | set(exp[e]))) for e, k in votes.items()), key=lambda x: (x[1], -x[0]))
        if j >= 0.5:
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

rar, cards, priced, total = [], [], 0, 0
for c in ygo:
    by_set = collections.defaultdict(list)
    for s in c.get("card_sets", []):
        by_set[s["set_name"]].append(s)
    out = []
    for sn, ps in by_set.items():
        vs = sorted(exp[set2exp[sn]].get(nk(c["name"]), [])) if sn in set2exp else []
        for s in ps:
            v = pick(vs, ps, s)  # un seul prix (bas = haut) : plus de fourchette de la version la moins chère à la plus chère
            if s["set_rarity"] not in rar:
                rar.append(s["set_rarity"])
            out.append([s["set_code"], rar.index(s["set_rarity"]), v, v])
            lo = v
            total += 1
            priced += lo > 0
    cards.append([c["id"], c["name"], float(c["card_prices"][0]["cardmarket_price"] or 0), out, fr.get(c["id"], "")])

assert len(cards) > 10000 and priced > total * 0.8, f"données anormales : {len(cards)} cartes, {priced}/{total} éditions avec prix"
# type de chaque carte (« Spell Card|Quick-Play »…), pour trier la collection : split.py en tire t.json
kinds = {c["id"]: c["type"] + ("|" + c.get("race", "") if c["type"] in ("Spell Card", "Trap Card") else "") for c in ygo}
attrs = {c["id"]: c["attribute"] for c in ygo if c.get("attribute")}  # FIRE, WATER… (monstres seulement)
assert len(xp) > 300, f"extensions Cardmarket anormales : {len(xp)} séries"
json.dump({"d": DAY, "r": rar, "c": cards, "t": kinds, "a": attrs, "x": xp},
          open("prices.json", "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
print(f"{len(cards)} cartes, {priced}/{total} éditions avec prix -> prices.json")
