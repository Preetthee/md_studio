"""One-off icon conversion: SVG pack -> tinted PNGs in assets/icons.

Development dependency only (svglib + reportlab + Pillow); the app itself
only needs Pillow at runtime. Re-run after replacing icons in the source
folder:

    .venv\\Scripts\\python.exe scripts\\convert_icons.py
"""

from pathlib import Path
import io
import re

from PIL import Image
from reportlab.graphics import renderPM
from svglib.svglib import svg2rlg

SRC = Path(r"C:\Users\Preetthee\Downloads\icons")
DST = Path(__file__).resolve().parent.parent / "assets" / "icons"
SIZE = 96  # 2x+ the largest display size, so icons stay crisp on HiDPI
ICON_COLOR = "#e6eaf2"  # matches PALETTE["text"]; tinted further at runtime

# Source file -> bundled asset name.
NAMES = {
    "metastudio-logo.svg": "logo.png",
    "Dashboard.svg": "dashboard.png",
    "File Explorer.svg": "explorer.png",
    "Metadata Viewer.svg": "viewer.png",
    "Metadata Editor.svg": "editor.png",
    "Monitor.svg": "monitor.png",
    "History.svg": "history.png",
    "Settings.svg": "settings.png",
    "Image.svg": "image.png",
    "Video.svg": "video.png",
    "generic file.svg": "file.png",
}


def normalize(svg_text: str) -> str:
    """Force every paint color to black and ensure explicit width/height.

    svglib rasterizes inconsistently with CSS style attributes, arbitrary
    fill colors, and viewBox-only sizing, so normalize before parsing:
    - fills/strokes other than "none" become #000000 (luminance inversion
      later needs predictable darkness)
    - viewBox-only SVGs get width/height derived from the viewBox
    """
    svg_text = re.sub(r'fill="(?!none")[^"]*"', 'fill="#000000"', svg_text)
    svg_text = re.sub(r'stroke="(?!none)[^"]*"', 'stroke="#000000"', svg_text)
    svg_text = re.sub(r'fill:\s*#[0-9A-Fa-f]{3,8}', "fill: #000000", svg_text)

    # CSS style attributes confuse svglib sizing (e.g. "width: 1em" -> 12pt).
    svg_text = re.sub(r'\s+style="[^"]*"', "", svg_text)

    # lxml rejects a str input that carries an encoding declaration.
    svg_text = re.sub(r"\s*<\?xml[^?]*\?>", "", svg_text, count=1)

    # Match the real <svg ...> tag: a leading comment ends with "-->",
    # which would confuse a naive split on ">".
    tag_match = re.search(r"<svg\b[^>]*>", svg_text)
    if tag_match and "width=" not in tag_match.group(0):
        viewBox = re.search(r'viewBox="([\d.\-\s]+)"', tag_match.group(0))
        if viewBox:
            parts = viewBox.group(1).split()
            width, height = float(parts[2]), float(parts[3])
            svg_text = svg_text.replace(
                "<svg", f'<svg width="{width}" height="{height}"', 1
            )
    return svg_text


def convert(src: Path, dst: Path) -> None:
    drawing = svg2rlg(io.StringIO(normalize(src.read_text(encoding="utf-8"))))
    if drawing is None:
        raise ValueError(f"{src.name}: svglib could not parse the file")

    # Render at the drawing's native size, then resize with Pillow.
    # (drawing.scale() does not resize the canvas, so scaling up would
    # draw the content outside it and produce a blank image.)
    tmp = dst.with_suffix(".tmp.png")
    renderPM.drawToFile(drawing, str(tmp), fmt="PNG")

    img = Image.open(tmp)
    scale = SIZE / max(img.width, img.height)
    img = img.resize(
        (max(1, round(img.width * scale)), max(1, round(img.height * scale))),
        Image.LANCZOS,
    )
    if img.mode == "RGBA":
        alpha = img.getchannel("A")
        # renderPM sometimes emits opaque white instead of transparency.
        if alpha.getextrema()[0] == 255:
            alpha = img.convert("L").point(lambda v: 255 - v)
    else:
        # Black art on white background: luminance becomes alpha.
        alpha = img.convert("L").point(lambda v: 255 - v)

    out = Image.new("RGBA", img.size, ICON_COLOR)
    out.putalpha(alpha)
    out.save(dst)
    tmp.unlink()

    # Sanity check: the icon must not be blank.
    if alpha.getextrema()[1] == 0:
        raise ValueError(f"{src.name}: converted icon is blank")


def main() -> None:
    DST.mkdir(parents=True, exist_ok=True)
    for src_name, dst_name in NAMES.items():
        src = SRC / src_name
        if not src.exists():
            print(f"MISSING  {src_name}")
            continue
        convert(src, DST / dst_name)
        print(f"OK       {dst_name}")


if __name__ == "__main__":
    main()