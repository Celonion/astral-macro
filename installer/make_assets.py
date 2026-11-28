from PIL import Image, ImageDraw, ImageFilter
import math, os
OUT = "src/AstralMacro/.runtime/assets"
os.makedirs(OUT, exist_ok=True)
N = 1024
def grad(size, c1, c2):
    im = Image.new("RGB", (size, size))
    px = im.load()
    for y in range(size):
        for x in range(size):
            t = (x + y) / (2 * size - 2)
            px[x, y] = tuple(int(c1[i] + (c2[i] - c1[i]) * t) for i in range(3))
    return im
def star(draw, cx, cy, R, r, fill):
    pts = []
    for i in range(8):
        a = math.pi / 4 * i - math.pi / 2
        rad = R if i % 2 == 0 else r
        pts.append((cx + rad * math.cos(a), cy + rad * math.sin(a)))
    draw.polygon(pts, fill=fill)
def make():
    bg = grad(N, (124, 58, 237), (14, 165, 233))
    mask = Image.new("L", (N, N), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, N - 1, N - 1), radius=int(N * 0.23), fill=255)
    tile = Image.new("RGBA", (N, N), (0, 0, 0, 0))
    # тёмная подложка + градиентная рамка
    inner = Image.new("RGB", (N, N), (12, 12, 32))
    border = int(N * 0.035)
    m2 = Image.new("L", (N, N), 0)
    ImageDraw.Draw(m2).rounded_rectangle((border, border, N - 1 - border, N - 1 - border), radius=int(N * 0.20), fill=255)
    base = Image.composite(inner, bg, m2)
    tile.paste(base, (0, 0), mask)
    # свечение
    glow = Image.new("RGBA", (N, N), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    star(gd, N / 2, N / 2, N * 0.40, N * 0.10, (167, 139, 250, 255))
    glow = glow.filter(ImageFilter.GaussianBlur(N * 0.04))
    tile = Image.alpha_composite(tile, glow)
    d = ImageDraw.Draw(tile)
    star(d, N / 2, N / 2, N * 0.36, N * 0.085, (255, 255, 255, 255))
    star(d, N * 0.74, N * 0.27, N * 0.10, N * 0.028, (34, 211, 238, 255))
    star(d, N * 0.25, N * 0.76, N * 0.065, N * 0.018, (244, 114, 182, 255))
    return tile
t = make()
for s in (64, 44):
    t.resize((s, s), Image.LANCZOS).save(f"{OUT}/logo_{s}.png")
t.resize((256, 256), Image.LANCZOS).save(f"{OUT}/logo_256.png")
sizes = [256, 128, 64, 48, 32, 24, 16]
t.save(f"{OUT}/astral.ico", sizes=[(s, s) for s in sizes])
t.resize((512, 512), Image.LANCZOS).save("docs/logo_preview.png")
print(os.listdir(OUT))
