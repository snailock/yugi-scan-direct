"""Historique des prix pour la courbe de la collection -> p/<SET>.json + p/_dates.json

  python history.py fetch <cache>       télécharge une archive TCGCSV par semaine depuis 2024-02-08 (+ la plus récente)
                                        et la liste des produits Yu-Gi-Oh ; ne retélécharge pas ce qui est déjà là
  python -I history.py build <cache>    (re)construit p/ à partir de ces archives et de ../prices.json
  python history.py add                 relevé hebdomadaire : ajoute à p/ les prix Cardmarket de ../prices.json (tâche GitHub)

Deux séries par édition (code + rareté), alignées sur les dates de p/_dates.json :
  - indice tiré des prix TCGplayer en dollars (marché américain, voir clean) : ne sert qu'à ESTIMER l'évolution passée ;
  - euros Cardmarket : les vrais prix, un point par relevé (add) ; une reconstruction (build) reprend ceux déjà dans p/.
Valeurs en centimes. Format : {"CODE|Rareté": [début $, [$…], début €, [€…]]} ; p/_dates.json : {"d": dates, "r": première date en vrais prix, "p": séries}.
<cache> doit être un dossier hors du projet : ce sont des fichiers téléchargés, on ne lance rien depuis là.
"""
import sys, os, json, re, gzip, time, statistics, glob, shutil, tempfile, datetime, urllib.request, urllib.error, site
from multiprocessing import Pool

sys.path.append(site.getusersitepackages())  # py7zr est installé pour l'utilisateur, que python -I ne charge pas
HERE = os.path.dirname(os.path.abspath(__file__))
SITE = "https://tcgcsv.com"
FIRST = datetime.date(2024, 2, 8)  # première archive publiée


def get(url, dst):
    if os.path.exists(dst):
        return False
    req = urllib.request.Request(url, headers={"User-Agent": "price-history-script/1.0"})
    for wait in (60, 120, 300, 0):  # le site limite le débit (429, parfois 401) : on attend, on n'insiste pas
        try:
            data = urllib.request.urlopen(req, timeout=120).read(); break
        except urllib.error.HTTPError as e:
            if e.code not in (429, 401) or not wait: raise
            print("pause", wait, "s (", e.code, ")", flush=True); time.sleep(wait)
    with open(dst + ".part", "wb") as f:
        f.write(data)
    os.replace(dst + ".part", dst)
    return True


def fetch(cache):
    os.makedirs(cache + "/a", exist_ok=True); os.makedirs(cache + "/g", exist_ok=True)
    today = datetime.date.today()
    days = [FIRST + datetime.timedelta(7 * i) for i in range((today - FIRST).days // 7 + 1)]
    for back in range(4):  # le point le plus récent : aujourd'hui s'il est déjà publié, sinon les jours d'avant
        d = today - datetime.timedelta(back)
        try:
            get(f"{SITE}/archive/tcgplayer/prices-{d}.ppmd.7z", f"{cache}/a/prices-{d}.ppmd.7z"); break
        except Exception:
            continue
    for n, d in enumerate(days):
        try:
            if get(f"{SITE}/archive/tcgplayer/prices-{d}.ppmd.7z", f"{cache}/a/prices-{d}.ppmd.7z"):
                time.sleep(3)
        except Exception as e:
            print("archive manquante", d, e, flush=True)
        if n % 20 == 0: print("archives", n, "/", len(days), flush=True)
    get(f"{SITE}/tcgplayer/2/groups", cache + "/groups.json")
    groups = json.load(open(cache + "/groups.json", encoding="utf-8"))["results"]
    for n, g in enumerate(groups):
        try:
            if get(f"{SITE}/tcgplayer/2/{g['groupId']}/products", f"{cache}/g/{g['groupId']}.json"):
                time.sleep(0.6)
        except Exception as e:
            print("produits manquants", g["groupId"], e, flush=True)
        if n % 100 == 0: print("produits", n, "/", len(groups), flush=True)
    print("fini :", len(glob.glob(cache + "/a/*.7z")), "archives,", len(glob.glob(cache + "/g/*.json")), "séries", flush=True)


# ---------- rapprochement de nos éditions avec les produits TCGplayer ----------
def ck(s):  # même clé que la page : LOB-FR001, LOB-EN001, LOB-E001 -> LOB-001
    m = re.match(r"^([A-Z0-9]+)-([A-Z0-9]+)$", str(s).upper().replace(" ", ""))
    return m.group(1) + "-" + re.sub(r"^(EN|FR|DE|IT|SP|PT|AE|JP|KR)(?=.)|^[EFGISPAJK](?=\d)", "", m.group(2)) if m else ""

nk = lambda s: re.sub(r"[^a-z0-9]", "", str(s).lower())
COMMON = {"common", "short print", "super short print", "common / short print"}  # TCGplayer ne les distingue pas
rar = lambda r: "common" if str(r).lower().strip() in COMMON else str(r).lower().strip()


def product_maps(cache):
    exact, norm, name, code = {}, {}, {}, {}
    for f in glob.glob(cache + "/g/*.json"):
        for p in json.load(open(f, encoding="utf-8"))["results"]:
            e = {x["name"]: x["value"] for x in p.get("extendedData", [])}
            num, r = str(e.get("Number", "")).upper().strip(), rar(e.get("Rarity", ""))
            if "-" not in num:
                continue
            pid = p["productId"]
            exact.setdefault((num, r), pid); norm.setdefault((ck(num), r), pid)
            name.setdefault((num.split("-")[0], nk(re.sub(r"\(.*?\)", "", p["name"])), r), pid)
            code.setdefault(num, set()).add(pid)
    return exact, norm, name, code


def match(ours, maps):
    """-> {(code, rareté): productId}, et le décompte par méthode"""
    exact, norm, name, code = maps
    out, how = {}, {"code exact": 0, "code sans région": 0, "nom dans la série": 0, "seul produit de ce code": 0, "aucun": 0}
    for c in ours["c"]:
        for p in c[3]:
            cd, r = p[0].upper(), rar(ours["r"][p[1]])
            if not p[2]:
                continue  # sans prix Cardmarket : pas de courbe
            for label, pid in (("code exact", exact.get((cd, r))), ("code sans région", norm.get((ck(cd), r))),
                               ("nom dans la série", name.get((cd.split("-")[0], nk(c[1]), r))),
                               ("seul produit de ce code", next(iter(code[cd])) if len(code.get(cd, ())) == 1 else None)):
                if pid:
                    out[(p[0], ours["r"][p[1]])] = pid; how[label] += 1; break
            else:
                how["aucun"] += 1
    return out, how


def clean(u):
    """Prix américains (centimes) -> indice d'évolution sans les aberrations. La page ne se sert que des rapports entre dates.
    Une vente isolée à un prix farfelu fixe le « prix du marché » d'une carte peu vendue : médiane glissante sur 5 semaines,
    puis bornes à 8 fois le niveau habituel de la carte. Et + 0,25 $ partout, sinon une carte qui passe de 3 à 30 centimes
    compterait pour une hausse de 900 %."""
    m = [statistics.median(u[max(0, i - 2):i + 3]) for i in range(len(u))]
    mid = statistics.median(m)
    return [round(min(max(x, mid / 8), mid * 8)) + 25 for x in m]


WANT = set()
def init(want):
    global WANT
    WANT = want

def read_archive(path):
    """-> (date, {productId: {variante: prix du marché}}) pour les produits Yu-Gi-Oh (catégorie 2) qui nous intéressent"""
    date = re.search(r"prices-(\d{4}-\d\d-\d\d)", path).group(1)
    keep = os.path.join(os.path.dirname(os.path.dirname(path)), "x", date + ".json.gz")  # archive déjà lue : on reprend sa lecture
    if not os.path.exists(keep):
        import py7zr
        tmp, found = tempfile.mkdtemp(prefix="tcg"), {}
        try:
            with py7zr.SevenZipFile(path) as z:
                names = [n for n in z.getnames() if n.split("/")[1:2] == ["2"] and n.endswith("/prices")]
                z.extract(path=tmp, targets=names)
            for n in names:
                try:
                    rows = json.load(open(os.path.join(tmp, n), encoding="utf-8"))["results"]
                except Exception:
                    continue
                for x in rows:
                    # marketPrice seulement (ventes réelles). Sans vente, midPrice suit les annonces farfelues à 99 999 $.
                    if x.get("marketPrice"):
                        found.setdefault(str(x["productId"]), {})[x.get("subTypeName") or ""] = x["marketPrice"]
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        os.makedirs(os.path.dirname(keep), exist_ok=True)
        with gzip.open(keep + ".part", "wt", encoding="utf-8") as f:
            json.dump(found, f, separators=(",", ":"))
        os.replace(keep + ".part", keep)
    with gzip.open(keep, "rt", encoding="utf-8") as f:
        return date, {int(k): v for k, v in json.load(f).items() if int(k) in WANT}


def build(cache):
    ours = json.load(open(os.path.join(HERE, "..", "prices.json"), encoding="utf-8"))
    pid_of, how = match(ours, product_maps(cache))
    print("éditions rapprochées :", how, flush=True)
    files = sorted(glob.glob(cache + "/a/prices-*.ppmd.7z"))
    with Pool(4, init, (set(pid_of.values()),)) as pool:
        days = dict(pool.imap_unordered(read_archive, files))
    # vrais prix Cardmarket déjà relevés dans p/ : {clé: {date: centimes}}. Ils ne se retrouvent nulle part ailleurs : on les garde tous.
    old, real_dates, pdir = {}, [], os.path.join(HERE, "p")
    if os.path.exists(pdir + "/_dates.json"):
        idx = json.load(open(pdir + "/_dates.json", encoding="utf-8"))
        od, real_dates = idx["d"], idx["d"][idx["r"]:]
        for f in glob.glob(pdir + "/[!_]*.json"):
            for k, v in json.load(open(f, encoding="utf-8")).items():
                old[k] = {od[v[2] + i]: x for i, x in enumerate(v[3])}
    # dates : les archives américaines jusqu'au premier vrai relevé (à plus de 3 jours, pour rester à un point par semaine), puis les relevés
    cut = str(datetime.date.fromisoformat(real_dates[0]) - datetime.timedelta(3)) if real_dates else "9999"
    dates = sorted(d for d in days if d < cut) + real_dates
    print(len(dates), "dates, de", dates[0], "à", dates[-1], "dont", len(real_dates) or 1, "en vrais prix", flush=True)
    # par produit : la variante (Unlimited, 1st Edition…) la plus souvent cotée, suivie sur toute la période
    best = {}
    for pid in set(pid_of.values()):
        count = {}
        for d in dates:
            for sub in days.get(d, {}).get(pid, {}):
                count[sub] = count.get(sub, 0) + 1
        if count:
            best[pid] = max(count, key=lambda s: (count[s], s == "Unlimited"))
    os.makedirs(pdir, exist_ok=True)
    for f in glob.glob(pdir + "/[!_]*.json"):  # pas p/_cm.json : les versions Cardmarket choisies (build_prices.py)
        os.remove(f)
    sets, with_usd = {}, 0
    for c in ours["c"]:
        for p in c[3]:
            if not p[2] or "-" not in p[0]:
                continue
            key = p[0] + "|" + ours["r"][p[1]]
            pid = pid_of.get((p[0], ours["r"][p[1]]))
            usd, start, last = [], 0, None
            if pid in best:
                for i, d in enumerate(dates):
                    v = days.get(d, {}).get(pid, {}).get(best[pid])
                    if v is None and last is None:
                        continue
                    if last is None:
                        start = i
                    last = v if v is not None else last  # jour sans cote : on garde la dernière connue
                    usd.append(round(last * 100))
                usd = clean(usd)
                with_usd += 1
            eur = old.pop(key, None) or {dates[-1]: round(p[2] * 100)}  # jamais relevée : son prix d'aujourd'hui, à la dernière date
            sets.setdefault(p[0].split("-")[0].upper(), {})[key] = [start, usd, *real_serie(eur, dates)]
    for key, eur in old.items():  # éditions relevées autrefois et sans prix aujourd'hui : leurs relevés restent
        sets.setdefault(key.split("-")[0].upper(), {})[key] = [0, [], *real_serie(eur, dates)]
    write_p(pdir, sets, dates)
    print(len(sets), "séries,", sum(map(len, sets.values())), "éditions dont", with_usd, "avec historique -> p/")


def real_serie(eur, dates):
    """{date: centimes} -> (indice de la première date relevée, [centimes à chaque date depuis]) ; date sans relevé : le précédent"""
    cs, cv, last = dates.index(min(eur)), [], None
    for d in dates[cs:]:
        last = eur.get(d, last); cv.append(last)
    return cs, cv


def write_p(pdir, sets, dates):  # du texte simple : le site le compresse lui-même, et git n'enregistre que les différences
    for prefix, data in sets.items():
        json.dump(data, open(f"{pdir}/{prefix}.json", "w", encoding="utf-8"), separators=(",", ":"))
    real = min(v[2] for data in sets.values() for v in data.values())  # première date avec de vrais prix Cardmarket
    json.dump({"d": dates, "r": real, "p": sorted(sets)}, open(pdir + "/_dates.json", "w", encoding="utf-8"), separators=(",", ":"))


# ---------- relevé hebdomadaire : un vrai prix Cardmarket de plus par édition ----------
def extend(dates, sets, new, day):
    """Ajoute le relevé du jour `day` ; new = {série: {clé: centimes}}. Modifie dates et sets ; -> (éditions connues, retrouvées)."""
    gap = (datetime.date.fromisoformat(day) - datetime.date.fromisoformat(dates[-1])).days
    assert gap >= 0, f"relevé du {day} plus ancien que le dernier ({dates[-1]})"
    if gap < 4:
        dates[-1] = day  # relancé dans la même semaine : il remplace le dernier relevé au lieu de s'y ajouter
    else:
        dates.append(day)
    n, seen, hit = len(dates), 0, 0
    for prefix in set(sets) | set(new):
        data, now = sets.setdefault(prefix, {}), new.get(prefix, {})
        for key, v in data.items():
            e = v[3]; e += [e[-1]] * (n - v[2] - len(e))  # pas de prix cette fois : on garde le précédent
            seen += 1
            if key in now:
                e[-1] = now[key]; hit += 1
        for key, cents in now.items():
            if key not in data:
                data[key] = [0, [], n - 1, [cents]]  # nouvelle carte : son histoire commence aujourd'hui
    return seen, hit


def add():  # python history.py add   (après build_prices.py ; c'est ce que lance la tâche GitHub chaque semaine)
    ours = json.load(open(os.path.join(HERE, "..", "prices.json"), encoding="utf-8"))
    pdir = os.path.join(HERE, "p")
    idx = json.load(open(pdir + "/_dates.json", encoding="utf-8"))
    sets = {p: json.load(open(f"{pdir}/{p}.json", encoding="utf-8")) for p in idx["p"]}
    new = {}
    for c in ours["c"]:
        for p in c[3]:
            if p[2] and "-" in p[0]:
                new.setdefault(p[0].split("-")[0].upper(), {})[p[0] + "|" + ours["r"][p[1]]] = round(p[2] * 100)
    seen, hit = extend(idx["d"], sets, new, ours["d"])
    assert hit > 0.9 * seen, f"relevé anormal : {hit} éditions retrouvées sur {seen}"  # on n'écrit rien d'un relevé à moitié vide
    write_p(pdir, sets, idx["d"])
    print("relevé du", ours["d"], ":", hit, "éditions retrouvées sur", seen, "|", len(idx["d"]) - idx["r"], "relevés de vrais prix,", len(idx["d"]), "dates")


def check():  # python history.py check
    assert ck("LOB-FR001") == ck("LOB-EN001") == ck("LOB-E001") == "LOB-001"
    ours = {"r": ["Ultra Rare", "Short Print"], "c": [[1, "Blue-Eyes", 0, [["LOB-EN001", 0, 5.0, 5.0], ["LOB-E002", 1, 1.0, 1.0], ["XX-EN003", 0, 0, 0]], ""]]}
    got, how = match(ours, ({("LOB-EN001", "ultra rare"): 10}, {("LOB-002", "common"): 11}, {}, {}))
    assert got == {("LOB-EN001", "Ultra Rare"): 10, ("LOB-E002", "Short Print"): 11}, got  # code exact ; code sans région + « Short Print » = commune
    assert how["aucun"] == 0  # l'édition sans prix Cardmarket n'est pas comptée
    assert clean([100, 100, 99999, 100, 100, 100, 1, 1, 1, 1, 1]) == [125] * 6 + [37] * 5  # le pic isolé disparaît, la chute est bornée à ÷8 (12 + 25)
    dates, sets = ["2026-12-01", "2026-12-08"], {"LOB": {"A|R": [0, [100, 110], 1, [500]]}}
    extend(dates, sets, {"LOB": {"A|R": 520, "B|C": 30}}, "2026-12-15")  # une semaine après : un point de plus, une nouvelle carte
    assert dates[-1] == "2026-12-15" and sets["LOB"] == {"A|R": [0, [100, 110], 1, [500, 520]], "B|C": [0, [], 2, [30]]}, sets
    extend(dates, sets, {"LOB": {"A|R": 530}}, "2026-12-16")  # le lendemain : remplace le dernier relevé
    extend(dates, sets, {}, "2026-12-23")  # semaine sans prix : on garde les précédents
    assert dates == ["2026-12-01", "2026-12-08", "2026-12-16", "2026-12-23"] and sets["LOB"] == {"A|R": [0, [100, 110], 1, [500, 530, 530]], "B|C": [0, [], 2, [30, 30]]}, sets
    assert real_serie({"2026-12-08": 5, "2026-12-23": 7}, dates) == (1, [5, 5, 7])
    print("ok")


if __name__ == "__main__":
    {"fetch": fetch, "build": build, "add": add, "check": check}[sys.argv[1]](*sys.argv[2:3])
