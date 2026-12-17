# -*- coding: utf-8 -*-
"""Map webpack chunks of a reference build to the chunks of a new build by
content (vivo renumbers every chunk on each release).

Anchors per file: Chinese string literals (8..80 chars) and long identifiers
(>= 12 chars). Only the numbered chunks compete: the big shared bundles hold
copies of many modules (they did in the old build too) and are never an image.

Resolution order:
  split    the best target holds < 80% of the anchors and another chunk holds
           a substantial share -> the chunk was split, it maps to both;
  clear    one target holds >= 90% and no other comes within 10% -> that one;
  twins    several old chunks with identical content and several identical
           targets -> paired in id order (targets already claimed by a clear
           chunk are removed first);
  tie      otherwise, when another target ties, the renumbering offset shared
           by the confidently mapped neighbours decides.

Usage: py -I chunk_map.py <ref_asar> <target_asar> <out_json>
"""
import collections, json, os, re, sys

sys.stdout.reconfigure(encoding='utf-8')
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from asarlib import Asar

ref_asar, target_asar, out = sys.argv[1:4]
ANCHOR = re.compile(r'"([^"\n]{8,80})"|([A-Za-z_$][A-Za-z0-9_$]{11,})')
CJK = re.compile(r'[\u4e00-\u9fff]')
NUM = re.compile(r'^(\d+)\.js$')
BIG_SHARED = {'renderer.js', 'child-window.js', 'module-share-preview.js',
              'camera-preview~notice-prompt.js', 'app-modules.js', 'app-modules-note.js',
              'app-connection.js', 'app-components.js', 'main.js',
              'verdor1.js', 'verdor2.js', 'verdor3.js'}


def ui(a):
    return [n for n in sorted(a.entries)
            if n.startswith('dist/electron/') and not n.startswith('dist/electron/static/')
            and n.endswith('.js') and not n.rsplit('/', 1)[-1].startswith('locales-')]


def anchors(t):
    s = set()
    for m in ANCHOR.finditer(t):
        lit, ident = m.group(1), m.group(2)
        if lit is not None and CJK.search(lit):
            s.add('L' + lit)
        elif ident is not None:
            s.add('I' + ident)
    return s


def bn(p):
    return p.rsplit('/', 1)[-1]


def nid(p):
    m = NUM.match(bn(p))
    return int(m.group(1)) if m else None


R, T = Asar(ref_asar), Asar(target_asar)
tfiles = ui(T)
by_name = {bn(g): g for g in tfiles}
index = collections.defaultdict(set)
for g in tfiles:
    for x in anchors(T.txt(g)):
        index[x].add(g)


def ranked_items(sc):
    """Score order, ties broken by name: identical on every run."""
    return sorted(sc.items(), key=lambda kv: (-kv[1], kv[0]))


score, asets = {}, {}
for f in ui(R):
    an = anchors(R.txt(f))
    asets[f] = an
    sc = collections.Counter()
    for x in an:
        for g in index.get(x, ()):
            sc[g] += 1
    score[f] = (len(an), sc)

num = [f for f in score if nid(f) is not None and score[f][0]]
rank = {f: [(g, k) for g, k in ranked_items(score[f][1]) if nid(g) is not None] for f in num}

# confidently mapped chunks -> renumbering offset of the neighbourhood
conf = {nid(f): nid(rank[f][0][0]) for f in num
        if rank[f] and rank[f][0][1] / score[f][0] >= 0.9
        and (len(rank[f]) < 2 or rank[f][1][1] <= 0.6 * rank[f][0][1])}


def predicted(old_id):
    offs = collections.Counter(n - o for o, n in conf.items() if abs(o - old_id) <= 8)
    if not offs:
        return None
    best_off = max(sorted(set(offs.values())), key=lambda v: (offs[v], v))
    return 'dist/electron/%d.js' % (old_id + best_off)


result = {f: {'new': [], 'anchors': score[f][0]} for f in score}
claimed = set()


def put(f, images, note):
    full = ranked_items(score[f][1])
    r = rank.get(f) or full
    result[f].update(new=images, note=note,
                     top=[(bn(g), k) for g, k in full[:3]],
                     ratio=round(r[0][1] / score[f][0], 2) if score[f][0] else 0)
    claimed.update(images)


deferred = []
for f in score:
    if not score[f][0] or not score[f][1]:
        continue
    n = score[f][0]
    if nid(f) is None:
        same = by_name.get(bn(f))
        if same is not None and score[f][1].get(same, 0) >= 0.5 * max(score[f][1].values()):
            put(f, [same], 'identity')
        else:
            put(f, [ranked_items(score[f][1])[0][0]], '')
        continue
    r = rank[f]
    if not r:
        continue
    (best, c), second = r[0], (r[1][1] if len(r) > 1 else 0)
    if c / n < 0.8 and second >= 0.5 * c and second >= 0.2 * n:
        put(f, [g for g, k in r[:3] if k >= 0.5 * c and k >= 0.2 * n], 'split')
    elif c / n >= 0.9 and second < 0.9 * c:
        put(f, [best], '')
    else:
        deferred.append(f)

# twins: identical old chunks and identical target candidates -> pair in id order
groups = collections.defaultdict(list)
for f in deferred:
    groups[frozenset(asets[f])].append(f)
for olds in groups.values():
    n = score[olds[0]][0]
    targets = sorted({g for f in olds for g, k in rank[f] if k >= 0.95 * n and k == rank[f][0][1]}, key=nid)
    if len(olds) > 1:
        free = [g for g in targets if g not in claimed] or targets
        for i, f in enumerate(sorted(olds, key=nid)):
            put(f, [free[min(i, len(free) - 1)]], 'twins')
        continue
    f = olds[0]
    best, c = rank[f][0]
    pred = predicted(nid(f))
    if pred in score[f][1] and score[f][1][pred] >= c and pred not in claimed:
        put(f, [pred], 'offset')
    elif best not in claimed and pred in score[f][1] and score[f][1][pred] >= 0.9 * c and pred != best:
        put(f, [pred], 'offset')
    else:
        put(f, [best], '' if c / n >= 0.8 else 'weak')

json.dump(result, open(out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print('== named files ==')
for f, r in result.items():
    if nid(f) is not None or not r['anchors']:
        continue
    print(f'  {bn(f):34s} -> {", ".join(bn(g) for g in r["new"]) or "-":34s} top={r.get("top", [])[:2]} {r.get("note", "")}')
print('== numbered chunks ==')
line = []
for f in sorted((k for k in result if nid(k) is not None), key=nid):
    r = result[f]
    tag = {'split': '+', 'twins': '=', 'offset': '*', 'weak': '?'}.get(r.get('note'), '')
    line.append('%d>%s%s' % (nid(f), ','.join(str(nid(g)) for g in r['new']) or '-', tag))
print('  ' + '  '.join(line))
print(f'numbered chunks: {sum(1 for f in result if nid(f) is not None)}, '
      f'mapped: {sum(1 for f, r in result.items() if nid(f) is not None and r["new"])}')
print('legend: + split across chunks   = one of identical twins (paired in order)   '
      '* by renumbering offset   ? weak content match')
print('written ->', out)
