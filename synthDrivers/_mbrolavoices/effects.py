# -*- coding: utf-8 -*-
"""Voice effects: pitch/inflection/singing/vibrato/comedy on the .pho text and
breathiness/echo/limiter on the PCM audio.  Pure Python (no third-party modules)."""
import array
import math
import random

_PENTA = (0, 2, 4, 7, 9)
# a cheerful little tune (semitones above the base pitch, pentatonic steps)
_TUNE = (0, 2, 4, 2, 7, 4, 2, 0, 4, 7, 9, 7, 4, 2, 4, 0, 2, 4, 7, 12, 9, 7, 4, 2)


def parse_pho(text):
    items = []
    for line in text.replace("\r\n", "\n").split("\n"):
        if not line.strip() or line.startswith(";"):
            continue
        parts = line.split("\t")
        name = parts[0].strip()
        try:
            dur = float(parts[1].split()[0]) if len(parts) > 1 and parts[1].split() else 50.0
        except ValueError:
            dur = 50.0
        pts = []
        nums = []
        for chunk in parts[2:]:
            nums += chunk.split()
        try:
            vals = [float(x) for x in nums]
            pts = [(vals[i], vals[i + 1]) for i in range(0, len(vals) - 1, 2)]
        except ValueError:
            pts = []
        items.append([name, dur, pts])
    return items


def format_pho(items):
    out = []
    for name, dur, pts in items:
        line = "%s\t%d" % (name, max(1, int(round(dur))))
        if pts:
            line += "\t" + " ".join("%d %d" % (max(0, min(100, int(round(p)))),
                                               max(40, min(700, int(round(v)))))
                                    for p, v in pts)
        out.append(line)
    return "\n".join(out) + "\n"


def _interp(pts, pos):
    if not pts:
        return None
    if pos <= pts[0][0]:
        return pts[0][1]
    for (p1, v1), (p2, v2) in zip(pts, pts[1:]):
        if pos <= p2:
            return v1 if p2 == p1 else v1 + (v2 - v1) * (pos - p1) / (p2 - p1)
    return pts[-1][1]


def transform_pho(text, pitch=50, inflection=50, singing=0, vibrato=0, comedy=0,
                  rng=random):
    """Apply pitch, inflection and the musical/comedy effects to a .pho text."""
    items = parse_pho(text)
    if not items:
        return text
    allv = [v for _, _, pts in items for _, v in pts]
    if not allv:
        return text
    mean = sum(allv) / len(allv)
    pf = 2.0 ** ((pitch - 50) / 50.0)
    rf = max(0.0, inflection / 50.0) * (1.0 + comedy / 60.0)
    base = mean * pf
    note_i = 0
    t_ms = 0.0
    for it in items:
        name, dur, pts = it
        if pts:
            semi_off = 0.0
            if comedy:
                semi_off = rng.uniform(-comedy, comedy) / 100.0 * 4.0
                dur *= 1.0 + rng.uniform(-comedy, comedy) / 400.0
            newpts = []
            for p, v in pts:
                nv = (mean + (v - mean) * rf) * pf * (2.0 ** (semi_off / 12.0))
                newpts.append((p, nv))
            if singing and dur >= 55:
                semis = _TUNE[note_i % len(_TUNE)]
                note_i += 1
                note = base * (2.0 ** (semis / 12.0))
                w = min(1.0, singing / 100.0)
                newpts = [(p, v + (note - v) * w) for p, v in newpts]
                dur = min(420.0, dur * (1.0 + 0.9 * singing / 100.0))
            if vibrato and dur >= 35:
                amp = vibrato / 100.0 * 0.07
                n = max(3, int(dur / 18))
                res = []
                for k in range(n + 1):
                    pos = 100.0 * k / n
                    v0 = _interp(newpts, pos)
                    t = (t_ms + dur * pos / 100.0) / 1000.0
                    res.append((pos, v0 * (1.0 + amp * math.sin(2.0 * math.pi * 5.6 * t))))
                newpts = res
            it[1] = dur
            it[2] = newpts
        t_ms += it[1]
    return format_pho(items)


def _lowshelf(x, rate, gain_db, fc=190.0):
    """RBJ low-shelf biquad over a list of floats."""
    A = 10.0 ** (gain_db / 40.0)
    w0 = 2.0 * math.pi * fc / rate
    cw, sw = math.cos(w0), math.sin(w0)
    alpha = sw / 2.0 * math.sqrt(2.0)
    sA = math.sqrt(A)
    b0 = A * ((A + 1) - (A - 1) * cw + 2 * sA * alpha)
    b1 = 2 * A * ((A - 1) - (A + 1) * cw)
    b2 = A * ((A + 1) - (A - 1) * cw - 2 * sA * alpha)
    a0 = (A + 1) + (A - 1) * cw + 2 * sA * alpha
    a1 = -2 * ((A - 1) + (A + 1) * cw)
    a2 = (A + 1) + (A - 1) * cw - 2 * sA * alpha
    b0, b1, b2, a1, a2 = b0 / a0, b1 / a0, b2 / a0, a1 / a0, a2 / a0
    x1 = x2 = y1 = y2 = 0.0
    for i in range(len(x)):
        v = x[i]
        y = b0 * v + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2
        x2, x1 = x1, v
        y2, y1 = y1, y
        x[i] = y
    return x


def postprocess(pcm, rate, gain, boost, breath, echo, bass=50):
    """pcm: bytes (int16 LE). gain: overall gain; boost 0-100; returns bytes."""
    a = array.array("h")
    a.frombytes(pcm)
    n = len(a)
    if n == 0:
        return pcm
    x = [float(v) for v in a]
    if bass != 50:
        x = _lowshelf(x, rate, (bass - 50) / 50.0 * 12.0)
    if breath > 0:
        g = 0.9 * breath / 100.0
        coef = 1.0 / max(1.0, 0.006 * rate)
        env = 0.0
        prev = 0.0
        rnd = random.random
        for i in range(n):
            v = x[i]
            env += (abs(v) - env) * coef
            nz = rnd() * 2.0 - 1.0
            x[i] = v + g * (nz - prev) * env * 0.9
            prev = nz
    if echo > 0:
        d = int(0.21 * rate)
        fb = 0.25 + 0.35 * echo / 100.0
        wet = 0.7 * echo / 100.0
        x += [0.0] * (d * 3)
        w = [0.0] * len(x)
        for i in range(len(x)):
            wi = x[i]
            if i >= d:
                wi += fb * w[i - d]
            w[i] = wi
            if i >= d:
                x[i] += wet * w[i - d]
    total = gain * (1.0 + 3.0 * boost / 100.0)
    out = array.array("h")
    ap = out.append
    knee = 20000.0
    span = 32767.0 - knee
    tanh = math.tanh
    for v in x:
        v *= total
        if v > knee:
            v = knee + span * tanh((v - knee) / span)
        elif v < -knee:
            v = -knee - span * tanh((-v - knee) / span)
        ap(int(v))
    if array.array("h", [1]).tobytes() != b"\x01\x00":
        out.byteswap()
    return out.tobytes()
