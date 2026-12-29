"""Generate trimmed Messora app logos, favicons, and PWA icons from messora-logo.png."""
from pathlib import Path
from PIL import Image

PUBLIC_DIR = Path(__file__).resolve().parents[1] / "public"
SRC_LOGO = PUBLIC_DIR / "messora-logo.png"
BG_HEX = (250, 251, 249, 255)  # #FAFBF9
BG_RGB = (250, 251, 249)


def find_ink_bbox(img: Image.Image, *, y_min: int, y_max: int) -> tuple[int, int, int, int]:
    px = img.load()
    w, h = img.size
    xs: list[int] = []
    ys: list[int] = []
    for y in range(max(0, y_min), min(h, y_max)):
        for x in range(w):
            r, g, b, a = px[x, y]
            # Exclude zero-alpha and stray faint corner anti-aliasing dust
            if a > 20 and (r < 245 or g < 245 or b < 245):
                xs.append(x)
                ys.append(y)
    return (min(xs), min(ys), max(xs) + 1, max(ys) + 1)


def fit_on_canvas(
    foreground: Image.Image,
    *,
    canvas_size: int,
    max_ratio: float,
    bg_color: tuple[int, int, int, int] | None,
) -> Image.Image:
    target = int(round(canvas_size * max_ratio))
    fg = foreground.copy()
    fg.thumbnail((target, target), Image.Resampling.LANCZOS)
    canvas = Image.new("RGBA", (canvas_size, canvas_size), bg_color or (0, 0, 0, 0))
    offset = ((canvas_size - fg.width) // 2, (canvas_size - fg.height) // 2)
    canvas.paste(fg, offset, fg)
    return canvas


def main() -> None:
    if not SRC_LOGO.exists():
        raise FileNotFoundError(f"Source logo not found at {SRC_LOGO}")

    src = Image.open(SRC_LOGO).convert("RGBA")

    # 1. Crop full lockup (cloche + leaf + "Messora" wordmark), clearing exterior stray pixels
    full_bbox = find_ink_bbox(src, y_min=100, y_max=900)
    full_raw = src.crop(full_bbox)
    # Remove any faint semi-transparent white noise outside main lockup ink if present
    full_px = full_raw.load()
    for y in range(full_raw.height):
        for x in range(full_raw.width):
            r, g, b, a = full_px[x, y]
            if a < 15:
                full_px[x, y] = (0, 0, 0, 0)

    # Save logo-full.png (max height 256px, transparent)
    scale = min(1.0, 256.0 / full_raw.height)
    full_resized = full_raw.resize(
        (max(1, round(full_raw.width * scale)), max(1, round(full_raw.height * scale))),
        Image.Resampling.LANCZOS,
    )
    full_resized.save(PUBLIC_DIR / "logo-full.png", format="PNG", optimize=True)

    # 2. Crop ONLY cloche + leaf emblem (above the wordmark gap around y=665)
    mark_bbox = find_ink_bbox(src, y_min=100, y_max=665)
    mark_raw = src.crop(mark_bbox)
    mark_256 = fit_on_canvas(mark_raw, canvas_size=256, max_ratio=0.92, bg_color=None)
    mark_256.save(PUBLIC_DIR / "logo-mark.png", format="PNG", optimize=True)

    # 3. Favicons from cloche + leaf mark
    fav_32 = fit_on_canvas(mark_raw, canvas_size=32, max_ratio=0.90, bg_color=None)
    fav_32.save(PUBLIC_DIR / "favicon-32x32.png", format="PNG", optimize=True)
    fav_64 = fit_on_canvas(mark_raw, canvas_size=64, max_ratio=0.92, bg_color=None)
    fav_64.save(PUBLIC_DIR / "favicon.ico", format="ICO", sizes=[(16, 16), (32, 32), (48, 48)])

    # 4. PWA standard icons (~14% padding each side -> 72% foreground box) on #FAFBF9
    pwa_192 = fit_on_canvas(full_raw, canvas_size=192, max_ratio=0.72, bg_color=BG_HEX)
    pwa_192.save(PUBLIC_DIR / "pwa-192x192.png", format="PNG", optimize=True)

    pwa_512 = fit_on_canvas(full_raw, canvas_size=512, max_ratio=0.72, bg_color=BG_HEX)
    pwa_512.save(PUBLIC_DIR / "pwa-512x512.png", format="PNG", optimize=True)

    # 5. PWA maskable icon: strictly inside inner 60% safe zone on solid #FAFBF9
    pwa_mask = fit_on_canvas(full_raw, canvas_size=512, max_ratio=0.60, bg_color=BG_HEX).convert("RGB")
    pwa_mask.save(PUBLIC_DIR / "pwa-maskable-512x512.png", format="PNG", optimize=True)

    # 6. Apple Touch Icon (180x180, opaque solid #FAFBF9 background)
    apple_180 = fit_on_canvas(full_raw, canvas_size=180, max_ratio=0.72, bg_color=BG_HEX).convert("RGB")
    apple_180.save(PUBLIC_DIR / "apple-touch-icon-180x180.png", format="PNG", optimize=True)

    generated = [
        "messora-logo.png",
        "logo-full.png",
        "logo-mark.png",
        "favicon-32x32.png",
        "favicon.ico",
        "pwa-192x192.png",
        "pwa-512x512.png",
        "pwa-maskable-512x512.png",
        "apple-touch-icon-180x180.png",
    ]
    for name in generated:
        p = PUBLIC_DIR / name
        if p.suffix == ".ico":
            im = Image.open(p)
            print(f"{name:28s} | {im.size[0]}x{im.size[1]} | {p.stat().st_size} bytes")
        else:
            im = Image.open(p)
            print(f"{name:28s} | {im.size[0]}x{im.size[1]} ({im.mode}) | {p.stat().st_size} bytes")


if __name__ == "__main__":
    main()
