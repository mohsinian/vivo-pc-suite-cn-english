# -*- coding: utf-8 -*-
"""Minimal read-only asar helper shared by my_tools scripts."""
import json
import struct


def walk(node, path=()):
    for k, v in node.items():
        if isinstance(v, dict) and 'files' in v:
            for it in walk(v['files'], path + (k,)):
                yield it
        elif isinstance(v, dict) and 'offset' in v:
            yield path + (k,), v


class Asar:
    def __init__(self, path):
        self.path = path
        self.f = open(path, 'rb')
        h = self.f.read(16)
        assert struct.unpack('<I', h[0:4])[0] == 4, 'not an asar: ' + path
        hs = struct.unpack('<I', h[12:16])[0]
        self.f.seek(16)
        self.header = json.loads(self.f.read(hs).decode('utf-8'))
        self.base = 12 + ((4 + hs + 3) // 4 * 4)
        self.entries = {'/'.join(p): m for p, m in walk(self.header['files'])}
        self._cache = {}

    def read(self, name):
        m = self.entries[name]
        self.f.seek(self.base + int(m['offset']))
        return self.f.read(int(m['size']))

    def has(self, name):
        return name in self.entries

    def txt(self, name):
        if name not in self._cache:
            if name not in self.entries:
                return None
            self._cache[name] = self.read(name).decode('utf-8', 'replace')
        return self._cache[name]
