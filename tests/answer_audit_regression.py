"""End-to-end regression for inline answers, highlights, and source-bound outputs."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

import pymupdf

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


def invoke(script, *args, expected_error=None):
    result = subprocess.run(
        [sys.executable, "-B", str(SCRIPTS / script), *map(str, args)],
        capture_output=True, text=True, encoding="utf-8",
    )
    if expected_error:
        assert result.returncode != 0 and expected_error in result.stderr, result.stderr
    else:
        assert result.returncode == 0, result.stderr
    return result.stdout


def check_cut(root):
    source = root / "三栏讲义.pdf"
    with pymupdf.open() as doc:
        page = doc.new_page(width=842, height=595)
        lines = [
            (40, 92, "1．若 x ＝ 2，求 x＋1"),
            (40, 115, "把 x 代进这个式子。"),
            (40, 178, "2．"),
            (50, 205, "【问题情境】"),
            (50, 232, "设未知量 x 大于零。"),
            (50, 258, "【深入探究】"),
            (50, 282, "求 x 的所有值。"),
            (50, 307, "【解答】本题的值为 3。"),
            (40, 490, "3．称为特殊定义的两数"),
            (40, 514, "这两数之和等于六。"),
            (305, 92, "求满足条件的所有可能值。"),
            (305, 118, "【解答】两个数都是三。"),
            (305, 210, "4．若 a ＝ 1，求 a＋1。"),
            (305, 233, "本题有四个选项。"),
            (565, 92, "5．计算 8 除以 2。"),
            (565, 115, "写出计算式和结果。"),
            (565, 210, "6．计算两个数之和。"),
            (565, 233, "写出运算过程。"),
        ]
        for x, y, value in lines:
            page.insert_text((x, y), value, fontname="china-s", fontsize=10)
        doc.save(source)
    output = root / "cut"
    invoke("cut_questions.py", source, "--merge", "--dpi", 72, "-o", output)
    questions = json.loads((output/"questions.json").read_text(encoding="utf-8"))
    by_number = {row["qno"]: row for row in questions}
    anchors = [(row["qno"], row["column"]) for row in questions]
    assert anchors == [(1, 0), (2, 0), (3, 0), (4, 1), (5, 2), (6, 2)], anchors
    stage = by_number[2]
    assert "所有值" in stage["text"] and "本题的值为" in stage["text_full"], stage
    assert "本题的值为" not in stage["text"], stage
    definition = by_number[3]
    assert definition["continues_to_column"] == 1 and definition["likely_question"], definition
    assert "求满足条件的所有可能值" in definition["text"] and "8 除以 2" not in definition["text_full"], definition

    boundary = root / "有新章节.pdf"
    with pymupdf.open(source) as doc:
        doc[0].insert_text((305, 69), "课后巩固", fontname="china-s", fontsize=10)
        doc.save(boundary)
    for merge in ([], ["--merge"]):
        output = root / ("after-boundary-merged" if merge else "after-boundary")
        invoke("cut_questions.py", boundary, *merge, "--dpi", 72, "-o", output)
        rows = json.loads((output/"questions.json").read_text(encoding="utf-8"))
        record = next(row for row in rows if row["qno"] == 3)
        assert not record["likely_question"] and "求满足条件" not in record["text"], record


    sparse = root / "中栏稀疏.pdf"
    with pymupdf.open(source) as doc:
        page = doc[0]
        page.add_redact_annot(pymupdf.Rect(304, 102, 557, 130), fill=False)
        page.apply_redactions()
        doc.save(sparse)
    output = root / "sparse"
    invoke("cut_questions.py", sparse, "--merge", "--dpi", 72, "-o", output)
    rows = json.loads((output/"questions.json").read_text(encoding="utf-8"))
    record = next(row for row in rows if row["qno"] == 3)
    assert "8 除以 2" not in record["text_full"], record


def check_audit(root):
    source = root / "原稿.pdf"
    with pymupdf.open() as doc:
        page = doc.new_page(width=400, height=290)
        page.draw_rect((35, 40, 61, 60), color=None, fill=(1, 1, 0))
        page.draw_rect((61, 40, 105, 60), color=None, fill=(1, 1, 0))
        page.draw_rect((35, 80, 105, 100), color=None, fill=(1, 0.55, 0))
        page.insert_text((38, 55), "x = 3")
        page.insert_text((38, 95), "x = -3")
        page.insert_text((38, 135), "Native yellow")
        annot = page.add_highlight_annot(page.search_for("Native yellow"))
        annot.update()
        scan = page.get_pixmap()
        page = doc.new_page(width=400, height=290)
        page.insert_image(page.rect, pixmap=scan)
        page.set_rotation(90)
        doc.set_toc([[1, "Existing bookmark", 1]])
        doc.save(source)
    original = source.read_bytes()

    color_index = json.loads(invoke("answer_audit.py", source))
    assert color_index["pdf_sha256"] == sha256(original).hexdigest()
    ranges = color_index["pages"][0]["yellow_regions"]
    assert [r["source"] for r in ranges] == ["fill", "highlight"], ranges
    assert ranges[0]["bbox"] == [35, 40, 105, 60], ranges
    assert color_index["pages"][1]["yellow_regions"] == []
    for page, bbox, color in ((1, [35, 40, 105, 60], True), (1, [35, 80, 105, 100], False),
                              (1, ranges[1]["bbox"], True), (2, [35, 40, 105, 60], True)):
        measured = json.loads(invoke("answer_audit.py", source, "--page", page, "--bbox", *bbox))
        assert (measured["yellow_fraction"] > 0.55) == color, measured

    first = {"page": 1, "column": 1, "bbox": [35, 40, 105, 60]}
    second = {"page": 1, "column": 1, "bbox": [35, 80, 105, 100]}
    rotated = {"page": 2, "column": 1, "bbox": [35, 40, 105, 60]}
    audit = {
        "title": "标黄回归", "pdf_sha256": color_index["pdf_sha256"],
        "questions": [{
            "id": "Q001", "title": "第 1 题", "question": first, "answer": second,
            "items": [
                {"part": "（1）", "request": "单一数值", "printed": "3", "verified": "3",
                 "math": "ok", "highlight": "marked", "result_locations": [first]},
                {"part": "（2）", "request": "单一数值", "printed": "-3", "verified": "3",
                 "math": "answer", "highlight": "missing", "result_locations": [second],
                 "highlight_note": "原答 -3 为白底或其他底色。"},
                {"part": "（3）", "request": "<script>PDF text</script>", "printed": "3 或 -3",
                 "verified": "3 或 -3", "math": "ok", "highlight": "partial",
                 "result_locations": [first, second], "highlight_note": "-3 未标黄。"},
            ],
        }],
        "findings": [
            {"id": "E01", "question_id": "Q001", "kind": "answer", "title": "终答错误",
             "note": "由题设应为 3。", "locations": [rotated]},
            {"id": "E02", "question_id": "Q001", "kind": "highlight", "title": "漏标",
             "note": "标黄缺失。", "locations": [
                 {**second, "bbox": [38, 83, 56, 97], "caption": "负号未标"}]},
        ],
    }
    spec = root / "audit.json"
    spec.write_text(json.dumps(audit, ensure_ascii=False), encoding="utf-8")
    annotated = root / "批注.pdf"
    invoke("draw_annotations.py", "--src", source, "--spec", spec, "--dst", annotated)
    with pymupdf.open(annotated) as doc:
        assert doc.get_toc()[0] == [1, "Existing bookmark", 1]
        assert any(row[1].endswith("题干") and row[2] == 1 for row in doc.get_toc())
        assert any("E01" in row[1] and row[2] == 2 for row in doc.get_toc())
        page = doc[1]
        mark = next(page.annots(types=(pymupdf.PDF_ANNOT_SQUARE,)))
        assert mark.info["content"] == "由题设应为 3。"
        assert max(abs(a-b) for a,b in zip(mark.rect, rotated["bbox"])) < 2
    invoke("make_report.py", spec, "--pdf", source, "--marked-pdf", annotated,
           "--html-only", "-o", root)
    report = (root / "校对报告.html").read_text(encoding="utf-8")
    assert "待处理问题" in report and "问题与改法" in report and "逐题记录" in report
    assert "未标黄" in report and "部分标黄" in report and "终答有误" in report
    assert '<dt>原答</dt><dd><mark class="audit-diff-old">-3</mark></dd>' in report
    assert '<dt>建议改为</dt><dd><mark class="audit-diff-new">3</mark></dd>' in report
    assert "题干起点" in report and "解答起点" in report
    assert "data:image/png;base64," in report and "#page=2" in report
    assert 'id="finding-E02"' in report and "负号未标" in report
    assert 'class="audit-marker marker-highlight"' in report and "(38, 83, 56, 97)" not in report
    assert "&lt;script&gt;PDF text&lt;/script&gt;" in report
    assert not (root / "校对报告.md").exists()

    unrelated = root / "不同原稿的批注.pdf"
    with pymupdf.open() as doc:
        doc.new_page(width=400, height=290)
        doc.new_page(width=400, height=290).set_rotation(90)
        doc.save(unrelated)
    invoke("make_report.py", spec, "--pdf", source, "--marked-pdf", unrelated,
           "-o", root / "wrong", expected_error="原稿生成的批注")
    changed = root / "页方向不匹配的批注.pdf"
    with pymupdf.open(annotated) as doc:
        doc[1].set_rotation(0)
        doc.save(changed)
    invoke("make_report.py", spec, "--pdf", source, "--marked-pdf", changed,
           "-o", root / "wrong", expected_error="页数或版式")

    revised = root / "revised-audit.json"
    audit["questions"][0]["items"][0]["note"] = "单独修订报告正文。"
    revised.write_text(json.dumps(audit), encoding="utf-8")
    invoke("make_report.py", revised, "--pdf", source, "--marked-pdf", annotated,
           "-o", root / "new-note")
    audit["findings"][0]["note"] = "更新后的批注。"
    revised.write_text(json.dumps(audit), encoding="utf-8")
    invoke("make_report.py", revised, "--pdf", source, "--marked-pdf", annotated,
           "-o", root / "new-mark", expected_error="核查标记与当前记录不一致")

    invoke("draw_annotations.py", "--src", source, "--spec", spec, "--dst", source,
           expected_error="输出路径")
    assert source.read_bytes() == original
    audit["pdf_sha256"] = "0" * 64
    spec.write_text(json.dumps(audit), encoding="utf-8")
    invoke("make_report.py", spec, "--pdf", source, "--html-only", "-o", root,
           expected_error="SHA-256")


def check_cropped_bookmarks(root):
    source, marked = root / "cropped.pdf", root / "cropped-marked.pdf"
    spec = root / "cropped-audit.json"
    target = pymupdf.Rect(20, 60, 80, 90)
    with pymupdf.open() as doc:
        for rotation in (0, 90, 180, 270):
            pg = doc.new_page(width=400, height=310)
            pg.set_cropbox(pymupdf.Rect(30, 20, 330, 300))
            pg.set_rotation(rotation)
        doc.set_toc([[1, f"Before {i}", i] for i in range(1, 5)])
        for i, row in enumerate(doc.get_toc(simple=False)):
            xref = row[3]["xref"]
            doc.xref_set_key(xref, "A", f"<</S/GoTo/D[{doc[i].xref} 0 R/XYZ 95 205 0]>>")
        doc.save(source)
    with pymupdf.open(source) as doc:
        old = [row[3]["to"] for row in doc.get_toc(simple=False)]
        expected = [(target * page.rotation_matrix).top_left for page in doc]
    data = {
        "title": "旋转和裁切",
        "pdf_sha256": sha256(source.read_bytes()).hexdigest(),
        "findings": [],
        "questions": [
            {"id": f"Q{i}", "title": f"题 {i}", "question": {"page": i, "bbox": list(target)}}
            for i in range(1, 5)
        ],
    }
    spec.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    invoke("draw_annotations.py", "--src", source, "--spec", spec, "--dst", marked)
    with pymupdf.open(marked) as doc:
        rows = doc.get_toc(simple=False)
        for row, point in zip(rows[:4], old):
            assert (row[3]["to"] - point).norm() < 0.02, row
        items = [row for row in rows if row[0] == 2]
        assert len(items) == 4
        for number, (row, point) in enumerate(zip(items, expected), 1):
            assert row[2] == number and (row[3]["to"] - point).norm() < 0.02, row


if __name__ == "__main__":
    with TemporaryDirectory(prefix="answer-audit-regression-") as temp:
        root = Path(temp)
        check_cut(root)
        check_audit(root)
        check_cropped_bookmarks(root)
    print("PASS: 跨栏题干、黄标证据、批注书签、离线报告与源文件校验")
