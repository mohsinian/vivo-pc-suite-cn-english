# -*- coding: utf-8 -*-
"""Locale tables embedded in webpack bundles (vivo PC Suite 7.2.1+).

Since 7.2.1 `locales-<lang>.js` only holds the context map; the JSON tables
themselves (`common`, `connection`, ... per language) are emitted inside the
window bundles as `exports=JSON.parse('...')` modules, in two syntaxes:
  keyed : 711:function(e){e.exports=JSON.parse('{...}')}
  array : function(e){e.exports=JSON.parse('{...}')}   (concatenated module)
"""
import hashlib
import json
import re

PAYLOAD = re.compile(r"JSON\.parse\((?:'((?:[^'\\]|\\.)*)'|\"((?:[^\"\\]|\\.)*)\")\)")


def unescape_js(s):
    out, i = [], 0
    while i < len(s):
        c = s[i]
        if c != '\\':
            out.append(c)
            i += 1
            continue
        i += 1
        if i >= len(s):
            break
        n = s[i]
        if n == 'n':
            out.append('\n')
        elif n == 't':
            out.append('\t')
        elif n == 'r':
            out.append('\r')
        elif n == 'b':
            out.append('\b')
        elif n == 'f':
            out.append('\f')
        elif n == 'v':
            out.append('\v')
        elif n == 'x':
            out.append(chr(int(s[i + 1:i + 3], 16)))
            i += 2
        elif n == 'u':
            if i + 1 < len(s) and s[i + 1] == '{':
                j = s.index('}', i)
                out.append(chr(int(s[i + 2:j], 16)))
                i = j
            else:
                out.append(chr(int(s[i + 1:i + 5], 16)))
                i += 4
        elif n == '\n':
            pass  # line continuation
        else:
            out.append(n)
        i += 1
    return ''.join(out)


def escape_js(s, quote):
    """Escape text for a JS string literal delimited by `quote` (JSON-safe)."""
    out = []
    for c in s:
        if c == '\\':
            out.append('\\\\')
        elif c == quote:
            out.append('\\' + quote)
        elif c == '\n':
            out.append('\\n')
        elif c == '\r':
            out.append('\\r')
        elif c == '\t':
            out.append('\\t')
        elif ord(c) < 0x20 or c in '\u2028\u2029':
            out.append('\\u%04x' % ord(c))
        else:
            out.append(c)
    return ''.join(out)


def fingerprint(obj):
    return hashlib.sha1(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()


def find_payloads(text):
    """Every JSON.parse('<literal>') in text -> list of dicts
    (a, b: payload span without quotes, quote, raw, obj or None)."""
    out = []
    for m in PAYLOAD.finditer(text):
        if m.group(1) is not None:
            a, b, q, raw = m.start(1), m.end(1), "'", m.group(1)
        else:
            a, b, q, raw = m.start(2), m.end(2), '"', m.group(2)
        obj = None
        try:
            obj = json.loads(unescape_js(raw))
        except Exception:
            pass
        out.append({'a': a, 'b': b, 'quote': q, 'raw': raw, 'obj': obj})
    return out


def is_table(obj):
    return (isinstance(obj, dict) and len(obj) >= 8
            and all(isinstance(k, str) and isinstance(v, str) for k, v in obj.items()))


def ground_truth(keyed_text, stub_text):
    """(locale, namespace) -> table object, read from a bundle that still has
    keyed module ids + the `locales-<locale>.js` stub holding the id map."""
    ns_to_id = json.loads(re.search(r'\{("\./[A-Za-z]+\.json":\d+,?)+\}', stub_text).group(0))
    out = {}
    for ref, mid in ns_to_id.items():
        ns = ref[2:-5]
        m = re.search(r'(?<![0-9])' + re.escape(str(mid)) + r":function\([a-z]\)\{[a-z]\.exports=JSON\.parse\('((?:[^'\\]|\\.)*)'\)\}", keyed_text)
        if not m:
            continue
        try:
            out[ns] = json.loads(unescape_js(m.group(1)))
        except Exception:
            pass
    return out
