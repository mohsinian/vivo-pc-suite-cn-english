# -*- coding: utf-8 -*-
"""Applique en_US_tables.json (ecrit par inject_locales.py) aux tables en_US
embarquees dans les bundles de fenetres (disposition « embedded », 7.2.1+).

A executer APRES apply_literals.py --apply : on travaille sur les fichiers de
patched/ ; un bundle qui porte des tables en_US sans avoir ete modifie par
apply_literals y est ajoute depuis l'asar d'origine.

Usage :
    set PC_ASAR_SRC=<asar original>
    python inject_tables.py
"""
import json, os, struct, sys

sys.stdout.reconfigure(encoding='utf-8')
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from locale_tables import find_payloads, fingerprint, escape_js, unescape_js
from inject_locales import ASAR, OUT_TABLES, walk, embedded_tables

PATCHED = os.path.join(HERE, 'patched')


def asar_entries():
    with open(ASAR, 'rb') as fh:
        h = fh.read(16)
        hs = struct.unpack('<I', h[12:16])[0]
        fh.seek(16)
        hdr = json.loads(fh.read(hs).decode('utf-8'))
        base = 12 + ((4 + hs + 3) // 4 * 4)
    return hdr, base


def read_orig(name, hdr, base):
    node = hdr['files']
    for part in name.split('/')[:-1]:
        node = node[part]['files']
    m = node[name.rsplit('/', 1)[-1]]
    with open(ASAR, 'rb') as fh:
        fh.seek(base + int(m['offset']))
        return fh.read(int(m['size'])).decode('utf-8')


def main():
    if not os.path.exists(OUT_TABLES):
        print('ECHEC', OUT_TABLES, 'absent : lancer inject_locales.py')
        return 1
    merged = json.load(open(OUT_TABLES, encoding='utf-8'))
    zh, en = embedded_tables()
    if not en:
        print('disposition inline : les tables sont deja dans locales-en_US.js.new, rien a faire')
        return 0
    orig_fp = {fingerprint(o): ns for ns, o in en.items()}

    hdr, base = asar_entries()
    names = ['/'.join(p) for p, m in walk(hdr['files'], [])
             if p and p[0] == 'dist' and p[1] == 'electron'
             and p[-1].endswith('.js') and len(p) == 3 and not p[-1].startswith('locales-')]

    total_files = total_tables = 0
    for name in names:
        path = os.path.join(PATCHED, *name.split('/'))
        from_patched = os.path.exists(path)
        text = open(path, encoding='utf-8', newline='').read() if from_patched \
            else read_orig(name, hdr, base)
        hits = []
        for p in find_payloads(text):
            if isinstance(p['obj'], dict) and p['obj']:
                ns = orig_fp.get(fingerprint(p['obj']))
                if ns:
                    hits.append((p, ns))
        if not hits:
            continue
        added = 0
        for p, ns in sorted(hits, key=lambda h: -h[0]['a']):
            want = merged[ns]
            added += len(want) - len(p['obj'])
            raw = escape_js(json.dumps(want, ensure_ascii=False, separators=(',', ':')), p['quote'])
            assert json.loads(unescape_js(raw)) == want, ns
            text = text[:p['a']] + raw + text[p['b']:]
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8', newline='') as fh:
            fh.write(text)
        total_files += 1
        total_tables += len(hits)
        print('%-34s tables en_US remplacees: %d/%d  cles ajoutees: %d%s' % (
            name.rsplit('/', 1)[-1], len(hits), len(en), added,
            '' if from_patched else '  (extrait de l asar)'))

    if total_tables != len(en) * total_files:
        print('ECHEC: nombre de tables inattendu')
        return 1
    print('OK: %d tables en_US dans %d bundles, cles en_US par table: %s' % (
        total_tables, total_files, {ns: len(v) for ns, v in merged.items()}))
    return 0


if __name__ == '__main__':
    sys.exit(main())
