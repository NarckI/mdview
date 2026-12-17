"""Run with Python and Pillow on a system with Lato installed."""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

out = Path(__file__).resolve().parent
logo = Image.open(out.parents[1] / "packaging/mdview.png").convert("RGBA")
ink = "#0d1117"
icon = Image.new("RGB", (512, 512), ink)
# Play supplies the outside mask. Keep the original glyph on a full background.
icon.paste(logo.crop((64, 128, 448, 384)), (64, 128))
icon.convert("RGBA").save(out / "icon.png")

banner = Image.new("RGB", (1024, 500), "#142339")
draw = ImageDraw.Draw(banner)
for x in range(24, 1024, 32):
    for y in range(10, 500, 32):
        if x < 360 or y < 110 or y > 390:
            draw.ellipse((x, y, x + 2, y + 2), fill="#304765")
mark = logo.resize((256, 256), Image.Resampling.LANCZOS)
banner.paste(mark, (102, 122), mark)
draw.text((406, 130), "mdview", font=ImageFont.truetype("Lato-Heavy.ttf", 112), fill="white")
draw.text((412, 280), "Read and edit Markdown", font=ImageFont.truetype("Lato-Regular.ttf", 42), fill="#a8d1ff")
banner.save(out / "feature.png")
