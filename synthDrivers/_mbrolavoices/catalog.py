# -*- coding: utf-8 -*-
"""Catalogue of the MBROLA voices that eSpeak NG can drive (generated from its voice files)."""
from collections import OrderedDict

# voice id -> (country, language, NVDA language code, gender, bundled)
VOICES = OrderedDict([
    ('us1', ('United States', 'English (American)', 'en_US', 'female', True)),
    ('us2', ('United States', 'English (American)', 'en_US', 'male', True)),
    ('us3', ('United States', 'English (American)', 'en_US', 'male', True)),
    ('en1', ('United Kingdom', 'English (British)', 'en_GB', 'male', False)),
    ('ar1', ('Arab countries', 'Arabic', 'ar', 'male', False)),
    ('ar2', ('Arab countries', 'Arabic', 'ar', 'male', False)),
    ('fr5', ('Belgium', 'French (Belgium)', 'fr_BE', 'male', False)),
    ('br1', ('Brazil', 'Portuguese (Brazil)', 'pt_BR', 'male', False)),
    ('br2', ('Brazil', 'Portuguese (Brazil)', 'pt_BR', 'female', False)),
    ('br3', ('Brazil', 'Portuguese (Brazil)', 'pt_BR', 'male', False)),
    ('br4', ('Brazil', 'Portuguese (Brazil)', 'pt_BR', 'female', False)),
    ('ca1', ('Canada', 'French (Canada)', 'fr_CA', 'male', False)),
    ('ca2', ('Canada', 'French (Canada)', 'fr_CA', 'male', False)),
    ('cr1', ('Croatia', 'Croatian', 'hr', 'male', False)),
    ('cz1', ('Czech Republic', 'Czech', 'cs', 'female', False)),
    ('cz2', ('Czech Republic', 'Czech', 'cs', 'male', False)),
    ('ee1', ('Estonia', 'Estonian', 'et', 'male', False)),
    ('fr1', ('France', 'French', 'fr_FR', 'male', False)),
    ('fr2', ('France', 'French', 'fr_FR', 'female', False)),
    ('fr3', ('France', 'French', 'fr_FR', 'male', False)),
    ('fr4', ('France', 'French', 'fr_FR', 'female', False)),
    ('fr6', ('France', 'French', 'fr_FR', 'male', False)),
    ('fr7', ('France', 'French', 'fr_FR', 'male', False)),
    ('de1', ('Germany', 'German', 'de', 'female', False)),
    ('de2', ('Germany', 'German', 'de', 'male', False)),
    ('de3', ('Germany', 'German', 'de', 'female', False)),
    ('de4', ('Germany', 'German', 'de', 'male', False)),
    ('de5', ('Germany', 'German', 'de', 'female', False)),
    ('de6', ('Germany', 'German', 'de', 'male', False)),
    ('de7', ('Germany', 'German', 'de', 'female', False)),
    ('de8', ('Germany', 'German', 'de', 'male', False)),
    ('gr1', ('Greece', 'Greek', 'el', 'male', False)),
    ('gr2', ('Greece', 'Greek', 'el', 'male', False)),
    ('hu1', ('Hungary', 'Hungarian', 'hu', 'female', False)),
    ('ic1', ('Iceland', 'Icelandic', 'is', 'male', False)),
    ('in1', ('India', 'Hindi', 'hi', 'male', False)),
    ('in2', ('India', 'Hindi', 'hi', 'female', False)),
    ('tl1', ('India', 'Telugu', 'te', 'female', False)),
    ('id1', ('Indonesia', 'Indonesian', 'id', 'male', False)),
    ('ir1', ('Iran', 'Persian', 'fa', 'male', False)),
    ('hb1', ('Israel', 'Hebrew', 'he', 'male', False)),
    ('hb2', ('Israel', 'Hebrew', 'he', 'female', False)),
    ('it1', ('Italy', 'Italian', 'it', 'male', False)),
    ('it2', ('Italy', 'Italian', 'it', 'female', False)),
    ('it3', ('Italy', 'Italian', 'it', 'male', False)),
    ('it4', ('Italy', 'Italian', 'it', 'female', False)),
    ('jp1', ('Japan', 'Japanese', 'ja', 'male', False)),
    ('jp2', ('Japan', 'Japanese', 'ja', 'female', False)),
    ('jp3', ('Japan', 'Japanese', 'ja', 'female', False)),
    ('lt1', ('Lithuania', 'Lithuanian', 'lt', 'male', False)),
    ('lt2', ('Lithuania', 'Lithuanian', 'lt', 'male', False)),
    ('ma1', ('Malaysia', 'Malay', 'ms', 'female', False)),
    ('mx1', ('Mexico', 'Spanish (Mexico)', 'es_MX', 'male', False)),
    ('mx2', ('Mexico', 'Spanish (Mexico)', 'es_MX', 'male', False)),
    ('nl1', ('Netherlands', 'Dutch', 'nl', 'male', False)),
    ('nl2', ('Netherlands', 'Dutch', 'nl', 'male', False)),
    ('nl3', ('Netherlands', 'Dutch', 'nl', 'female', False)),
    ('nz1', ('New Zealand', 'Maori', 'mi', 'male', False)),
    ('pl1', ('Poland', 'Polish', 'pl', 'female', False)),
    ('pt1', ('Portugal', 'Portuguese (Portugal)', 'pt_PT', 'female', False)),
    ('ro1', ('Romania', 'Romanian', 'ro', 'male', False)),
    ('af1', ('South Africa', 'Afrikaans', 'af', 'male', False)),
    ('es1', ('Spain', 'Spanish (Spain)', 'es_ES', 'male', False)),
    ('es2', ('Spain', 'Spanish (Spain)', 'es_ES', 'male', False)),
    ('es3', ('Spain', 'Spanish (Spain)', 'es_ES', 'female', False)),
    ('es4', ('Spain', 'Spanish (Spain)', 'es_ES', 'male', False)),
    ('sw1', ('Sweden', 'Swedish', 'sv', 'male', False)),
    ('sw2', ('Sweden', 'Swedish', 'sv', 'female', False)),
    ('tr1', ('Turkey', 'Turkish', 'tr', 'male', False)),
    ('tr2', ('Turkey', 'Turkish', 'tr', 'female', False)),
    ('la1', ('Vatican City', 'Latin', 'la', 'male', False)),
    ('vz1', ('Venezuela', 'Spanish (Venezuela)', 'es_VE', 'male', False)),
])


def countries():
    out = []
    for x in VOICES.values():
        c = x[0]
        if c not in out:
            out.append(c)
    return out


def languages(country):
    out = []
    for x in VOICES.values():
        c, l = x[0], x[1]
        if c == country and l not in out:
            out.append(l)
    return out


def voices(country, language):
    return [v for v, x in VOICES.items() if x[0] == country and x[1] == language]

def db(voice):
    """The MBROLA database file a voice uses."""
    x = VOICES[voice]
    return x[5] if len(x) > 5 else voice


def lang_code(voice):
    return VOICES[voice][2]


def lang_groups():
    """NVDA language code -> (language shown, [voice ids])."""
    out = OrderedDict()
    for v, x in VOICES.items():
        c, l, n, g, b = x[:5]
        out.setdefault(n, (l, []))[1].append(v)
    return out
