"""Construit prices.json dans le dossier courant : cartes + éditions (YGOPRODeck) avec prix par édition en euros
(guide de prix public Cardmarket). À lancer depuis le dossier parent de scan-direct/, où split.py et history.py le lisent :
  python scan-direct/build_prices.py   puis   python scan-direct/split.py   et   python scan-direct/history.py add
"""
import json, re, datetime, collections, urllib.request


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    return json.load(urllib.request.urlopen(req))


CM = "https://downloads.s3.cardmarket.com/productCatalog/"
ygo = get("https://db.ygoprodeck.com/api/v7/cardinfo.php")["data"]
fr = {c["id"]: c["name"] for c in get("https://db.ygoprodeck.com/api/v7/cardinfo.php?language=fr")["data"]}  # noms français
prod = get(CM + "productList/products_singles_3.json")["products"]
guide = {p["idProduct"]: p for p in get(CM + "priceGuide/price_guide_3.json")["priceGuides"]}

nk = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())
price = lambda p: next((v for v in (p.get("trend"), p.get("avg"), p.get("low")) if v), 0)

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

RANK = ["Common", "Short Print", "Super Short Print", "Rare", "Super Rare", "Ultra Rare", "Secret Rare", "Ultimate Rare",
        "Gold Rare", "Ghost Rare", "Platinum Secret Rare", "Prismatic Secret Rare", "Collector's Rare",
        "Quarter Century Secret Rare", "Starlight Rare"]
rank = lambda r: RANK.index(r) if r in RANK else 5

rar, cards, priced, total = [], [], 0, 0
for c in ygo:
    by_set = collections.defaultdict(list)
    for s in c.get("card_sets", []):
        by_set[s["set_name"]].append(s)
    out = []
    for sn, ps in by_set.items():
        vs = sorted(exp[set2exp[sn]].get(nk(c["name"]), [])) if sn in set2exp else []
        ranks = [rank(s["set_rarity"]) for s in ps]
        # ponytail: quand un set a autant de versions Cardmarket que de raretés distinctes, on suppose
        # « plus rare = plus cher » ; sinon on garde la fourchette min-max (le fichier Cardmarket ne nomme pas les versions)
        zipped = len(vs) == len(ps) and len(set(ranks)) == len(ps)
        order = sorted(range(len(ps)), key=lambda i: ranks[i])
        for i, s in enumerate(ps):
            lo, hi = (vs[order.index(i)],) * 2 if zipped else (vs[0], vs[-1]) if vs else (0, 0)
            if s["set_rarity"] not in rar:
                rar.append(s["set_rarity"])
            out.append([s["set_code"], rar.index(s["set_rarity"]), lo, hi])
            total += 1
            priced += lo > 0
    cards.append([c["id"], c["name"], float(c["card_prices"][0]["cardmarket_price"] or 0), out, fr.get(c["id"], "")])

assert len(cards) > 10000 and priced > total * 0.8, f"données anormales : {len(cards)} cartes, {priced}/{total} éditions avec prix"
# type de chaque carte (« Spell Card|Quick-Play »…), pour trier la collection : split.py en tire t.json
kinds = {c["id"]: c["type"] + ("|" + c.get("race", "") if c["type"] in ("Spell Card", "Trap Card") else "") for c in ygo}
attrs = {c["id"]: c["attribute"] for c in ygo if c.get("attribute")}  # FIRE, WATER… (monstres seulement)
json.dump({"d": datetime.date.today().isoformat(), "r": rar, "c": cards, "t": kinds, "a": attrs},
          open("prices.json", "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
print(f"{len(cards)} cartes, {priced}/{total} éditions avec prix -> prices.json")
