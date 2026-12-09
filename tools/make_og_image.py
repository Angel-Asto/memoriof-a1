"""Genera app/static/img/og-image.jpg (imagen al compartir el sitio en redes)."""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
IMG = ROOT / "app" / "static" / "img"
W, H = 1200, 630


def font(names, size):
    for n in names:
        try:
            return ImageFont.truetype(n, size)
        except OSError:
            continue
    return ImageFont.load_default()


def main():
    bg = Image.open(IMG / "cementerio.jpg").convert("RGB")
    scale = max(W / bg.width, H / bg.height)
    bg = bg.resize((int(bg.width * scale), int(bg.height * scale)), Image.LANCZOS)
    top = (bg.height - H) // 3
    bg = bg.crop(((bg.width - W) // 2, top, (bg.width - W) // 2 + W, top + H)).filter(ImageFilter.GaussianBlur(3))
    overlay = Image.new("RGBA", (W, H), (20, 16, 14, 205))
    img = Image.alpha_composite(bg.convert("RGBA"), overlay)

    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse((W // 2 - 330, -260, W // 2 + 330, 330), fill=(224, 194, 122, 70))
    img = Image.alpha_composite(img, glow.filter(ImageFilter.GaussianBlur(90)))

    logo = Image.open(IMG / "logo-wordmark.png").convert("RGBA")
    logo = logo.resize((int(logo.width * 1.25), int(logo.height * 1.25)), Image.LANCZOS)
    img.alpha_composite(logo, ((W - logo.width) // 2, 120))

    d = ImageDraw.Draw(img)
    serif = font(["georgiai.ttf", "C:/Windows/Fonts/georgiai.ttf", "DejaVuSerif-Italic.ttf"], 50)
    sans = font(["segoeui.ttf", "C:/Windows/Fonts/segoeui.ttf", "DejaVuSans.ttf"], 27)
    gold = (224, 194, 122)
    for i, line in enumerate(["“Recordar es una forma de", "volver a encontrarnos”"]):
        w = d.textlength(line, font=serif)
        d.text(((W - w) / 2, 270 + i * 66), line, font=serif, fill=(255, 255, 255))
    sub = "Homenajes digitales con código QR para personas y mascotas"
    d.text(((W - d.textlength(sub, font=sans)) / 2, 440), sub, font=sans, fill=gold)
    d.line((W / 2 - 60, 510, W / 2 + 60, 510), fill=gold, width=2)
    img.convert("RGB").save(IMG / "og-image.jpg", quality=88, optimize=True)
    print("og-image.jpg generado")


if __name__ == "__main__":
    main()
