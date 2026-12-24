# pdf to word / web page. keeps text, headings, bold and pictures, not the exact layout

import base64
import html
import io
import re
import unicodedata
import zipfile
from statistics import median

import pypdfium2.raw as pdfium

BAD_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")
RTL = re.compile("[\u0590-\u08ff\ufb1d-\ufdff\ufe70-\ufefc]")
OLD_FORMS = re.compile("[\ufb00-\ufdff\ufe70-\ufefc]+")  # joined letters saved as shapes, turns them back to normal ones


class Line:
    def __init__(self):
        self.text, self.sizes, self.bold = "", [], 0
        self.left = self.bottom = float("inf")
        self.right = self.top = float("-inf")

    def finish(self):
        self.size = median(self.sizes) if self.sizes else 11
        self.is_bold = self.bold > len(self.sizes) / 2
        self.text = OLD_FORMS.sub(lambda m: unicodedata.normalize("NFKC", m[0]), self.text).replace("\x02", "\ufffe")


def _lines(page):
    from ctypes import byref, c_double
    text = page.get_textpage()
    raw = text.raw
    lines, line = [], Line()
    box = [c_double() for _ in range(4)]
    matrix = pdfium.FS_MATRIX()
    for i in range(text.count_chars()):
        code = pdfium.FPDFText_GetUnicode(raw, i)
        if code in (10, 13):
            if line.text.strip():
                lines.append(line)
            line = Line()
            continue
        char = chr(code) if code else ""
        line.text += char
        if not char.strip():
            continue
        size = pdfium.FPDFText_GetFontSize(raw, i)
        if pdfium.FPDFText_GetMatrix(raw, i, byref(matrix)):
            size *= max(abs(matrix.d), abs(matrix.b)) or 1
        line.sizes.append(size)
        line.bold += pdfium.FPDFText_GetFontWeight(raw, i) >= 600
        if pdfium.FPDFText_GetCharBox(raw, i, *map(byref, box)):
            left, right, bottom, top = (b.value for b in box)
            line.left, line.right = min(line.left, left), max(line.right, right)
            line.bottom, line.top = min(line.bottom, bottom), max(line.top, top)
    if line.text.strip():
        lines.append(line)
    for line in lines:
        line.finish()
    text.close()
    return lines


def _paragraphs(lines):
    out = []
    edge = max((ln.right for ln in lines), default=0)
    start = min((ln.left for ln in lines), default=0)
    last = None
    for ln in lines:
        rtl = len(RTL.findall(ln.text)) > len(ln.text) / 3
        same = last and abs(last.size - ln.size) < 0.6 and last.is_bold == ln.is_bold and out[-1]["rtl"] == rtl
        close = last and 0 < last.bottom - ln.bottom < ln.size * 1.9
        # the line before went all the way, so this one carries on from it
        full = last and (last.left < start + ln.size * 4 if rtl else last.right > edge - ln.size * 6)
        text = ln.text.strip()
        if same and close and full:
            before = out[-1]["text"]
            out[-1]["text"] = before[:-1] + text if before.endswith("\ufffe") else f"{before} {text}"
        else:
            out.append({"text": text, "size": ln.size, "bold": ln.is_bold, "top": ln.top, "rtl": rtl})
        last = ln
    for p in out:
        p["text"] = BAD_XML.sub("", p["text"].replace("\ufffe", "-"))
    return out


def _pictures(page):
    out = []
    for obj in page.get_objects(filter=[pdfium.FPDF_PAGEOBJ_IMAGE], max_depth=5):
        try:
            left, bottom, right, top = obj.get_bounds()
            if right - left < 8 or top - bottom < 8:
                continue
            out.append({"image": obj.get_bitmap(render=True).to_pil(), "width": right - left, "height": top - bottom,
                        "top": top})
        except Exception:
            continue  # one bad picture shouldn't lose the whole file
    return out


def read_blocks(pdf, on_page=lambda n: None):
    pages = []
    for n in range(len(pdf)):
        on_page(n)
        page = pdf[n]
        width, height = page.get_size()
        text = _paragraphs(_lines(page))
        if text:
            # pictures go in before the first text that sits lower than them
            blocks = text
            for pic in sorted(_pictures(page), key=lambda p: -p["top"]):
                at = next((k for k, b in enumerate(blocks) if b["top"] < pic["top"] - pic["height"] / 2), len(blocks))
                blocks.insert(at, pic)
        else:  # scanned, there is only a picture
            blocks = [{"image": page.render(scale=150 / 72).to_pil(), "width": width, "height": height, "top": height}]
        pages.append({"blocks": blocks, "width": width, "height": height})
        page.close()
    return pages


def has_text(pages):
    return any("text" in b for p in pages for b in p["blocks"])


def _picture_bytes(img):
    buf = io.BytesIO()
    if img.mode in ("RGBA", "LA", "P", "1"):
        img.convert("RGBA").save(buf, "PNG")
        return buf.getvalue(), "png"
    img.convert("RGB").save(buf, "JPEG", quality=90)
    return buf.getvalue(), "jpeg"


NS = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
      'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
      'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" '
      'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
      'xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture"')
XML = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
RELS = "http://schemas.openxmlformats.org/package/2006/relationships"
MARGIN = 54


def _word_picture(n, block, room):
    scale = min(1, room / block["width"])
    cx, cy = int(block["width"] * scale * 12700), int(block["height"] * scale * 12700)
    return (f'<w:p><w:r><w:drawing><wp:inline><wp:extent cx="{cx}" cy="{cy}"/><wp:docPr id="{n}" name="Picture {n}"/>'
            '<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture"><pic:pic>'
            f'<pic:nvPicPr><pic:cNvPr id="{n}" name="Picture {n}"/><pic:cNvPicPr/></pic:nvPicPr>'
            f'<pic:blipFill><a:blip r:embed="pic{n}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
            f'<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
            '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic></a:graphicData></a:graphic>'
            '</wp:inline></w:drawing></w:r></w:p>')


def write_docx(pages, out):
    body, pics = [], []
    for number, page in enumerate(pages):
        for k, b in enumerate(page["blocks"]):
            if number and not k:
                body.append('<w:p><w:r><w:br w:type="page"/></w:r></w:p>')
            if "image" in b:
                pics.append(_picture_bytes(b["image"]))
                body.append(_word_picture(len(pics), b, page["width"] - 2 * MARGIN))
                continue
            half = max(2, round(b["size"] * 2))
            body.append(f'<w:p><w:pPr>{"<w:bidi/>" if b["rtl"] else ""}<w:spacing w:after="120"/></w:pPr><w:r><w:rPr>'
                        f'{"<w:b/><w:bCs/>" if b["bold"] else ""}<w:sz w:val="{half}"/><w:szCs w:val="{half}"/>'
                        f'{"<w:rtl/>" if b["rtl"] else ""}</w:rPr>'
                        f'<w:t xml:space="preserve">{html.escape(b["text"], quote=False)}</w:t></w:r></w:p>')
    first = pages[0]
    wide = ' w:orient="landscape"' if first["width"] > first["height"] else ""
    m = MARGIN * 20
    body.append(f'<w:sectPr><w:pgSz w:w="{round(first["width"] * 20)}" w:h="{round(first["height"] * 20)}"{wide}/>'
                f'<w:pgMar w:top="{m}" w:right="{m}" w:bottom="{m}" w:left="{m}" w:header="0" w:footer="0" w:gutter="0"/>'
                '</w:sectPr>')
    office = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    links = "".join(f'<Relationship Id="pic{n}" Type="{office}/image" Target="media/pic{n}.{ext}"/>'
                    for n, (_, ext) in enumerate(pics, 1))
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", XML + (
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/><Default Extension="png" ContentType="image/png"/>'
            '<Default Extension="jpeg" ContentType="image/jpeg"/><Override PartName="/word/document.xml" ContentType='
            '"application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>'))
        z.writestr("_rels/.rels", XML + (f'<Relationships xmlns="{RELS}"><Relationship Id="doc" Type="{office}/officeDocument" '
                                         'Target="word/document.xml"/></Relationships>'))
        z.writestr("word/_rels/document.xml.rels", XML + f'<Relationships xmlns="{RELS}">{links}</Relationships>')
        z.writestr("word/document.xml", XML + f'<w:document {NS}><w:body>{"".join(body)}</w:body></w:document>')
        for n, (data, ext) in enumerate(pics, 1):
            z.writestr(f"word/media/pic{n}.{ext}", data)


def write_html(pages, out, title):
    body = []
    for page in pages:
        for b in page["blocks"]:
            if "image" in b:
                data, ext = _picture_bytes(b["image"])
                body.append(f'<p><img width="{round(b["width"] * 4 / 3)}" '
                            f'src="data:image/{ext};base64,{base64.b64encode(data).decode()}"></p>')
            else:
                text = html.escape(b["text"], quote=False)
                body.append(f'<p{" dir=rtl" if b["rtl"] else ""} style="font-size:{b["size"]:.0f}pt">'
                            f'{f"<b>{text}</b>" if b["bold"] else text}</p>')
        body.append("<hr>")
    page = "\n".join(body[:-1])
    with open(out, "w", encoding="utf-8") as f:
        f.write(f'<!doctype html>\n<meta charset="utf-8">\n<title>{html.escape(title)}</title>\n'
                f'<body style="max-width:800px;margin:40px auto;font-family:sans-serif">\n{page}\n')
