"""
Makes six small photos of price boards for Lab 8, with the notes that a phone writes into every photo (EXIF).

    python tools/make_photos.py <folder>          needs Pillow

Everything is invented: the pictures, the phone, the times and the agent. The place of a photo is the place of its market in
WFP's price file (Kabuga, Kiyanzi, Kivuruga), except for the last one: a point 1.4 km north of the market of Kabuga.
"""
import sys
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageDraw

MARKETS = {"kabuga": (-2.69, 29.85), "kiyanzi": (-2.35, 30.76), "kivuruga": (-2.16, 29.39)}
PHOTOS = [("2026/12-21-kabuga-1.jpg", "kabuga", "2026:12:21 08:12:40"), ("2026/12-21-kiyanzi-1.jpg", "kiyanzi", "2026:12:21 08:55:03"),
          ("2026/12-21-kivuruga-1.jpg", "kivuruga", "2026:12:21 09:20:31"), ("2026/12-23-kabuga-1.jpg", "kabuga", "2026:12:23 08:09:12"),
          ("2026/12-23-kiyanzi-1.jpg", "kiyanzi", "2026:12:23 08:51:47"), ("2026/12-23-kabuga-2.jpg", None, "2026:12:23 20:47:55")]


def degrees(value):
    value = abs(value)
    whole, rest = int(value), (value - int(value)) * 60
    return (float(whole), float(int(rest)), round((rest - int(rest)) * 60, 2))


def main():
    folder = Path(sys.argv[1])
    for name, market, when in PHOTOS:
        lat, lon = MARKETS[market] if market else (MARKETS["kabuga"][0] + 1.4 / 111.2, MARKETS["kabuga"][1])
        picture = Image.new("RGB", (96, 64), (38, 70, 50))
        draw = ImageDraw.Draw(picture)
        for y in (14, 28, 42):                           # three lines of "chalk"
            draw.line((12, y, 84, y), fill=(230, 230, 220), width=3)
        notes = picture.getexif()
        notes[0x0110] = "Example Phone 7"                # the model
        notes[0x0132] = when                             # date and time
        notes[0x8825] = {1: "S", 2: degrees(lat), 3: "E", 4: degrees(lon)}
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        picture.save(path, "JPEG", quality=60, exif=notes)
        print(path.stat().st_size, "bytes", name, datetime.strptime(when, "%Y:%m:%d %H:%M:%S"))


if __name__ == "__main__":
    main()
