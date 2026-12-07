# -*- coding: utf-8 -*-
"""Runs when NVDA removes the add-on: delete every downloaded voice."""
import os
import shutil


def onUninstall():
    try:
        import globalVars
        base = globalVars.appArgs.configPath
    except Exception:
        return
    shutil.rmtree(os.path.join(base, "MBROLAVoices"), ignore_errors=True)
