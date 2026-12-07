# -*- coding: utf-8 -*-
"""NVDA synthesizer "MBROLA" (English built in; other voices are downloaded).

eSpeak NG is used only to turn text into phonemes with durations and pitch;
the sound itself is produced by MBROLA diphone voices.  Everything needed is
bundled in synthDrivers/_mbrolavoices/bin.
"""
import array
import heapq
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import wave
from collections import OrderedDict

import config
import nvwave
from logHandler import log
from speech.commands import (
    BreakCommand, CharacterModeCommand, IndexCommand, LangChangeCommand,
)
from synthDriverHandler import (
    SynthDriver, VoiceInfo, synthDoneSpeaking, synthIndexReached,
)
from autoSettingsUtils.driverSetting import DriverSetting, NumericDriverSetting
try:
    from autoSettingsUtils.utils import StringParameterInfo
except Exception:  # pragma: no cover
    StringParameterInfo = None

from ._mbrolavoices import catalog, diphones, effects, paths

_HERE = os.path.dirname(os.path.abspath(__file__))
_BIN = os.path.join(_HERE, "_mbrolavoices", "bin")
_ESPEAK = os.path.join(_BIN, "espeak-ng.exe")
_MBROLA = os.path.join(_BIN, "mbrola.exe")
_DATA = os.path.join(_BIN, "espeak-ng-data")
_NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# NVDA language code -> (display name, voices in order), from the catalogue
_LANGS = catalog.lang_groups()
_VOICE_LANG = {v: l for l, (_, vs) in _LANGS.items() for v in vs}
_ALL_VOICES = [v for _, (_, vs) in _LANGS.items() for v in vs]


def _voiceInfoFile(voice):
    """Returns (phtrans file name, gender) read from eSpeak's voice definition."""
    phtrans, gender = voice + "_phtrans", ""
    try:
        with open(os.path.join(_DATA, "voices", "mb", "mb-" + voice), "r",
                  encoding="latin1") as f:
            for line in f:
                t = line.split()
                if len(t) >= 3 and t[0] == "mbrola":
                    phtrans = t[2]
                elif len(t) >= 2 and t[0] == "gender":
                    gender = t[1]
    except Exception:
        pass
    return phtrans, gender


def _langSetting():
    try:
        return DriverSetting("lang", "&Languages", availableInSettingsRing=True,
                             defaultVal="en_US", displayName="Languages")
    except TypeError:
        return DriverSetting("lang", "&Languages", True, "en_US")


def _voiceSetting():
    st = SynthDriver.VoiceSetting()
    try:
        st.displayNameWithAccelerator = "V&oices"
        st.displayName = "Voices"
    except Exception:
        pass
    return st


def _numeric(id_, label, default, ring=True):
    try:
        return NumericDriverSetting(id_, label, availableInSettingsRing=ring,
                                    defaultVal=default, minVal=0, maxVal=100,
                                    minStep=1, normalStep=5, largeStep=10)
    except TypeError:
        return NumericDriverSetting(id_, label, ring, default)


def _info(cls, id_, name, lang=None):
    if cls is VoiceInfo:
        return VoiceInfo(id_, name, lang)
    return StringParameterInfo(id_, name)


# loudness levelling between the voice databases (measured)
_GAIN = {"us1": 1.0, "us2": 1.0, "us3": 1.7, "en1": 1.65, "ar1": 2.2, "ar2": 0.85,
         "af1": 0.8, "ic1": 2.9, "tl1": 1.9, "br1": 0.45, "br2": 1.1, "br3": 1.3,
         "br4": 0.7, "es1": 1.95, "es2": 0.9, "es3": 1.5, "es4": 0.67, "mx1": 1.3,
         "mx2": 1.5, "vz1": 1.9}
_RUNTIME = ("vcruntime140.dll", "vcruntime140_1.dll", "msvcp140.dll")
_SPLIT = re.compile(r"(?<=[.!?;:\n])\s+")


def _nvdaDirs():
    out = []
    try:
        import globalVars
        v = getattr(globalVars, "appDir", None)
        if v:
            out.append(v)
        ap = getattr(getattr(globalVars, "appArgs", None), "appPath", None)
        if ap:
            out.append(ap)
    except Exception:
        pass
    out.append(getattr(sys, "prefix", "") or "")
    out.append(os.path.dirname(sys.executable or ""))
    out.append(os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32"))
    seen, res = set(), []
    for d in out:
        if d and d.lower() not in seen and os.path.isdir(d):
            seen.add(d.lower())
            res.append(d)
    return res


def _prepareRuntime():
    """Copy the Visual C++ runtime DLLs next to espeak-ng.exe when missing."""
    dirs = _nvdaDirs()
    for name in _RUNTIME:
        target = os.path.join(_BIN, name)
        if os.path.isfile(target):
            continue
        for d in dirs:
            src = os.path.join(d, name)
            if os.path.isfile(src):
                try:
                    shutil.copy2(src, target)
                except Exception:
                    pass
                break


def _env():
    env = os.environ.copy()
    env["PATH"] = os.pathsep.join([_BIN] + _nvdaDirs() + [env.get("PATH", "")])
    return env


def _popen(*args, **kw):
    for attempt in range(4):
        try:
            return subprocess.Popen(*args, **kw)
        except PermissionError:
            if attempt == 3:
                raise
            time.sleep(0.25)


class _Notifier(object):
    """Calls NVDA's index / done notifications on time, using our own clock.

    The sound card callbacks are not reliable for this, and NVDA waits for these notifications
    before it sends the next part of a long announcement."""

    def __init__(self):
        self._heap = []
        self._seq = 0
        self._cond = threading.Condition()
        self._alive = True
        threading.Thread(target=self._run, daemon=True, name="mbrola-notify").start()

    def schedule(self, due, fn):
        with self._cond:
            self._seq += 1
            heapq.heappush(self._heap, (due, self._seq, fn))
            self._cond.notify()

    def clear(self):
        with self._cond:
            del self._heap[:]

    def stop(self):
        with self._cond:
            self._alive = False
            self._cond.notify()

    def _run(self):
        while True:
            with self._cond:
                while self._alive and not self._heap:
                    self._cond.wait()
                if not self._alive:
                    return
                due, _, fn = self._heap[0]
                delay = due - time.time()
                if delay > 0:
                    self._cond.wait(delay)
                    continue
                heapq.heappop(self._heap)
            try:
                fn()
            except Exception:
                log.error("mbrola: notification failed", exc_info=True)


class SynthDriver(SynthDriver):
    name = "mbrola"
    description = "MBROLA"
    supportedSettings = (
        _langSetting(),
        _voiceSetting(),
        SynthDriver.RateSetting(),
        SynthDriver.PitchSetting(),
        SynthDriver.InflectionSetting(),
        SynthDriver.VolumeSetting(),
        _numeric("boost", "Volume &boost", 0),
        _numeric("bass", "Bas&s", 50),
        _numeric("size", "Voice si&ze", 50),
        _numeric("singing", "&Singing melody", 0),
        _numeric("vibrato", "Vibrat&o", 0),
        _numeric("comedy", "&Comedy intonation", 0),
        _numeric("breath", "Bre&athiness", 0),
        _numeric("echo", "&Echo", 0),
    )
    supportedCommands = {IndexCommand, CharacterModeCommand, LangChangeCommand,
                         BreakCommand}
    supportedNotifications = {synthIndexReached, synthDoneSpeaking}

    @classmethod
    def check(cls):
        return os.path.isfile(_ESPEAK) and os.path.isfile(_MBROLA)

    def __init__(self):
        super().__init__()
        self._phtrans, self._gender = {}, {}
        self._ready = []
        self._scan()
        if not self._ready:
            raise RuntimeError("No MBROLA voices found in " + _DATA)
        _prepareRuntime()
        self._env = _env()
        self._voice = self._ready[0]
        self._lang = _VOICE_LANG[self._voice]
        self._rate = 40
        self._pitch = 50
        self._volume = 100
        self._inflection = 50
        self._boost = 0
        self._bass = 50
        self._size = 50
        self._singing = 0
        self._vibrato = 0
        self._comedy = 0
        self._breath = 0
        self._echo = 0
        self._guiIds = []
        self._playEnd = 0.0                   # when the audio fed so far will have been played
        self._synthTime = 0.3                 # typical time to make one announcement
        self._autoGain = {}
        self._notifier = _Notifier()
        self._gen = 0
        self._procs = []
        self._plock = threading.Lock()        # protects self._procs only
        self._playerLock = threading.RLock()
        self._player = None
        self._playerRate = None
        self._mode = None                     # "pipe" or "direct"
        self._errCount = 0
        self._lastBeep = 0.0
        self._q = queue.Queue()
        self._alive = True
        self._thread = threading.Thread(target=self._worker, daemon=True,
                                        name="mbrola")
        self._thread.start()

    # ------------------------------------------------------------ settings
    def _scan(self):
        """Find the voices that are available now (built in or downloaded)."""
        paths.sync_voices()
        ready = []
        for v in _ALL_VOICES:
            ph, g = _voiceInfoFile(v)
            if os.path.isfile(os.path.join(_DATA, "mbrola", catalog.db(v))) and \
                    os.path.isfile(os.path.join(_DATA, "mbrola_ph", ph)):
                ready.append(v)
                self._phtrans[v], self._gender[v] = ph, g
        self._ready = ready

    def _langVoices(self, lang):
        return [v for v in _LANGS[lang][1] if v in self._ready]

    def _voiceName(self, v):
        g = self._gender.get(v, "")
        return "%s (%s)" % (v, g) if g else v

    def _get_availableLangs(self):
        self._scan()                                  # picks up voices downloaded in the meantime
        return OrderedDict(
            (l, _info(StringParameterInfo or VoiceInfo, l, _LANGS[l][0], l))
            for l in _LANGS if self._langVoices(l))

    def _get_lang(self):
        return self._lang

    def _set_lang(self, l):
        if l in _LANGS and l != self._lang and self._langVoices(l):
            self._lang = l
            self._voice = self._langVoices(l)[0]      # first voice of the language
            try:
                import wx
                wx.CallAfter(self._refreshVoiceChoice)
            except Exception:
                pass

    def _refreshVoiceChoice(self):
        """Make NVDA's 'Voices' list show only the voices of the chosen language."""
        try:
            import wx
            choice = None
            stack = list(wx.GetTopLevelWindows())
            while stack and choice is None:
                w = stack.pop()
                c = getattr(w, "voiceList", None)
                if isinstance(c, wx.Choice):
                    choice = c
                    break
                stack.extend(w.GetChildren())
            if choice is None:
                return
            voices = self._get_availableVoices()
            ids = list(voices)
            self._guiIds = ids
            choice.Set([voices[i].displayName for i in ids])
            if self._voice in ids:
                choice.SetSelection(ids.index(self._voice))
            choice.Unbind(wx.EVT_CHOICE)

            def onChoice(evt):
                sel = choice.GetSelection()
                if 0 <= sel < len(self._guiIds):
                    self._set_voice(self._guiIds[sel])

            choice.Bind(wx.EVT_CHOICE, onChoice)
        except Exception:
            log.error("mbrola: could not refresh the voice list", exc_info=True)

    def _get_availableVoices(self):
        return OrderedDict(
            (v, VoiceInfo(v, self._voiceName(v), _VOICE_LANG[v]))
            for v in self._langVoices(self._lang))

    def _get_voice(self):
        return self._voice

    def _set_voice(self, v):
        if v in self._ready:
            self._voice = v
            self._lang = _VOICE_LANG[v]

    def _get_language(self):
        return _VOICE_LANG[self._voice]

    def _get_rate(self):
        return self._rate

    def _set_rate(self, v):
        self._rate = int(v)

    def _get_pitch(self):
        return self._pitch

    def _set_pitch(self, v):
        self._pitch = int(v)

    def _get_inflection(self):
        return self._inflection

    def _set_inflection(self, v):
        self._inflection = int(v)

    def _get_volume(self):
        return self._volume

    def _set_volume(self, v):
        self._volume = int(v)

    def _get_bass(self):
        return self._bass

    def _set_bass(self, v):
        self._bass = int(v)

    def _get_boost(self):
        return self._boost

    def _set_boost(self, v):
        self._boost = int(v)

    def _get_size(self):
        return self._size

    def _set_size(self, v):
        self._size = int(v)

    def _get_singing(self):
        return self._singing

    def _set_singing(self, v):
        self._singing = int(v)

    def _get_vibrato(self):
        return self._vibrato

    def _set_vibrato(self, v):
        self._vibrato = int(v)

    def _get_comedy(self):
        return self._comedy

    def _set_comedy(self, v):
        self._comedy = int(v)

    def _get_breath(self):
        return self._breath

    def _set_breath(self, v):
        self._breath = int(v)

    def _get_echo(self):
        return self._echo

    def _set_echo(self, v):
        self._echo = int(v)

    # ---------------------------------------------------------- speaking
    def _voiceForLang(self, lang, current):
        """Voice for an NVDA language code; keeps the current voice if it fits."""
        if not lang:
            return current
        lang = lang.replace("-", "_")
        base = lang.split("_")[0]
        group = lang if lang in _LANGS else None
        if group is None:
            cur = _VOICE_LANG[current]
            if cur.split("_")[0] == base:
                return current
            group = next((l for l in _LANGS if l.split("_")[0] == base
                          and self._langVoices(l)), None)
            if group is None and base in ("fil", "tl", "tel"):
                group = "te" if base == "tel" else None
        if group is None or not self._langVoices(group):
            return current
        if _VOICE_LANG[current] == group:
            return current
        return self._langVoices(group)[0]

    def _params(self):
        return {"rate": self._rate, "pitch": self._pitch, "infl": self._inflection,
                "vol": self._volume, "boost": self._boost, "bass": self._bass, "size": self._size,
                "sing": self._singing, "vib": self._vibrato, "comedy": self._comedy,
                "breath": self._breath, "echo": self._echo}

    def speak(self, speechSequence):
        gen = self._gen
        voice = self._voice
        P = self._params()
        buf = []

        def flush():
            text = "".join(buf).strip()
            del buf[:]
            if text:
                self._q.put((gen, "text", text, voice, P))

        for item in speechSequence:
            if isinstance(item, str):
                buf.append(item)
            elif isinstance(item, IndexCommand):
                flush()
                self._q.put((gen, "index", item.index, voice, P))
            elif isinstance(item, BreakCommand):
                flush()
                self._q.put((gen, "break", item.time, voice, P))
            elif isinstance(item, LangChangeCommand):
                flush()
                voice = self._voiceForLang(item.lang, self._voice)
        flush()
        self._q.put((gen, "done", None, voice, P))

    def cancel(self):
        self._gen += 1
        self._notifier.clear()
        self._playEnd = 0.0
        try:
            while True:
                self._q.get_nowait()
        except queue.Empty:
            pass
        with self._plock:
            procs = list(self._procs)
        for p in procs:
            try:
                p.kill()
            except Exception:
                pass
        with self._playerLock:
            if self._player:
                try:
                    self._player.stop()
                except Exception:
                    pass

    def pause(self, switch):
        with self._playerLock:
            if self._player:
                try:
                    self._player.pause(switch)
                except Exception:
                    pass

    def terminate(self):
        self._alive = False
        self.cancel()
        self._q.put(None)
        self._notifier.stop()
        self._thread.join(3)
        with self._playerLock:
            if self._player:
                try:
                    self._player.close()
                except Exception:
                    pass
                self._player = None

    # ------------------------------------------------------------ worker
    def _ensurePlayer(self, rate):
        with self._playerLock:
            if self._player and self._playerRate == rate:
                return self._player
            if self._player:
                try:
                    self._player.close()
                except Exception:
                    pass
            try:
                dev = config.conf["audio"]["outputDevice"]
            except Exception:
                dev = config.conf["speech"]["outputDevice"]
            self._player = nvwave.WavePlayer(channels=1, samplesPerSec=rate,
                                             bitsPerSample=16, outputDevice=dev,
                                             wantDucking=False)
            self._playerRate = rate
            return self._player

    def _feed(self, rate, data):
        self._ensurePlayer(rate).feed(data)
        self._playEnd = max(self._playEnd, time.time()) + len(data) / float(2 * rate)

    @staticmethod
    def _silence(ms, rate):
        return b"\0\0" * int(rate * ms / 1000.0)

    def _worker(self):
        rate_hz = 16000
        while self._alive:
            item = self._q.get()
            if item is None:
                break
            gen, kind, arg, voice, P = item
            if gen != self._gen:
                continue
            try:
                if kind == "text":
                    t0 = time.time()
                    for part in self._chunks(arg):
                        if gen != self._gen:
                            break
                        res = self._synthesize(part, voice, P, gen)
                        if gen != self._gen or res is None:
                            continue
                        rate_hz, pcm = res
                        self._feed(rate_hz, pcm)
                    if gen == self._gen:
                        self._synthTime = 0.5 * self._synthTime + 0.5 * (time.time() - t0)
                elif kind == "index":
                    lead = min(2.5, max(0.15, self._synthTime))
                    self._notifier.schedule(
                        max(time.time(), self._playEnd - lead),
                        lambda i=arg: synthIndexReached.notify(synth=self, index=i))
                elif kind == "break":
                    self._feed(rate_hz, self._silence(arg, rate_hz))
                elif kind == "done":
                    self._notifier.schedule(
                        max(time.time(), self._playEnd) + 0.02,
                        lambda: synthDoneSpeaking.notify(synth=self))
            except Exception:
                log.error("mbrola worker error", exc_info=True)

    @staticmethod
    def _chunks(text):
        """Split long text into sentence sized pieces (<= ~200 characters)."""
        out, cur = [], ""
        for s in _SPLIT.split(text):
            if cur and len(cur) + len(s) > 200:
                out.append(cur)
                cur = s
            else:
                cur = (cur + " " + s).strip() if cur else s
        if cur:
            out.append(cur)
        return out or [text]

    # ------------------------------------------------------------ synthesis
    def _exec(self, cmd, data, gen):
        """Run one process, feeding `data`; returns (returncode, stdout, stderr)."""
        p = _popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                   stderr=subprocess.PIPE, cwd=_BIN, env=self._env,
                   creationflags=_NOWIN)
        with self._plock:
            self._procs.append(p)
        try:
            if gen != self._gen:
                p.kill()
            try:
                out, err = p.communicate(data, timeout=40)
            except subprocess.TimeoutExpired:
                p.kill()
                out, err = p.communicate()
            return p.returncode, out, err
        finally:
            with self._plock:
                if p in self._procs:
                    self._procs.remove(p)

    def _readWav(self, path):
        if os.path.isfile(path) and os.path.getsize(path) > 44:
            with wave.open(path, "rb") as w:
                if w.getsampwidth() == 2 and w.getnchannels() == 1:
                    return w.getframerate(), w.readframes(w.getnframes())
        return None

    def _synthesize(self, text, voice, P, gen):
        """Like _synthesizeNew, but a sentence that was made before comes straight from memory
        (menus, typed letters and repeated words need no programs to be started)."""
        cache = self.__dict__.setdefault("_pcmCache", {})
        key = (text, voice, tuple(sorted((k, v) for k, v in P.items() if not isinstance(v, (list, dict)))))
        hit = cache.get(key)
        if hit is not None:
            return hit
        res = self._synthesizeNew(text, voice, P, gen)
        if res and gen == self._gen:
            if len(cache) >= 120:
                cache.pop(next(iter(cache)))
            cache[key] = res
        return res

    def _synthesizeNew(self, text, voice, P, gen):
        # eSpeak drops the last character of stdin text unless it is
        # followed by a newline, so always terminate the text with one.
        data = (text + "\n").encode("utf-8")
        wpm = str(int(80 + P["rate"] * 3.7))
        base = [_ESPEAK, "--path=" + _BIN, "-v", "mb-" + voice, "-b", "1",
                "-s", wpm, "-p", "50", "--stdin"]
        voicefile = os.path.join(_DATA, "mbrola", catalog.db(voice))
        tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
        tmp.close()
        problems = []
        try:
            for mode in ([self._mode] if self._mode else ["pipe", "direct"]):
                if gen != self._gen:
                    return None
                try:
                    if mode == "pipe":
                        code, pho, err = self._exec(base + ["-q", "--pho"], data, gen)
                        if gen != self._gen:
                            return None
                        if code != 0:
                            problems.append("espeak-ng exit %s %s" % (code, err[:200]))
                            continue
                        pho = pho.decode("latin1", "replace")
                        if not pho.strip():
                            return None                  # nothing to say
                        pho = diphones.repair(pho, diphones.load_index(voicefile), catalog.db(voice))
                        pho = effects.transform_pho(
                            pho, pitch=P["pitch"], inflection=P["infl"],
                            singing=P["sing"], vibrato=P["vib"], comedy=P["comedy"])
                        pho = pho.encode("latin1", "replace")
                        try:
                            os.remove(tmp.name)
                        except OSError:
                            pass
                        cmd = [_MBROLA, "-e"]
                        if P["size"] != 50:                  # voice size = vocal tract length
                            base_rate = diphones.voice_rate(voicefile)
                            cmd += ["-l", str(int(base_rate * 2.0 ** ((50 - P["size"]) / 100.0)))]
                        code, _, err = self._exec(cmd + [voicefile, "-", tmp.name], pho, gen)
                        if gen != self._gen:
                            return None
                        if code != 0:
                            problems.append("mbrola exit %s %s" % (code, err[:200]))
                            continue
                    else:
                        try:
                            os.remove(tmp.name)
                        except OSError:
                            pass
                        code, _, err = self._exec(base + ["-w", tmp.name], data, gen)
                        if gen != self._gen:
                            return None
                        if code != 0:
                            problems.append("direct exit %s %s" % (code, err[:200]))
                            continue
                    res = self._readWav(tmp.name)
                    if res:
                        self._mode = mode
                        self._errCount = 0
                        rate_hz, pcm = res
                        gain = P["vol"] / 100.0 * self._voiceGain(voice, pcm)
                        if P["boost"] or P["breath"] or P["echo"] or P["bass"] != 50 \
                                or abs(gain - 1.0) > 0.02:
                            pcm = effects.postprocess(pcm, rate_hz, gain, P["boost"],
                                                      P["breath"], P["echo"], P["bass"])
                        return rate_hz, pcm
                    problems.append("%s mode: no audio" % mode)
                except Exception as e:
                    problems.append("%s mode: %r" % (mode, e))
            self._noteFailure("; ".join(problems))
            return None
        finally:
            try:
                os.remove(tmp.name)
            except OSError:
                pass

    def _voiceGain(self, voice, pcm):
        """Loudness levelling: measured values for the first voices, learned for the others."""
        if catalog.db(voice) in _GAIN:
            return _GAIN[catalog.db(voice)]
        g = self._autoGain.get(voice)
        if g is None:
            samples = array.array("h")
            samples.frombytes(pcm[:len(pcm) // 2 * 2])
            loud = [abs(x) for x in samples[::7] if abs(x) > 300]
            if len(loud) < 50:
                return 1.0
            rms = (sum(x * x for x in loud) / float(len(loud))) ** 0.5
            g = self._autoGain[voice] = min(3.0, max(0.4, 3000.0 / rms))
        return g

    def _noteFailure(self, text):
        """Log quietly (no dialogs); beep at most once every 20 seconds."""
        self._errCount += 1
        if self._errCount <= 5:
            log.error("mbrola: no audio produced: " + text)
            try:
                with open(os.path.join(tempfile.gettempdir(), "mbrola-debug.log"),
                          "a", encoding="utf-8") as f:
                    f.write(text + "\n")
            except Exception:
                pass
        now = time.time()
        if now - self._lastBeep > 20:
            self._lastBeep = now
            try:
                import tones
                tones.beep(220, 120)
            except Exception:
                pass
