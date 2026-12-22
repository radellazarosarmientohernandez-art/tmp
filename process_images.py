#!/usr/bin/env python3
"""Procesa fotos de pending/: conserva los muebles y sustituye el fondo.

Requiere Pillow y rembg. Las imágenes originales nunca se modifican.
"""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter
from rembg import remove, new_session
import io
import statistics

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "pending"
DEST = ROOT / "done"
SIZE = (1600, 1200)
EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}


def make_room(size=SIZE):
    w, h = size
    im = Image.new("RGB", size, "#d9dce0")
    px = im.load()
    split = int(h * .70)
    top, bottom = (226, 229, 232), (190, 196, 202)
    for y in range(split):
        t = y / max(1, split - 1)
        c = tuple(round(top[i] * (1-t) + bottom[i] * t) for i in range(3))
        for x in range(w):
            px[x, y] = c
    for y in range(split, h):
        t = (y - split) / (h - split)
        c = (int(190-18*t), int(177-15*t), int(157-13*t))
        for x in range(w):
            px[x, y] = c
    d = ImageDraw.Draw(im)
    d.rectangle((0, split-8, w, split+5), fill="#f1f0ed")
    d.rectangle((0, split+5, w, split+13), fill="#aaa39a")
    d.rectangle((75, 85, 420, split-35), fill="#f5f4f0", outline="#aaaeb1", width=10)
    d.rectangle((90, 100, 405, split-50), fill="#b8d0d8")
    d.rectangle((240, 100, 253, split-50), fill="#f5f4f0")
    d.rectangle((90, 285, 405, 298), fill="#f5f4f0")
    rug = Image.new("RGBA", size, (0, 0, 0, 0))
    ImageDraw.Draw(rug).ellipse((120, 720, 1480, 1190), fill=(0, 0, 0, 38))
    rug = rug.filter(ImageFilter.GaussianBlur(24))
    im = Image.alpha_composite(im.convert("RGBA"), rug)
    d = ImageDraw.Draw(im)
    d.ellipse((110, 700, 1490, 1165), fill="#d4cec3", outline="#bcb4a8", width=5)
    d.ellipse((145, 730, 1455, 1135), outline="#e8e3da", width=5)
    for y in range(split+70, h, 105):
        d.line((0, y, w, y+8), fill="#b3a895", width=2)
    for x in range(80, w, 250):
        d.line((x, split+15, x-30, h), fill="#b3a895", width=2)
    return im


def color_name(rgb):
    r, g, b = rgb
    if max(r, g, b)-min(r, g, b) < 22:
        if sum((r, g, b))/3 < 65: return "negro"
        if sum((r, g, b))/3 < 145: return "gris oscuro"
        return "gris claro"
    if r > g*1.18 and r > b*1.18: return "rojizo o marrón"
    if r > g*1.10 and g > b*1.10: return "beige o marrón claro"
    if g > r*1.12 and g > b*1.08: return "verde"
    if b > r*1.12 and b > g*1.05: return "azul"
    return "tono mixto"


def as_rgba(result):
    # rembg devuelve PIL.Image cuando recibe PIL.Image en versiones recientes;
    # versiones anteriores pueden devolver bytes.
    if isinstance(result, Image.Image):
        return result.convert("RGBA")
    if isinstance(result, (bytes, bytearray)):
        return Image.open(io.BytesIO(result)).convert("RGBA")
    raise TypeError(f"Tipo de resultado inesperado de rembg: {type(result)!r}")


def main():
    if not SOURCE.is_dir():
        raise SystemExit("No existe la carpeta pending/.")
    DEST.mkdir(exist_ok=True)
    files = sorted(p for p in SOURCE.iterdir() if p.suffix.lower() in EXTENSIONS)
    if not files:
        raise SystemExit("No hay imágenes compatibles en pending/.")

    session = new_session("u2net")
    success = 0
    for path in files:
        print(f"Procesando: {path.name}", flush=True)
        try:
            with Image.open(path) as source_image:
                original = source_image.convert("RGB")
            # Se desactiva alpha_matting: evita la descomposición Cholesky
            # problemática y los avisos de rendimiento observados en Actions.
            result = remove(original, session=session)
            fg = as_rgba(result)
            alpha = fg.getchannel("A")
            bbox = alpha.getbbox()
            if not bbox:
                print(f"OMITIDA (máscara vacía): {path.name}")
                continue
            fg = fg.crop(bbox)

            max_w, max_h = 1480, 930
            scale = min(max_w / fg.width, max_h / fg.height, 1.0)
            fg = fg.resize(
                (max(1, round(fg.width*scale)), max(1, round(fg.height*scale))),
                Image.Resampling.LANCZOS
            )
            x = (SIZE[0] - fg.width)//2
            y = SIZE[1] - fg.height - 95
            room = make_room().convert("RGBA")

            shadow = Image.new("RGBA", fg.size, (25, 23, 20, 0))
            shadow.putalpha(
                fg.getchannel("A").filter(ImageFilter.GaussianBlur(22))
                .point(lambda v: int(v*.22))
            )
            room.alpha_composite(shadow, (x+12, y+22))
            room.alpha_composite(fg, (x, y))

            out = DEST / (path.stem + ".jpg")
            room.convert("RGB").save(out, "JPEG", quality=94, optimize=True)

            pix, mask = fg.convert("RGB"), fg.getchannel("A")
            samples = [
                pix.getpixel((xx, yy))
                for yy in range(0, pix.height, max(1, pix.height//80))
                for xx in range(0, pix.width, max(1, pix.width//80))
                if mask.getpixel((xx, yy)) > 220
            ]
            tone = "tono no determinado"
            if samples:
                med = tuple(int(statistics.median(c[i] for c in samples)) for i in range(3))
                tone = color_name(med)
            description = (
                f"Juego de muebles tapizados en tonos {tone}. "
                "La fotografía muestra el conjunto completo; el estilo y los detalles "
                "de cada pieza pueden apreciarse directamente en la imagen."
            )
            (DEST / (path.stem + ".txt")).write_text(description + "\n", encoding="utf-8")
            success += 1
            print(f"OK: {out.name} y {path.stem}.txt", flush=True)
        except Exception as exc:
            print(f"ERROR en {path.name}: {exc}", flush=True)

    print(f"\nProceso terminado: {success} de {len(files)} imágenes procesadas.")
    if success == 0:
        raise SystemExit("No se pudo procesar ninguna imagen.")


if __name__ == "__main__":
    main()
