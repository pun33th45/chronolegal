"""Light variants of the ChronoLegal logo for dark (structure navy) surfaces.

Navy ink -> structure foreground (#E8EDF4), slate tagline -> structure muted
(#9BA9BD), brass kept as is; alpha (anti-aliasing) unchanged.
usage (from frontend/): python scripts/logo_light_variant.py
"""
from PIL import Image

LIGHT = (0xE8, 0xED, 0xF4)
MUTED = (0x9B, 0xA9, 0xBD)


def recolour(src: str, dst: str) -> None:
    im = Image.open(src).convert('RGBA')
    px = im.load()
    w, h = im.size
    for y in range(h):
        for x in range(w):
            r, g, b, a = px[x, y]
            if a == 0:
                continue
            if r > b + 25:  # brass / gold: keep
                continue
            lum = (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255
            px[x, y] = (*(LIGHT if lum < 0.28 else MUTED), a)
    im.save(dst, optimize=True)
    print('wrote', dst)


if __name__ == '__main__':
    recolour('public/chronolegal-mark.png', 'public/chronolegal-mark-light.png')
    recolour('public/chronolegal-logo.png', 'public/chronolegal-logo-light.png')
