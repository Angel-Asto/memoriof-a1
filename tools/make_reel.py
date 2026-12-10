"""Genera el reel vertical (9:16) de InMemoryOf para TikTok / Instagram Reels.

Uso:   python tools/make_reel.py [--voz es-MX-JorgeNeural] [--velocidad +12%]
Salida: docs/video/inmemoryof-reel.mp4  (1080x1920, ~30 s)

Estilo "viral": voz neuronal rápida y continua, subtítulos palabra por palabra
con la palabra actual resaltada, insignias "PASO N" y pantallas reales de la app
dentro de un celular. Las pantallas se capturan de una copia aislada de la app.

Requisitos extra: pip install -r requirements-dev.txt (playwright, imageio-ffmpeg, edge-tts).
La voz usa el servicio de lectura en voz alta de Microsoft Edge (requiere internet);
solo se envía el texto del guion.
"""
from __future__ import annotations

import argparse
import asyncio
import math
import re
import shutil
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import edge_tts
import imageio_ffmpeg
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from make_video import BASE, EMAIL, PASSWORD, start_server  # noqa: E402

IMG = ROOT / "app" / "static" / "img"
DEMO = IMG / "demo"
OUT = ROOT / "docs" / "video" / "inmemoryof-reel.mp4"
W, H = 1080, 1920
FPS = 30
GOLD = (240, 200, 110)
INK = (24, 20, 18)
WHITE = (255, 255, 255)

# Layout
PHONE_H = 1180
PHONE_W = round(PHONE_H * 390 / 844)
PHONE_X = (W - PHONE_W) // 2
PHONE_Y = 610
BEZEL = 16
RADIUS = 58
ZOOM = 1.2  # acerca el contenido de la pantalla para que se lea en el celular


@dataclass
class Segment:
    key: str
    text: str            # lo que se lee (y se muestra en subtítulos)
    badge: str = ""      # "PASO 1 · TU CUENTA"
    start: float = 0.0
    end: float = 0.0
    words: list = field(default_factory=list)


SCRIPT = [
    Segment("hook", "¿Y si su recuerdo viviera para siempre en un código QR?"),
    Segment("intro", "Te enseño a crear un homenaje en cinco pasos."),
    Segment("cuenta", "Uno: crea tu cuenta en In Memory Of.", "PASO 1 · TU CUENTA"),
    Segment("historia", "Dos: escribe su historia, sus fechas y una frase que lo represente.", "PASO 2 · SU HISTORIA"),
    Segment("fotos", "Tres: sube sus mejores fotos.", "PASO 3 · FOTOS"),
    Segment("qr", "Cuatro: descarga tu código QR, o pídelo grabado en una placa de acero.", "PASO 4 · CÓDIGO QR"),
    Segment("recuerda", "Cinco: ponlo en su lápida. Quien lo escanee podrá conocer su historia, "
                        "encender una vela y dejarle un mensaje.", "PASO 5 · RECUERDA"),
    Segment("cta", "Guárdalo para cuando lo necesites, y compártelo con quien esté recordando a alguien."),
]

TOKEN = re.compile(r"[\wáéíóúüñÁÉÍÓÚÜÑ]+[^\s\w]*", re.UNICODE)


# ---------------------------------------------------------------- voz
async def _tts(text: str, voice: str, rate: str, mp3: Path):
    comm = edge_tts.Communicate(text, voice, rate=rate, boundary="WordBoundary")
    marks = []
    with open(mp3, "wb") as f:
        async for chunk in comm.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                start = chunk["offset"] / 1e7
                marks.append((start, start + chunk["duration"] / 1e7, chunk["text"]))
    return marks


def voice_and_timing(voice: str, rate: str, tmp: Path) -> tuple[Path, float]:
    full = " ".join(s.text for s in SCRIPT)
    mp3 = tmp / "voz.mp3"
    marks = asyncio.run(_tts(full, voice, rate, mp3))
    # Palabras del guion con su puntuación, alineadas con las marcas de la voz.
    tokens = [(seg_i, tok) for seg_i, s in enumerate(SCRIPT) for tok in TOKEN.findall(s.text)]
    if len(tokens) != len(marks):
        print(f"Aviso: {len(tokens)} palabras en el guion y {len(marks)} marcas de voz; se ajusta.")
    for (seg_i, tok), (st, en, _) in zip(tokens, marks):
        SCRIPT[seg_i].words.append((st, en, tok))
    total = marks[-1][1] + 0.35 + END_CARD  # la tarjeta final entra al terminar la voz
    for i, s in enumerate(SCRIPT):
        s.start = 0.0 if i == 0 else SCRIPT[i].words[0][0] - 0.12
    for i, s in enumerate(SCRIPT):
        s.end = SCRIPT[i + 1].start if i + 1 < len(SCRIPT) else total
    return mp3, total


# ---------------------------------------------------------------- pantallas
@dataclass
class Screen:
    path: Path
    y0: float  # desplazamiento inicial (px de la imagen ya escalada al ancho del celular)
    y1: float


def capture(shots: Path) -> dict[str, Screen]:
    from playwright.sync_api import sync_playwright

    screens: dict[str, Screen] = {}
    scale = (PHONE_W - 2 * BEZEL) * ZOOM / 390

    def grab(page, key, start_sel=None, pan=0, offset=70):
        page.evaluate("document.querySelectorAll('.reveal').forEach(e=>e.classList.add('is-visible'))")
        page.evaluate("document.querySelectorAll('img[loading=lazy]').forEach(e=>e.loading='eager')")
        page.evaluate("document.querySelectorAll('[data-flash]').forEach(e=>e.remove())")
        # la barra fija aparecería a mitad de la captura de página completa
        page.evaluate("document.querySelectorAll('[data-nav]').forEach(e=>e.style.position='relative')")
        page.evaluate("document.querySelectorAll('.wa-float').forEach(e=>e.remove())")
        page.wait_for_timeout(600)
        y = 0
        if start_sel:
            y = page.evaluate("(s)=>document.querySelector(s).getBoundingClientRect().top+scrollY", start_sel) - offset
        path = shots / f"{key}.png"
        page.screenshot(path=str(path), full_page=True)
        screens[key] = Screen(path, max(0, y) * scale, max(0, y + pan) * scale)

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge")
        ctx = dict(viewport={"width": 390, "height": 844}, device_scale_factor=3, is_mobile=True,
                   has_touch=True, locale="es-CL")
        owner = browser.new_context(**ctx)
        page = owner.new_page()

        page.goto(BASE + "/m/maria-ines-arenas-rivera-demo")
        page.wait_for_load_state("networkidle")
        grab(page, "hook", None, 260)

        page.goto(BASE + "/")
        page.wait_for_load_state("networkidle")
        grab(page, "intro", "#como-funciona", 520)

        page.goto(BASE + "/cuenta/registro")
        page.fill("#name", "Familia Guzmán Arenas")
        page.fill("#email", EMAIL)
        page.fill("#password", PASSWORD)
        page.fill("#confirm", PASSWORD)
        page.check("#accept")
        grab(page, "cuenta", "form.card", 160, 40)
        page.click("form.card [type=submit]")
        page.wait_for_url("**/panel/")

        page.goto(BASE + "/panel/nuevo")
        page.fill("#full_name", "Arturo Guzmán Soto")
        page.fill("#birth_date", "1920-03-02")
        page.fill("#death_date", "2009-11-18")
        page.fill("#birth_place", "Valdivia")
        page.fill("#epitaph", "Su risa sigue llenando la casa")
        page.fill("#biography", "Agricultor, padre de tres hijos y el mejor contador de historias de la familia.\n\n"
                                "Amaba su huerto y las tardes de domingo con sus nietos.")
        page.set_input_files("#profile_photo", str(DEMO / "ines2.jpg"))
        grab(page, "historia", "#datos", 620, 80)
        page.click("#datos [type=submit]")
        page.wait_for_url("**/panel/*")
        memorial_id = page.url.split("/panel/")[1].split("#")[0]
        slug = page.get_attribute("a[href^='/m/']", "href").split("/m/")[1]
        page.set_input_files("#photos", [str(DEMO / f) for f in ("ines1.jpg", "ines3.jpg", "ines4.jpg", "ines5.jpeg")])
        page.click("#fotos [type=submit]")
        page.wait_for_load_state("networkidle")
        grab(page, "fotos", "#fotos", 520, 80)

        page.goto(f"{BASE}/panel/{memorial_id}/qr")
        page.wait_for_load_state("networkidle")
        grab(page, "qr", ".qr-sheet", 120, 70)

        visitor = browser.new_context(**ctx).new_page()
        visitor.goto(f"{BASE}/m/{slug}")
        visitor.wait_for_load_state("networkidle")
        visitor.click("[data-tribute=vela] button")
        visitor.wait_for_timeout(800)
        grab(visitor, "recuerda", None, 560)

        page.goto(BASE + "/")
        page.wait_for_load_state("networkidle")
        grab(page, "cta", ".plaque-section", 380, 20)
        browser.close()
    return screens


# ---------------------------------------------------------------- dibujo
def font(names, size):
    for n in names:
        for base in ("", "C:/Windows/Fonts/"):
            try:
                return ImageFont.truetype(base + n, size)
            except OSError:
                pass
    return ImageFont.load_default()


F_CAP = font(["seguibl.ttf", "segoeuib.ttf", "DejaVuSans-Bold.ttf"], 92)
F_BADGE = font(["segoeuib.ttf", "DejaVuSans-Bold.ttf"], 44)
F_SMALL = font(["segoeuib.ttf", "DejaVuSans-Bold.ttf"], 34)


def ease_out_back(t):
    c1, c3 = 1.70158, 2.70158
    return 1 + c3 * (t - 1) ** 3 + c1 * (t - 1) ** 2


def smooth(t):
    t = min(max(t, 0), 1)
    return t * t * (3 - 2 * t)


def background() -> Image.Image:
    bg = Image.open(IMG / "bosque.jpeg").convert("RGB")
    s = max(W / bg.width, H / bg.height)
    bg = bg.resize((math.ceil(bg.width * s), math.ceil(bg.height * s)), Image.LANCZOS)
    bg = bg.crop(((bg.width - W) // 2, (bg.height - H) // 2, (bg.width - W) // 2 + W, (bg.height - H) // 2 + H))
    bg = bg.filter(ImageFilter.GaussianBlur(14))
    img = Image.alpha_composite(bg.convert("RGBA"), Image.new("RGBA", (W, H), (18, 14, 12, 200)))
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse((W // 2 - 520, 380, W // 2 + 520, 1500), fill=(*GOLD, 55))
    img = Image.alpha_composite(img, glow.filter(ImageFilter.GaussianBlur(160)))
    # sombra del celular
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle((PHONE_X + 10, PHONE_Y + 40, PHONE_X + PHONE_W + 10, PHONE_Y + PHONE_H + 40),
                                         RADIUS, fill=(0, 0, 0, 190))
    img = Image.alpha_composite(img, sh.filter(ImageFilter.GaussianBlur(45)))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((PHONE_X, PHONE_Y, PHONE_X + PHONE_W, PHONE_Y + PHONE_H), RADIUS, fill=(10, 10, 12),
                        outline=(92, 88, 84), width=4)
    logo = Image.open(IMG / "logo-wordmark.png").convert("RGBA")
    logo.thumbnail((300, 60))
    img.alpha_composite(logo, ((W - logo.width) // 2, 92))
    return img


SCREEN_W = PHONE_W - 2 * BEZEL
SCREEN_H = PHONE_H - 2 * BEZEL
SCREEN_MASK = Image.new("L", (SCREEN_W, SCREEN_H), 0)
ImageDraw.Draw(SCREEN_MASK).rounded_rectangle((0, 0, SCREEN_W, SCREEN_H), RADIUS - BEZEL, fill=255)


class ScreenView:
    def __init__(self, screen: Screen):
        img = Image.open(screen.path).convert("RGB")
        zw = round(SCREEN_W * ZOOM)
        h = round(img.height * zw / img.width)
        img = img.resize((zw, h), Image.LANCZOS)
        left = (zw - SCREEN_W) // 2
        self.img = img.crop((left, 0, left + SCREEN_W, h))
        maxy = max(0, h - SCREEN_H)
        self.y0, self.y1 = min(screen.y0, maxy), min(screen.y1, maxy)

    def frame(self, t: float) -> Image.Image:
        y = self.y0 + (self.y1 - self.y0) * smooth(t)
        return self.img.crop((0, round(y), SCREEN_W, round(y) + SCREEN_H))


def draw_badge(img: Image.Image, text: str, t: float):
    if not text or t <= 0:
        return
    s = ease_out_back(min(t / 0.35, 1))
    d0 = ImageDraw.Draw(img)
    tw = d0.textlength(text, font=F_BADGE)
    bw, bh = int(tw + 70), 86
    badge = Image.new("RGBA", (bw + 40, bh + 40), (0, 0, 0, 0))
    bd = ImageDraw.Draw(badge)
    bd.rounded_rectangle((24, 28, bw + 16, bh + 32), 22, fill=(0, 0, 0, 110))
    badge = badge.filter(ImageFilter.GaussianBlur(8))
    bd = ImageDraw.Draw(badge)
    bd.rounded_rectangle((20, 20, bw + 20, bh + 20), 22, fill=GOLD)
    bd.text((20 + 35, 20 + 14), text, font=F_BADGE, fill=INK)
    if s != 1:
        nw, nh = max(1, int(badge.width * s)), max(1, int(badge.height * s))
        badge = badge.resize((nw, nh), Image.BICUBIC)
    img.alpha_composite(badge, ((W - badge.width) // 2, 500 - badge.height // 2))


def caption_chunks(seg: Segment):
    """Agrupa en bloques cortos (máx. 4 palabras / ~18 letras), cortando en la puntuación."""
    chunks, cur = [], []
    for w in seg.words:
        if cur and len(" ".join(x[2] for x in cur + [w])) > 18:
            chunks.append(cur)
            cur = []
        cur.append(w)
        if len(cur) == 4 or re.search(r"[.,:;?!]$", w[2]):
            chunks.append(cur)
            cur = []
    if cur:
        chunks.append(cur)
    return chunks


def draw_caption(img: Image.Image, chunk, now: float, chunk_start: float):
    d = ImageDraw.Draw(img)
    words = [w[2] for w in chunk]
    space = d.textlength(" ", font=F_CAP)
    widths = [d.textlength(w, font=F_CAP) for w in words]
    total = sum(widths) + space * (len(words) - 1)
    lines = [list(range(len(words)))]
    if total > W - 120 and len(words) > 1:
        lines = [list(range(len(words) - 1)), [len(words) - 1]]
    pop = ease_out_back(min((now - chunk_start) / 0.18, 1))
    y = 300 - (len(lines) - 1) * 55
    for line in lines:
        lw = sum(widths[i] for i in line) + space * (len(line) - 1)
        x = (W - lw) / 2
        for i in line:
            st, en, _ = chunk[i]
            active = st <= now < max(en, st + 0.12) or (i == len(chunk) - 1 and now >= st)
            fill = GOLD if active else WHITE
            dy = -8 if active else 0
            yy = y + dy + (1 - pop) * 30
            d.text((x, yy), words[i], font=F_CAP, fill=fill, stroke_width=9, stroke_fill=(0, 0, 0))
            x += widths[i] + space
        y += 110


def draw_dots(img: Image.Image, seg_index: int):
    steps = [i for i, s in enumerate(SCRIPT) if s.badge]
    if seg_index not in steps:
        return
    d = ImageDraw.Draw(img)
    n, gap = len(steps), 34
    x0 = W / 2 - (n - 1) * gap / 2
    for k, si in enumerate(steps):
        r = 9 if si == seg_index else 6
        col = GOLD if si <= seg_index else (255, 255, 255, 110)
        d.ellipse((x0 + k * gap - r, 1848 - r, x0 + k * gap + r, 1848 + r), fill=col)


END_CARD = 2.2
_END = {}


def end_card(img: Image.Image, t: float) -> Image.Image:
    """Cierre de marca: logo, frase y llamado a la acción sobre fondo oscuro."""
    if "card" not in _END:
        card = Image.new("RGBA", (W, H), (16, 12, 10, 235))
        glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(glow).ellipse((W // 2 - 460, 520, W // 2 + 460, 1300), fill=(*GOLD, 70))
        card = Image.alpha_composite(card, glow.filter(ImageFilter.GaussianBlur(150)))
        logo = Image.open(IMG / "logo-wordmark.png").convert("RGBA")
        logo = logo.resize((logo.width * 2, logo.height * 2), Image.LANCZOS)
        card.alpha_composite(logo, ((W - logo.width) // 2, 720))
        d = ImageDraw.Draw(card)
        serif = font(["georgiai.ttf"], 64)
        for i, line in enumerate(["Recordar es volver", "a encontrarnos"]):
            d.text(((W - d.textlength(line, font=serif)) / 2, 920 + i * 80), line, font=serif, fill=WHITE)
        cta = "CREA SU HOMENAJE HOY"
        cw = d.textlength(cta, font=F_BADGE) + 80
        d.rounded_rectangle(((W - cw) / 2, 1140, (W + cw) / 2, 1236), 48, fill=GOLD)
        d.text(((W - cw) / 2 + 40, 1160), cta, font=F_BADGE, fill=INK)
        _END["card"] = card
    a = smooth(t)
    if a <= 0:
        return img
    card = _END["card"]
    if a < 1:
        card = card.copy()
        card.putalpha(card.getchannel("A").point(lambda v: int(v * a)))
    return Image.alpha_composite(img, card)


def render(screens: dict[str, Screen], mp3: Path, total: float, out: Path):
    base = background()
    views = {k: ScreenView(v) for k, v in screens.items()}
    chunks = [(si, c) for si, s in enumerate(SCRIPT) for c in caption_chunks(s)]
    writer = imageio_ffmpeg.write_frames(
        str(out), (W, H), fps=FPS, codec="libx264", quality=None, pix_fmt_out="yuv420p",
        audio_path=str(mp3), audio_codec="aac",
        output_params=["-crf", "20", "-preset", "medium", "-movflags", "+faststart", "-b:a", "128k"],
        macro_block_size=8,
    )
    writer.send(None)
    frames = int(total * FPS)
    prev_screen = None
    for f in range(frames):
        now = f / FPS
        si = max(i for i, s in enumerate(SCRIPT) if s.start <= now)
        seg = SCRIPT[si]
        t = (now - seg.start) / max(seg.end - seg.start, 0.01)
        img = base.copy()
        scr = views[seg.key].frame(t)
        # transición: la pantalla nueva sube desde abajo
        trans = smooth((now - seg.start) / 0.32) if si > 0 else 1
        if trans < 1 and prev_screen is not None:
            off = int(SCREEN_H * (1 - trans))
            canvas = prev_screen.copy()
            canvas.paste(scr.crop((0, 0, SCREEN_W, SCREEN_H - off)), (0, off))
            scr = canvas
        img.paste(scr, (PHONE_X + BEZEL, PHONE_Y + BEZEL), SCREEN_MASK)
        draw_badge(img, seg.badge, now - seg.start)
        # subtítulo activo
        active = None
        for k, (csi, chunk) in enumerate(chunks):
            nxt = chunks[k + 1][1][0][0] if k + 1 < len(chunks) else total
            if chunk[0][0] - 0.05 <= now < nxt - 0.05:
                active = chunk
        if active:
            draw_caption(img, active, now, active[0][0])
        draw_dots(img, si)
        if now > total - END_CARD:
            img = end_card(img, (now - (total - END_CARD)) / 0.35)
        # fundido final
        if now > total - 0.5:
            a = (now - (total - 0.5)) / 0.5
            img = Image.blend(img.convert("RGB"), Image.new("RGB", (W, H), (0, 0, 0)), a * 0.85).convert("RGBA")
        writer.send(img.convert("RGB").tobytes())
        if f + 1 < frames:
            nxt_si = max(i for i, s in enumerate(SCRIPT) if s.start <= (f + 1) / FPS)
            if nxt_si != si:
                prev_screen = views[seg.key].frame(1.0)
    writer.close()
    print(f"Reel: {out}  ({total:.1f} s)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--voz", default="es-MX-JorgeNeural")
    ap.add_argument("--velocidad", default="+20%")
    ap.add_argument("--salida", default=str(OUT))
    args = ap.parse_args()

    tmp = Path(tempfile.mkdtemp(prefix="inmemoryof-reel-"))
    shots = tmp / "shots"
    shots.mkdir()
    mp3, total = voice_and_timing(args.voz, args.velocidad, tmp)
    print("Duración de la voz:", round(total, 1), "s")
    server = start_server(tmp)
    try:
        screens = capture(shots)
    finally:
        server.shutdown()
    out = Path(args.salida)
    out.parent.mkdir(parents=True, exist_ok=True)
    render(screens, mp3, total, out)
    shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
