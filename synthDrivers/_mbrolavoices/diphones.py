# -*- coding: utf-8 -*-
"""Reads the diphone index of an MBROLA voice database and repairs .pho text so
that MBROLA never has to replace an unknown diphone by silence."""
import struct

_CACHE = {}
_FREQ = {}


def voice_rate(path, default=16000):
    load_index(path)
    return _FREQ.get(path, default)

_ALIASES = {"R": "r", "Q": "G", "O2": "O", "A~": "A", "e": "E", "a:": "aa",
            "i:": "ii", "u:": "uu"}

# eSpeak phoneme -> phoneme of the voice database (None = drop). Used when
# eSpeak emits names that the database does not contain.
_ES = {"o/": ["o"], "e/": ["e"], "L/": ["L", "jj", "j", "y"], "l^": ["L", "jj", "j", "l"]}
_ES34 = {"h": None, "oI": ("o", "i"), "aI": ("a", "i"), "eI": ("e", "i"), "aU": ("a", "u"),
         "@": ["e"], "@-": ["e"], "R2": ["rr", "R"], ";": None, "*": None, "S": ["s"],
         "dZ": ["jj", "y", "j"], "L/": ["L", "y", "jj"], "L": ["y", "jj", "j"], "j": ["jj"],
         "tS": ("t", "s")}
_PT = {"a/": ["a"], "A": ["a"], "OY": ("o", "y"), "ts": ("t", "s")}
_TE = {"k#": "kh", "g#": "gh", "c#": "ch", "J#": "jh", "t#": "th", "d#": "dh",
       "p#": "ph", "b#": "bh", "v#": "v", "t.": "T", "d.": "D", "n.": "N",
       "l.": "L", "s.": "S", "S;": "s'", "n^": "n~", "l-": "l", "l/": "l",
       ";": None, "#X1": None, "#X2": None}
VOICE_ALIASES = {"tl1": _TE}
for _v in ("es1", "es2", "mx1", "mx2", "vz1"):
    VOICE_ALIASES[_v] = _ES
for _v in ("es3", "es4"):
    VOICE_ALIASES[_v] = _ES34
for _v in ("br1", "br2", "br3", "br4"):
    VOICE_ALIASES[_v] = _PT


def load_index(path):
    """Return (phonemes, pairs) of the voice database, or None on any problem."""
    if path in _CACHE:
        return _CACHE[path]
    result = None
    try:
        with open(path, "rb") as f:
            d = f.read(400000)
        if d[:6] != b"MBROLA":
            raise ValueError("not an MBROLA database")
        nb, = struct.unpack_from("<h", d, 11)
        old, = struct.unpack_from("<H", d, 13)
        p = 15
        if old == 0:
            sizemrk, = struct.unpack_from("<i", d, p)
            p += 4
        else:
            sizemrk = old
        p += 4                  # SizeRaw
        _FREQ[path], = struct.unpack_from("<h", d, p)
        p += 2 + 2              # Freq, MBRPeriod, Coding

        def zs():
            nonlocal p
            e = d.index(b"\0", p)
            s = d[p:e].decode("latin1")
            p = e + 1
            return s

        pairs, i, ipm = set(), 0, 0
        while ipm != sizemrk and i < nb:
            l = zs()
            r = zs()
            p += 2
            nf = d[p]
            p += 2
            ipm += nf
            pairs.add((l, r))
            i += 1
        while i < nb:
            zs()
            zs()
            tl = zs()
            tr = zs()
            pairs.add((tl, tr))
            i += 1
        phonemes = set(x for a, b in pairs for x in (a, b))
        if len(pairs) > 100:
            result = (phonemes, pairs)
    except Exception:
        result = None
    _CACHE[path] = result
    return result


def _variants(ph):
    seen = []
    for v in (_ALIASES.get(ph), ph.rstrip(".:"), ph.replace(".", ""),
              ph.replace("_h", ""), ph[:1]):
        if v and v != ph and v not in seen:
            seen.append(v)
    return seen


def _resolve(name, table, phonemes):
    """-> list of phoneme names (possibly empty)."""
    if name in phonemes or name not in table:
        return [name]
    v = table[name]
    if v is None:
        return []
    if isinstance(v, str):
        return [v] if v in phonemes else [name]
    if isinstance(v, tuple):
        parts = [x for x in v if x in phonemes]
        return parts or [name]
    for cand in v:                      # list of alternatives
        if cand in phonemes:
            return [cand]
    return [name]


def repair(pho, index, voice=None):
    """pho: str with lines 'phoneme<TAB>duration[<TAB>pitch pairs]'."""
    if not index:
        return pho
    phonemes, pairs = index
    table = VOICE_ALIASES.get(voice) or {}
    out = []                    # list of [name, rest]
    for line in pho.replace("\r\n", "\n").split("\n"):
        if not line.strip() or line.startswith(";"):
            continue
        name, sep, rest = line.partition("\t")
        name = name.strip()
        names = _resolve(name, table, phonemes)
        entries = []
        if len(names) > 1:                       # split a diphthong / affricate
            fields = rest.split("\t", 1)
            try:
                dur = int(fields[0].split()[0])
            except Exception:
                dur = 100
            first = max(20, int(dur * 0.55))
            entries.append([names[0], str(first) + (("\t" + fields[1]) if len(fields) > 1 else "")])
            for extra in names[1:]:
                entries.append([extra, str(max(20, dur - first))])
        elif len(names) == 1:
            entries.append([names[0], rest])
        else:
            continue
        for name, rest in entries:
            if name not in phonemes:
                for v in _variants(name):
                    if v in phonemes:
                        name = v
                        break
                else:
                    name = "_"
                    rest = rest.split("\t")[0]       # keep duration only
            if out:
                prev = out[-1][0]
                if (prev, name) not in pairs:
                    for v in _variants(name):
                        if (prev, v) in pairs:
                            name = v
                            break
                    else:
                        for v in _variants(prev):
                            if (v, name) in pairs and (len(out) < 2 or (out[-2][0], v) in pairs):
                                out[-1][0] = v
                                break
                        else:
                            out.append(["_", "8"])
            out.append([name, rest])
    return "\n".join((n + "\t" + r) if r else n for n, r in out) + "\n"
