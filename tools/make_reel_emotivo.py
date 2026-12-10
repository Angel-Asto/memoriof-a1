"""Reel emotivo de InMemoryOf (9:16) con voz solemne y música original suave.

Uso:   python tools/make_reel_emotivo.py [--voz es-MX-JorgeNeural] [--velocidad -8%] [--tono -5Hz]
Salida: docs/video/inmemoryof-reel-emotivo.mp4

Narrativa (arco emocional en tres actos, pensado para retener y conectar sin presionar):
  1. Identificación y nostalgia: fotos antiguas en blanco y negro, frase que el espectador
     reconoce como propia ("se van, pero nunca del todo").
  2. Giro y esperanza: la foto recupera el color cuando "el recuerdo sigue vivo";
     se muestra la solución en tres pasos simples (baja carga cognitiva).
  3. Legado y pertenencia: nietos, raíces, historia que no se pierde. Cierre con la frase
     de marca y una invitación amable a guardar/compartir (sin urgencia ni miedo).

La música (piano y colchón de cuerdas en La menor) se compone aquí mismo con numpy:
es original y libre de derechos.
"""
from __future__ import annotations

import argparse
import asyncio
import math
import random
import re
import shutil
import subprocess
import sys
import tempfile
import wave
from dataclasses import dataclass, field
from pathlib import Path

import edge_tts
import imageio_ffmpeg
import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from make_video import BASE, start_server  # noqa: E402

IMG = ROOT / "app" / "static" / "img"
DEMO = IMG / "demo"
OUT = ROOT / "docs" / "video" / "inmemoryof-reel-emotivo.mp4"
W, H, FPS = 1080, 1920, 30
SR = 44100
GOLD = (236, 204, 140)
WHITE = (255, 255, 255)
FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()


@dataclass
class Seg:
    key: str
    text: str
    visual: str          # photo:<archivo> | phone:<pantalla> | end
    pause: float = 0.8   # silencio después de la frase (solemnidad)
    badge: str = ""
    color: str = "color"  # gris | revivir | color (solo fotos)
    start: float = 0.0
    end: float = 0.0
    words: list = field(default_factory=list)
    audio: np.ndarray | None = None


SCRIPT = [
    Seg("hook", "Hay personas que se van… pero nunca se van del todo.", "photo:ines5.jpeg", 0.8, color="gris"),
    Seg("dolor", "Con los años, sus historias quedan en una caja de fotos… y empiezan a borrarse.",
        "photo:ines4.jpg", 0.8, color="gris"),
    Seg("giro", "Por eso creamos un lugar donde su recuerdo pueda seguir vivo.", "photo:ines3.jpg", 0.6,
        color="revivir"),
    Seg("historia", "Escribes su historia, con sus fechas y las palabras que la definían.", "phone:historia", 0.35,
        "1 · SU HISTORIA"),
    Seg("fotos", "Guardas las fotos que más quieres.", "phone:fotos", 0.35, "2 · SUS FOTOS"),
    Seg("qr", "Y recibes un código QR, grabado en una placa para su lápida.", "phone:qr", 0.45, "3 · SU PLACA"),
    Seg("escanea", "Quien lo escanee podrá conocer quién fue, encender una vela… y dejarle unas palabras.",
        "phone:vela", 0.8),
    Seg("legado", "Para que tus nietos sepan de dónde vienen. Para que su historia nunca se pierda.",
        "photo:ines1.jpg", 0.9),
    Seg("cierre", "In Memory Of. Porque recordar es una forma de volver a encontrarnos.", "end", 0.7),
    Seg("cta", "Guarda este video. Quizás alguien cercano lo necesite hoy.", "end", 0.4),
]

TOKEN = re.compile(r"[\wáéíóúüñÁÉÍÓÚÜÑ]+[^\s\w]*", re.UNICODE)
INTRO = 1.2   # la música entra antes que la voz
OUTRO = 2.6   # la música sigue después de la última palabra


# ================================================================ voz
async def _tts(text, voice, rate, pitch, path):
    comm = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch, boundary="WordBoundary")
    marks = []
    with open(path, "wb") as f:
        async for ch in comm.stream():
            if ch["type"] == "audio":
                f.write(ch["data"])
            elif ch["type"] == "WordBoundary":
                st = ch["offset"] / 1e7
                marks.append((st, st + ch["duration"] / 1e7))
    return marks


def decode(path: Path) -> np.ndarray:
    raw = subprocess.run([FFMPEG, "-v", "error", "-i", str(path), "-f", "s16le", "-ac", "1", "-ar", str(SR), "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768


def build_voice(voice, rate, pitch, tmp: Path) -> tuple[np.ndarray, float]:
    t = INTRO
    for i, s in enumerate(SCRIPT):
        mp3 = tmp / f"v{i}.mp3"
        for attempt in range(4):  # reintentos ante cortes de red
            try:
                marks = asyncio.run(_tts(s.text, voice, rate, pitch, mp3))
                break
            except Exception as exc:  # noqa: BLE001 — errores de red variados de aiohttp
                if attempt == 3:
                    raise
                print(f"Voz: reintentando ({exc.__class__.__name__})")
                __import__("time").sleep(3 * (attempt + 1))
        s.audio = decode(mp3)
        toks = TOKEN.findall(s.text)
        if len(toks) != len(marks):
            print(f"Aviso [{s.key}]: {len(toks)} palabras vs {len(marks)} marcas")
        s.start = t
        s.words = [(t + a, t + b, w) for (a, b), w in zip(marks, toks)]
        t += len(s.audio) / SR + s.pause
    total = t + OUTRO
    for i, s in enumerate(SCRIPT):
        s.start = 0.0 if i == 0 else s.start - 0.25
    for i, s in enumerate(SCRIPT):
        s.end = SCRIPT[i + 1].start if i + 1 < len(SCRIPT) else total
    # pista de voz completa
    track = np.zeros(int(total * SR) + SR, dtype=np.float32)
    t = INTRO
    for s in SCRIPT:
        i0 = int(t * SR)
        track[i0:i0 + len(s.audio)] += s.audio
        t += len(s.audio) / SR + s.pause
    rms = np.sqrt(np.mean(track[track != 0] ** 2)) if np.any(track) else 1
    track *= 10 ** (-17 / 20) / max(rms, 1e-6)  # voz a ~ -17 dBFS RMS
    return track[: int(total * SR)], total


# ================================================================ música original
NOTE = {"A": 9, "B": 11, "C": 0, "D": 2, "E": 4, "F": 5, "G": 7}


def freq(name: str) -> float:
    n, octave = name[:-1], int(name[-1])
    semis = NOTE[n[0]] + (1 if "#" in n else 0) + 12 * (octave + 1)
    return 440 * 2 ** ((semis - 69) / 12)


def piano(f: float, dur: float, vel: float) -> np.ndarray:
    t = np.arange(int(dur * SR)) / SR
    tone = np.zeros_like(t)
    for k, a in enumerate([1.0, 0.45, 0.22, 0.12, 0.06, 0.03], start=1):
        tone += a * np.sin(2 * np.pi * f * k * t * (1 + 0.0004 * k)) * np.exp(-t * (0.9 + 0.55 * k))
    attack = np.minimum(1, t / 0.006)
    return vel * tone * attack


def pad(freqs, dur: float) -> np.ndarray:
    t = np.arange(int(dur * SR)) / SR
    sig = sum(np.sin(2 * np.pi * f * t) + 0.3 * np.sin(2 * np.pi * f * 2.003 * t) for f in freqs)
    env = np.minimum(1, t / 1.6) * np.minimum(1, (dur - t) / 1.4).clip(0, 1)
    lfo = 1 + 0.08 * np.sin(2 * np.pi * 0.25 * t)
    return sig * env * lfo / len(freqs)


def reverb(x: np.ndarray, seconds=3.2, seed=7) -> np.ndarray:
    rng = np.random.default_rng(seed)
    n = int(seconds * SR)
    ir = rng.standard_normal(n) * np.exp(-np.arange(n) / SR / (seconds / 5))
    ir[0] = 0
    size = 1 << int(np.ceil(np.log2(len(x) + n)))
    y = np.fft.irfft(np.fft.rfft(x, size) * np.fft.rfft(ir, size), size)[: len(x)]
    return y / (np.max(np.abs(y)) + 1e-9)


def compose(total: float) -> np.ndarray:
    """Piano arpegiado + colchón de cuerdas. Progresión Am – F – C – G (melancólica y esperanzadora)."""
    beat = 60 / 64
    bar = beat * 4
    prog = [("A2", ["A3", "C4", "E4"], "E5"), ("F2", ["F3", "A3", "C4"], "C5"),
            ("C3", ["C4", "E4", "G4"], "G5"), ("G2", ["G3", "B3", "D4"], "D5")]
    n = int((total + 4) * SR)
    dry_l, dry_r = np.zeros(n), np.zeros(n)
    pads = np.zeros(n)
    t, i = 0.0, 0
    rng = random.Random(3)
    while t < total + 2:
        bass, chord, top = prog[i % 4]
        pattern = [bass, chord[0], chord[1], chord[2], chord[1], chord[0], top if i % 2 else chord[2], chord[1]]
        for k, note in enumerate(pattern):
            start = max(0.0, t + k * beat / 2 + rng.uniform(-0.01, 0.01))
            vel = (0.55 if k == 0 else 0.30) * (0.85 + 0.15 * rng.random())
            s = piano(freq(note), 3.5, vel)
            a = int(start * SR)
            if a >= n:
                break
            seg = s[: n - a]
            pan = 0.5 + 0.25 * math.sin(k)
            dry_l[a:a + len(seg)] += seg * (1 - pan) * 2
            dry_r[a:a + len(seg)] += seg * pan * 2
        p = pad([freq(x) for x in chord], bar + 1.5)
        a = int(t * SR)
        pads[a:a + len(p)] += p[: n - a] * 0.35
        t += bar
        i += 1
    wet_l, wet_r = reverb(dry_l + pads, seed=7), reverb(dry_r + pads, seed=11)
    left = 0.55 * dry_l / (np.max(np.abs(dry_l)) + 1e-9) + 0.6 * wet_l + 0.25 * pads / (np.max(np.abs(pads)) + 1e-9)
    right = 0.55 * dry_r / (np.max(np.abs(dry_r)) + 1e-9) + 0.6 * wet_r + 0.25 * pads / (np.max(np.abs(pads)) + 1e-9)
    music = np.stack([left, right], axis=1)[: int(total * SR)]
    # suavizar agudos (filtro paso bajo simple) para un sonido cálido
    k = 6
    music = np.apply_along_axis(lambda c: np.convolve(c, np.ones(k) / k, mode="same"), 0, music)
    tt = np.arange(len(music)) / SR
    fade = np.minimum(1, tt / 2.5) * np.clip((total - tt) / 2.8, 0, 1)
    music *= fade[:, None]
    return music / (np.max(np.abs(music)) + 1e-9)


def mix(voice: np.ndarray, music: np.ndarray) -> np.ndarray:
    n = min(len(voice), len(music))
    voice, music = voice[:n], music[:n]
    # la música baja suavemente cuando habla la voz ("ducking")
    env = np.abs(voice)
    win = int(0.35 * SR)
    # media móvil con suma acumulada: O(n) en vez de una convolución directa O(n·ventana)
    c = np.cumsum(np.concatenate([np.zeros(win // 2 + 1), env, np.zeros(win)]))
    env = (c[win:win + len(env)] - c[:len(env)]) / win
    duck = 1 - 0.45 * np.clip(env / (np.max(env) * 0.25 + 1e-9), 0, 1)
    music_gain = 10 ** (-23 / 20)  # música baja
    out = music * music_gain * duck[:, None] + voice[:, None]
    peak = np.max(np.abs(out))
    if peak > 0.95:
        out *= 0.95 / peak
    return out


def write_wav(path: Path, stereo: np.ndarray):
    data = (np.clip(stereo, -1, 1) * 32767).astype(np.int16)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(data.tobytes())


# ================================================================ pantallas del celular
PHONE_H = 1120
PHONE_W = round(PHONE_H * 390 / 844)
PHONE_X = (W - PHONE_W) // 2
PHONE_Y = 600
BEZEL, RADIUS, ZOOM = 16, 58, 1.2
SCREEN_W, SCREEN_H = PHONE_W - 2 * BEZEL, PHONE_H - 2 * BEZEL


def capture(shots: Path) -> dict:
    from playwright.sync_api import sync_playwright

    out = {}
    scale = SCREEN_W * ZOOM / 390

    def grab(page, key, sel=None, pan=0, offset=60, viewport_only=False):
        page.evaluate("document.querySelectorAll('.reveal').forEach(e=>e.classList.add('is-visible'))")
        page.evaluate("document.querySelectorAll('img[loading=lazy]').forEach(e=>e.loading='eager')")
        page.evaluate("document.querySelectorAll('[data-flash],.wa-float').forEach(e=>e.remove())")
        page.evaluate("document.querySelectorAll('[data-nav]').forEach(e=>e.style.position='relative')")
        # esperar a que TODAS las imágenes terminen de cargar (si no, salen cuadros negros)
        for _ in range(75):  # hasta ~15 s (wait_for_function usa eval, que la CSP de la app bloquea)
            if page.evaluate("[...document.images].every(i => i.complete && i.naturalWidth > 0)"):
                break
            page.wait_for_timeout(200)
        page.wait_for_timeout(700)
        y = page.evaluate("(s)=>document.querySelector(s).getBoundingClientRect().top+scrollY", sel) - offset if sel else 0
        path = shots / f"{key}.png"
        if viewport_only:
            # Las fotos fuera de pantalla a veces no se pintan en la captura de página completa:
            # se lleva la galería a la vista y se captura solo lo visible (y una segunda vista para el paneo).
            page.evaluate("(y)=>window.scrollTo(0, y)", max(0, y))
            page.evaluate("document.querySelectorAll('img').forEach(e=>{e.decoding='sync'})")
            page.wait_for_timeout(1200)
            page.screenshot(path=str(path))
            out[key] = (path, 0, 0)
            return
        page.screenshot(path=str(path), full_page=True)
        out[key] = (path, max(0, y) * scale, max(0, y + pan) * scale)

    slug = "maria-ines-arenas-rivera-demo"
    with sync_playwright() as p:
        b = p.chromium.launch(channel="msedge")
        ctx = dict(viewport={"width": 390, "height": 844}, device_scale_factor=3, is_mobile=True, has_touch=True)
        pg = b.new_context(**ctx).new_page()
        pg.goto(f"{BASE}/m/{slug}")
        pg.wait_for_load_state("networkidle")
        grab(pg, "historia", ".bio", 520, 40)
        pg.evaluate("document.querySelectorAll('img').forEach(e=>e.loading='eager')")
        pg.click("#tab-fotos")
        grab(pg, "fotos", ".gallery", 0, 70, viewport_only=True)
        pg.goto(BASE + "/")
        pg.wait_for_load_state("networkidle")
        grab(pg, "qr", ".plaque-stage", 160, 60)
        v = b.new_context(**ctx).new_page()
        v.goto(f"{BASE}/m/{slug}")
        v.wait_for_load_state("networkidle")
        v.click("[data-tribute=vela] button")
        v.wait_for_timeout(900)
        v.click("#tab-mensajes")
        grab(v, "vela", None, 760)
        b.close()
    return out


# ================================================================ dibujo
def font(names, size):
    for n in names:
        for base in ("", "C:/Windows/Fonts/"):
            try:
                return ImageFont.truetype(base + n, size)
            except OSError:
                pass
    return ImageFont.load_default()


F_CAP = font(["georgiai.ttf", "DejaVuSerif-Italic.ttf"], 66)
F_BADGE = font(["seguisb.ttf", "segoeuib.ttf"], 36)
F_END = font(["georgiai.ttf"], 62)
F_SMALL = font(["segoeui.ttf"], 34)


def smooth(t):
    t = min(max(t, 0.0), 1.0)
    return t * t * (3 - 2 * t)


def fit_cover(img: Image.Image, w: int, h: int) -> Image.Image:
    s = max(w / img.width, h / img.height)
    img = img.resize((math.ceil(img.width * s), math.ceil(img.height * s)), Image.LANCZOS)
    return img.crop(((img.width - w) // 2, (img.height - h) // 2, (img.width - w) // 2 + w, (img.height - h) // 2 + h))


VIGNETTE = None


def vignette() -> Image.Image:
    global VIGNETTE
    if VIGNETTE is None:
        v = Image.new("L", (W, H), 0)
        ImageDraw.Draw(v).ellipse((-260, 120, W + 260, H - 120), fill=255)
        v = v.filter(ImageFilter.GaussianBlur(220))
        VIGNETTE = Image.composite(Image.new("RGBA", (W, H), (0, 0, 0, 0)),
                                   Image.new("RGBA", (W, H), (8, 6, 5, 235)), v)
    return VIGNETTE


class PhotoScene:
    """Foto a pantalla completa con movimiento lento (Ken Burns) y tratamiento de color."""

    def __init__(self, path: Path, mode: str, seg_key: str):
        src = Image.open(path).convert("RGB")
        self.panorama = src.width > src.height
        big_h = int(H * 1.12)
        if self.panorama:
            s = big_h / src.height
            self.color = src.resize((int(src.width * s), big_h), Image.LANCZOS)
        else:
            self.color = fit_cover(src, int(W * 1.12), big_h)
        self.color = ImageEnhance.Color(self.color).enhance(1.05)
        warm = Image.new("RGB", self.color.size, (255, 214, 170))
        self.color = Image.blend(self.color, warm, 0.08)
        g = ImageOps.grayscale(self.color)
        self.gray = ImageOps.colorize(g, (24, 20, 18), (236, 228, 214))
        self.mode, self.key = mode, seg_key

    def frame(self, t: float) -> Image.Image:
        e = smooth(t)
        iw, ih = self.color.size
        if self.panorama:  # recorre la foto de izquierda a derecha
            x = (iw - W) * (0.08 + 0.84 * e)
            box = (x, (ih - H) / 2, x + W, (ih + H) / 2)
        else:
            z = 1 + 0.10 * e
            cw, ch = W * 1.12 / z, H * 1.12 / z
            top = max(0.0, (ih - ch) / 2 - 30 * e)  # leve subida, sin salir de la imagen
            box = ((iw - cw) / 2, top, (iw + cw) / 2, top + ch)
        if self.mode == "gris":
            base = self.gray
        elif self.mode == "revivir":  # el color vuelve mientras se dice "seguir vivo"
            base = Image.blend(self.gray, self.color, smooth((t - 0.25) / 0.6))
        else:
            base = self.color
        bx0, by0 = max(0.0, box[0]), max(0.0, box[1])
        box = (bx0, by0, min(float(iw), bx0 + (box[2] - box[0])), min(float(ih), by0 + (box[3] - box[1])))
        img = base.resize((W, H), Image.BICUBIC, box=box).convert("RGBA")
        if self.key == "dolor":  # el recuerdo se desvanece
            fade = smooth((t - 0.55) / 0.45)
            if fade > 0:
                img = Image.blend(img, img.filter(ImageFilter.GaussianBlur(6)), fade * 0.8)
                img = Image.blend(img, Image.new("RGBA", (W, H), (230, 222, 208, 255)), fade * 0.25)
        return Image.alpha_composite(img, vignette())


class PhoneScene:
    _bg = None

    def __init__(self, shot):
        path, y0, y1 = shot
        img = Image.open(path).convert("RGB")
        zw = round(SCREEN_W * ZOOM)
        h = round(img.height * zw / img.width)
        img = img.resize((zw, h), Image.LANCZOS)
        left = (zw - SCREEN_W) // 2
        self.img = img.crop((left, 0, left + SCREEN_W, h))
        maxy = max(0, h - SCREEN_H)
        self.y0, self.y1 = min(y0, maxy), min(y1, maxy)
        self.mask = Image.new("L", (SCREEN_W, SCREEN_H), 0)
        ImageDraw.Draw(self.mask).rounded_rectangle((0, 0, SCREEN_W, SCREEN_H), RADIUS - BEZEL, fill=255)

    @classmethod
    def background(cls):
        if cls._bg is None:
            bg = fit_cover(Image.open(DEMO / "ines3.jpg").convert("RGB"), W, H).filter(ImageFilter.GaussianBlur(28))
            bg = Image.alpha_composite(bg.convert("RGBA"), Image.new("RGBA", (W, H), (14, 11, 9, 205)))
            glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            ImageDraw.Draw(glow).ellipse((W // 2 - 500, 500, W // 2 + 500, 1500), fill=(*GOLD, 50))
            bg = Image.alpha_composite(bg, glow.filter(ImageFilter.GaussianBlur(170)))
            sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            ImageDraw.Draw(sh).rounded_rectangle((PHONE_X + 8, PHONE_Y + 36, PHONE_X + PHONE_W + 8,
                                                  PHONE_Y + PHONE_H + 36), RADIUS, fill=(0, 0, 0, 200))
            bg = Image.alpha_composite(bg, sh.filter(ImageFilter.GaussianBlur(45)))
            ImageDraw.Draw(bg).rounded_rectangle((PHONE_X, PHONE_Y, PHONE_X + PHONE_W, PHONE_Y + PHONE_H), RADIUS,
                                                 fill=(10, 10, 12), outline=(96, 90, 84), width=4)
            cls._bg = Image.alpha_composite(bg, vignette())
        return cls._bg

    def frame(self, t: float) -> Image.Image:
        img = self.background().copy()
        y = self.y0 + (self.y1 - self.y0) * smooth(t)
        scr = self.img.crop((0, round(y), SCREEN_W, round(y) + SCREEN_H))
        img.paste(scr, (PHONE_X + BEZEL, PHONE_Y + BEZEL), self.mask)
        return img


class EndScene:
    def __init__(self):
        bg = fit_cover(Image.open(DEMO / "ines1.jpg").convert("RGB"), W, H).filter(ImageFilter.GaussianBlur(30))
        bg = Image.alpha_composite(bg.convert("RGBA"), Image.new("RGBA", (W, H), (12, 9, 8, 222)))
        glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(glow).ellipse((W // 2 - 420, 560, W // 2 + 420, 1240), fill=(*GOLD, 70))
        bg = Image.alpha_composite(bg, glow.filter(ImageFilter.GaussianBlur(160)))
        # vela
        d = ImageDraw.Draw(bg)
        cx = W // 2
        d.rounded_rectangle((cx - 34, 760, cx + 34, 900), 8, fill=(244, 238, 226))
        flame = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        fd = ImageDraw.Draw(flame)
        fd.ellipse((cx - 70, 640, cx + 70, 790), fill=(255, 200, 110, 90))
        flame = flame.filter(ImageFilter.GaussianBlur(30))
        fd = ImageDraw.Draw(flame)
        fd.polygon([(cx, 668), (cx + 18, 720), (cx + 12, 748), (cx, 756), (cx - 12, 748), (cx - 18, 720)],
                   fill=(255, 226, 150, 255))
        self.flame = flame
        logo = Image.open(IMG / "logo-wordmark.png").convert("RGBA")
        logo = logo.resize((int(logo.width * 1.9), int(logo.height * 1.9)), Image.LANCZOS)
        bg.alpha_composite(logo, ((W - logo.width) // 2, 980))
        self.bg = Image.alpha_composite(bg, vignette())

    def frame(self, t: float, now: float) -> Image.Image:
        img = self.bg.copy()
        flicker = 0.85 + 0.15 * math.sin(now * 9.1) * math.sin(now * 3.7)
        f = self.flame.copy()
        f.putalpha(f.getchannel("A").point(lambda v: int(v * flicker)))
        return Image.alpha_composite(img, f)


# ---------------------------------------------------------------- partículas de luz
class Dust:
    def __init__(self, n=46, seed=5):
        rng = random.Random(seed)
        self.p = [(rng.uniform(0, W), rng.uniform(0, H), rng.uniform(4, 13), rng.uniform(8, 28),
                   rng.uniform(0, 6.28), rng.uniform(0.25, 0.8)) for _ in range(n)]
        self.sprites = {}

    def sprite(self, r):
        r = int(r)
        if r not in self.sprites:
            s = Image.new("RGBA", (r * 6, r * 6), (0, 0, 0, 0))
            ImageDraw.Draw(s).ellipse((r * 2, r * 2, r * 4, r * 4), fill=(*GOLD, 255))
            self.sprites[r] = s.filter(ImageFilter.GaussianBlur(r * 0.9))
        return self.sprites[r]

    def draw(self, img: Image.Image, now: float):
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        for x, y, r, speed, ph, a in self.p:
            yy = (y - now * speed) % H
            xx = x + 18 * math.sin(now * 0.4 + ph)
            alpha = a * (0.55 + 0.45 * math.sin(now * 1.3 + ph))
            sp = self.sprite(r)
            if alpha < 1:
                sp = sp.copy()
                sp.putalpha(sp.getchannel("A").point(lambda v, k=alpha: int(v * k * 0.6)))
            layer.alpha_composite(sp, (int(xx - sp.width / 2), int(yy - sp.height / 2)))
        return Image.alpha_composite(img, layer)


# ---------------------------------------------------------------- subtítulos
def chunks(seg: Seg):
    out, cur = [], []
    for w in seg.words:
        if cur and len(" ".join(x[2] for x in cur + [w])) > 30:
            out.append(cur)
            cur = []
        cur.append(w)
        if re.search(r"[.,:;?!…]$", w[2]) and len(" ".join(x[2] for x in cur)) > 12:
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    return out


def wrap(d, words, maxw):
    lines, cur = [], []
    for i, w in enumerate(words):
        test = " ".join(words[j] for j in cur + [i])
        if cur and d.textlength(test, font=F_CAP) > maxw:
            lines.append(cur)
            cur = []
        cur.append(i)
    lines.append(cur)
    return lines


def draw_caption(img: Image.Image, chunk, now, y_center):
    first = chunk[0][0]
    a = smooth((now - first + 0.15) / 0.35)
    if a <= 0:
        return img
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    words = [w[2] for w in chunk]
    lines = wrap(d, words, W - 160)
    lh = 86
    y = y_center - (len(lines) * lh) / 2 + (1 - a) * 14
    sp = d.textlength(" ", font=F_CAP)
    for line in lines:
        lw = sum(d.textlength(words[i], font=F_CAP) for i in line) + sp * (len(line) - 1)
        x = (W - lw) / 2
        for i in line:
            st = chunk[i][0]
            spoken = now >= st - 0.02
            col = (*WHITE, int(255 * a)) if spoken else (255, 255, 255, int(110 * a))
            d.text((x + 2, y + 3), words[i], font=F_CAP, fill=(0, 0, 0, int(160 * a)))
            d.text((x, y), words[i], font=F_CAP, fill=col)
            x += d.textlength(words[i], font=F_CAP) + sp
        y += lh
    shadow = layer.filter(ImageFilter.GaussianBlur(10))
    img = Image.alpha_composite(img, shadow)
    return Image.alpha_composite(img, layer)


def draw_badge(img, text, t_since):
    if not text:
        return img
    a = smooth(t_since / 0.6)
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    tw = d.textlength(text, font=F_BADGE)
    y = 520
    d.line(((W - tw) / 2 - 70, y + 22, (W - tw) / 2 - 20, y + 22), fill=(*GOLD, int(200 * a)), width=2)
    d.line(((W + tw) / 2 + 20, y + 22, (W + tw) / 2 + 70, y + 22), fill=(*GOLD, int(200 * a)), width=2)
    d.text(((W - tw) / 2, y), text, font=F_BADGE, fill=(*GOLD, int(255 * a)))
    return Image.alpha_composite(img, layer)


# ================================================================ render
def render(shots, audio_wav: Path, total: float, out: Path):
    scenes = {}
    for s in SCRIPT:
        if s.visual.startswith("photo:"):
            scenes[s.key] = PhotoScene(DEMO / s.visual.split(":")[1], s.color, s.key)
        elif s.visual.startswith("phone:"):
            scenes[s.key] = PhoneScene(shots[s.visual.split(":")[1]])
    end = EndScene()
    dust = Dust()
    all_chunks = [(si, c) for si, s in enumerate(SCRIPT) for c in chunks(s)]

    def scene_frame(si, now):
        s = SCRIPT[si]
        if s.visual == "end":
            first_end = next(i for i, x in enumerate(SCRIPT) if x.visual == "end")
            t = (now - SCRIPT[first_end].start) / (total - SCRIPT[first_end].start)
            return end.frame(t, now)
        return scenes[s.key].frame((now - s.start) / max(s.end - s.start, 0.01))

    # verificación rápida: cada escena se puede dibujar al inicio, mitad y final
    for si, s in enumerate(SCRIPT):
        for frac in (0.0, 0.5, 1.0, 1.3):
            scene_frame(si, s.start + (s.end - s.start) * frac)

    writer = imageio_ffmpeg.write_frames(
        str(out), (W, H), fps=FPS, codec="libx264", quality=None, pix_fmt_out="yuv420p",
        audio_path=str(audio_wav), audio_codec="aac",
        output_params=["-crf", "20", "-preset", "medium", "-movflags", "+faststart", "-b:a", "192k"],
        macro_block_size=8,
    )
    writer.send(None)
    XF = 0.8  # fundido cruzado lento entre escenas
    for f in range(int(total * FPS)):
        now = f / FPS
        si = max(i for i, s in enumerate(SCRIPT) if s.start <= now)
        img = scene_frame(si, now)
        s = SCRIPT[si]
        same_end = s.visual == "end" and si > 0 and SCRIPT[si - 1].visual == "end"
        if si > 0 and now - s.start < XF and not same_end:
            prev = scene_frame(si - 1, now)
            img = Image.blend(prev, img, smooth((now - s.start) / XF))
        img = dust.draw(img, now)
        img = draw_badge(img, s.badge, now - s.start)
        # subtítulo
        y_cap = 330 if s.visual.startswith("phone:") else (1500 if s.visual.startswith("photo:") else 1420)
        active = None
        for k, (csi, ch) in enumerate(all_chunks):
            nxt = all_chunks[k + 1][1][0][0] if k + 1 < len(all_chunks) else ch[-1][1] + 1.2
            if ch[0][0] - 0.15 <= now < min(nxt - 0.1, ch[-1][1] + 1.0):
                active = ch
        if active:
            img = draw_caption(img, active, now, y_cap)
        # fundido de entrada y salida
        if now < 0.8:
            img = Image.blend(Image.new("RGBA", (W, H), (0, 0, 0, 255)), img, smooth(now / 0.8))
        if now > total - 1.2:
            img = Image.blend(img, Image.new("RGBA", (W, H), (0, 0, 0, 255)), smooth((now - (total - 1.2)) / 1.2))
        writer.send(img.convert("RGB").tobytes())
    writer.close()
    print(f"Reel emotivo: {out}  ({total:.1f} s)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--voz", default="es-MX-JorgeNeural")
    ap.add_argument("--velocidad", default="-4%")
    ap.add_argument("--tono", default="-5Hz")
    ap.add_argument("--salida", default=str(OUT))
    args = ap.parse_args()

    tmp = Path(tempfile.mkdtemp(prefix="inmemoryof-emotivo-"))
    shots_dir = tmp / "shots"
    shots_dir.mkdir()
    voice, total = build_voice(args.voz, args.velocidad, args.tono, tmp)
    print(f"Duración: {total:.1f} s")
    music = compose(total)
    audio = mix(voice, music)
    wav = tmp / "mezcla.wav"
    write_wav(wav, audio)
    server = start_server(tmp)
    try:
        shots = capture(shots_dir)
    finally:
        server.shutdown()
    out = Path(args.salida)
    out.parent.mkdir(parents=True, exist_ok=True)
    render(shots, wav, total, out)
    shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
