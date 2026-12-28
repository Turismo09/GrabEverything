# icons, badges, thumbnails, the logo. all drawn with PIL

import base64
import io
import math
import re

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps

import brands

PREVIEW_SIZE = (272, 153)
ROW_SIZE = (96, 54)

GLYPHS = {
    "download": "", "paste": "", "settings": "", "close": "",
    "retry": "", "folder": "", "play": "", "check": "",
    "error": "", "link": "", "back": "", "video": "",
    "audio": "", "trash": "", "warning": "", "music": "",
    "list": "", "lock": "", "info": "", "sync": "", "file": "",
    "compress": "",
}

# only windows has that font, everything else gets these
LINES = {
    "download": "M12 4v11M7 10.5l5 5 5-5M5 20h14",
    "paste": "M9 5H6.5v15h11V5H15M9 3.5h6v3H9z",
    "settings": "M12 9.2a2.8 2.8 0 100 5.6 2.8 2.8 0 000-5.6zM10.5 5.7L10.7 3.4L13.3 3.4L13.5 5.7L15.4 6.5L17.2 5L19 "
                "6.8L17.5 8.6L18.3 10.5L20.6 10.7L20.6 13.3L18.3 13.5L17.5 15.4L19 17.2L17.2 19L15.4 17.5L13.5 18.3L1"
                "3.3 20.6L10.7 20.6L10.5 18.3L8.6 17.5L6.8 19L5 17.2L6.5 15.4L5.7 13.5L3.4 13.3L3.4 10.7L5.7 10.5L6.5"
                " 8.6L5 6.8L6.8 5L8.6 6.5z",
    "close": "M6.5 6.5l11 11M17.5 6.5l-11 11",
    "retry": "M19 12a7 7 0 11-2.2-5.1M19 4v4.2h-4.2",
    "folder": "M3.5 18.5v-13H9l2 2.5h9.5v10.5z",
    "play": "M8 5.5v13l10.5-6.5z",
    "check": "M5 12.5l4.5 4.5L19 7.5",
    "error": "M12 3.8a8.2 8.2 0 100 16.4 8.2 8.2 0 000-16.4zM12 8v5M12 16v.2",
    "link": "M10 14a3.6 3.6 0 005.1 0l3.2-3.2a3.6 3.6 0 00-5.1-5.1l-1.4 1.4M14 10a3.6 3.6 0 00-5.1 0l-3.2 3.2"
            "a3.6 3.6 0 005.1 5.1l1.4-1.4",
    "back": "M19 12H5M11 6l-6 6 6 6",
    "video": "M3.5 6.5h12v11h-12zM15.5 10.5l5-3v9l-5-3z",
    "audio": "M4 9.5v5h3.5L12 18.5v-13L7.5 9.5zM15.5 9a4 4 0 010 6M18 6.5a7.5 7.5 0 010 11",
    "trash": "M4.5 6.5h15M9 6.5V4h6v2.5M6.5 6.5l1 13.5h9l1-13.5M10 10v6.5M14 10v6.5",
    "warning": "M12 4L3 19.5h18zM12 10v4.5M12 17v.2",
    "music": "M9 17.5V5.5l9.5-2v12M9 17.5a2.5 2.5 0 11-5 0 2.5 2.5 0 015 0zM18.5 15.5a2.5 2.5 0 11-5 0 2.5 2.5 0 015 0z",
    "list": "M8.5 6.5h11M8.5 12h11M8.5 17.5h11M4.5 6.5h.2M4.5 12h.2M4.5 17.5h.2",
    "lock": "M6 11h12v9H6zM8.5 11V8a3.5 3.5 0 017 0v3",
    "info": "M12 3.8a8.2 8.2 0 100 16.4 8.2 8.2 0 000-16.4zM12 11v5M12 8v.2",
    "sync": "M4.5 11a7.6 7.6 0 0113-4.3L19.5 9M19.5 4.5V9H15M19.5 13a7.6 7.6 0 01-13 4.3L4.5 15M4.5 19.5V15H9",
    "file": "M6 3.5h8l4.5 4.5v12.5H6zM14 3.5V8h4.5",
    "share": "M12 15.5V4M7.5 8L12 3.5 16.5 8M5.5 13v7h13v-7",
    "compress": "M19.5 4.5L14 10M14 5v5h5M4.5 19.5L10 14M5 14h5v5",
}

_icon_font_cache = {}


def _icon_font(size):
    if size not in _icon_font_cache:
        font = None
        for name in ("SegoeIcons.ttf", "segmdl2.ttf"):
            try:
                font = ImageFont.truetype(name, size)
                break
            except OSError:
                continue
        _icon_font_cache[size] = font
    return _icon_font_cache[size]


def has_icon_font():
    return _icon_font(16) is not None


def _line_icon(name, color, px):
    import resvg_py
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{px}" height="{px}" viewBox="2.4 2.4 19.2 19.2" fill="none" '
           f'stroke="{color}" stroke-width="1.35" stroke-linecap="round" stroke-linejoin="round"><path d="{LINES[name]}"/></svg>')
    return Image.open(io.BytesIO(bytes(resvg_py.svg_to_bytes(svg_string=svg)))).convert("RGBA")


def icon(name, color, size=16, scale=3):
    px = size * scale
    font = _icon_font(px)
    if font is None:
        try:
            return _line_icon(name, color if color.startswith("#") else "#ffffff", px)
        except Exception:
            return None
    img = Image.new("RGBA", (px, px), (0, 0, 0, 0))
    ImageDraw.Draw(img).text((px / 2, px / 2), GLYPHS[name], font=font, fill=color, anchor="mm")
    return img


def icon_circle(name, ink, bg, size=64):
    px = size * 3
    img = Image.new("RGBA", (px, px), (0, 0, 0, 0))
    ImageDraw.Draw(img).ellipse((0, 0, px - 1, px - 1), fill=bg)
    mark = icon(name, ink, size=int(size * 0.44), scale=3)
    if mark:
        img.paste(mark, ((px - mark.width) // 2, (px - mark.height) // 2), mark)
    return img


def blank(width=1, height=1):
    return Image.new("RGBA", (width, height), (0, 0, 0, 0))


def _text_font(size, bold=True):
    names = ("segoeuib.ttf", "arialbd.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf") if bold else \
            ("segoeui.ttf", "arial.ttf", "Arial.ttf", "DejaVuSans.ttf")
    for name in names:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def _ink_for(color):
    r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    return "#101218" if (0.299 * r + 0.587 * g + 0.114 * b) > 160 else "#ffffff"


def round_corners(img, radius):
    img = img.convert("RGBA")
    mask = Image.new("L", img.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, img.size[0] - 1, img.size[1] - 1), radius=radius, fill=255)
    img.putalpha(mask)
    return img


_NUM = re.compile(r"[-+]?(?:\d*\.\d+|\d+\.?\d*)(?:[eE][-+]?\d+)?")


def _arc(x1, y1, rx, ry, rot, large, sweep, x2, y2):
    # svg arc -> points, math from the svg spec (F.6.5)
    if (x1, y1) == (x2, y2):
        return []
    if not rx or not ry:
        return [(x2, y2)]
    rx, ry = abs(rx), abs(ry)
    c, s = math.cos(math.radians(rot)), math.sin(math.radians(rot))
    dx, dy = (x1 - x2) / 2, (y1 - y2) / 2
    xp, yp = c * dx + s * dy, -s * dx + c * dy
    fix = xp ** 2 / rx ** 2 + yp ** 2 / ry ** 2
    if fix > 1:
        rx, ry = rx * math.sqrt(fix), ry * math.sqrt(fix)
    num = rx * rx * ry * ry - rx * rx * yp * yp - ry * ry * xp * xp
    co = math.sqrt(max(0.0, num / (rx * rx * yp * yp + ry * ry * xp * xp)))
    if large == sweep:
        co = -co
    cxp, cyp = co * rx * yp / ry, -co * ry * xp / rx
    cx, cy = c * cxp - s * cyp + (x1 + x2) / 2, s * cxp + c * cyp + (y1 + y2) / 2
    a1 = math.atan2((yp - cyp) / ry, (xp - cxp) / rx)
    a2 = math.atan2((-yp - cyp) / ry, (-xp - cxp) / rx)
    da = a2 - a1
    if sweep and da < 0:
        da += 2 * math.pi
    elif not sweep and da > 0:
        da -= 2 * math.pi
    steps = max(4, int(abs(da) / (math.pi / 24)))
    pts = []
    for k in range(1, steps + 1):
        a = a1 + da * k / steps
        x, y = rx * math.cos(a), ry * math.sin(a)
        pts.append((c * x - s * y + cx, s * x + c * y + cy))
    return pts


def _cubic(p0, p1, p2, p3, steps=16):
    pts = []
    for k in range(1, steps + 1):
        t = k / steps
        u = 1 - t
        pts.append(tuple(u ** 3 * a + 3 * u * u * t * b + 3 * u * t * t * c + t ** 3 * d
                         for a, b, c, d in zip(p0, p1, p2, p3)))
    return pts


def _svg_path(d):
    # only M L H V C S A Z, that's all the logos use
    i, n = 0, len(d)

    def skip():
        nonlocal i
        while i < n and d[i] in " ,\n\t":
            i += 1

    def num():
        nonlocal i
        skip()
        m = _NUM.match(d, i)
        i = m.end()
        return float(m.group())

    def flag():  # arc flags can be squashed together, like "01"
        nonlocal i
        skip()
        i += 1
        return d[i - 1] == "1"

    shapes, pts = [], []
    x = y = sx = sy = 0.0
    cmd, ctrl = None, None
    while True:
        skip()
        if i >= n:
            break
        if d[i].isalpha():
            cmd = d[i]
            i += 1
        elif cmd in "Mm":  # implicit lineto after M
            cmd = "L" if cmd == "M" else "l"
        rel = cmd.islower()
        ox, oy = (x, y) if rel else (0.0, 0.0)
        op = cmd.upper()
        if op == "Z":
            if len(pts) > 2:
                shapes.append(pts)
            pts, x, y, ctrl = [], sx, sy, None
            continue
        if op == "M":
            if len(pts) > 2:
                shapes.append(pts)
            x, y = num() + ox, num() + oy
            sx, sy, pts, ctrl = x, y, [(x, y)], None
        elif op == "L":
            x, y = num() + ox, num() + oy
            pts.append((x, y)); ctrl = None
        elif op == "H":
            x = num() + (x if rel else 0)
            pts.append((x, y)); ctrl = None
        elif op == "V":
            y = num() + (y if rel else 0)
            pts.append((x, y)); ctrl = None
        elif op in "CS":
            if op == "C":
                c1 = (num() + ox, num() + oy)
            else:
                c1 = (2 * x - ctrl[0], 2 * y - ctrl[1]) if ctrl else (x, y)
            c2 = (num() + ox, num() + oy)
            end = (num() + ox, num() + oy)
            pts += _cubic((x, y), c1, c2, end)
            ctrl, (x, y) = c2, end
        elif op == "A":
            rx, ry, rot = num(), num(), num()
            large, sweep = flag(), flag()
            ex, ey = num() + ox, num() + oy
            pts += _arc(x, y, rx, ry, rot, large, sweep, ex, ey)
            x, y, ctrl = ex, ey, None
        else:
            raise ValueError(f"svg command {cmd} not supported")
    if len(pts) > 2:
        shapes.append(pts)
    return shapes


def site_logo(key, size):
    if key not in brands.LOGOS:
        return None
    big = size * 4  # supersample
    k = big / 24
    # nonzero fill rule, 128 = 0
    acc = Image.new("L", (big, big), 128)
    for pts in _svg_path(brands.LOGOS[key]):
        area = sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1]))
        if not area:
            continue
        m = Image.new("L", (big, big), 0)
        ImageDraw.Draw(m).polygon([(px * k, py * k) for px, py in pts], fill=1)
        acc = ImageChops.add(acc, m) if area > 0 else ImageChops.subtract(acc, m)
    return acc.point(lambda v: 0 if v == 128 else 255).resize((size, size), Image.Resampling.LANCZOS)


def badge(color, letter=None, glyph=None, size=96, ink=None, site=None):
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle((0, 0, size - 1, size - 1), radius=int(size * 0.28), fill=color)
    ink = ink or _ink_for(color)
    mark = site_logo(site, round(size * 0.58)) if site else None
    if mark:
        off = (size - mark.width) // 2
        img.paste(Image.new("RGBA", mark.size, ink), (off, off), mark)
    elif glyph and (mark := icon(glyph, ink, int(size * 0.5), 1)):
        img.paste(mark, ((size - mark.width) // 2, (size - mark.height) // 2), mark)
    else:
        draw.text((size / 2, size / 2 + size * 0.02), letter or "?", font=_text_font(int(size * 0.5)),
                  fill=ink, anchor="mm")
    return img


LOGO_COLORS = [(0.0, "#ffa04a"), (0.5, "#ff4f64"), (1.0, "#d42f86")]
_logo_cache = {}


def _squircle(size, n=5.0):
    r, pts = size / 2, []
    for i in range(720):
        t = 2 * math.pi * i / 720
        c, s = math.cos(t), math.sin(t)
        pts.append((r + math.copysign(abs(c) ** (2 / n), c) * r, r + math.copysign(abs(s) ** (2 / n), s) * r))
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).polygon(pts, fill=255)
    return mask


def _diagonal_gradient(size, stops):
    across = Image.linear_gradient("L").rotate(90).resize((size, size))
    down = Image.linear_gradient("L").resize((size, size))
    ramp = ImageChops.add(across, down, scale=2.0)

    def channel(ch):
        table = []
        for i in range(256):
            p = i / 255
            for (p0, c0), (p1, c1) in zip(stops, stops[1:]):
                if p <= p1:
                    a, b = int(c0[1 + 2 * ch:3 + 2 * ch], 16), int(c1[1 + 2 * ch:3 + 2 * ch], 16)
                    table.append(round(a + (b - a) * (p - p0) / (p1 - p0)))
                    break
        return ramp.point(table)

    return Image.merge("RGB", [channel(c) for c in range(3)])


def _stroke(draw, points, width):
    draw.line(points, fill=255, width=width, joint="curve")
    for x, y in (points[0], points[-1]):
        draw.ellipse((x - width / 2, y - width / 2, x + width / 2, y + width / 2), fill=255)


def _rounded_triangle(draw, corners, radius):
    cx, cy = sum(x for x, _ in corners) / 3, sum(y for _, y in corners) / 3
    inset = []
    for x, y in corners:
        k = 1 - radius * 2 / math.hypot(x - cx, y - cy)
        inset.append((cx + (x - cx) * k, cy + (y - cy) * k))
    draw.polygon(inset, fill=255)
    draw.line(inset + inset[:2], fill=255, width=radius * 2, joint="curve")
    for x, y in inset:
        draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=255)


def _draw_logo(S, shape=None, zoom=1.0):
    k = S / 1024  # shapes are on a 1024 grid
    shape = shape or _squircle(S)
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    img.paste(_diagonal_gradient(S, LOGO_COLORS), (0, 0), shape)

    gloss = Image.linear_gradient("L").resize((S, S)).point(lambda v: max(0, 34 - v * 34 // 140))
    light = Image.new("RGBA", (S, S), (255, 255, 255, 0))
    light.putalpha(ImageChops.multiply(gloss, shape))
    img = Image.alpha_composite(img, light)

    def at(*points):
        return [((512 + (x - 512) * zoom) * k, (512 + (y - 512) * zoom) * k) for x, y in points]

    mark = Image.new("L", (S, S), 0)
    draw = ImageDraw.Draw(mark)
    z = k * zoom
    _stroke(draw, at((512, 214), (512, 470)), round(104 * z))                           # stem
    _rounded_triangle(draw, at((320, 428), (704, 428), (512, 664)), round(44 * z))      # play-shaped head
    _stroke(draw, at((264, 640), (264, 788), (760, 788), (760, 640)), round(96 * z))    # tray

    shadow = Image.new("L", (S, S), 0)
    shadow.paste(mark, (0, round(24 * k)))
    shadow = shadow.filter(ImageFilter.GaussianBlur(28 * k)).point(lambda v: v * 32 // 100)
    dark = Image.new("RGBA", (S, S), (70, 0, 40, 0))
    dark.putalpha(ImageChops.multiply(shadow, shape))
    img = Image.alpha_composite(img, dark)

    white = Image.new("RGBA", (S, S), (255, 255, 255, 0))
    white.putalpha(mark)
    return Image.alpha_composite(img, white)


def logo(size=96):
    canvas = 1024 if size <= 512 else 2048
    if canvas not in _logo_cache:
        _logo_cache[canvas] = _draw_logo(canvas)
    if size not in _logo_cache:
        _logo_cache[size] = _logo_cache[canvas].resize((size, size), Image.Resampling.LANCZOS)
    return _logo_cache[size]


def write_phone_icons(android, apple):
    # phones cut the corners themselves. android only shows the middle two thirds
    _draw_logo(1024, Image.new("L", (1024, 1024), 255)).convert("RGB").save(apple)
    _draw_logo(1296, Image.new("L", (1296, 1296), 255), 0.62).convert("RGB").resize((432, 432), Image.Resampling.LANCZOS).save(android)


def write_icns(path):
    # mac icons have some air around them
    big = Image.new("RGBA", (1024, 1024), (0, 0, 0, 0))
    big.paste(logo(824), (100, 100))
    big.save(path, format="ICNS")
    return path


def write_ico(path):
    sizes = [16, 20, 24, 32, 40, 48, 64, 128, 256]
    images = [logo(s) for s in sizes]
    images[-1].save(path, format="ICO", sizes=[(s, s) for s in sizes], append_images=images[:-1])
    return path


def placeholder(size, bg, ink, radius=None, glyph="video"):
    w, h = size[0] * 2, size[1] * 2
    img = Image.new("RGB", (w, h), bg)
    mark = icon(glyph, ink, size=max(12, size[1] // 4), scale=2)
    if mark:
        img.paste(mark, ((w - mark.width) // 2, (h - mark.height) // 2), mark)
    return round_corners(img, radius if radius is not None else max(8, size[1] // 6) * 2)


def fit_thumb(img, size, radius=None):
    w, h = size[0] * 2, size[1] * 2  # 2x for hidpi
    img = img.convert("RGB")
    if img.width / img.height >= 1.5:
        out = ImageOps.fit(img, (w, h), Image.Resampling.LANCZOS)
    else:
        out = ImageOps.fit(img, (w, h), Image.Resampling.LANCZOS).filter(ImageFilter.GaussianBlur(max(6, h // 14)))
        out = Image.blend(out, Image.new("RGB", (w, h), "#000000"), 0.35)
        front = ImageOps.contain(img, (w, h), Image.Resampling.LANCZOS)
        out.paste(front, ((w - front.width) // 2, (h - front.height) // 2))
    if radius == 0:
        return out
    return round_corners(out, radius if radius is not None else max(8, size[1] // 6) * 2)


def thumb_from_bytes(data, size):
    return fit_thumb(Image.open(io.BytesIO(data)), size)


def to_b64_jpeg(raw, size=ROW_SIZE):
    small = fit_thumb(raw, size, radius=0)
    buf = io.BytesIO()
    small.save(buf, format="JPEG", quality=82)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def from_b64_jpeg(text, size=ROW_SIZE):
    try:
        return fit_thumb(Image.open(io.BytesIO(base64.b64decode(text))), size)
    except Exception:
        return None
