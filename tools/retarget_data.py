# -*- coding: utf-8 -*-
"""Carry the dictionary targeting decisions of a reference build over to a new
build whose webpack chunks were re-numbered / re-split.

In the reference build the pipeline decided, per occurrence, "translate" or
"leave alone" through two FILE-based mechanisms:
  map_files.json  literal -> old chunks where it may be translated
  skip.json       exact occurrences (file, offset) that must never be touched
File names are meaningless in a rebuilt app, so:
  - allow-lists are carried through the chunk map (old chunk -> new chunk);
  - each protected occurrence is found again in the new build by the code
    around it (normalised, so minified variable renames do not matter).

Literal classes (measured on the reference build):
  unrestricted   not in map_files.json          -> left unrestricted
  recorded       every occurrence was translated -> allowed wherever it occurs
  restricted     some occurrences were left      -> only in images of the old
                 allowed chunks, minus protected occurrences

Usage:
  py -I retarget_data.py <repo_dir> <ref_asar> <ref_map_files> <ref_skip>
                         <target_asar> <chunk_map.json> <out_dir>
Outputs: map_files.json, skip.json (for apply_literals.py) + reports.
"""
import collections, json, os, re, sys

sys.stdout.reconfigure(encoding='utf-8')
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from asarlib import Asar

repo, ref_asar, ref_mf, ref_skip, target_asar, cmap_path, out_dir = sys.argv[1:8]
os.makedirs(out_dir, exist_ok=True)

mp = {}
for fn in sorted(os.listdir(repo)):
    if fn.startswith('map_en') and fn.endswith('.json'):
        mp.update(json.load(open(os.path.join(repo, fn), encoding='utf-8')))
mf = json.load(open(ref_mf, encoding='utf-8'))
skip = {k: set(v) for k, v in json.load(open(ref_skip, encoding='utf-8')).items()}
cmap = json.load(open(cmap_path, encoding='utf-8'))

# a new window bundle with no counterpart inherits the decisions of the old ones
INHERIT = {'camera-preview~notice-prompt.js': ['renderer.js', 'child-window.js', 'module-share-preview.js']}


def ui_files(a):
    return [n for n in sorted(a.entries)
            if n.startswith('dist/electron/') and not n.startswith('dist/electron/static/')
            and n.rsplit('.', 1)[-1] in ('js', 'html')
            and not n.rsplit('/', 1)[-1].startswith('locales-')]


def bn(p):
    return p.rsplit('/', 1)[-1]


def occurrences(a, ui, skey):
    occ = []
    if not skey:
        return occ
    for q in ('"', "'", '`'):
        if re.search(r'(?<!\\)' + re.escape(q), skey):
            continue
        for n in ui:
            t = a.txt(n)
            st = 0
            while True:
                i = t.find(q + skey + q, st)
                if i < 0:
                    break
                occ.append((n, i + 1))
                st = i + 1
    return occ


SHORT_ID = re.compile(r'(?<![A-Za-z0-9_$.])[A-Za-z$_][A-Za-z0-9$_]?(?![A-Za-z0-9_$])')
WS = re.compile(r'\s+')


def signature(t, start, length, left, right):
    a = max(0, start - 1 - left)
    b = min(len(t), start + length + 1 + right)
    return WS.sub('', SHORT_ID.sub('_', t[a:b]))


R, T = Asar(ref_asar), Asar(target_asar)
ui_r, ui_t = ui_files(R), ui_files(T)
tset = set(ui_t)


def images_of(old_bn):
    """New files that hold the content of the old chunk `old_bn`."""
    f = 'dist/electron/' + old_bn
    if f in cmap:
        return [g for g in cmap[f]['new'] if g in tset] or [f]
    return [f] if f in tset else []


# images of "old chunks where literal may be translated", per literal
allowed_images = {}
for lit, olds in mf.items():
    imgs = []
    for o in olds:
        for g in images_of(o):
            if g not in imgs:
                imgs.append(g)
    allowed_images[lit] = set(imgs)

stats = collections.Counter()
new_mf, new_skip = {}, collections.defaultdict(list)
lost_spans, reviewed = [], []

# ---- protected occurrences: find them again by context ----------------------
span_by_file = collections.defaultdict(list)
for f, pos in skip.items():
    for p in sorted(pos):
        span_by_file[f].append(p)
for f, plist in span_by_file.items():
    if f not in R.entries:
        continue
    tr = R.txt(f)
    for p in plist:
        q = tr[p - 1]
        if q not in '"\'`':
            # half of the upstream list points at the opening quote instead of
            # the string: those spans never protected anything (iskip() tests
            # the content start). Reproduce the behaviour that shipped.
            stats['span_ineffective'] += 1
            continue
        e = tr.find(q, p)
        while e > 0 and tr[e - 1] == '\\':
            e = tr.find(q, e + 1)
        lit = tr[p:e]
        if e < 0:
            lost_spans.append((f, p, 'unterminated'))
            continue
        sig_l = signature(tr, p, len(lit), 70, 45)
        sig_n = signature(tr, p, len(lit), 28, 22)
        found = None
        for scope in ([g for g in images_of(bn(f)) if g in T.entries], ui_t):
            cands = [o for o in occurrences(T, scope, lit)]
            for n, tp in cands:
                tt = T.txt(n)
                if signature(tt, tp, len(lit), 70, 45) == sig_l:
                    found = (n, tp, 'long')
                    break
            if found:
                break
            for n, tp in cands:
                tt = T.txt(n)
                if signature(tt, tp, len(lit), 28, 22) == sig_n:
                    found = (n, tp, 'near')
                    break
            if found:
                break
            if len(cands) == 1:
                found = (cands[0][0], cands[0][1], 'single candidate')
                break
        if found:
            new_skip[found[0]].append(found[1])
            stats['span_' + found[2]] += 1
        else:
            lost_spans.append((f, p, 'LITERAL %s || REF CONTEXT %s' % (
                json.dumps(lit[:50], ensure_ascii=False),
                json.dumps(tr[max(0, p - 90):p + len(lit) + 50], ensure_ascii=False))))

# ---- literals --------------------------------------------------------------
restricted_rows = []
for lit, en in mp.items():
    skey = lit.replace('\r\n', '\\n').replace('\n', '\\n').replace('\r', '\\r').replace('\t', '\\t')
    if lit not in mf:
        stats['unrestricted'] += 1
        continue
    allow = set(mf.get(lit, []))
    occ_r = occurrences(R, ui_r, skey)
    truly_restricted = any((bn(n) not in allow) or (p in skip.get(n, ())) for n, p in occ_r)
    occ_t = occurrences(T, ui_t, skey)
    if not truly_restricted:
        files = sorted({bn(n) for n, _ in occ_t})
        if files:
            new_mf[lit] = files
        stats['recorded_literals'] += 1
        stats['recorded_T'] += len(occ_t)
        continue

    img = set(allowed_images[lit])
    row = {'lit': lit, 'en': en, 'T': [], 'U': []}
    prot = {n: set(v) for n, v in new_skip.items()}
    for n, p in occ_t:
        inherit = any('dist/electron/' + o in img for o in INHERIT.get(bn(n), []))
        if (n in img or inherit) and p not in prot.get(n, ()):
            row['T'].append((n, p))
        else:
            row['U'].append((n, p))
    files_T = sorted({bn(n) for n, _ in row['T']})
    new_mf[lit] = files_T if files_T else ['__none__.js']
    for n, p in row['U']:
        new_skip[n].append(p)
    stats['restricted_literals'] += 1
    stats['restricted_T'] += len(row['T'])
    stats['restricted_U'] += len(row['U'])
    restricted_rows.append(row)

json.dump(new_mf, open(os.path.join(out_dir, 'map_files.json'), 'w', encoding='utf-8'),
          ensure_ascii=False, indent=0)
json.dump({k: sorted(set(v)) for k, v in sorted(new_skip.items())},
          open(os.path.join(out_dir, 'skip.json'), 'w', encoding='utf-8'), indent=0)

with open(os.path.join(out_dir, 'lost_spans.txt'), 'w', encoding='utf-8') as fh:
    for f, p, why in lost_spans:
        fh.write(f'{f} @{p}: {json.dumps(why, ensure_ascii=False)}\n')
with open(os.path.join(out_dir, 'restricted_decisions.txt'), 'w', encoding='utf-8') as fh:
    for row in sorted(restricted_rows, key=lambda r: r['lit']):
        fh.write(f'T={len(row["T"])} U={len(row["U"])}  '
                 f'{json.dumps(row["lit"], ensure_ascii=False)[:40]} -> {json.dumps(row["en"], ensure_ascii=False)[:40]}\n')
        by = collections.Counter(bn(n) for n, _ in row['U'])
        if by:
            fh.write('      left alone in: ' + ', '.join(f'{k} x{v}' for k, v in by.most_common()) + '\n')

print('dictionary literals:', len(mp))
print('  unrestricted:', stats['unrestricted'], '| recorded-only:', stats['recorded_literals'],
      '(target occurrences translated: %d)' % stats['recorded_T'])
print('  restricted:', stats['restricted_literals'],
      '| target occurrences translated: %d | left alone: %d' % (stats['restricted_T'], stats['restricted_U']))
print('protected occurrences listed: %d | effective in reference: %d | never took effect: %d' % (
    sum(len(v) for v in span_by_file.values()), stats['span_long'] + stats['span_near']
    + stats['span_single'] + len(lost_spans), stats['span_ineffective']))
print('  effective ones relocated (exact/near context/unique): %d/%d/%d | NOT FOUND in target: %d' % (
    stats['span_long'], stats['span_near'], stats['span_single'], len(lost_spans)))
print('map_files entries:', len(new_mf), '| skip spans:', sum(len(set(v)) for v in new_skip.values()))
print('written ->', out_dir)
