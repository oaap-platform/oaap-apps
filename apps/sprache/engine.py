"""Aus einer kurzen Aufnahme Text machen. Nur im Speicher: Hier wird nichts gespeichert und kein Text protokolliert."""
import io
import threading
import time

RATE = 16000
SLOW = 10                   # so viele Sekunden darf das Lesen einer Aufnahme dauern


class Bad(Exception):
    """Mit dieser Aufnahme geht es nicht; der Satz ist für Menschen."""


class Busy(Exception):
    pass


def kind(data):
    """Das Format an den ersten Bytes. Nur diese vier: Sich selbst überlassen, nimmt FFmpeg auch Dateien, die bloß auf anderes
    verweisen, und öffnet dann Netzverbindungen oder Dateien dieses Containers (0.1.1)."""
    if data[:4] == b"\x1aE\xdf\xa3":
        return "matroska"
    if data[:4] == b"OggS":
        return "ogg"
    if data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        return "wav"
    if data[4:8] == b"ftyp":
        return "mov"
    raise Bad("Dieses Format ist keine Aufnahme eines Browsers.")


def decode(data, longest):
    """Aufnahme eines Browsers (WebM, Ogg, MP4, WAV) → Töne mit 16 kHz. Bricht ab, sobald sie zu lang ist: Eine kleine
    Datei kann stundenlang sein."""
    import av
    import numpy as np
    parts, n, form, end = [], 0, kind(data), time.monotonic() + SLOW
    try:
        with av.open(io.BytesIO(data), mode="r", format=form, metadata_errors="ignore") as box:
            if not box.streams.audio:
                raise Bad("In der Aufnahme ist kein Ton.")
            tone = av.AudioResampler(format="s16", layout="mono", rate=RATE)
            for frame in box.decode(audio=0):
                for x in tone.resample(frame):
                    a = x.to_ndarray().reshape(-1)
                    n += len(a)
                    parts.append(a)
                if n > longest * RATE:
                    raise Bad(f"Die Aufnahme ist länger als {longest} Sekunden.")
                if time.monotonic() > end:
                    raise Bad("Die Aufnahme lässt sich nicht schnell genug lesen.")
    except Bad:
        raise
    except Exception as e:  # noqa: BLE001 -- fremde Daten: Jeder Fehler hier heißt, sie sind nicht lesbar
        raise Bad(f"Die Aufnahme ist nicht lesbar ({type(e).__name__}).") from None
    if not n:
        raise Bad("In der Aufnahme ist kein Ton.")
    return np.concatenate(parts).astype("float32") / 32768


class Engine:
    """Ein Modell, eine Aufnahme zur Zeit; die übrigen warten höchstens `wait` Sekunden."""

    def __init__(self, folder, threads=4, wait=12, most=8):
        self.folder, self.threads, self.wait, self.most = folder, threads, wait, most
        self.turn, self.lock, self.waiting, self.model = threading.Lock(), threading.Lock(), 0, None

    def load(self):
        from faster_whisper import WhisperModel
        self.model = WhisperModel(self.folder, device="cpu", compute_type="int8", cpu_threads=self.threads, local_files_only=True)

    def ready(self):
        return self.model is not None

    def hear(self, data, language, longest):
        """→ (Text, Sekunden Ton, Sekunden Arbeit)"""
        if not self.ready():
            raise Busy("Die Spracherkennung startet noch.")
        with self.lock:
            if self.waiting >= self.most:
                raise Busy("Gerade sprechen zu viele. Bitte gleich noch einmal.")
            self.waiting += 1
        try:
            sound = decode(data, longest)
            if not self.turn.acquire(timeout=self.wait):
                raise Busy("Gerade sprechen zu viele. Bitte gleich noch einmal.")
            try:
                began = time.monotonic()
                # vad_filter: ohne Sprache kein Text. Ohne ihn erfindet das Modell zu Rauschen etwas (gemessen).
                found, _ = self.model.transcribe(sound, language=language, beam_size=3, vad_filter=True, condition_on_previous_text=False)
                text = " ".join(" ".join(x.text.split()) for x in found).strip()
                return text, len(sound) / RATE, time.monotonic() - began
            finally:
                self.turn.release()
        finally:
            with self.lock:
                self.waiting -= 1
