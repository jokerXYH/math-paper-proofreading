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
            (40, 178, "2．综合与探究"),
            (50, 205, "【问题情境】"),
            (50, 232, "设未知量 x 大于零。"),
            (50, 258, "【深入探究】"),
            (50, 282, "求 x 的所有值。"),
            (50, 307, "【解答】本题的值为 3。"),
            (40, 490, "3．称为特殊定义的两数"),
            (40, 514, "这两数之和等于六。"),
            (305, 92, "直接写出满足条件的值。"),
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
    assert {2, 3} <= by_number.keys(), [(q["qno"], q["column"]) for q in questions]
    stage = by_number[2]
    assert "所有值" in stage["text"] and "本题的值为" in stage["text_full"], stage
    assert "本题的值为" not in stage["text"], stage
    definition = by_number[3]
    assert definition["continues_to_column"] == 1 and definition["likely_question"], definition
    assert "直接写出满足条件的值" in definition["text"], definition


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
             "note": "标黄缺失。", "locations": [second]},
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
    assert "数学核查" in report and "标黄核查" in report and "逐题定位" in report
    assert "1 项未标黄" in report and "1 项部分标黄" in report
    assert "data:image/png;base64," in report and "#page=2" in report
    assert "&lt;script&gt;PDF text&lt;/script&gt;" in report
    assert not (root / "校对报告.md").exists()

    invoke("draw_annotations.py", "--src", source, "--spec", spec, "--dst", source,
           expected_error="输出路径")
    assert source.read_bytes() == original
    audit["pdf_sha256"] = "0" * 64
    spec.write_text(json.dumps(audit), encoding="utf-8")
    invoke("make_report.py", spec, "--pdf", source, "--html-only", "-o", root,
           expected_error="SHA-256")


if __name__ == "__main__":
    with TemporaryDirectory(prefix="answer-audit-regression-") as temp:
        root = Path(temp)
        check_cut(root)
        check_audit(root)
    print("PASS: 跨栏题干、黄标证据、批注书签、离线报告与源文件校验")
