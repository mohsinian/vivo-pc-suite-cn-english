# -*- coding: utf-8 -*-
"""Re-target the patches that failed on a new build.

A patch is `old -> new` over a snippet of minified code. When vivo rebuilds the
app the snippet usually still exists but with different string contents: a
word-level translation fired (or did not), vivo edited the text, or vivo
translated it natively. Matching the snippet verbatim then fails, and so do the
expected occurrence counts (the new build duplicates some modules).

For every failed patch:
  1. the snippet is cut into code parts (matched exactly) and string literals
     (matched as wildcards);
  2. the skeleton is searched in the post-dictionary text of the new build,
     first in the chunks the old chunk was mapped to, then everywhere;
  3. each wildcard is compared with the literal the patch expected:
        same        identical                                   -> translation applies
        partial     obtained from the expected text by applying  -> translation applies
                    KNOWN word translations, and nothing else
        done        already the patch's translation              -> kept
        native      English, something else (vivo's own)         -> kept for literal-wise
                                                                    patches, MANUAL otherwise
        changed     anything else                                -> MANUAL, not touched
  4. only occurrences whose every literal is same/partial/done count; the
     patch is re-targeted onto each of them (no expected-count check).

A bare-string patch (no code around the literal) is only searched in the chunks
the old chunk was mapped to: in 7.0.x it was file-specific on purpose.

Usage:
  py -I retarget_patches.py <repo_dir> <target_asar> <chunk_map.json> <out_dir>
Outputs: patches_new.json (kept + re-targeted, failed originals removed),
         manual.txt
"""
import collections, functools, json, os, re, sys

sys.stdout.reconfigure(encoding='utf-8')
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from asarlib import Asar

repo, asar_path, cmap_path, out_dir = sys.argv[1:5]
os.makedirs(out_dir, exist_ok=True)
A = Asar(asar_path)
cmap = json.load(open(cmap_path, encoding='utf-8'))
PATCHED = os.path.join(repo, 'patched')
CJK = re.compile(r'[\u4e00-\u9fff]')
QUOTES = '"\'`'
PAYLOAD = re.compile(r"JSON\.parse\((?:'((?:[^'\\]|\\.)*)'|\"((?:[^\"\\]|\\.)*)\")\)")
ALL_JS = [n for n in sorted(A.entries)
          if n.startswith('dist/electron/') and n.endswith('.js') and '/static/' not in n
          and not n.rsplit('/', 1)[-1].startswith('locales-')]

# known word translations, indexed by first character
WORDS = collections.defaultdict(list)
for fn in sorted(os.listdir(repo)):
    if fn.startswith('map_en') and fn.endswith('.json'):
        for k, v in json.load(open(os.path.join(repo, fn), encoding='utf-8')).items():
            if k:
                WORDS[k[0]].append((k, v))

_cache, _ranges, _lits = {}, {}, {}


def text(name):
    """post-dictionary text of the working tree (patched/ or original)."""
    if name not in _cache:
        p = os.path.join(PATCHED, *name.split('/'))
        if os.path.exists(p):
            _cache[name] = open(p, encoding='utf-8', newline='').read()
        else:
            _cache[name] = A.txt(name) or ''
    return _cache[name]


def json_ranges(name):
    """embedded JSON blocks (translation tables of every language, configs)"""
    if name not in _ranges:
        _ranges[name] = [(m.start(), m.end()) for m in PAYLOAD.finditer(text(name))]
    return _ranges[name]


def in_json(name, pos):
    return any(a <= pos < b for a, b in json_ranges(name))


def candidates(old_file):
    out = []
    if old_file in A.entries:
        out.append(old_file)
    r = cmap.get(old_file)
    if r:
        for g in r['new']:
            if g in A.entries and g not in out:
                out.append(g)
    return out or [old_file]


def bn(p):
    return p.rsplit('/', 1)[-1]


def tokenize(frag, lead=None):
    """tokens: ('code', s) ('str', quote, content) ('part', quote, content)
    ('close', quote) ('open', quote, content)"""
    toks, buf = [], []
    i, n = 0, len(frag)
    if lead:
        j = 0
        while j < n and frag[j] != lead:
            if frag[j] == '\\':
                j += 1
            j += 1
        toks.append(('part', lead, frag[:j]))
        if j < n:
            toks.append(('close', lead))
        i = j + 1
    while i < n:
        c = frag[i]
        if c in QUOTES:
            if buf:
                toks.append(('code', ''.join(buf)))
                buf = []
            j = i + 1
            while j < n and frag[j] != c:
                if frag[j] == '\\':
                    j += 1
                j += 1
            if j >= n:
                toks.append(('open', c, frag[i + 1:]))
                i = n
            else:
                toks.append(('str', c, frag[i + 1:j]))
                i = j + 1
        else:
            buf.append(c)
            i += 1
    if buf:
        toks.append(('code', ''.join(buf)))
    return toks


def build(toks):
    """skeleton regex; the string literals are capture groups, in order"""
    rx = []
    for t in toks:
        k = t[0]
        if k == 'code':
            rx.append(re.escape(t[1]))
        elif k == 'str':
            rx.append(re.escape(t[1]) + '((?:[^' + re.escape(t[1]) + '\\\\]|\\\\.)*)' + re.escape(t[1]))
        elif k == 'part':
            rx.append('(?<=' + re.escape(t[1]) + ')' + re.escape(t[2]))
        elif k == 'close':
            rx.append(re.escape(t[1]))
        elif k == 'open':
            rx.append(re.escape(t[2]))
    return re.compile(''.join(rx), re.S)


def fixed_anchor(toks):
    best = ''
    for t in toks:
        s = t[1] if t[0] in ('code', 'close') else t[2]
        if len(s) > len(best):
            best = s
    return best


def fixed_len(toks):
    return sum(len(t[1]) for t in toks if t[0] in ('code', 'close')) + \
        sum(len(t[2]) for t in toks if t[0] in ('part', 'open'))


def structural(old_toks, new_toks):
    """True when the patch changes code, not only string contents."""
    def key(toks):
        return [(t[0], t[2] if t[0] in ('part', 'open') else t[1])
                for t in toks if t[0] in ('code', 'close', 'part', 'open')]
    if key(old_toks) != key(new_toks):
        return True
    return sum(t[0] == 'str' for t in old_toks) != sum(t[0] == 'str' for t in new_toks)


def js_form(s, q):
    """translation as it appears in source inside a `q`-quoted literal"""
    if q == '"':
        return s.replace('\\', '\\\\').replace('"', '\\"')
    if q == "'":
        return s.replace('\\', '\\\\').replace("'", "\\'")
    return s.replace('\\', '\\\\').replace('`', '\\`').replace('${', '\\${')


def derivable(src, found, q):
    """True when `found` is `src` with some known word translations applied."""
    if not CJK.search(found) or found == src:
        return False

    @functools.lru_cache(maxsize=None)
    def go(i, j):
        if i == len(src):
            return j == len(found)
        if j == len(found):
            return False
        if src[i] == found[j] and go(i + 1, j + 1):
            return True
        for k, v in WORDS.get(src[i], ()):
            if src.startswith(k, i):
                for form in {v, js_form(v, q), v.strip()}:
                    if form and found.startswith(form, j) and go(i + len(k), j + len(form)):
                        return True
        return False

    try:
        return go(0, 0)
    except RecursionError:
        return False


def classify(G, L, M, q):
    """how the text found in the new build relates to the expected source"""
    if G == L:
        return 'same'
    if M is not None and G == M:
        return 'done'
    if derivable(L, G, q):
        return 'partial'
    if CJK.search(G):
        return 'changed'
    return 'native'


PLAUSIBLE = ('same', 'partial', 'done')


def find(name, toks, old_len):
    """skeleton matches of `toks` in file `name`: [(start, end, quote, groups)]"""
    t = text(name)
    rx = build(toks)
    anchor = fixed_anchor(toks)
    hits = {}
    if len(anchor) >= 6:
        st = 0
        while True:
            i = t.find(anchor, st)
            if i < 0:
                break
            st = i + 1
            a = max(0, i - old_len - 300)
            b = min(len(t), i + len(anchor) + old_len + 300)
            for m in rx.finditer(t, a, b):
                hits[m.start()] = (m.end(), m.groups())
    else:
        for m in rx.finditer(t):
            hits[m.start()] = (m.end(), m.groups())
    q = next((tk[1] for tk in toks if tk[0] == 'str'), '"')
    return [(s, e, q, g) for s, (e, g) in sorted(hits.items()) if not in_json(name, s)]


def cjk_literals(name):
    """quoted string literals containing Chinese, outside embedded JSON:
    (content_start, quote, content)"""
    if name not in _lits:
        t = text(name)
        out = []
        for q in QUOTES:
            rx = re.compile(re.escape(q) + '((?:[^' + re.escape(q) + '\\\\]|\\\\.)*)' + re.escape(q))
            out += [(m.start(1), q, m.group(1)) for m in rx.finditer(t)
                    if CJK.search(m.group(1)) and not in_json(name, m.start())]
        _lits[name] = out
    return _lits[name]


def snippet(name, s, e, pad=70):
    t = text(name)
    return t[max(0, s - pad):min(len(t), e + pad)]


patches = json.load(open(os.path.join(repo, 'patches.json'), encoding='utf-8'))
failed = json.load(open(os.path.join(repo, 'failed_patches.json'), encoding='utf-8'))
failed_keys = {(p['file'], p['old']) for p in failed}

stats = collections.Counter()
manual, retargeted = [], []
more_or_less = collections.Counter()
log = []


def note(kind, p, ev):
    manual.append((kind, p, ev))


def emit(tag, name, a, b):
    retargeted.append({'file': name, 'old': a, 'new': b, 'expect': 1})
    log.append((tag, name, a, b))


for p in failed:
    fn, old, new, exp = p['file'], p['old'], p['new'], p.get('expect', 1)
    toks_old, toks_new = tokenize(old), tokenize(new)
    lits_old = [t[2] for t in toks_old if t[0] == 'str']
    lits_new = [t[2] for t in toks_new if t[0] == 'str']
    # a restructuring patch may not keep one target literal per source literal
    lits_pair = lits_new if len(lits_new) == len(lits_old) else [None] * len(lits_old)
    files = candidates(fn)
    elsewhere = [g for g in ALL_JS if g not in files]
    is_struct = structural(toks_old, toks_new)
    zh_idx = [i for i, s in enumerate(lits_old) if s and CJK.search(s)]

    if not lits_old:
        # text fragment with no complete literal (e.g. starts inside a template literal)
        tot = sum(text(g).count(old) for g in files)
        if any(text(g).count(new) for g in files) and tot == 0:
            stats['done'] += 1
        elif tot:
            stats['fragment'] += 1
            for g in files:
                if old in text(g):
                    emit('fragment', g, old, new)
        else:
            stats['gone'] += 1
            note('GONE (text fragment not found)', p, [old])
        continue

    if fixed_len(toks_old) < 4 and len(zh_idx) == 1:
        # bare string patch: nothing to anchor on, so only the chunks the old
        # chunk was mapped to, and only exact / derivable / already-done forms.
        L = lits_old[zh_idx[0]]
        M = lits_pair[zh_idx[0]] if lits_pair[zh_idx[0]] is not None else new
        if len(L) < 3:
            stats['bare_short'] += 1      # short bare words: the dictionary pass owns them
            continue
        found = []
        for g in files:
            for pos, q, G in cjk_literals(g):
                k = classify(G, L, M, q)
                if k in PLAUSIBLE and len(G) >= len(L):
                    found.append((g, pos, q, G, k))
        if not found:
            stats['gone'] += 1
            note('GONE (no plausible form of the string left)', p, [L])
            continue
        act = [f for f in found if f[4] != 'done']
        if not act:
            stats['done'] += 1
            continue
        if len(act) != exp:
            more_or_less['more' if len(act) > exp else 'less'] += 1
        for g, pos, q, G, k in act:
            emit('bare:' + k, g, q + G + q, q + M + q)
        stats['retargeted_bare'] += 1
        continue

    hit_rows, changed_rows = [], []      # (name, start, end, quote, groups, kinds)

    def scan(names, lead):
        toks = tokenize(old, lead)
        for name in names:
            for s, e, q, groups in find(name, toks, len(old)):
                kinds = [classify(G, L, M, q) for G, L, M in zip(groups, lits_old, lits_pair)]
                if len(kinds) != len(groups):
                    continue
                row = (name, s, e, q, groups, kinds)
                if all(k in PLAUSIBLE for k in kinds):
                    hit_rows.append(row)
                elif 'changed' in kinds:
                    changed_rows.append(row)

    for lead in (None, '"', "'", '`'):
        scan(files, lead)
        if hit_rows or changed_rows:
            break
    if not hit_rows and not changed_rows:
        for lead in (None, '"', "'", '`'):
            scan(elsewhere, lead)
            if hit_rows or changed_rows:
                break

    if not hit_rows and not changed_rows:
        stats['gone'] += 1
        note('GONE (no plausible form of the snippet left)', p, [lits_old])
        continue

    act = [r for r in hit_rows if not all(k == 'done' for k in r[5])]
    if not act:
        stats['done'] += 1
        continue
    if len(act) != exp:
        more_or_less['more' if len(act) > exp else 'less'] += 1
    if changed_rows:
        stats['vivo_changed'] += 1
        note('TEXT CHANGED BY VIVO IN %d PLACE(S) (not touched)' % len(changed_rows), p,
             ['%s @%d: expected %s, found %s' % (bn(r[0]), r[1],
              json.dumps([L for L, k in zip(lits_old, r[5]) if k == 'changed'], ensure_ascii=False)[:160],
              json.dumps([G for G, k in zip(r[4], r[5]) if k == 'changed'], ensure_ascii=False)[:160])
              for r in changed_rows[:4]])

    built, blocked = [], False
    rx = build(toks_old)
    for name, s, e, q, groups, kinds in act:
        if is_struct and 'native' in kinds:
            blocked = True
            continue
        pieces, prev, changed = [], s, False
        m = rx.match(text(name), s, e)
        for gi, (gs, ge) in enumerate([m.span(k) for k in range(1, len(groups) + 1)]):
            pieces.append(text(name)[prev:gs])
            M, G, k = lits_pair[gi], groups[gi], kinds[gi]
            if is_struct:
                pieces.append(M if M is not None else '')
                changed = True
            elif k == 'native':
                pieces.append(G)
            else:
                pieces.append(M)
                changed = changed or (M != G)
            prev = ge
        pieces.append(text(name)[prev:e])
        if changed:
            built.append((name, text(name)[s:e], new if is_struct else ''.join(pieces)))
    if blocked:
        stats['structural'] += 1
        note('RESTRUCTURING PATCH on text already English (not touched)', p, [])
        continue
    if not built:
        stats['done'] += 1
        continue
    stats['retargeted_struct' if is_struct else 'retargeted'] += 1
    for name, a, b in built:
        emit('struct' if is_struct else 'snippet', name, a, b)

kept = [p for p in patches if (p['file'], p['old']) not in failed_keys]


def occurrences_outside_json(name, s):
    t, i, n = text(name), 0, 0
    while True:
        i = t.find(s, i)
        if i < 0:
            return n
        if not in_json(name, i):
            n += 1
        i += 1


# one entry per (file, source, target) with the exact number of occurrences:
# the pipeline applies a patch only when the count matches
agg = collections.OrderedDict()
for e in retargeted:
    key = (e['file'], e['old'], e['new'])
    agg[key] = agg.get(key, 0) + 1
final = []
for (f, o, n), c in agg.items():
    total = occurrences_outside_json(f, o)
    final.append({'file': f, 'old': o, 'new': n, 'expect': total or c})
retargeted = final

json.dump(kept + retargeted, open(os.path.join(out_dir, 'patches_new.json'), 'w', encoding='utf-8'),
          ensure_ascii=False)

with open(os.path.join(out_dir, 'manual.txt'), 'w', encoding='utf-8') as fh:
    for kind, p, ev in manual:
        fh.write('== %s\n   file: %s\n   old: %s\n   new: %s\n' % (
            kind, p['file'], json.dumps(p['old'], ensure_ascii=False)[:500],
            json.dumps(p['new'], ensure_ascii=False)[:500]))
        for e in ev:
            fh.write('   - %s\n' % (e if isinstance(e, str) else json.dumps(e, ensure_ascii=False)[:600]))
        fh.write('\n')
with open(os.path.join(out_dir, 'review.txt'), 'w', encoding='utf-8') as fh:
    for tag, name, a, b in log:
        fh.write('[%s] %s\n    %s\n -> %s\n' % (tag, bn(name),
                 json.dumps(a, ensure_ascii=False)[:260], json.dumps(b, ensure_ascii=False)[:260]))

print('failed patches analysed:', len(failed))
for k, v in stats.most_common():
    print('  %-20s %d' % (k, v))
print('  occurrences vs the 7.0.x expectation: more in %d patches, fewer in %d' % (
    more_or_less['more'], more_or_less['less']))
print('re-targeted patch entries:', len(retargeted), '| kept originals:', len(kept), '| manual:', len(manual))
print('written ->', out_dir)
