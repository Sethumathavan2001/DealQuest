"""
Generate Dealquest's brand assets and product illustrations with Pillow.

    python scripts/generate_images.py

Writes:
    static/img/logo.png, static/img/favicon.png      (the "DQ" logo)
    core/seed_images/<key>.png                        (product images used by seed_demo)

Everything is drawn with simple shapes at 2x size and downscaled for smooth edges.
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
SEED_DIR = ROOT / "core" / "seed_images"
STATIC_IMG = ROOT / "static" / "img"

W, H = 1600, 1200  # drawn at 2x, saved at 800x600
BRAND_A, BRAND_B = (255, 138, 61), (232, 51, 111)


# ---------------------------------------------------------------- helpers

def font(size, bold=True):
    names = ["seguibl.ttf", "ariblk.ttf", "arialbd.ttf"] if bold else ["segoeui.ttf", "arial.ttf"]
    for name in names:
        for base in (Path("C:/Windows/Fonts"), Path("/usr/share/fonts/truetype/dejavu")):
            if (base / name).exists():
                return ImageFont.truetype(str(base / name), size)
    for fallback in ("DejaVuSans-Bold.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(fallback, size)
        except OSError:
            pass
    return ImageFont.load_default(size=size)


def gradient(size, c1, c2, vertical=True):
    w, h = size
    n = h if vertical else w
    strip = Image.new("RGB", (1, n) if vertical else (n, 1))
    for i in range(n):
        t = i / max(n - 1, 1)
        px = tuple(int(c1[k] + (c2[k] - c1[k]) * t) for k in range(3))
        strip.putpixel((0, i) if vertical else (i, 0), px)
    return strip.resize((w, h))


def rounded_mask(size, radius):
    mask = Image.new("L", size, 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, size[0] - 1, size[1] - 1], radius=radius, fill=255)
    return mask


def grad_rect(img, box, c1, c2, radius=0, vertical=True):
    x0, y0, x1, y1 = [int(v) for v in box]
    size = (x1 - x0, y1 - y0)
    img.paste(gradient(size, c1, c2, vertical), (x0, y0), rounded_mask(size, radius))


def soft_shadow(img, box, blur=40, opacity=90):
    layer = Image.new("L", img.size, 0)
    ImageDraw.Draw(layer).ellipse(box, fill=opacity)
    layer = layer.filter(ImageFilter.GaussianBlur(blur))
    img.paste((20, 20, 40), (0, 0), layer)


def background(c1, c2):
    img = gradient((W, H), c1, c2).convert("RGB")
    glow = Image.new("L", (W, H), 0)
    ImageDraw.Draw(glow).ellipse([W * 0.15, H * 0.05, W * 0.85, H * 0.85], fill=120)
    glow = glow.filter(ImageFilter.GaussianBlur(160))
    img.paste((255, 255, 255), (0, 0), glow)
    return img


def watermark(img):
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([W - 190, H - 130, W - 50, H - 50], radius=22, fill=(255, 255, 255))
    d.text((W - 120, H - 90), "DQ", font=font(52), fill=BRAND_B, anchor="mm")


# ---------------------------------------------------------------- products

def draw_phone(img):
    d = ImageDraw.Draw(img)
    soft_shadow(img, [430, 1000, 1170, 1090])
    # back phone (camera side), tilted look by offset
    grad_rect(img, [520, 170, 900, 1000], (120, 140, 175), (70, 85, 120), radius=70)
    d.rounded_rectangle([560, 220, 760, 420], radius=46, fill=(45, 52, 70))
    for cx, cy in ((615, 275), (705, 275), (615, 365)):
        d.ellipse([cx - 36, cy - 36, cx + 36, cy + 36], fill=(20, 22, 30), outline=(140, 150, 170), width=6)
        d.ellipse([cx - 14, cy - 14, cx + 14, cy + 14], fill=(60, 90, 140))
    d.ellipse([690, 345, 720, 375], fill=(255, 230, 170))
    # front phone
    d.rounded_rectangle([720, 230, 1100, 1050], radius=70, fill=(25, 27, 35))
    grad_rect(img, [740, 250, 1080, 1030], (255, 120, 90), (120, 60, 220), radius=56)
    d.ellipse([895, 275, 925, 305], fill=(15, 15, 20))
    d.text((910, 470), "9:41", font=font(96), fill="white", anchor="mm")
    d.rounded_rectangle([820, 560, 1000, 576], radius=8, fill=(255, 255, 255, 120))
    for i, x in enumerate((780, 860, 940, 1020)):
        d.rounded_rectangle([x - 28, 880, x + 28, 936], radius=16, fill=(255, 255, 255))
    d.rounded_rectangle([1098, 400, 1112, 500], radius=6, fill=(60, 60, 70))


def draw_laptop(img):
    d = ImageDraw.Draw(img)
    soft_shadow(img, [260, 940, 1340, 1040])
    d.rounded_rectangle([400, 230, 1200, 780], radius=30, fill=(40, 42, 50))
    grad_rect(img, [430, 260, 1170, 750], (80, 170, 255), (130, 80, 230), radius=12)
    d.ellipse([980, 300, 1080, 400], fill=(255, 220, 120))
    d.polygon([(430, 750), (430, 560), (700, 430), (950, 600), (1170, 470), (1170, 750)], fill=(90, 70, 190))
    d.polygon([(430, 750), (430, 660), (760, 560), (1170, 690), (1170, 750)], fill=(60, 45, 150))
    d.polygon([(300, 800), (1300, 800), (1380, 900), (220, 900)], fill=(205, 210, 220))
    d.rectangle([220, 900, 1380, 930], fill=(160, 165, 178))
    d.rounded_rectangle([700, 835, 900, 880], radius=10, fill=(185, 190, 200))
    d.rectangle([380, 790, 1220, 800], fill=(150, 155, 165))


def draw_tv(img):
    d = ImageDraw.Draw(img)
    soft_shadow(img, [300, 1010, 1300, 1090])
    d.rounded_rectangle([170, 170, 1430, 900], radius=24, fill=(22, 24, 30))
    grad_rect(img, [195, 195, 1405, 875], (255, 160, 90), (90, 60, 180), radius=8)
    d.ellipse([920, 300, 1120, 500], fill=(255, 230, 150))
    d.polygon([(195, 875), (195, 640), (480, 420), (760, 700), (1000, 520), (1405, 800), (1405, 875)], fill=(60, 40, 120))
    d.polygon([(195, 875), (195, 760), (600, 600), (1000, 780), (1405, 700), (1405, 875)], fill=(40, 25, 90))
    d.polygon([(380, 900), (440, 900), (360, 1050), (300, 1050)], fill=(60, 62, 70))
    d.polygon([(1160, 900), (1220, 900), (1300, 1050), (1240, 1050)], fill=(60, 62, 70))
    d.text((800, 888), "4K", font=font(18), fill=(150, 150, 160), anchor="mm")


def draw_headphones(img):
    d = ImageDraw.Draw(img)
    soft_shadow(img, [380, 990, 1220, 1080])
    d.arc([420, 160, 1180, 920], start=180, end=360, fill=(40, 42, 52), width=70)
    d.arc([450, 190, 1150, 890], start=200, end=340, fill=(90, 95, 110), width=18)
    for x0 in (330, 1030):
        d.rounded_rectangle([x0 + 70, 480, x0 + 170, 620], radius=30, fill=(70, 72, 85))
        grad_rect(img, [x0, 560, x0 + 240, 980], (60, 62, 75), (25, 26, 32), radius=110)
        d.rounded_rectangle([x0 + 35, 600, x0 + 205, 940], radius=85, fill=(232, 51, 111))
        d.rounded_rectangle([x0 + 70, 650, x0 + 170, 890], radius=50, fill=(255, 138, 61))


def draw_watch(img):
    d = ImageDraw.Draw(img)
    soft_shadow(img, [520, 1030, 1080, 1100])
    d.rounded_rectangle([650, 60, 950, 420], radius=40, fill=(30, 140, 130))
    d.rounded_rectangle([650, 780, 950, 1120], radius=40, fill=(30, 140, 130))
    for y in (860, 930, 1000):
        d.ellipse([785, y, 815, y + 30], fill=(20, 100, 95))
    d.rounded_rectangle([560, 330, 1040, 870], radius=120, fill=(45, 48, 58))
    d.rounded_rectangle([590, 360, 1010, 840], radius=100, fill=(10, 10, 14))
    for r, col in ((170, (255, 70, 90)), (130, (120, 230, 80)), (90, (60, 200, 255))):
        box = [800 - r, 600 - r, 800 + r, 600 + r]
        d.arc(box, 0, 360, fill=tuple(c // 4 for c in col), width=30)
        d.arc(box, -90, 200, fill=col, width=30)
    d.rounded_rectangle([1035, 520, 1075, 640], radius=14, fill=(90, 95, 110))


def draw_camera(img):
    d = ImageDraw.Draw(img)
    soft_shadow(img, [260, 960, 1340, 1060])
    d.rounded_rectangle([600, 230, 1000, 400], radius=30, fill=(45, 47, 56))
    grad_rect(img, [260, 330, 1340, 960], (60, 63, 74), (28, 29, 36), radius=70)
    d.rounded_rectangle([260, 330, 520, 960], radius=70, fill=(36, 37, 45))
    d.rounded_rectangle([320, 240, 460, 330], radius=20, fill=(232, 51, 111))
    d.ellipse([1130, 400, 1260, 470], fill=(210, 215, 225))
    for r, col in ((300, (90, 92, 104)), (255, (25, 25, 30)), (200, (50, 60, 90)), (140, (20, 30, 60)),
                   (80, (40, 90, 170))):
        d.ellipse([820 - r, 650 - r, 820 + r, 650 + r], fill=col)
    d.ellipse([760, 580, 820, 640], fill=(220, 235, 255))


def draw_washer(img):
    d = ImageDraw.Draw(img)
    soft_shadow(img, [430, 1030, 1170, 1110])
    grad_rect(img, [450, 120, 1150, 1060], (250, 250, 252), (215, 218, 226), radius=50)
    d.rounded_rectangle([450, 120, 1150, 290], radius=50, fill=(235, 237, 242))
    d.rectangle([450, 240, 1150, 290], fill=(235, 237, 242))
    d.rounded_rectangle([520, 170, 700, 240], radius=14, fill=(30, 40, 60))
    d.text((610, 205), "1:20", font=font(40), fill=(110, 220, 255), anchor="mm")
    d.ellipse([960, 160, 1060, 260], fill=(200, 204, 214), outline=(160, 165, 178), width=8)
    d.ellipse([500, 380, 1100, 980], fill=(190, 195, 206))
    d.ellipse([540, 420, 1060, 940], fill=(70, 80, 100))
    glass = Image.new("L", (W, H), 0)
    ImageDraw.Draw(glass).ellipse([580, 460, 1020, 900], fill=255)
    img.paste(gradient((W, H), (120, 200, 255), (40, 110, 200)), (0, 0), glass)
    d.chord([580, 460, 1020, 900], 10, 170, fill=(30, 90, 180))
    d.arc([600, 480, 1000, 880], 200, 260, fill=(255, 255, 255), width=14)


def draw_fridge(img):
    d = ImageDraw.Draw(img)
    soft_shadow(img, [520, 1060, 1080, 1130])
    grad_rect(img, [550, 60, 1050, 1090], (232, 236, 242), (190, 196, 208), radius=40, vertical=False)
    d.line([(550, 420), (1050, 420)], fill=(150, 156, 170), width=8)
    d.rounded_rectangle([980, 180, 1010, 360], radius=12, fill=(120, 126, 140))
    d.rounded_rectangle([980, 480, 1010, 760], radius=12, fill=(120, 126, 140))
    d.rounded_rectangle([620, 150, 760, 230], radius=12, fill=(30, 40, 60))
    d.text((690, 190), "4°C", font=font(36), fill=(110, 220, 255), anchor="mm")
    d.rectangle([600, 1090, 640, 1120], fill=(80, 80, 90))
    d.rectangle([960, 1090, 1000, 1120], fill=(80, 80, 90))


def draw_scooter(img):
    d = ImageDraw.Draw(img)
    soft_shadow(img, [260, 1000, 1360, 1080])
    for cx in (420, 1180):
        d.ellipse([cx - 140, 760, cx + 140, 1040], fill=(30, 30, 36))
        d.ellipse([cx - 70, 830, cx + 70, 970], fill=(170, 175, 188))
        d.ellipse([cx - 25, 875, cx + 25, 925], fill=(60, 60, 70))
    d.rounded_rectangle([400, 820, 1120, 900], radius=36, fill=(232, 51, 111))
    d.rounded_rectangle([440, 800, 1000, 830], radius=12, fill=(40, 40, 48))
    d.line([(1120, 860), (1180, 900)], fill=(60, 60, 70), width=34)
    d.line([(1040, 160), (1150, 860)], fill=(60, 62, 72), width=46)
    d.line([(930, 170), (1160, 150)], fill=(40, 40, 48), width=40)
    d.ellipse([1110, 230, 1170, 290], fill=(255, 230, 150))


def draw_sofa(img):
    d = ImageDraw.Draw(img)
    soft_shadow(img, [180, 960, 1420, 1060])
    c_dark, c_mid, c_light = (190, 95, 60), (225, 125, 80), (245, 160, 110)
    d.rounded_rectangle([260, 320, 1340, 760], radius=70, fill=c_dark)
    for x in (300, 650, 1000):
        d.rounded_rectangle([x, 350, x + 330, 700], radius=50, fill=c_mid)
    d.rounded_rectangle([200, 560, 1400, 920], radius=60, fill=c_dark)
    for x in (320, 655, 990):
        d.rounded_rectangle([x, 600, x + 320, 760], radius=40, fill=c_light)
    d.rounded_rectangle([160, 470, 340, 930], radius=60, fill=c_mid)
    d.rounded_rectangle([1260, 470, 1440, 930], radius=60, fill=c_mid)
    for x in (240, 1330):
        d.rectangle([x, 920, x + 30, 1010], fill=(70, 50, 40))
    d.rounded_rectangle([420, 440, 560, 560], radius=30, fill=(255, 210, 120))


def draw_recliner(img):
    d = ImageDraw.Draw(img)
    soft_shadow(img, [280, 960, 1320, 1060])
    c1, c2, c3 = (55, 75, 120), (75, 100, 155), (95, 125, 185)
    d.rounded_rectangle([420, 150, 900, 760], radius=110, fill=c1)
    d.rounded_rectangle([470, 200, 850, 520], radius=90, fill=c2)
    d.rounded_rectangle([460, 620, 1060, 860], radius=70, fill=c2)
    d.polygon([(1040, 700), (1340, 760), (1330, 900), (1040, 860)], fill=c3)
    d.rounded_rectangle([370, 520, 560, 900], radius=60, fill=c3)
    d.rounded_rectangle([880, 560, 1080, 900], radius=60, fill=c3)
    d.rectangle([480, 900, 520, 1000], fill=(50, 45, 45))
    d.rectangle([980, 900, 1020, 1000], fill=(50, 45, 45))


def draw_bicycle(img):
    d = ImageDraw.Draw(img)
    soft_shadow(img, [220, 1000, 1380, 1070])
    for cx in (430, 1170):
        d.ellipse([cx - 230, 560, cx + 230, 1020], outline=(30, 30, 36), width=34)
        d.ellipse([cx - 200, 590, cx + 200, 990], outline=(150, 155, 168), width=6)
        for ang in range(0, 180, 30):
            import math
            a = math.radians(ang)
            dx, dy = 195 * math.cos(a), 195 * math.sin(a)
            d.line([(cx - dx, 790 - dy), (cx + dx, 790 + dy)], fill=(170, 175, 186), width=4)
        d.ellipse([cx - 22, 768, cx + 22, 812], fill=(60, 60, 70))
    frame = (232, 51, 111)
    d.line([(430, 790), (700, 790)], fill=frame, width=30)
    d.line([(700, 790), (620, 450)], fill=frame, width=30)
    d.line([(430, 790), (620, 450)], fill=frame, width=30)
    d.line([(620, 450), (1040, 470)], fill=frame, width=30)
    d.line([(700, 790), (1040, 470)], fill=frame, width=30)
    d.line([(1040, 470), (1170, 790)], fill=frame, width=30)
    d.line([(1040, 470), (1010, 340)], fill=(50, 50, 60), width=26)
    d.line([(940, 330), (1110, 330)], fill=(40, 40, 48), width=26)
    d.line([(620, 450), (600, 380)], fill=(50, 50, 60), width=24)
    d.rounded_rectangle([510, 350, 700, 395], radius=20, fill=(30, 30, 36))
    d.ellipse([665, 755, 735, 825], fill=(70, 70, 80))


def draw_controller(img):
    d = ImageDraw.Draw(img)
    soft_shadow(img, [300, 960, 1300, 1050])
    body = (40, 42, 52)
    d.ellipse([280, 420, 720, 1000], fill=body)
    d.ellipse([880, 420, 1320, 1000], fill=body)
    d.rounded_rectangle([380, 330, 1220, 760], radius=180, fill=body)
    d.rounded_rectangle([420, 280, 640, 360], radius=30, fill=(70, 72, 85))
    d.rounded_rectangle([960, 280, 1180, 360], radius=30, fill=(70, 72, 85))
    d.rounded_rectangle([440, 500, 480, 640], radius=8, fill=(150, 155, 168))
    d.rounded_rectangle([390, 550, 530, 590], radius=8, fill=(150, 155, 168))
    for (cx, cy), col in (((1080, 480), (90, 200, 120)), ((1150, 550), (232, 51, 111)),
                          ((1010, 550), (70, 140, 255)), ((1080, 620), (255, 190, 60))):
        d.ellipse([cx - 34, cy - 34, cx + 34, cy + 34], fill=col)
    for cx in (640, 960):
        d.ellipse([cx - 75, 640, cx + 75, 790], fill=(20, 20, 26))
        d.ellipse([cx - 52, 663, cx + 52, 767], fill=(80, 84, 98))
    d.ellipse([770, 440, 830, 500], fill=(255, 138, 61))


PRODUCT_IMAGES = {
    "smartphone": (draw_phone, (255, 236, 220), (250, 205, 215)),
    "laptop": (draw_laptop, (226, 236, 255), (210, 220, 250)),
    "tv": (draw_tv, (235, 228, 255), (215, 205, 245)),
    "headphones": (draw_headphones, (255, 232, 218), (255, 214, 226)),
    "smartwatch": (draw_watch, (220, 245, 240), (200, 230, 238)),
    "camera": (draw_camera, (238, 238, 245), (215, 218, 232)),
    "washing-machine": (draw_washer, (222, 240, 255), (205, 225, 250)),
    "refrigerator": (draw_fridge, (228, 244, 250), (210, 228, 240)),
    "e-scooter": (draw_scooter, (255, 236, 228), (250, 215, 222)),
    "sofa": (draw_sofa, (255, 244, 230), (248, 226, 210)),
    "recliner": (draw_recliner, (228, 234, 250), (214, 220, 242)),
    "bicycle": (draw_bicycle, (238, 250, 232), (220, 238, 222)),
    "game-controller": (draw_controller, (240, 232, 255), (222, 214, 248)),
}


def make_product_image(key):
    drawer, c1, c2 = PRODUCT_IMAGES[key]
    img = background(c1, c2)
    drawer(img)
    watermark(img)
    return img.resize((W // 2, H // 2), Image.LANCZOS)


# ---------------------------------------------------------------- logo

def make_logo(size=512):
    s = size * 2
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    tile = gradient((s, s), BRAND_A, BRAND_B, vertical=False).rotate(0)
    diag = Image.new("RGB", (s, s))
    for y in range(0, s, 4):  # diagonal blend
        t = y / s
        row = gradient((s, 4), tuple(int(BRAND_A[k] * (1 - t * .4) + BRAND_B[k] * t * .4) for k in range(3)),
                       BRAND_B, vertical=False)
        diag.paste(row, (0, y))
    img.paste(diag, (0, 0), rounded_mask((s, s), int(s * 0.24)))
    d = ImageDraw.Draw(img)
    notch = int(s * 0.09)
    for cx in (0, s):  # ticket notches
        d.ellipse([cx - notch, s // 2 - notch, cx + notch, s // 2 + notch], fill=(0, 0, 0, 0))
    f = font(int(s * 0.46))
    x0, y0, x1, y1 = d.textbbox((0, 0), "DQ", font=f)
    d.text(((s - (x1 - x0)) / 2 - x0, (s - (y1 - y0)) / 2 - y0), "DQ", font=f, fill="white")
    del tile
    return img.resize((size, size), Image.LANCZOS)


def main():
    SEED_DIR.mkdir(parents=True, exist_ok=True)
    STATIC_IMG.mkdir(parents=True, exist_ok=True)
    logo = make_logo(512)
    logo.save(STATIC_IMG / "logo.png")
    logo.resize((64, 64), Image.LANCZOS).save(STATIC_IMG / "favicon.png")
    for key in PRODUCT_IMAGES:
        make_product_image(key).save(SEED_DIR / f"{key}.png", optimize=True)
    print(f"Wrote logo + {len(PRODUCT_IMAGES)} product images")


if __name__ == "__main__":
    main()
