"""Generate crisp PNG PWA icons and favicon.svg from Messora's forest/emerald cloche mark."""
from pathlib import Path
from PIL import Image, ImageDraw

OUT_DIR = Path(__file__).resolve().parents[2] / "frontend" / "public"


def draw_messora_icon(size: int, maskable: bool = False) -> Image.Image:
    forest = (15, 61, 46, 255)      # #0F3D2E
    emerald = (22, 163, 74, 255)    # #16A34A
    mint = (134, 239, 172, 255)     # #86EFAC
    white = (255, 255, 255, 255)

    img = Image.new("RGBA", (size, size), forest if maskable else (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    if not maskable:
        radius = int(size * 0.22)
        draw.rounded_rectangle([0, 0, size - 1, size - 1], radius=radius, fill=forest)

    pad = int(size * (0.18 if maskable else 0.12))
    w = size - 2 * pad
    cx = size // 2

    # Top cloche knob
    knob_r = max(3, int(w * 0.075))
    knob_y = pad + int(w * 0.14)
    draw.ellipse([cx - knob_r, knob_y - knob_r, cx + knob_r, knob_y + knob_r], fill=mint)

    # Cloche dome (half circle)
    dome_top = knob_y + int(knob_r * 0.5)
    dome_left = pad + int(w * 0.10)
    dome_right = size - pad - int(w * 0.10)
    dome_bottom = pad + int(w * 0.64)
    draw.pieslice([dome_left, dome_top, dome_right, dome_bottom + (dome_bottom - dome_top)], 180, 360, fill=emerald)

    # Thali base plate
    plate_top = dome_bottom + int(w * 0.04)
    plate_bottom = plate_top + int(w * 0.15)
    draw.rounded_rectangle(
        [pad + int(w * 0.04), plate_top, size - pad - int(w * 0.04), plate_bottom],
        radius=max(3, int(w * 0.06)),
        fill=white,
    )

    # Accent tray underline
    tray_top = plate_bottom + int(w * 0.05)
    tray_bottom = tray_top + max(3, int(w * 0.055))
    draw.rounded_rectangle(
        [pad + int(w * 0.22), tray_top, size - pad - int(w * 0.22), tray_bottom],
        radius=max(2, int(w * 0.03)),
        fill=mint,
    )
    return img


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    draw_messora_icon(192).save(OUT_DIR / "pwa-192x192.png", format="PNG")
    draw_messora_icon(512).save(OUT_DIR / "pwa-512x512.png", format="PNG")
    draw_messora_icon(512, maskable=True).save(OUT_DIR / "pwa-maskable-512x512.png", format="PNG")
    draw_messora_icon(180).save(OUT_DIR / "apple-touch-icon-180x180.png", format="PNG")
    (OUT_DIR / "favicon.svg").write_text(
        (OUT_DIR / "icon.svg").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    print(f"Generated PWA icons in {OUT_DIR}")


if __name__ == "__main__":
    main()
