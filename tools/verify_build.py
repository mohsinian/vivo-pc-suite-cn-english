# -*- coding: utf-8 -*-
"""Syntax-check every modified JS file of patched/ and make sure every embedded
JSON.parse(...) payload still parses in the original, patched and built asar.
Usage: py -I verify_721.py <repo_dir> <orig_asar> <built_asar>
"""
import json, os, subprocess, sys

sys.stdout.reconfigure(encoding='utf-8')
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from asarlib import Asar
from locale_tables import find_payloads

repo, orig, built = sys.argv[1:4]
files = json.load(open(os.path.join(repo, 'patched', '_list.json')))['files']
bad = 0
for f in files:
    if f.endswith('.js'):
        r = subprocess.run(['node', '--check', os.path.join(repo, 'patched', *f.split('/'))],
                           capture_output=True, text=True)
        if r.returncode:
            bad += 1
            print('SYNTAX FAIL', f, r.stderr[:300])
print('syntax: %d JS files checked, %d failed' % (sum(f.endswith('.js') for f in files), bad))

O, B = Asar(orig), Asar(built)
print('entries: original %d | built %d' % (len(O.entries), len(B.entries)))
assert set(O.entries) == set(B.entries), 'file list differs'
badj = 0
for f in files:
    t = B.txt(f)
    for p in find_payloads(t):
        if p['obj'] is None:
            o = O.txt(f)
            same = p['raw'] in o          # already unparsable in the original
            if not same:
                badj += 1
                print('BROKEN JSON PAYLOAD', f, p['raw'][:80])
print('embedded JSON payloads in modified files: broken (not broken in original):', badj)

# English tables present in the built bundles and language switch flipped
import re
for f in ('dist/electron/renderer.js', 'dist/electron/child-window.js',
          'dist/electron/module-share-preview.js', 'dist/electron/camera-preview~notice-prompt.js'):
    t = B.txt(f)
    left = [len(re.findall(p, t)) for p in (r'return"zh_CN";const ', r'\(\):"zh_CN",(?=[A-Za-z_$][\w$]*=new )',
                                            r'\?"en_US":"zh_CN",messages:\{\}')]
    en = sum(1 for p in find_payloads(t) if isinstance(p['obj'], dict) and 'que-ding' in p['obj']
             and p['obj'].get('que-ding') == 'OK')
    print('  %-32s zh_CN decision points left: %s | en_US tables: %d' % (f.rsplit('/', 1)[-1], left, en))
sys.exit(1 if (bad or badj) else 0)
