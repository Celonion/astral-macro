import struct, io, sys
from PIL import Image
src, out = sys.argv[1], sys.argv[2]
base = Image.open(src).convert("RGBA")
def dib(sz):
    im = base.resize((sz, sz), Image.LANCZOS)
    px = im.load()
    hdr = struct.pack("<IiiHHIIiiII", 40, sz, sz * 2, 1, 32, 0, sz * sz * 4, 0, 0, 0, 0)
    rows = bytearray()
    for y in range(sz - 1, -1, -1):
        for x in range(sz):
            r, g, b, a = px[x, y]
            rows += bytes((b, g, r, a))
    mask = bytes(((sz + 31) // 32) * 4 * sz)
    return hdr + bytes(rows) + mask
def png(sz):
    bio = io.BytesIO(); base.resize((sz, sz), Image.LANCZOS).save(bio, "PNG"); return bio.getvalue()
imgs = [(256, png(256))] + [(s, dib(s)) for s in (48, 32, 24, 16)]
grp = struct.pack("<HHH", 0, 1, len(imgs))
for i, (s, d) in enumerate(imgs, 1):
    grp += struct.pack("<BBBBHHIH", 0 if s == 256 else s, 0 if s == 256 else s, 0, 0, 1, 32, len(d), i)
n = len(imgs)
# --- раскладка ресурсов
def dir_(entries, named=0):
    b = struct.pack("<IIHHHH", 0, 0, 0, 0, named, len(entries))
    for k, off in entries: b += struct.pack("<II", k, off)
    return b
HIGH = 0x80000000
off = 16 + 2 * 8                      # root: ICON(3), GROUP(14)
icon_dir = off; off += 16 + n * 8
grp_dir = off; off += 16 + 8
lang_dirs = []                        # по одной на ресурс (n иконок + 1 группа)
for _ in range(n + 1): lang_dirs.append(off); off += 16 + 8
entries_at = []
for _ in range(n + 1): entries_at.append(off); off += 16
blobs = []
for d in [x[1] for x in imgs] + [grp]:
    off = (off + 3) & ~3; blobs.append(off); off += len(d)
total = off
buf = bytearray(total)
def put(o, b): buf[o:o + len(b)] = b
put(0, dir_([(3, HIGH | icon_dir), (14, HIGH | grp_dir)]))
put(icon_dir, dir_([(i + 1, HIGH | lang_dirs[i]) for i in range(n)]))
put(grp_dir, dir_([(1, HIGH | lang_dirs[n])]))
for i, ld in enumerate(lang_dirs): put(ld, dir_([(0x0409, entries_at[i])]))
relocs = []
datas = [x[1] for x in imgs] + [grp]
for i, e in enumerate(entries_at):
    put(e, struct.pack("<IIII", blobs[i], len(datas[i]), 0, 0))
    relocs.append(e)                   # поле OffsetToData требует релокации ADDR32NB
    put(blobs[i], datas[i])
# --- COFF
rs_off = 20 + 40
reloc_off = rs_off + total
sym_off = reloc_off + 10 * len(relocs)
coff = struct.pack("<HHIIIHH", 0x8664, 1, 0, sym_off, 1, 0, 0)
sec = struct.pack("<8sIIIIIIHHI", b".rsrc", 0, 0, total, rs_off, reloc_off, 0, len(relocs), 0, 0x40000040)
rel = b"".join(struct.pack("<IIH", r, 0, 3) for r in relocs)
sym = struct.pack("<8sIhHBB", b".rsrc", 0, 1, 0, 3, 0)
open(out, "wb").write(coff + sec + bytes(buf) + rel + sym + struct.pack("<I", 4))
print("syso", len(coff + sec + bytes(buf) + rel + sym) , "bytes")
