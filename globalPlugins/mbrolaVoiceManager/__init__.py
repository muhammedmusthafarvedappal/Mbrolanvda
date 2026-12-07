# -*- coding: utf-8 -*-
"""MBROLA voice manager: choose a country, a language and a voice, then download or delete it."""
import os
import threading
import time
import urllib.request

import globalPluginHandler
import gui
import ui
import wx
from logHandler import log

from synthDrivers._mbrolavoices import catalog, paths

_UA = {"User-Agent": "NVDA-MBROLA-voice-manager"}
_URLS = [u.strip() for u in os.environ.get("MBROLA_VOICE_URL", "").split("|") if u.strip()] or [
    "https://github.com/numediart/MBROLA-voices/raw/master/data/{v}/{v}",
    "https://raw.githubusercontent.com/numediart/MBROLA-voices/master/data/{v}/{v}",
    "https://github.com/numediart/MBROLA-voices/raw/main/data/{v}/{v}",
    "https://raw.githubusercontent.com/numediart/MBROLA-voices/main/data/{v}/{v}",
]


# ----------------------------------------------------------------------- downloading
def download_voice(voice, report, cancel=lambda: False):
    """Download one voice into the persistent folder and make it visible to eSpeak."""
    voice = catalog.db(voice) if voice in catalog.VOICES else voice          # e.g. ml-tl1 -> tl1
    os.makedirs(paths.persist_dir(), exist_ok=True)
    dest = os.path.join(paths.persist_dir(), voice)
    part = dest + ".part"
    last = None
    url = ""
    for template in _URLS:
        url = template.format(v=voice)
        try:
            resp = urllib.request.urlopen(urllib.request.Request(url, headers=_UA), timeout=60)
            total = int(resp.headers.get("Content-Length") or 0)
            got = 0
            with open(part, "wb") as f:
                while True:
                    if cancel():
                        raise RuntimeError("cancelled")
                    chunk = resp.read(1 << 18)
                    if not chunk:
                        break
                    f.write(chunk)
                    got += len(chunk)
                    if total:
                        report(got / float(total))
            if total and got != total:
                raise RuntimeError("the download was cut short (%d of %d bytes)" % (got, total))
            with open(part, "rb") as f:
                head = f.read(6)
            if head != b"MBROLA":
                raise RuntimeError("the file is not an MBROLA voice")
            os.replace(part, dest)
            paths.link_voice(voice)
            report(1.0)
            return
        except Exception as e:
            last = e
            try:
                os.remove(part)
            except OSError:
                pass
    raise RuntimeError("could not download the voice %s (%s). Address tried: %s" % (voice, last, url))


# ----------------------------------------------------------------------- dialogs
class ProgressDialog(wx.Dialog):
    """Only a progress bar and one line of status; it closes itself when finished."""

    def __init__(self, parent, title):
        super().__init__(parent, title=title, style=wx.CAPTION)
        sizer = wx.BoxSizer(wx.VERTICAL)
        self.status = wx.StaticText(self, label="Starting...")
        self.gauge = wx.Gauge(self, range=100, size=(360, 22))
        sizer.Add(self.status, 0, wx.ALL, 10)
        sizer.Add(self.gauge, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM | wx.EXPAND, 10)
        self.SetSizerAndFit(sizer)
        self.CenterOnScreen()
        self.Bind(wx.EVT_CLOSE, lambda e: None)          # cannot be closed before it finishes
        self._lastSpoken = -10

    def update(self, fraction, text):
        pct = int(max(0.0, min(1.0, fraction)) * 100)
        self.gauge.SetValue(pct)
        self.status.SetLabel("%s: %d percent" % (text, pct))
        if pct - self._lastSpoken >= 10 or pct == 100:
            self._lastSpoken = pct
            ui.message("%s, %d percent" % (text, pct))


class VoiceManager(wx.Dialog):
    """Countries -> languages -> voices -> Download / Delete."""

    def __init__(self, parent):
        super().__init__(parent, title="MBROLA voices")
        self.view = [v for v in catalog.VOICES if not catalog.VOICES[v][4]]       # built in voices are not listed
        self.countries = self._countries()
        self.langs = []
        self.voiceIds = []
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(wx.StaticText(self, label="&Search (type part of a country, language or voice name):"),
                  0, wx.ALL, 8)
        self.search = wx.TextCtrl(self)
        sizer.Add(self.search, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        sizer.Add(wx.StaticText(self, label="&Countries:"), 0, wx.LEFT | wx.TOP, 8)
        self.countryList = wx.ListBox(self, choices=self.countries, style=wx.LB_SINGLE)
        sizer.Add(self.countryList, 1, wx.EXPAND | wx.ALL, 8)
        sizer.Add(wx.StaticText(self, label="&Languages in this country:"), 0, wx.LEFT, 8)
        self.langList = wx.ListBox(self, choices=[], style=wx.LB_SINGLE)
        sizer.Add(self.langList, 1, wx.EXPAND | wx.ALL, 8)
        sizer.Add(wx.StaticText(self, label="&Voices:"), 0, wx.LEFT, 8)
        self.voiceList = wx.ListBox(self, choices=[], style=wx.LB_SINGLE)
        sizer.Add(self.voiceList, 1, wx.EXPAND | wx.ALL, 8)
        row = wx.BoxSizer(wx.HORIZONTAL)
        self.download = wx.Button(self, label="&Download")
        self.delete = wx.Button(self, label="D&elete voice")
        self.close = wx.Button(self, wx.ID_CANCEL, label="&Close")
        for b in (self.download, self.delete, self.close):
            row.Add(b, 0, wx.ALL, 8)
        sizer.Add(row, 0, wx.ALIGN_RIGHT)
        self.SetSizerAndFit(sizer)
        self.SetMinSize((520, 560))
        self.CenterOnScreen()
        self.download.SetDefault()
        self.search.Bind(wx.EVT_TEXT, lambda e: self._onSearch())
        self.countryList.Bind(wx.EVT_LISTBOX, self._onCountry)
        self.langList.Bind(wx.EVT_LISTBOX, self._onLanguage)
        self.voiceList.Bind(wx.EVT_LISTBOX, self._onVoice)
        self.download.Bind(wx.EVT_BUTTON, self._onDownload)
        self.delete.Bind(wx.EVT_BUTTON, self._onDelete)
        self._onSearch()

    # -- search and the three lists
    def _countries(self):
        out = []
        for v in self.view:
            if catalog.VOICES[v][0] not in out:
                out.append(catalog.VOICES[v][0])
        return out

    def _languages(self, country):
        out = []
        for v in self.view:
            x = catalog.VOICES[v]
            if x[0] == country and x[1] not in out:
                out.append(x[1])
        return out

    def _voices(self, country, language):
        return [v for v in self.view if catalog.VOICES[v][0] == country and catalog.VOICES[v][1] == language]

    def _onSearch(self):
        q = self.search.GetValue().strip().lower()
        self.view = [v for v, x in catalog.VOICES.items()
                     if not x[4] and (not q or q in x[0].lower() or q in x[1].lower() or q in v.lower())]
        self.countries = self._countries()
        self.countryList.Set(self.countries)
        if self.countries:
            self.countryList.SetSelection(0)
        self._fillLanguages()

    def _fillLanguages(self):
        i = self.countryList.GetSelection()
        self.langs = self._languages(self.countries[i]) if i >= 0 else []
        self.langList.Set(self.langs)
        if self.langs:
            self.langList.SetSelection(0)
        self._fillVoices()

    def _fillVoices(self, keep=None):
        c, l = self.countryList.GetSelection(), self.langList.GetSelection()
        self.voiceIds = self._voices(self.countries[c], self.langs[l]) if c >= 0 and l >= 0 else []
        labels = ["%s (%s) - %s" % (v, catalog.VOICES[v][3], paths.status(v)) for v in self.voiceIds]
        self.voiceList.Set(labels)
        if self.voiceIds:
            self.voiceList.SetSelection(self.voiceIds.index(keep) if keep in self.voiceIds else 0)
        self._updateButtons()

    def _selected(self):
        i = self.voiceList.GetSelection()
        return self.voiceIds[i] if 0 <= i < len(self.voiceIds) else None

    def _updateButtons(self):
        v = self._selected()
        self.delete.Show(bool(v) and paths.status(v) == "downloaded")     # only for a downloaded voice
        self.Layout()

    def _onCountry(self, evt):
        self._fillLanguages()
        evt.Skip()

    def _onLanguage(self, evt):
        self._fillVoices()
        evt.Skip()

    def _onVoice(self, evt):
        self._updateButtons()
        evt.Skip()

    # -- actions
    def _onDownload(self, evt):
        v = self._selected()
        if not v:
            return
        if paths.status(v) != "not downloaded":
            gui.messageBox("This voice is already available.", "MBROLA voices", wx.OK | wx.ICON_INFORMATION)
            return
        self._run_download(v)
        self._fillVoices(keep=v)
        self.voiceList.SetFocus()

    def _run_download(self, voice):
        progress = ProgressDialog(self, "Downloading voice")
        result = []
        label = "Downloading %s" % voice

        def report(fraction):
            wx.CallAfter(progress.update, fraction, label)

        def worker():
            try:
                download_voice(voice, report)
                result.append(None)
            except Exception as e:
                log.error("MBROLA voice manager: download failed", exc_info=True)
                result.append(e)
            finally:
                wx.CallAfter(progress.EndModal, wx.ID_OK)

        threading.Thread(target=worker, daemon=True, name="mbrola-download").start()
        progress.ShowModal()
        progress.Destroy()
        if result and result[0] is None:
            gui.messageBox("The voice %s is ready. Choose it in the NVDA speech settings." % voice,
                           "MBROLA voices", wx.OK | wx.ICON_INFORMATION)
        else:
            gui.messageBox("The download failed: %s" % (result[0] if result else "unknown error"),
                           "MBROLA voices", wx.OK | wx.ICON_ERROR)

    def _onDelete(self, evt):
        v = self._selected()
        if not v or paths.status(v) != "downloaded":
            return
        c, lang, _, gender, _b = catalog.VOICES[v]
        if gui.messageBox("Do you want to delete the voice %s (%s, %s)?" % (v, lang, gender),
                          "Delete voice", wx.YES_NO | wx.ICON_QUESTION) != wx.YES:
            return
        paths.remove_voice(v)
        ui.message("Voice %s deleted" % v)
        self._fillVoices(keep=v)
        self.voiceList.SetFocus()


class GlobalPlugin(globalPluginHandler.GlobalPlugin):
    def __init__(self):
        super().__init__()
        self._open = False
        tools = gui.mainFrame.sysTrayIcon.toolsMenu
        self._item = tools.Append(wx.ID_ANY, "MBROLA voices...")
        gui.mainFrame.sysTrayIcon.Bind(wx.EVT_MENU, self._onMenu, self._item)

    def terminate(self):
        try:
            gui.mainFrame.sysTrayIcon.toolsMenu.Remove(self._item)
        except Exception:
            pass
        super().terminate()

    def _onMenu(self, evt):
        if self._open:
            return
        self._open = True
        try:
            try:
                gui.mainFrame.prePopup()
            except Exception:
                pass
            dlg = VoiceManager(gui.mainFrame)
            dlg.ShowModal()
            dlg.Destroy()
            try:
                gui.mainFrame.postPopup()
            except Exception:
                pass
        finally:
            self._open = False
