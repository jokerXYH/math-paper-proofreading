# -*- coding: utf-8 -*-
"""Inspect original yellow highlights and provide shared PDF evidence coordinates."""
import argparse
from hashlib import sha256
import json
import math
from pathlib import Path

import pymupdf


SOURCE_HASH_KEY = "MathPaperProofreadingSourceSHA256"
MARKS_HASH_KEY = "MathPaperProofreadingMarksSHA256"


def open_source(path, expected_hash=None):
    payload = Path(path).read_bytes()
    digest = sha256(payload).hexdigest()
    if expected_hash is not None and digest != expected_hash:
        raise ValueError("原稿 PDF SHA-256 与核查记录不一致，请使用原稿。")
    doc = pymupdf.open(stream=payload, filetype="pdf")
    if doc.needs_pass:
        doc.close()
        raise ValueError("请提供可读取的 PDF 副本。")
    return doc, digest


def open_audit_pdf(path, data):
    expected = data.get("pdf_sha256")
    if not isinstance(expected, str) or len(expected) != 64:
        raise ValueError("核查记录需包含原稿的 SHA-256。")
    return open_source(path, expected)[0]


def marks_fingerprint(audit):
    # The report can change its per-item notes without invalidating the PDF's marks.
    spec = {key: audit.get(key, []) for key in ("findings", "marks", "notes")}
    spec["anchors"] = [
        {key: q.get(key) for key in ("title", "question", "answer")} for q in audit["questions"]
    ]
    payload = json.dumps(spec, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return sha256(payload.encode("utf-8")).hexdigest()


def stamp_audit(doc, audit):
    catalog = doc.pdf_catalog()
    doc.xref_set_key(catalog, SOURCE_HASH_KEY, pymupdf.get_pdf_str(audit["pdf_sha256"]))
    doc.xref_set_key(catalog, MARKS_HASH_KEY, pymupdf.get_pdf_str(marks_fingerprint(audit)))


def verify_marked_pdf(doc, path, audit):
    with pymupdf.open(path, filetype="pdf") as marked:
        catalog = marked.pdf_catalog()
        if marked.xref_get_key(catalog, SOURCE_HASH_KEY) != ("string", audit["pdf_sha256"]):
            raise ValueError("链接目标不是由这份原稿生成的批注 PDF。")
        if marked.xref_get_key(catalog, MARKS_HASH_KEY) != ("string", marks_fingerprint(audit)):
            raise ValueError("批注 PDF 的核查标记与当前记录不一致，请用当前记录生成批注。")
        if len(doc) != len(marked) or any(
            original.rect != annotated.rect or original.rotation != annotated.rotation
            or original.cropbox != annotated.cropbox
            for original, annotated in zip(doc, marked)
        ):
            raise ValueError("批注 PDF 的页数或版式与原稿不一致。")


def is_answer_audit(data):
    return "questions" in data and "findings" in data


def page_bounds(page):
    return page.rect * page.derotation_matrix


def locate(doc, record):
    if not isinstance(record, dict):
        raise ValueError("位置须为包含 page 和 bbox 的对象。")
    number, coords = record.get("page"), record.get("bbox")
    if type(number) is not int or not 1 <= number <= len(doc):
        raise ValueError(f"页码须为 1 到 {len(doc)} 的整数。")
    if not isinstance(coords, (list, tuple)) or len(coords) != 4 or not all(
        type(value) in (int, float) and math.isfinite(value) for value in coords
    ):
        raise ValueError("bbox 须为四个有限数值。")
    page = doc[number - 1]
    box, bounds = pymupdf.Rect(coords), page_bounds(page)
    if box.is_empty or not (bounds + (-0.01, -0.01, 0.01, 0.01)).contains(box):
        raise ValueError(f"第 {number} 页的 bbox 须在页面内且有正面积。")
    return page, box & bounds


def render_box(page, box, dpi=144):
    return page.get_pixmap(clip=box * page.rotation_matrix, dpi=dpi, colorspace=pymupdf.csRGB)


def yellow_rgb(red, green, blue, scale=1):
    return (
        red >= 0.72 * scale and green >= 0.66 * scale
        and blue <= min(red, green) - 0.13 * scale
        and -0.12 * scale <= red - green <= 0.28 * scale
    )


def yellow_color(color):
    if color and len(color) == 4:
        cyan, magenta, yellow, black = color
        color = tuple((1 - ink) * (1 - black) for ink in (cyan, magenta, yellow))
    return bool(color and len(color) == 3 and yellow_rgb(*color))


def vector_highlights(page):
    highlights, appearances = [], []
    for annot in page.annots(types=(pymupdf.PDF_ANNOT_HIGHLIGHT,)):
        if yellow_color(annot.colors.get("stroke")) and annot.opacity != 0:
            appearances.append(annot.rect + (-0.2, -0.2, 0.2, 0.2))
            vertices = annot.vertices or []
            if vertices and len(vertices) % 4 == 0:
                highlights.extend(pymupdf.Quad(vertices[i:i + 4]).rect
                                  for i in range(0, len(vertices), 4))
            else:
                highlights.append(annot.rect)

    fills = []
    for drawing in page.get_drawings():
        if not yellow_color(drawing.get("fill")) or not drawing.get("fill_opacity"):
            continue
        rects = [item[1] for item in drawing["items"] if item[0] == "re"]
        # MuPDF exposes native highlight appearances as drawings too.
        fills.extend(rect for rect in (rects or [drawing["rect"]])
                     if not any(appearance.contains(rect) for appearance in appearances))
    fills.sort(key=lambda box: (round(box.y0, 1), round(box.y1, 1), box.x0))
    merged = []
    for rect in fills:
        if (
            merged and abs(rect.y0 - merged[-1].y0) <= 0.1
            and abs(rect.y1 - merged[-1].y1) <= 0.1
            and rect.x0 <= merged[-1].x1 + 0.2
        ):
            merged[-1] |= rect
        else:
            merged.append(pymupdf.Rect(rect))
    regions = [("fill", rect) for rect in merged]
    regions.extend(("highlight", rect) for rect in highlights)
    bounds = page_bounds(page)
    return [
        {"source": origin, "bbox": [round(coord, 3) for coord in box & bounds]}
        for origin, box in regions if box.intersects(bounds)
    ]


def box_yellow_pixels(page, box, dpi):
    pix = render_box(page, box, dpi)
    samples = pix.samples
    yellow = sum(yellow_rgb(r, g, b, 255)
                 for r, g, b in zip(samples[::3], samples[1::3], samples[2::3]))
    return yellow, pix.width * pix.height


def inspect_pdf(doc, fingerprint, page, bbox, dpi):
    if page is not None and not 1 <= page <= len(doc):
        raise ValueError(f"页码须为 1 到 {len(doc)} 的整数。")
    if bbox is not None:
        target, box = locate(doc, {"page": page, "bbox": bbox})
        yellow, total = box_yellow_pixels(target, box, dpi)
        regions = [region for region in vector_highlights(target)
                   if box.intersects(pymupdf.Rect(region["bbox"]))]
        return {"pdf_sha256": fingerprint, "page": page, "bbox": list(box),
                "yellow_pixels": yellow, "sampled_pixels": total,
                "yellow_fraction": round(yellow / total, 4),
                "overlapping_regions": regions}
    pages = [doc[page - 1]] if page is not None else doc
    return {"pdf_sha256": fingerprint, "pages": [
        {"page": p.number + 1, "rotation": p.rotation, "bounds": list(page_bounds(p)),
         "yellow_regions": vector_highlights(p)} for p in pages
    ]}


def main():
    parser = argparse.ArgumentParser(description="提取 PDF 黄标候选或取样指定答案框。")
    parser.add_argument("pdf")
    parser.add_argument("--page", type=int, help="物理页码，从 1 开始")
    parser.add_argument("--bbox", type=float, nargs=4, metavar=("X0", "Y0", "X1", "Y1"))
    parser.add_argument("--dpi", type=int, default=144)
    parser.add_argument("-o", "--out", type=Path, help="JSON 输出路径，缺省打印到标准输出")
    args = parser.parse_args()
    if args.bbox is not None and args.page is None:
        parser.error("--bbox 需要 --page")
    if not 36 <= args.dpi <= 300:
        parser.error("--dpi 须介于 36 和 300")
    try:
        doc, fingerprint = open_source(args.pdf)
        with doc:
            result = inspect_pdf(doc, fingerprint, args.page, args.bbox, args.dpi)
        payload = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            with args.out.open("x", encoding="utf-8") as output:
                output.write(payload)
        else:
            print(payload, end="")
    except (OSError, ValueError, RuntimeError) as error:
        parser.exit(2, f"{parser.prog}: {error}\n")


if __name__ == "__main__":
    main()
