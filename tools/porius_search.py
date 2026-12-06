#!/usr/bin/env python3
"""Search iNaturalist for observations that might be Porius filed under other names.

Runs the same searches as the Porius finder page (index.html), records every hit,
and draws contact sheets of the first photo of each record so they can be reviewed.
Writes everything to search-results/. Read-only use of the public iNaturalist API,
about one request a second.
"""
import csv, json, math, os, sys, time, traceback, datetime, io
import urllib.request, urllib.parse

API = os.environ.get('INAT_API', 'https://api.inaturalist.org/v1')
OUT = os.environ.get('OUT_DIR', 'search-results')
UA = 'Spood-scope Porius search (github.com/Themoojuice/Spood-scope; read-only)'
GAP = float(os.environ.get('GAP', '1.05'))
LIST_MAX = 3000

KNOWN = [('Mission River', -12.673, 141.895), ('Eliot Falls', -11.395, 142.407),
         ('Weipa (2025 records)', -12.64, 141.87), ('Julatten', -16.61, 145.34)]
TAXA_NEEDED = [('TARA', 'Tara', 'genus'), ('SIMAETHULA', 'Simaethula', 'genus'), ('SIMAETHA', 'Simaetha', 'genus'),
               ('PORIUS', 'Porius', 'genus'), ('VICIRIINI', 'Viciriini', 'tribe'), ('SALTICIDAE', 'Salticidae', 'family')]
PLACES_NEEDED = [('QLD', 'Queensland', 10), ('NT', 'Northern Territory', 10), ('AU', 'Australia', 0)]

LOG = []
def log(*a):
    s = ' '.join(str(x) for x in a)
    print(s, flush=True); LOG.append(s)

_last = [0.0]
def get(path, params=None):
    params = {k: v for k, v in (params or {}).items() if v is not None and v != ''}
    url = API + path + ('?' + urllib.parse.urlencode(params) if params else '')
    for attempt in range(4):
        wait = _last[0] + GAP - time.time()
        if wait > 0: time.sleep(wait)
        _last[0] = time.time()
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': 'application/json'})
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and attempt < 3:
                log('  HTTP', e.code, 'retrying'); time.sleep(10 * (attempt + 1)); continue
            raise
        except urllib.error.URLError as e:
            if attempt < 3: log('  network error', e, 'retrying'); time.sleep(10); continue
            raise

def fetch_bytes(url):
    req = urllib.request.Request(url, headers={'User-Agent': UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()

def resolve():
    ids = {}
    # The family first, then every other name is looked up inside Salticidae, so plants
    # or insects with the same name cannot crowd the results.
    r = get('/taxa', {'q': 'Salticidae', 'rank': 'family', 'per_page': 30})
    fam = next((x for x in r.get('results', []) if x.get('name') == 'Salticidae' and x.get('iconic_taxon_name') == 'Arachnida'), None)
    ids['SALTICIDAE'] = fam['id'] if fam else None
    log('taxon Salticidae family =', ids['SALTICIDAE'])
    for key, name, rank in TAXA_NEEDED:
        if key == 'SALTICIDAE': continue
        r = get('/taxa', {'q': name, 'rank': rank, 'taxon_id': ids['SALTICIDAE'], 'is_active': 'any', 'per_page': 50})
        res = r.get('results', [])
        exact = [x for x in res if x.get('name') == name and x.get('rank') == rank and x.get('iconic_taxon_name', 'Arachnida') == 'Arachnida']
        hit = next((x for x in exact if x.get('is_active', True)), None) or (exact[0] if exact else None)
        ids[key] = hit['id'] if hit else None
        log('taxon', name, rank, '=', ids[key], '' if not hit else ('(active)' if hit.get('is_active', True) else '(INACTIVE on iNaturalist)'))
        if not hit:
            log('  candidates:', '; '.join(f"{x.get('name')} {x.get('rank')} {x.get('id')} active={x.get('is_active')}" for x in res[:15]) or 'none')
    for key, name, lvl in PLACES_NEEDED:
        r = get('/places/autocomplete', {'q': name, 'per_page': 20})
        res = r.get('results', [])
        hit = (next((x for x in res if x.get('name') == name and x.get('admin_level') == lvl), None)
               or next((x for x in res if x.get('name') == name), None))
        ids[key] = hit['id'] if hit else None
        log('place', name, '=', ids[key], (hit or {}).get('display_name', ''))
    return ids

def areas(ids):
    return {
        'QLD_N': ('Queensland north of 25.9°S (Rainbow Beach northwards)',
                  {'place_id': ids['QLD'], 'swlat': -25.9, 'nelat': -8.0, 'swlng': 137.5, 'nelng': 155.0}),
        'NT': ('Northern Territory', {'place_id': ids['NT']}),
    }

def tiers(ids):
    T = ids
    # (id, label, params, uses_area, listed, weight)
    return [
        ('tara', 'Identified as Tara by anyone', {'ident_taxon_id': T['TARA']}, True, True, 5),
        ('simaethula', 'Identified as Simaethula by anyone', {'ident_taxon_id': T['SIMAETHULA']}, True, True, 4),
        ('simaetha_g', 'Simaetha, community ID left at genus', {'taxon_id': T['SIMAETHA'], 'hrank': 'genus', 'lrank': 'genus'}, True, True, 3),
        ('vic', 'Left at tribe Viciriini or subtribe Simaethina', {'taxon_id': T['VICIRIINI'], 'hrank': 'tribe', 'lrank': 'subtribe'}, True, True, 3),
        ('simaetha_all', 'Simaetha, all including species (count only)', {'taxon_id': T['SIMAETHA']}, True, False, 2),
        ('haystack', 'Jumping spiders left at family to subtribe, needs ID (count only)',
         {'taxon_id': T['SALTICIDAE'], 'hrank': 'family', 'lrank': 'subtribe', 'quality_grade': 'needs_id'}, True, False, 1),
        ('tara_ng', 'Identified as Tara, New Guinea and islands', {'ident_taxon_id': T['TARA'], 'swlat': -11.7, 'nelat': 0.5, 'swlng': 130.5, 'nelng': 156.5}, False, True, 5),
        ('text', 'Mentions "Porius" in the description', {'q': 'Porius', 'search_on': 'description'}, False, True, 5),
        ('known', 'Already identified as Porius by anyone', {'ident_taxon_id': T['PORIUS']}, False, True, 0),
        ('tara_au', 'Identified as Tara by anyone, all Australia', {'ident_taxon_id': T['TARA'], 'place_id': T['AU']}, False, True, 2),
    ]

def count(params, photos=True):
    p = dict(params); p['per_page'] = 0
    if photos: p['photos'] = 'true'
    return get('/observations', p)['total_results']

def list_ids(params):
    ids = []
    total = count(params)
    for page in range(1, math.ceil(total / 200) + 1):
        p = dict(params); p.update({'photos': 'true', 'only_id': 'true', 'per_page': 200, 'page': page})
        ids += [o['id'] for o in get('/observations', p).get('results', [])]
    return ids

def latlng(o):
    g = o.get('geojson') or {}
    if g.get('coordinates'): return g['coordinates'][1], g['coordinates'][0]
    if o.get('location'):
        a, b = o['location'].split(','); return float(a), float(b)
    return None, None

def nearest(lat, lng):
    if lat is None: return '', ''
    best = None
    for name, la, ln in KNOWN:
        d = 2 * 6371 * math.asin(math.sqrt(math.sin(math.radians(la - lat) / 2) ** 2 +
            math.cos(math.radians(lat)) * math.cos(math.radians(la)) * math.sin(math.radians(ln - lng) / 2) ** 2))
        if best is None or d < best[1]: best = (name, d)
    return best[0], round(best[1])

def size(url, s):
    import re
    return re.sub(r'/(square|thumb|small|medium|large|original)\.(jpe?g|png|gif)', '/' + s + r'.\2', url or '', flags=re.I)

def sheets(rows, prefix, title):
    """Contact sheets: 6 x 8 thumbnails, each labelled with its row number and observation ID."""
    from PIL import Image, ImageDraw, ImageFont
    os.makedirs(os.path.join(OUT, 'sheets'), exist_ok=True)
    W, H, CAP, COLS, ROWS = 300, 300, 40, 5, 6
    try:
        font = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 14)
    except Exception:
        font = ImageFont.load_default()
    per = COLS * ROWS
    made = []
    for s in range(0, len(rows), per):
        chunk = rows[s:s + per]
        sheet = Image.new('RGB', (COLS * W, ((len(chunk) + COLS - 1) // COLS) * (H + CAP) + 30), 'white')
        d = ImageDraw.Draw(sheet)
        d.text((6, 8), f'{title}  -  sheet {s // per + 1}  -  rows {s + 1}-{s + len(chunk)}', fill='black', font=font)
        for i, r in enumerate(chunk):
            x, y = (i % COLS) * W, 30 + (i // COLS) * (H + CAP)
            try:
                if r['photo']:
                    im = Image.open(io.BytesIO(fetch_bytes(size(r['photo'], 'medium')))).convert('RGB')
                    im.thumbnail((W - 4, H - 4))
                    sheet.paste(im, (x + (W - im.width) // 2, y + (H - im.height) // 2))
                time.sleep(0.2)
            except Exception as e:
                d.text((x + 6, y + 100), 'photo failed', fill='red', font=font)
            d.text((x + 4, y + H + 2), f"{r['row']}. {r['id']}  {r['taxon'][:20]}", fill='black', font=font)
            d.text((x + 4, y + H + 20), f"{r['place'][:36]}", fill='#555555', font=font)
        name = f'{prefix}_{s // per + 1:02d}.jpg'
        sheet.save(os.path.join(OUT, 'sheets', name), quality=82)
        made.append(name)
    return made

def main():
    os.makedirs(OUT, exist_ok=True)
    started = datetime.datetime.now(datetime.timezone.utc)
    ids = resolve()
    if not all(ids[k] for k in ('TARA', 'PORIUS', 'QLD', 'NT')):
        raise SystemExit('Could not resolve a required taxon or place; see log')
    AR, TI = areas(ids), tiers(ids)
    counts = []      # (area, tier, with_photos, all)
    hits = {}        # obs id -> set of (area, tier)
    for tid, label, params, uses_area, listed, w in TI:
        if None in params.values():
            log('skip', label, '(taxon or place not found)'); continue
        targets = AR.items() if uses_area else [('anywhere', ('anywhere', {}))]
        for akey, (alabel, ap) in targets:
            p = dict(params); p.update(ap)
            n_ph = count(p, photos=True); n_all = count(p, photos=False)
            counts.append((alabel, label, n_ph, n_all))
            log(f'{alabel} | {label}: {n_ph} with photos, {n_all} in all')
            if listed and n_ph and n_ph <= LIST_MAX:
                for oid in list_ids(p):
                    hits.setdefault(oid, set()).add((akey, tid))
            elif listed and n_ph > LIST_MAX:
                log('  too many to list')
    # details
    allids = sorted(hits)
    obs = {}
    for i in range(0, len(allids), 200):
        r = get('/observations', {'id': ','.join(map(str, allids[i:i + 200])), 'per_page': 200})
        for o in r.get('results', []): obs[o['id']] = o
        log('details', len(obs), 'of', len(allids))
    weight = {t[0]: t[5] for t in TI}
    label = {t[0]: t[1] for t in TI}
    rows = []
    for oid, tags in hits.items():
        o = obs.get(oid)
        if not o: continue
        lat, lng = latlng(o)
        nn, km = nearest(lat, lng)
        tset = sorted({t for _, t in tags})
        idents = sorted({(i.get('taxon') or {}).get('name', '?') for i in o.get('identifications', []) if i.get('current', True)})
        photo = (o.get('photos') or [{}])[0].get('url', '')
        rows.append({
            'id': oid, 'url': f'https://www.inaturalist.org/observations/{oid}',
            'taxon': (o.get('taxon') or {}).get('name', ''), 'rank': (o.get('taxon') or {}).get('rank', ''),
            'quality': o.get('quality_grade', ''), 'observed_on': o.get('observed_on') or '',
            'place': o.get('place_guess') or '', 'lat': lat if lat is not None else '', 'lng': lng if lng is not None else '',
            'obscured': o.get('obscured', False), 'observer': (o.get('user') or {}).get('login', ''),
            'n_photos': len(o.get('photos') or []), 'current_ids': '; '.join(idents),
            'searches': '; '.join(label[t] for t in tset), 'nearest_known': nn, 'km_to_known': km,
            'photo': photo, '_w': max(weight[t] for t in tset), '_known': 'known' in tset,
            '_review': any(t not in ('known', 'tara_au') for t in tset), '_au_tara': 'tara_au' in tset})
    def key(r): return (-r['_w'], r['km_to_known'] if r['km_to_known'] != '' else 1e9)
    review = sorted([r for r in rows if r['_review'] and not r['_known']], key=key)
    known = sorted([r for r in rows if r['_known']], key=key)
    au_tara_only = sorted([r for r in rows if r['_au_tara'] and not r['_review'] and not r['_known']], key=lambda r: r['lat'] if r['lat'] != '' else 0, reverse=True)
    fields = ['row', 'id', 'url', 'taxon', 'rank', 'quality', 'observed_on', 'place', 'lat', 'lng', 'obscured', 'observer',
              'n_photos', 'current_ids', 'searches', 'nearest_known', 'km_to_known', 'photo']
    for name, rs in (('review', review), ('known_porius', known), ('australian_tara_elsewhere', au_tara_only)):
        for i, r in enumerate(rs, 1): r['row'] = i
        with open(os.path.join(OUT, name + '.csv'), 'w', newline='') as f:
            wr = csv.DictWriter(f, fieldnames=fields, extrasaction='ignore'); wr.writeheader(); wr.writerows(rs)
    made = {}
    made['review'] = sheets(review, 'review', 'Candidates to review (searches in the target areas)')
    made['known'] = sheets(known, 'known', 'Already identified as Porius')
    made['tara'] = sheets(au_tara_only, 'tara_au', 'Australian Tara outside the target areas')
    finished = datetime.datetime.now(datetime.timezone.utc)
    with open(os.path.join(OUT, 'summary.md'), 'w') as f:
        f.write(f'# Porius search on iNaturalist\n\nRun {started:%Y-%m-%d %H:%M} to {finished:%H:%M} UTC, by tools/porius_search.py.\n\n')
        f.write('Counts are observations with photos (all observations in brackets). "Identified as X by anyone" means at least one current identification of X.\n\n')
        f.write('| Area | Search | With photos | All |\n|---|---|---|---|\n')
        for a, l, n1, n2 in counts: f.write(f'| {a} | {l} | {n1} | {n2} |\n')
        f.write(f'\nDistinct observations to review: **{len(review)}** (review.csv; contact sheets {", ".join(made["review"]) or "none"}).\n\n')
        f.write(f'Already identified as Porius: **{len(known)}** (known_porius.csv).\n\n')
        f.write(f'Australian Tara outside the target areas: **{len(au_tara_only)}** (australian_tara_elsewhere.csv).\n\n')
        f.write('Resolved IDs: ' + ', '.join(f'{k}={v}' for k, v in ids.items()) + '\n')

if __name__ == '__main__':
    code = 0
    try:
        main()
    except BaseException as e:
        log('FAILED:', repr(e)); log(traceback.format_exc()); code = 1
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, 'log.txt'), 'w') as f: f.write('\n'.join(LOG) + '\n')
    sys.exit(code)
