"""Build assets/icons/logo.icns from logo.png for the macOS app bundle.

Development dependency only (Pillow). PyInstaller picks the .icns up via
--icon on macOS builds; macOS Icon Services accepts PNG-compressed icon
slots, so no Apple-format conversion is needed. Re-run after replacing the
logo:

    .venv\\Scripts\\python.exe scripts\\make_icns.py
"""

import struct
from pathlib import Path

from PIL import Image

SRC = Path(__file__).resolve().parent.parent / "assets" / "icons" / "logo.png"
DST = SRC.with_name("logo.icns")

# (icns OSType, pixel size) slots. ic07/ic08/ic09 are the standard 128/256/
# 512 Retina ladder; icp4/icp5 cover the 16/32 small sizes.
SLOTS = [
    ("icp4", 16),
    ("icp5", 32),
    ("ic07", 128),
    ("ic08", 256),
    ("ic09", 512),
]


def main():
    logo = Image.open(SRC).convert("RGBA")

    entries = []
    for ostype, size in SLOTS:
        resized = logo.resize((size, size), Image.LANCZOS)
        import io
        buf = io.BytesIO()
        resized.save(buf, format="PNG", optimize=True)
        png = buf.getvalue()
        entries.append(ostype.encode("ascii") + struct.pack(">I", len(png) + 8) + png)

    body = b"".join(entries)
    DST.write_bytes(b"icns" + struct.pack(">I", len(body) + 8) + body)
    print(f"Wrote {DST} ({DST.stat().st_size} bytes, {len(SLOTS)} slots)")


if __name__ == "__main__":
    main()