"""Gera o ícone do app (PNG, ICO e ICNS se possível) com o Pillow."""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

HERE = Path(__file__).resolve().parent


def draw(size=1024):
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    r = int(size * 0.22)
    d.rounded_rectangle([0, 0, size - 1, size - 1], r, fill=(11, 13, 18, 255))
    # brilho
    glow = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse([size * .2, size * .2, size * .8, size * .8], fill=(245, 197, 24, 110))
    im = Image.alpha_composite(im, glow.filter(ImageFilter.GaussianBlur(size * .08)))
    d = ImageDraw.Draw(im)
    c, s = size / 2, size * 0.34
    # estrela de 4 pontas (a "lâmpada do gênio")
    pts = [(c, c - s), (c + s * .22, c - s * .22), (c + s, c), (c + s * .22, c + s * .22),
           (c, c + s), (c - s * .22, c + s * .22), (c - s, c), (c - s * .22, c - s * .22)]
    d.polygon(pts, fill=(245, 197, 24, 255))
    d.ellipse([c - s * .12, c - s * .12, c + s * .12, c + s * .12], fill=(255, 245, 200, 255))
    return im


def main():
    im = draw()
    im.save(HERE / "icon.png")
    im.save(HERE / "icon.ico", sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    try:
        im.save(HERE / "icon.icns")
    except Exception as e:  # noqa: BLE001 - ICNS é só para Mac
        print("ICNS não gerado:", e)
    print("ícones gerados em", HERE)


if __name__ == "__main__":
    main()
