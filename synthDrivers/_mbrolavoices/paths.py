# -*- coding: utf-8 -*-
"""Folders and helpers shared by the MBROLA synthesizer and its voice manager."""
import os
import shutil

from . import catalog

HERE = os.path.dirname(os.path.abspath(__file__))
BIN = os.path.join(HERE, "bin")
DATA = os.path.join(BIN, "espeak-ng-data")
MBROLA_DIR = os.path.join(DATA, "mbrola")


def root_dir():
    try:
        import globalVars
        base = globalVars.appArgs.configPath
    except Exception:
        base = os.path.expanduser("~")
    return os.path.join(base, "MBROLAVoices")


def persist_dir():
    """Downloaded voices live here (in NVDA's settings folder), so add-on updates keep them."""
    return os.path.join(root_dir(), "voices")


def link_voice(voice):
    """Make a downloaded voice visible to eSpeak, which looks in its own data folder."""
    voice = catalog.db(voice) if voice in catalog.VOICES else voice
    src = os.path.join(persist_dir(), voice)
    dst = os.path.join(MBROLA_DIR, voice)
    if os.path.isfile(src) and not os.path.isfile(dst):
        os.makedirs(MBROLA_DIR, exist_ok=True)
        try:
            os.link(src, dst)
        except OSError:
            shutil.copy2(src, dst)


def sync_voices():
    try:
        for name in os.listdir(persist_dir()):
            if name in catalog.VOICES or any(catalog.db(v) == name for v in catalog.VOICES):
                link_voice(name)
    except FileNotFoundError:
        pass


def status(voice):
    """'included', 'downloaded' or 'not downloaded'."""
    if catalog.VOICES[voice][4]:
        return "included"
    if os.path.isfile(os.path.join(persist_dir(), catalog.db(voice))):
        return "downloaded"
    return "not downloaded"


def remove_voice(voice):
    voice = catalog.db(voice)
    for p in (os.path.join(persist_dir(), voice), os.path.join(MBROLA_DIR, voice)):
        try:
            os.remove(p)
        except OSError:
            pass
