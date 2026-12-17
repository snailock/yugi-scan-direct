"""Matricules et raretés par langue (français, japonais, allemand…), d'après Yugipedia (CC BY-SA 4.0).

python langs.py fetch <dossier>   télécharge les fiches (environ 300 demandes, une toutes les 1,5 s) ; reprend où il s'est arrêté
python langs.py pack <dossier>    en tire langs.json (à côté de ce script), que split.py ajoute à la base
Fiches : <dossier>/cards.jsonl, une par ligne : {t: titre, id: mot de passe, n: {fr, ja}, s: {région: [[code, série, [raretés]]]}}
"""
import json, os, re, sys, time, urllib.error, urllib.parse, urllib.request

API = 'https://yugipedia.com/api.php?'
CATS = ['TCG cards', 'OCG cards']


def api(params):
    url = API + urllib.parse.urlencode({'format': 'json', 'formatversion': 2, 'maxlag': 5, **params})
    for wait in (10, 60, 180, 600):
        try:
            r = urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'card-collection-script/1.0'}), timeout=90)
            d = json.load(r)
            if 'error' not in d:
                return d
            print('erreur', d['error'].get('code'), flush=True)
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
            print('erreur', e, flush=True)
        time.sleep(wait)
    raise SystemExit('Yugipedia ne répond plus : relancer plus tard, la reprise est automatique.')


def field(text, name):
    m = re.search(r'^\|\s*' + name + r'\s*=[ \t]*(.*?)(?=^\||^\}\})', text, re.S | re.M)
    return m.group(1).strip() if m else ''


def plain(s):  # {{Ruby|青|あお}} -> 青
    s = re.sub(r'\{\{Ruby\|([^|}]*)\|[^}]*\}\}', r'\1', s)
    return re.sub(r"<[^>]+>|\[\[|\]\]|'''?", '', s).strip()


def card(page):
    t = page['revisions'][0]['slots']['main']['content']
    sets = {}
    for reg, body in re.findall(r'^\|\s*([a-z]{2})_sets\s*=[ \t]*(.*?)(?=^\||^\}\})', t, re.S | re.M):
        rows = []
        for line in body.strip().split('\n'):
            p = [plain(x) for x in line.split(';')]
            if len(p) >= 2 and p[1]:
                rows.append([p[0], p[1], [r.strip() for r in (p[2] if len(p) > 2 else '').split(',') if r.strip()]])
        if rows:
            sets[reg] = rows
    return {'t': page['title'], 'id': field(t, 'password'), 'n': {'fr': plain(field(t, 'fr_name')), 'ja': plain(field(t, 'ja_name'))}, 's': sets}


def fetch(out):
    os.makedirs(out, exist_ok=True)
    state, path = os.path.join(out, 'state.json'), os.path.join(out, 'cards.jsonl')
    st = json.load(open(state)) if os.path.exists(state) else {'cat': 0, 'cont': {}}
    seen = {json.loads(l)['t'] for l in open(path, encoding='utf-8')} if os.path.exists(path) else set()
    with open(path, 'a', encoding='utf-8') as f:
        while st['cat'] < len(CATS):
            d = api({'action': 'query', 'generator': 'categorymembers', 'gcmtitle': 'Category:' + CATS[st['cat']], 'gcmnamespace': 0,
                     'gcmlimit': 50, 'prop': 'revisions', 'rvprop': 'content', 'rvslots': 'main', **st['cont']})
            for p in d.get('query', {}).get('pages', []):
                if p['title'] not in seen and 'revisions' in p:
                    seen.add(p['title'])
                    f.write(json.dumps(card(p), ensure_ascii=False, separators=(',', ':')) + '\n')
            f.flush()
            st = {'cat': st['cat'], 'cont': d['continue']} if 'continue' in d else {'cat': st['cat'] + 1, 'cont': {}}
            json.dump(st, open(state, 'w'))
            print(CATS[min(st['cat'], len(CATS) - 1)], len(seen), flush=True)
            time.sleep(1.5)


# régions de Yugipedia -> langue de l'appli : E anglais, F français, J japonais. ponytail: les autres langues gardent les éditions anglaises
REGS = {'en': 'E', 'na': 'E', 'eu': 'E', 'oc': 'E', 'au': 'E', 'fr': 'F', 'fc': 'F', 'jp': 'J', 'ja': 'J'}


def pack(out):
    sets, rar, cards = {}, {}, []
    for line in open(os.path.join(out, 'cards.jsonl'), encoding='utf-8'):
        c = json.loads(line)
        rows = [[REGS[reg], code.upper().replace(' ', ''), sets.setdefault(s, len(sets)), [rar.setdefault(r, len(rar)) for r in rs]]
                for reg, rr in c['s'].items() if reg in REGS for code, s, rs in rr]
        if rows:  # [mot de passe, nom anglais, nom français, nom japonais, éditions]
            cards.append([int(c['id']) if c['id'].isdigit() else 0, c['t'], c['n']['fr'], c['n']['ja'], rows])
    assert len(cards) > 12000, f'données incomplètes : {len(cards)} cartes'
    json.dump({'s': list(sets), 'r': list(rar), 'c': cards}, open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'langs.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, separators=(',', ':'))
    print(len(cards), 'cartes,', sum(len(c[4]) for c in cards), 'éditions,', len(sets), 'séries')


def check():
    t = '{{CardTable2\n| password = 00000001\n| fr_name = Dragon\n| ja_name = {{Ruby|青|あお}}い\n| fr_sets = \nLDD-F001; Legend; Ultra Rare\nX-FR002; Autre; Common, Secret Rare\n| jp_sets =\n; Boîte; Ultra Rare\n}}'
    c = card({'title': 'D', 'revisions': [{'slots': {'main': {'content': t}}}]})
    assert c['id'] == '00000001' and c['n'] == {'fr': 'Dragon', 'ja': '青い'}, c
    assert c['s'] == {'fr': [['LDD-F001', 'Legend', ['Ultra Rare']], ['X-FR002', 'Autre', ['Common', 'Secret Rare']]], 'jp': [['', 'Boîte', ['Ultra Rare']]]}, c
    print('ok')


if __name__ == '__main__':
    check() if sys.argv[1:] == ['check'] else {'fetch': fetch, 'pack': pack}[sys.argv[1]](sys.argv[2])
