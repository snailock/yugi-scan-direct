"""Quelle version Cardmarket est quelle édition ? (utilisé par build_prices.py ; vérification : python versions.py)
Le fichier Cardmarket donne plusieurs produits du même nom dans une extension, sans dire leur rareté. Trois indices se complètent :
  - une rareté = un produit : deux raretés d'une carte ne se partagent jamais la même version ;
  - Cardmarket numérote les raretés d'une extension dans un ordre régulier, appris ici sur toutes les cartes du set : un prix absurde
    sur une carte n'y change rien ;
  - le prix américain de l'édition, qui peut contredire cet ordre quand l'écart est net (une carte sur 50 n'est pas numérotée comme son set).
Groupe = une carte, un set, une numérotation régionale (LOB-001, LOB-E001 et LOB-EN001 en font trois) :
  {"id": carte, "exp": extension, "R": {(rareté, matricule): prix en dollars ou None}, "V": [(n° de produit, prix en euros)],
   "n": nombre de produits de ce nom, même sans prix, "keys": [((rareté, matricule), clé de prix)]}
"""
import re, math, itertools, collections, statistics

# Réglages mesurés sur 1 823 groupes sans ambiguïté (3 mal placés, contre 308 avec « le prix le plus proche »).
POIDS = 3.0     # poids des prix de la carte face à l'ordre appris
PLAFOND = 2.0   # un prix absurde ne pèse jamais plus qu'un écart de x7 (e²)
ORDRE = 5.0     # poids maximal de l'ordre appris
MARGE, MARGE1 = 2.0, 3.5  # en dessous, un autre choix est presque aussi bon : version incertaine (MARGE1 : une seule rareté, donc pas d'ordre pour aider)
GARDE = 3.0     # le choix de la semaine dernière reste, sauf si un autre est meilleur d'au moins autant
COMMUNE = {"Short Print": "Common", "Super Short Print": "Common"}  # la même carte pour Cardmarket (et pour split.py)

ecart = lambda eur, usd: math.log((eur + .05) / (usd * .93 + .05))  # dollars -> euros ; 5 centimes de chaque côté : les centimes ne décident de rien


def cout(eur, usd):
    if not (eur and usd):
        return 1  # prix inconnu : ni bon ni mauvais
    e = abs(ecart(eur, usd))
    return min(PLAFOND, e) + e / 1000  # le petit reste départage deux versions toutes deux au plafond : la plus proche


proches = lambda a, b: 1 / 1.5 < (a + .05) / (b + .05) < 1.5  # se tromper entre ces deux versions ne se verrait pas


def aligner(cases, produits):
    """cases : [(case, dollars)], produits : [(n°, euros)], au moins aussi nombreux -> {case: n°} : un produit par case,
    les deux ordres respectés, écart total le plus petit"""
    n, m = len(cases), len(produits)
    T = [[0] * (m + 1)] + [[1e9] * (m + 1) for _ in cases]
    for i in range(1, n + 1):
        for j in range(i, m + 1):
            T[i][j] = min(T[i][j - 1], T[i - 1][j - 1] + cout(produits[j - 1][1], cases[i - 1][1]))
    out, j = {}, m
    for i in range(n, 0, -1):
        while T[i][j] == T[i][j - 1]:
            j -= 1
        j -= 1
        out[cases[i - 1][0]] = produits[j][0]
    return out


def groupes(ygo, prod, prix, set2exp, usd, nk, alias, junk):
    """prix : {n° de produit: euros}, usd : {clé de prix: dollars} -> [groupe] (voir en haut)"""
    par_nom, out = collections.defaultdict(list), []
    for p in prod:
        par_nom[p["idExpansion"], nk(p["name"])].append((p["idProduct"], prix[p["idProduct"]]))
    for c in ygo:
        t = collections.defaultdict(lambda: ({}, []))
        for s in c.get("card_sets", []):
            r, code = alias.get(s["set_rarity"], s["set_rarity"]), s["set_code"]
            if r in junk:
                continue
            key = code + "|" + s["set_rarity"]
            case = (COMMUNE.get(r, r), code)
            R, keys = t[s["set_name"], re.sub(r"^(EN|E(?=\d))?.*", r"\1", code.split("-")[-1])]
            R[case] = R.get(case) or usd.get(key) or float(s.get("set_price") or 0) or None
            keys.append((case, key))
        for (sn, _), (R, keys) in t.items():
            e = set2exp.get(sn)
            tous = par_nom.get((e, nk(c["name"])), [])
            V = sorted(v for v in tous if v[1] or len(R) > 1)  # sans prix, un produit ne sert qu'à compter les raretés
            if any(v for _, v in V):
                out.append({"id": c["id"], "exp": e, "R": R, "V": V, "n": len(tous), "keys": keys})
    return out


class Choix:
    """Choix(groupes, rang)(groupe, avant) -> {case: n° de produit}, {case: version incertaine ?}"""

    def __init__(self, G, rang):
        self.rang = lambda case: (rang(case[0]), case[1])
        self.voix = collections.defaultdict(float)  # (extension, rareté a, rareté b) -> à quel point a y est numérotée avant b
        self.usage = collections.Counter()  # (a, b) -> nombre d'extensions où a passe avant b : l'habitude générale
        self.pareils = collections.defaultdict(list)  # groupes du même set avec les mêmes raretés
        for g in G:
            R, V = g["R"], g["V"]
            if len(R) == len(V) > 1:
                self.pareils[self.sorte(g)].append(g)
                connus = sorted((r for r in R if R[r]), key=lambda r: R[r])
                place = aligner([(r, R[r]) for r in connus], sorted(V, key=lambda t: t[1]))  # la moins chère en dollars = la moins chère en euros
                for a, b in itertools.combinations(connus, 2):
                    if a[0] != b[0]:
                        k = (a[0], b[0]) if place[a] < place[b] else (b[0], a[0])
                        self.voix[(g["exp"], *k)] += min(1, math.log(R[b] / R[a]))  # prix presque égaux : ce groupe n'apprend rien
        for (e, a, b), w in list(self.voix.items()):
            self.usage[a, b] += w > self.voix.get((e, b, a), 0)

    sorte = staticmethod(lambda g: (g["exp"], tuple(sorted(r[0] for r in g["R"]))))

    def ordre(self, exp, a, b):
        """> 0 : dans cette extension, la case a est numérotée avant la case b"""
        if a[0] == b[0]:
            return 1.0 if a[1] < b[1] else -1.0
        k, h = (a[0], b[0]), (b[0], a[0])
        p = (self.usage[k] + (self.rang(a) < self.rang(b)) + .25) / (self.usage[k] + self.usage[h] + 1.5)
        return math.log((self.voix.get((exp, *k), 0) + 2 * p + .05) / (self.voix.get((exp, *h), 0) + 2 * (1 - p) + .05))

    def __call__(self, g, avant=None):
        """avant : le choix de la semaine dernière. Il ne sert plus dès qu'un de ses produits a disparu ou n'a plus de prix."""
        R, V = g["R"], g["V"]
        eur, cases = dict(V), sorted(R, key=self.rang)
        if not avant or set(avant) != set(R) or not all(eur.get(i) for i in avant.values()):
            avant = None
        if len(V) < len(R) or len(V) > len(R) and not all(R.values()):
            # une rareté sans produit à elle, ou un produit en trop et pas de prix en dollars : le prix le plus proche, sinon l'ordre des raretés
            vs = sorted((v, i) for i, v in V if v)
            choix = {r: (min(vs, key=lambda t: cout(t[0], R[r])) if R[r] else vs[round(n / max(len(cases) - 1, 1) * (len(vs) - 1))])[1]
                     for n, r in enumerate(cases)}
            return avant or choix, dict.fromkeys(R, len(V) > 1 or len({r[0] for r in R}) > 1)  # un seul produit, une seule rareté : c'est lui
        O = {(a, b): self.ordre(g["exp"], a, b) for a in cases for b in cases if a != b}
        suite = sorted(cases, key=lambda a: -sum(O[a, b] > 0 for b in cases if b != a))
        muets = [r for r in cases if not R[r]]
        if len(R) == len(V) and muets and len(muets) < len(R):
            # les raretés sans prix en dollars prennent les places que les autres laissent, d'après l'ensemble du set
            P, connus = self.pareils[self.sorte(g)], [r for r in suite if R[r]]
            typique = lambda r: statistics.median([h["R"][q] for h in P for q in h["R"] if q[0] == r[0] and h["R"][q]] or [R[r]])
            pris = set(aligner([(r, typique(r)) for r in connus],
                               [(j, statistics.median(h["V"][j][1] for h in P)) for j in range(len(V))]).values())
            reste = muets[:]
            suite = [connus.pop(0) if j in pris else reste.pop(0) for j in range(len(V))]
            for a, b in itertools.combinations(suite, 2):
                if not (R[a] and R[b]):
                    O[a, b] = 3.0 if R[a] or R[b] else 1.0
                    O[b, a] = -O[a, b]
        propre = lambda m: sum(cout(eur[i], R[r]) for r, i in m.items())
        total = lambda m: POIDS * propre(m) + min(ORDRE, sum(max(0, -2 * O[a, b]) for a in m for b in m if m[a] < m[b]))

        def voisins(m):  # tout ce qu'on obtient en échangeant deux cases, ou en donnant à une case un produit libre
            for a, b in itertools.combinations(m, 2):
                yield {**m, a: m[b], b: m[a]}
            for a in m:
                for i in eur:
                    if i not in m.values():
                        yield {**m, a: i}

        m = aligner([(r, R[r]) for r in suite], V)
        c = total(m)
        while True:
            mieux = min(((total(n), k, n) for k, n in enumerate(voisins(m))), default=None)
            if not mieux or mieux[0] > c - 1e-9:
                break
            c, _, m = mieux
        if avant and len(set(avant.values())) == len(R) and total(avant) - c < GARDE:  # deux raretés ont pu partager un produit tant que l'autre manquait
            m, c = avant, total(avant)
        # incertain : plus de 4 fois loin du prix américain…
        doute = {r: bool(R[r] and eur[m[r]]) and abs(ecart(eur[m[r]], R[r])) > math.log(4) for r in R}
        for n in voisins(m):  # … ou un autre choix presque aussi bon, ou l'ordre du set qui l'emporte sur les prix de la carte, si le prix en dépend…
            if total(n) - c < (MARGE if len(R) > 1 else MARGE1) or propre(m) - propre(n) > (math.log(2) if len(V) == len(R) else 0):
                for r in m:
                    doute[r] |= n[r] != m[r] and not proches(eur[n[r]], eur[m[r]])
        for a, b in itertools.combinations(muets, 2):  # … ou deux raretés sans prix en dollars : rien ne dit laquelle est laquelle
            if not proches(eur[m[a]], eur[m[b]]):
                doute[a] = doute[b] = True
        return m, doute


# --- vérifications (à chaque import : quelques millisecondes) ---
assert aligner([("a", 1), ("b", 50)], [(1, 1), (2, 9), (3, 45)]) == {"a": 1, "b": 3}
_A, _B, _C = ("Common", "X-1"), ("Ultra Rare", "X-1"), ("Secret Rare", "X-1")
_g = lambda V, R={_A: .2, _B: 5, _C: 60}, n=0: {"id": n, "exp": 1, "R": dict(R), "V": V}
_C1 = Choix([_g([(1, .2), (2, 5), (3, 55)], n=n) for n in range(9)], ["Common", "Ultra Rare", "Secret Rare"].index)
assert _C1(_g([(1, .2), (2, 5), (3, 55)])) == ({_A: 1, _B: 2, _C: 3}, {_A: False, _B: False, _C: False})
assert _C1(_g([(1, 900), (2, 5), (3, 55)])) == ({_A: 1, _B: 2, _C: 3}, {_A: True, _B: False, _C: False})  # prix absurde : même version, mais signalé
assert _C1(_g([(1, 55), (2, .2), (3, 5)]))[0] == {_A: 2, _B: 3, _C: 1}  # carte numérotée autrement que son set : ses prix l'emportent
_u = _g([(7, 4), (8, 6)], {_B: 5})
assert _C1(_u)[0] == _C1(_u, {_B: 7})[0] == {_B: 7} and _C1(_u, {_B: 8})[0] == {_B: 8}  # le choix de la semaine dernière reste…
assert _C1(_u, {_B: 9})[0] == {_B: 7} and _C1(_g([(7, 4), (8, 0)], {_B: 5}), {_B: 8})[0] == {_B: 7}  # … sauf produit disparu ou sans prix
assert _C1(_g([(7, 120), (8, 72)], {_B: 2}))[0] == {_B: 8}  # prix américain absurde pour les deux : la moins éloignée
assert _C1(_g([(1, 3)], {_A: .1, _B: 9}))[1] == {_A: True, _B: True} and _C1(_g([(1, 3)], {_A: 3, ("Common", "X-2"): 3}))[1][_A] is False
assert _C1(_g([(1, 5), (2, 1), (3, 9)], {_A: 5, _B: None, _C: None}))[1] == {_A: False, _B: True, _C: True}

if __name__ == "__main__":
    print("ok")
