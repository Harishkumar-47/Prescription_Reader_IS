"""Create a labeled layout exercise. No patient data or prescribing instructions."""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

NAMES = ("Metformin", "Atorvastatin", "Levothyroxine", "Amoxicillin", "Losartan",
         "Cetirizine", "Amlodipine", "Telmisartan", "Paracetamol", "Baclofen",
         "Folic Acid", "Azithrocin")


def fixture():
    page = Image.new("RGB", (900, 1720), "white")
    pen = ImageDraw.Draw(page)
    font = ImageFont.truetype("DejaVuSans.ttf", 32)
    small = ImageFont.truetype("DejaVuSans.ttf", 23)
    pen.text((45, 24), "SYNTHETIC OCR TEST    /    NOT A PRESCRIPTION", font=small, fill="black")
    for i, name in enumerate(NAMES):
        y = 85 + 134*i
        for x, label in [(52, f"{i+1})"), (150, name), (720, "Sample")]:
            pen.text((x,y), label, font=font, fill="#162445")
        pen.text((150,y+54), "Practice only",font=small,fill="#445566")
    return page


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with args.output.open("xb") as stream:
        fixture().save(stream, format="PNG")
