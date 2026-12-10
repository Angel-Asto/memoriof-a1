"""Genera el video tutorial de InMemoryOf, paso a paso y narrado.

Uso:   python tools/make_video.py
Salida: docs/video/inmemoryof-tutorial.mp4

Qué hace:
1. Levanta una copia aislada de la app (base de datos y fotos temporales).
2. Recorre el flujo real con Microsoft Edge (Playwright): portada, registro,
   creación del homenaje, fotos, QR, visita, vela, mensaje y moderación.
3. Narra cada paso con la voz en español de Windows (SAPI).
4. Monta el video 1080p con títulos, zoom suave y transiciones (ffmpeg).

Requisitos extra: pip install playwright imageio-ffmpeg  (usa el Edge instalado).
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import threading
import wave
from dataclasses import dataclass, field
from pathlib import Path

import imageio_ffmpeg
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

IMG = ROOT / "app" / "static" / "img"
OUT_DIR = ROOT / "docs" / "video"
W, H = 1920, 1080
FPS = 25
PORT = 5055
BASE = f"http://127.0.0.1:{PORT}"
GOLD = (224, 194, 122)
INK = (31, 26, 23)

EMAIL = "familia.demo@example.com"
PASSWORD = "Video-Demo-2026"  # cuenta efímera en una base temporal que se borra al terminar


@dataclass
class Scene:
    narration: str
    caption: str = ""
    step: str = ""
    image: Path | None = None
    kind: str = "shot"  # shot | title | end | phone
    focus: tuple[float, float] = (0.5, 0.45)  # punto hacia el que se acerca el zoom (0-1)
    zoom: float = 1.06
    audio: Path | None = None
    duration: float = 0.0
    extra: dict = field(default_factory=dict)


# ---------------------------------------------------------------- 1. servidor aislado
def start_server(tmp: Path):
    from werkzeug.serving import make_server

    from app import create_app
    from app.extensions import db

    app = create_app("development", {
        "SQLALCHEMY_DATABASE_URI": f"sqlite:///{(tmp / 'video.db').as_posix()}",
        "UPLOAD_FOLDER": str(tmp / "uploads"),
        "RATELIMIT_ENABLED": False,
        "DEBUG": False,
    })
    with app.app_context():
        db.create_all()
        from app.seed import seed_demo

        seed_demo()  # la portada muestra el ejemplo y la maqueta de la placa
    server = make_server("127.0.0.1", PORT, app, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


# ---------------------------------------------------------------- 2. capturas
def reveal(page):
    page.evaluate("document.querySelectorAll('.reveal').forEach(e=>e.classList.add('is-visible'))")
    page.evaluate("document.querySelectorAll('img[loading=lazy]').forEach(e=>e.loading='eager')")
    page.wait_for_timeout(700)


def scroll_to(page, selector, offset=90):
    page.evaluate(
        "([s, o]) => { const el = document.querySelector(s); window.scrollTo(0, el.getBoundingClientRect().top + scrollY - o); }",
        [selector, offset],
    )
    page.wait_for_timeout(500)


def focus_of(page, selector):
    box = page.locator(selector).first.bounding_box()
    vp = page.viewport_size
    if not box:
        return (0.5, 0.45)
    fx = min(max((box["x"] + box["width"] / 2) / vp["width"], 0.15), 0.85)
    fy = min(max((box["y"] + box["height"] / 2) / vp["height"], 0.15), 0.85)
    return (fx, fy)


def capture(shots: Path) -> list[Scene]:
    from playwright.sync_api import sync_playwright

    demo = ROOT / "app" / "static" / "img" / "demo"
    scenes: list[Scene] = [Scene(
        kind="title",
        narration="Bienvenido a In Memory Of. En este video te mostramos, paso a paso, cómo crear un homenaje "
                  "digital con código QR para recordar a quienes amamos.",
    )]
    n = 0

    def shot(page, narration, caption, focus_sel=None, zoom=1.06):
        nonlocal n
        n += 1
        path = shots / f"{n:02d}.png"
        page.screenshot(path=str(path))
        focus = focus_of(page, focus_sel) if focus_sel else (0.5, 0.45)
        scenes.append(Scene(narration=narration, caption=caption, image=path, focus=focus, zoom=zoom))

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge")
        owner = browser.new_context(viewport={"width": 1280, "height": 720}, device_scale_factor=1.5, locale="es-CL")
        page = owner.new_page()

        # Portada
        page.goto(BASE + "/")
        page.wait_for_load_state("networkidle")
        reveal(page)
        shot(page, "Todo comienza en nuestra página principal, donde conoces el servicio y sus planes.",
             "Conoce InMemoryOf", ".hero__content")
        scroll_to(page, "#como-funciona", 40)
        reveal(page)
        shot(page, "Funciona en tres pasos: creas el homenaje, recibes tu código QR, y lo compartes con "
                   "familia y amigos.", "Tres pasos simples", ".steps")
        scroll_to(page, ".plaque-section", 40)
        reveal(page)
        shot(page, "El código puede grabarse en una placa de acero o de madera, para instalarla en la lápida, "
                   "el nicho o la urna.", "La placa QR", ".plaque-stage", 1.08)

        # Registro
        page.goto(BASE + "/cuenta/registro")
        page.fill("#name", "Familia Guzmán Arenas")
        page.fill("#email", EMAIL)
        page.fill("#password", PASSWORD)
        page.fill("#confirm", PASSWORD)
        page.check("#accept")
        scroll_to(page, "form.card", 84)
        shot(page, "Para empezar, crea tu cuenta con tu nombre, tu correo y una contraseña segura.",
             "Crea tu cuenta", "form.card", 1.1)
        page.click("form.card [type=submit]")
        page.wait_for_url("**/panel/")
        shot(page, "Desde tu panel puedes crear homenajes para personas o para mascotas.",
             "Tu panel personal", ".empty", 1.08)

        # Nuevo homenaje
        page.goto(BASE + "/panel/nuevo")
        page.fill("#full_name", "María Inés Arenas Rivera")
        page.fill("#birth_date", "1923-04-15")
        page.fill("#death_date", "2013-07-22")
        page.fill("#birth_place", "Chile")
        page.fill("#epitaph", "Su luz sigue iluminando nuestro camino")
        page.fill("#biography", "María Inés nació en un pequeño pueblo rodeado de montañas. Fue una mujer noble, "
                                "trabajadora y el corazón de su comunidad.\n\nEn 1948 se casó con Arturo Guzmán y "
                                "juntos formaron una familia con tres hijos, llena de amor y enseñanzas.")
        page.set_input_files("#profile_photo", str(demo / "inesperfil.jpg"))
        scroll_to(page, "#datos", 80)
        shot(page, "Completa sus datos: el nombre, las fechas, una frase que la represente y su biografía. "
                   "También eliges la foto principal.", "Escribe su historia", "#datos", 1.08)
        scroll_to(page, "#visibility", 220)
        shot(page, "Decide si el homenaje será público, o privado con un código de acceso, y si quieres revisar "
                   "los mensajes antes de publicarlos.", "Privacidad a tu medida", "#visibility", 1.08)
        page.click("#datos [type=submit]")
        page.wait_for_url("**/panel/*")
        memorial_id = page.url.split("/panel/")[1].split("#")[0].split("?")[0]
        slug = page.get_attribute("a[href^='/m/']", "href").split("/m/")[1]

        # Fotos
        page.set_input_files("#photos", [str(demo / f) for f in
                                         ("ines1.jpg", "ines2.jpg", "ines3.jpg", "ines4.jpg", "ines5.jpeg")])
        page.click("#fotos [type=submit]")
        page.wait_for_load_state("networkidle")
        page.fill(".photo-admin__item input[name=caption]", "Una tarde en familia")
        page.click(".photo-admin__item button[value=caption]")
        page.wait_for_load_state("networkidle")
        scroll_to(page, "#fotos", 90)
        page.wait_for_timeout(400)
        shot(page, "Sube todas las fotos que quieras de una sola vez. Las optimizamos automáticamente y "
                   "eliminamos su ubicación para proteger tu privacidad.", "Agrega fotos", "#fotos", 1.06)

        # Línea de vida
        for year, title in [(1923, "Nace en un pueblo rodeado de montañas"), (1948, "Se casa con Arturo Guzmán"),
                            (2013, "Parte a los 90 años, rodeada de su familia")]:
            page.fill("#linea input[name=year]", str(year))
            page.fill("#linea input[name=title]", title)
            page.click("#linea [type=submit]")
            page.wait_for_load_state("networkidle")
        scroll_to(page, "#linea", 90)
        shot(page, "Con la línea de vida puedes destacar los momentos más importantes de su historia.",
             "Línea de vida", "#linea", 1.08)

        # QR
        page.goto(f"{BASE}/panel/{memorial_id}/qr")
        page.wait_for_load_state("networkidle")
        shot(page, "Listo. Tu código QR ya está disponible para descargar en alta calidad, o para grabarlo "
                   "en una placa.", "Tu código QR", ".qr-sheet", 1.1)

        # Visitante
        visitor = browser.new_context(viewport={"width": 1280, "height": 720}, device_scale_factor=1.5, locale="es-CL")
        vpage = visitor.new_page()
        vpage.goto(f"{BASE}/m/{slug}")
        vpage.wait_for_load_state("networkidle")
        shot(vpage, "Cuando alguien escanea el código, llega directamente a su homenaje.",
             "Al escanear el QR", ".memorial-cover", 1.05)
        scroll_to(vpage, ".timeline", 160)
        shot(vpage, "Allí puede leer su historia y recorrer su línea de vida.", "Su historia", ".timeline", 1.08)
        vpage.click("#tab-fotos")
        reveal(vpage)
        scroll_to(vpage, ".tabs", 90)
        shot(vpage, "También puede ver la galería de recuerdos...", "Galería de fotos", ".gallery", 1.05)
        vpage.click("[data-gallery-item]")
        vpage.wait_for_timeout(700)
        shot(vpage, "...y ampliar cada foto a pantalla completa.", "Visor de fotos", ".lightbox figure", 1.04)
        vpage.keyboard.press("Escape")
        vpage.evaluate("window.scrollTo(0, 0)")
        vpage.click("[data-tribute=vela] button")
        vpage.wait_for_timeout(900)
        scroll_to(vpage, ".tributes", 260)
        shot(vpage, "Con un solo toque, puede encender una vela o dejar una flor en su memoria.",
             "Enciende una vela", ".tributes", 1.12)
        vpage.click("#tab-mensajes")
        vpage.fill("#author_name", "Camila")
        vpage.fill("#relationship_label", "Nieta")
        vpage.fill("#message", "Abuelita, gracias por tus historias y tu cariño. Te extrañamos todos los días.")
        scroll_to(vpage, "#mensajes", 90)
        shot(vpage, "Y dejar un mensaje para la familia en el libro de condolencias.",
             "Deja un mensaje", "#mensajes form", 1.08)
        vpage.click("#mensajes [type=submit]")
        vpage.wait_for_load_state("networkidle")

        # Moderación
        page.goto(f"{BASE}/panel/{memorial_id}/mensajes")
        page.wait_for_load_state("networkidle")
        shot(page, "Tú decides qué se publica: revisa cada mensaje desde tu panel y apruébalo con un clic.",
             "Revisa los mensajes", ".messages", 1.1)
        page.click(".msg form:has(input[value=aprobado]) button")
        page.wait_for_load_state("networkidle")
        vpage.goto(f"{BASE}/m/{slug}?visto=1#mensajes")
        vpage.wait_for_load_state("networkidle")
        vpage.wait_for_timeout(500)
        scroll_to(vpage, ".messages", 200)
        shot(vpage, "Una vez aprobado, el mensaje queda publicado en el homenaje.", "Mensaje publicado",
             ".messages .msg", 1.1)

        # Celular
        phone = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2.5,
                                    is_mobile=True, has_touch=True, locale="es-CL")
        ppage = phone.new_page()
        ppage.goto(f"{BASE}/m/{slug}")
        ppage.wait_for_load_state("networkidle")
        ppage.wait_for_timeout(500)
        phone_path = shots / "phone.png"
        ppage.screenshot(path=str(phone_path))
        scenes.append(Scene(kind="phone", image=phone_path, caption="Funciona en cualquier celular",
                            narration="Y todo funciona desde cualquier celular, sin instalar aplicaciones."))
        browser.close()

    scenes.append(Scene(kind="end", narration="In Memory Of. Recordar es una forma de volver a encontrarnos. "
                                              "Crea hoy el homenaje de tu ser querido."))
    step = 0
    for s in scenes:
        if s.kind in {"shot", "phone"}:
            step += 1
            s.step = f"Paso {step}"
    return scenes


# ---------------------------------------------------------------- 3. narración
def narrate(scenes: list[Scene], tmp: Path) -> None:
    jobs = []
    for i, s in enumerate(scenes):
        s.audio = tmp / f"voz_{i:02d}.wav"
        jobs.append({"text": s.narration, "path": str(s.audio)})
    jobs_file = tmp / "voz.json"
    jobs_file.write_text(json.dumps(jobs, ensure_ascii=False), encoding="utf-8")
    ps = f"""
Add-Type -AssemblyName System.Speech
$jobs = Get-Content -Raw -Encoding UTF8 '{jobs_file}' | ConvertFrom-Json
$fmt = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(22050, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono)
foreach ($j in $jobs) {{
  $s = New-Object System.Speech.Synthesis.SpeechSynthesizer
  $v = $s.GetInstalledVoices() | Where-Object {{ $_.VoiceInfo.Culture.Name -like 'es-*' }} | Select-Object -First 1
  if ($v) {{ $s.SelectVoice($v.VoiceInfo.Name) }}
  $s.Rate = 0
  $s.SetOutputToWaveFile($j.path, $fmt)
  $s.Speak($j.text)
  $s.Dispose()
}}
"""
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True)
    for s in scenes:
        with wave.open(str(s.audio)) as w:
            speech = w.getnframes() / w.getframerate()
        lead = 0.45
        minimum = 4.5 if s.kind in {"title", "end"} else 3.2
        s.duration = max(minimum, lead + speech + 0.75)
        s.extra["lead"] = lead


def build_audio(scenes: list[Scene], out: Path) -> None:
    rate = 22050
    with wave.open(str(out), "wb") as dst:
        dst.setnchannels(1)
        dst.setsampwidth(2)
        dst.setframerate(rate)
        for s in scenes:
            with wave.open(str(s.audio)) as src:
                data = src.readframes(src.getnframes())
            total = int(round(s.duration * FPS)) / FPS  # alinear con los cuadros de video
            lead = int(s.extra["lead"] * rate) * 2
            body = b"\x00" * lead + data
            needed = int(total * rate) * 2
            dst.writeframes(body[:needed] + b"\x00" * max(0, needed - len(body)))


# ---------------------------------------------------------------- 4. composición
def font(size, bold=False, serif=False, italic=False):
    if serif:
        names = ["georgiai.ttf" if italic else ("georgiab.ttf" if bold else "georgia.ttf")]
    else:
        names = ["segoeuib.ttf" if bold else "segoeui.ttf"]
    for name in names + ["DejaVuSans.ttf"]:
        for base in ("", "C:/Windows/Fonts/"):
            try:
                return ImageFont.truetype(base + name, size)
            except OSError:
                pass
    return ImageFont.load_default()


def branded_background() -> Image.Image:
    bg = Image.open(IMG / "cementerio.jpg").convert("RGB")
    scale = max(W / bg.width, H / bg.height)
    bg = bg.resize((int(bg.width * scale) + 1, int(bg.height * scale) + 1), Image.LANCZOS)
    top = (bg.height - H) // 3
    bg = bg.crop(((bg.width - W) // 2, top, (bg.width - W) // 2 + W, top + H)).filter(ImageFilter.GaussianBlur(6))
    img = Image.alpha_composite(bg.convert("RGBA"), Image.new("RGBA", (W, H), (20, 16, 14, 215)))
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse((W // 2 - 520, -420, W // 2 + 520, 520), fill=(*GOLD, 60))
    return Image.alpha_composite(img, glow.filter(ImageFilter.GaussianBlur(140)))


def centered(draw, y, text, fnt, fill):
    w = draw.textlength(text, font=fnt)
    draw.text(((W - w) / 2, y), text, font=fnt, fill=fill)


def title_card(subtitle_lines, kicker) -> Image.Image:
    img = branded_background()
    logo = Image.open(IMG / "logo-wordmark.png").convert("RGBA")
    logo = logo.resize((int(logo.width * 2), int(logo.height * 2)), Image.LANCZOS)
    img.alpha_composite(logo, ((W - logo.width) // 2, 250))
    d = ImageDraw.Draw(img)
    centered(d, 470, kicker, font(30, bold=True), GOLD)
    for i, line in enumerate(subtitle_lines):
        centered(d, 545 + i * 84, line, font(66, serif=True, italic=True), (255, 255, 255))
    d.line((W / 2 - 80, 780, W / 2 + 80, 780), fill=GOLD, width=3)
    return img.convert("RGB")


def caption_overlay(scene: Scene) -> Image.Image:
    over = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    if not scene.caption:
        return over
    d = ImageDraw.Draw(over)
    f_step, f_cap = font(30, bold=True), font(46, serif=True)
    pad = 34
    step_w = d.textlength(scene.step.upper(), font=f_step) + 44
    cap_w = d.textlength(scene.caption, font=f_cap)
    box_w = int(step_w + cap_w + pad * 3)
    x0, y1 = 70, H - 70
    y0 = y1 - 110
    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle((x0 + 6, y0 + 12, x0 + box_w + 6, y1 + 12), 26, fill=(0, 0, 0, 120))
    over = Image.alpha_composite(over, shadow.filter(ImageFilter.GaussianBlur(18)))
    d = ImageDraw.Draw(over)
    d.rounded_rectangle((x0, y0, x0 + box_w, y1), 26, fill=(*INK, 235))
    d.rounded_rectangle((x0 + pad, y0 + 30, x0 + pad + step_w, y1 - 30), 25, fill=GOLD)
    d.text((x0 + pad + 22, y0 + 33), scene.step.upper(), font=f_step, fill=INK)
    d.text((x0 + pad * 2 + step_w, y0 + 22), scene.caption, font=f_cap, fill=(255, 255, 255))
    return over


def phone_frame(screen_path: Path) -> Image.Image:
    img = branded_background()
    screen = Image.open(screen_path).convert("RGB")
    sh = 880
    sw = int(screen.width * sh / screen.height)
    screen = screen.resize((sw, sh), Image.LANCZOS)
    bezel = 22
    px, py = (W - sw) // 2 + 330, (H - sh) // 2 - 20
    body = (px - bezel, py - bezel, px + sw + bezel, py + sh + bezel)
    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle((body[0] + 10, body[1] + 30, body[2] + 10, body[3] + 30), 70,
                                             fill=(0, 0, 0, 170))
    img = Image.alpha_composite(img, shadow.filter(ImageFilter.GaussianBlur(40)))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle(body, 70, fill=(12, 12, 14), outline=(80, 80, 86), width=3)
    mask = Image.new("L", (sw, sh), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, sw, sh), 50, fill=255)
    img.paste(screen, (px, py), mask)
    d.rounded_rectangle((px + sw // 2 - 60, py + 12, px + sw // 2 + 60, py + 42), 15, fill=(12, 12, 14))
    # texto a la izquierda
    d.text((250, 400), "En cualquier", font=font(76, serif=True), fill=(255, 255, 255))
    d.text((250, 495), "celular", font=font(76, serif=True, italic=True), fill=GOLD)
    d.text((250, 620), "Sin aplicaciones: solo", font=font(36), fill=(225, 220, 212))
    d.text((250, 668), "apunta la cámara al QR.", font=font(36), fill=(225, 220, 212))
    return img.convert("RGB")


def ken_burns(base: Image.Image, t: float, scene: Scene) -> Image.Image:
    z = 1 + (scene.zoom - 1) * (t * t * (3 - 2 * t))  # suavizado
    cw, ch = W / z, H / z
    fx, fy = scene.focus
    cx = min(max(fx * W, cw / 2), W - cw / 2)
    cy = min(max(fy * H, ch / 2), H - ch / 2)
    # el centro se desplaza progresivamente desde el medio hacia el foco
    cx = W / 2 + (cx - W / 2) * min(1, (z - 1) / max(scene.zoom - 1, 1e-6))
    cy = H / 2 + (cy - H / 2) * min(1, (z - 1) / max(scene.zoom - 1, 1e-6))
    box = (cx - cw / 2, cy - ch / 2, cx + cw / 2, cy + ch / 2)
    return base.resize((W, H), Image.BILINEAR, box=box)


def render(scenes: list[Scene], audio: Path, out: Path) -> None:
    writer = imageio_ffmpeg.write_frames(
        str(out), (W, H), fps=FPS, codec="libx264", quality=None, bitrate=None, pix_fmt_out="yuv420p",
        audio_path=str(audio), audio_codec="aac",
        output_params=["-crf", "22", "-preset", "medium", "-movflags", "+faststart", "-b:a", "96k"],
        macro_block_size=8,
    )
    writer.send(None)
    prev_last: Image.Image | None = None
    fade = int(0.45 * FPS)
    total_frames = 0
    for s in scenes:
        if s.kind == "title":
            base = title_card(["Cómo crear un homenaje", "con código QR"], "TUTORIAL PASO A PASO")
            overlay = None
        elif s.kind == "end":
            base = title_card(["Recordar es una forma", "de volver a encontrarnos"], "CREA HOY SU HOMENAJE")
            overlay = None
        elif s.kind == "phone":
            base = phone_frame(s.image)
            overlay = caption_overlay(s)
        else:
            base = Image.open(s.image).convert("RGB")
            if base.size != (W, H):
                base = base.resize((W, H), Image.LANCZOS)
            overlay = caption_overlay(s)
        frames = int(round(s.duration * FPS))
        zoom_scene = s if s.kind == "shot" else Scene(narration="", zoom=1.03)
        frame = base
        for i in range(frames):
            t = i / max(frames - 1, 1)
            frame = ken_burns(base, t, zoom_scene)
            if overlay is not None:
                a = min(1.0, max(0.0, (i - fade * 0.6) / (fade * 0.8)))  # el rótulo entra tras la transición
                if a > 0:
                    with_caption = Image.alpha_composite(frame.convert("RGBA"), overlay).convert("RGB")
                    frame = with_caption if a >= 1 else Image.blend(frame, with_caption, a)
            if prev_last is not None and i < fade:
                frame = Image.blend(prev_last, frame, (i + 1) / fade)
            writer.send(frame.tobytes())
            total_frames += 1
        prev_last = frame
    # fundido final a negro
    black = Image.new("RGB", (W, H), (0, 0, 0))
    for i in range(int(0.8 * FPS)):
        writer.send(Image.blend(prev_last, black, (i + 1) / int(0.8 * FPS)).tobytes())
    writer.close()
    print(f"Video: {out}  ({(total_frames + int(0.8 * FPS)) / FPS:.1f} s)")


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="inmemoryof-video-"))
    shots = tmp / "shots"
    shots.mkdir()
    server = start_server(tmp)
    try:
        scenes = capture(shots)
    finally:
        server.shutdown()
    narrate(scenes, tmp)
    audio = tmp / "narracion.wav"
    build_audio(scenes, audio)
    _pad_audio(audio, 0.8)  # silencio para el fundido final a negro
    out = OUT_DIR / "inmemoryof-tutorial.mp4"
    render(scenes, audio, out)
    (OUT_DIR / "guion.md").write_text(
        "# Guion del video tutorial\n\n" + "\n".join(
            f"{i}. **{s.step or s.kind.title()}{' — ' + s.caption if s.caption else ''}** ({s.duration:.1f} s): {s.narration}"
            for i, s in enumerate(scenes, 1)) + "\n", encoding="utf-8")
    shutil.copy(shots / "01.png", OUT_DIR / "portada-video.png")
    shutil.rmtree(tmp, ignore_errors=True)


def _pad_audio(path: Path, seconds: float) -> None:
    with wave.open(str(path)) as r:
        params, data = r.getparams(), r.readframes(r.getnframes())
    with wave.open(str(path), "wb") as w:
        w.setparams(params)
        w.writeframes(data + b"\x00" * int(seconds * params.framerate) * params.sampwidth)


if __name__ == "__main__":
    main()
