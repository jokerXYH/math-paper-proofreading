# -*- coding: utf-8 -*-
"""校对报告生成器（P0-5 + HTML 可视化）
=====================================================
把校对结果 JSON 生成：
  - 报告.md    （markdown 表格，贴聊天/存档都行）
  - 报告.html  （单文件、图片 base64 内嵌，可直接发给出题老师）

结果 JSON 格式:
{
  "title": "《专题七》校对报告",
  "source": "原稿.pdf",
  "mode": "A（纯题目）",
  "date": "2026-10-16",
  "issues": [
    {"level": "error|doubt|hint",           # error=红(错) doubt=橙(存疑) hint=蓝(提示,不算错)
     "page": 6, "qno": "第一题", "type": "题号错乱",
     "desc": "错在哪里（证据）",
     "correct": "正确答案/修改建议",
     "evidence": "验证依据（自算/程序/原题）",
     "crop": "crops/q_pg06_q07.png"}        # 可选，题目小图
  ],
  "verified": ["第5题：10、8/3、2/9（多值）", ...]   # 可选：已核验清单
}

用法:
  python make_report.py results.json -o 输出目录 [--name 校对报告]
  python make_report.py audit.json --pdf 原稿.pdf --marked-pdf 批注.pdf -o 输出目录
"""
import argparse
import base64
from difflib import SequenceMatcher
from html import escape
import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import quote

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

LEVELS = {
    "error": ("🔴", "错误（必须修改）", "#d32f2f", "#fdecea", "#f2b8b5"),
    "doubt": ("🟠", "存疑（待人工复核）", "#e65100", "#fff4e5", "#ffd8a8"),
    "hint": ("🔵", "提示（不算错误）", "#1565c0", "#e8f1fc", "#bcd7f5"),
    "pass": ("✅", "已核验通过", "#2e7d32", "#e8f5e9", "#c8e6c9"),
}


def img_tag(path, prefix="", max_w=None):
    if path and os.path.exists(path):
        data = base64.b64encode(open(path, "rb").read()).decode()
        style = f' style="max-width:{max_w}px"' if max_w else ""
        return f'<img class="shot" src="data:image/png;base64,{data}"{style}/>'
    return ""


def md_escape(s):
    return (s or "").replace("|", "\\|").replace("\n", " ")


MATH_STATUS = {
    "ok": "正确", "answer": "终答有误", "derivation": "步骤或写法",
    "ambiguity": "条件待说明", "unverified": "待复核",
}
HIGHLIGHT_STATUS = {
    "marked": "已标黄", "missing": "未标黄", "partial": "部分标黄",
    "uncertain": "待确认", "not-applicable": "不适用",
}
HIGHLIGHT_ISSUES = {
    "missing": "补标最终答案。", "partial": "补全最终答案的黄标。",
    "uncertain": "对照原稿确认黄标覆盖。",
}
ANSWER_TOKEN = re.compile(r"\s+|[+−±-]?(?:\d+(?:\.\d+)?|\.\d+)|[A-Za-z]+|.")


def html_text(value):
    return escape(str(value)) if value is not None else ""


def answer_diff(printed, verified):
    before = ANSWER_TOKEN.findall(str(printed))
    after = ANSWER_TOKEN.findall(str(verified))
    original, revised = [], []
    for op, a, b, c, d in SequenceMatcher(None, before, after).get_opcodes():
        old = html_text("".join(before[a:b]))
        new = html_text("".join(after[c:d]))
        if op != "equal":
            if old.strip():
                old = f'<mark class="audit-diff-old">{old}</mark>'
            if new.strip():
                new = f'<mark class="audit-diff-new">{new}</mark>'
        original.append(old)
        revised.append(new)
    return "".join(original), "".join(revised)


def pdf_url(path, output_dir):
    try:
        relative = os.path.relpath(path.resolve(), Path(output_dir).resolve())
        return quote(Path(relative).as_posix())
    except ValueError:
        return path.resolve().as_uri()


class AuditHtml:
    def __init__(self, doc, data, url):
        self.doc, self.data, self.url = doc, data, url
        self.math_issues = {"answer", "derivation", "ambiguity"}
        if any(item["math"] != "unverified" for q in data["questions"] for item in q["items"]):
            self.math_issues.add("unverified")

    def position(self, target):
        column = target.get("column")
        if self.data.get("columns") == 3 and column in (1, 2, 3):
            label = ("左栏", "中栏", "右栏")[column - 1]
        else:
            label = f"第 {column} 栏" if type(column) is int and column > 0 else ""
        return f'第 {int(target["page"])} 页' + (f" · {label}" if label else "")

    def source_link(self, target):
        from answer_audit import locate

        page, _ = locate(self.doc, target)
        number = page.number + 1
        return (f'<a href="{html_text(self.url)}#page={number}" target="_blank" rel="noopener">'
                f'{self.position(target)}</a>')

    def evidence(self, locations, *, mark=None, caption=""):
        from answer_audit import locate, page_bounds, render_box

        out = []
        for target in locations:
            page, box = locate(self.doc, target)
            viewport = box
            marker = ""
            if mark:
                viewport = (box + (-22, -7, 22, 7)) & page_bounds(page)
                frame = viewport * page.rotation_matrix
                rect = box * page.rotation_matrix
                marker = (
                    f'<span aria-hidden="true" class="audit-marker marker-{html_text(mark)}" '
                    f'style="left:{100 * (rect.x0 - frame.x0) / frame.width:.3f}%;'
                    f'top:{100 * (rect.y0 - frame.y0) / frame.height:.3f}%;'
                    f'width:{100 * rect.width / frame.width:.3f}%;'
                    f'height:{100 * rect.height / frame.height:.3f}%"></span>'
                )
            pixmap = render_box(page, viewport)
            image = base64.b64encode(pixmap.tobytes("png")).decode("ascii")
            label = html_text(target.get("caption") or caption)
            description = f'<span>{label}</span>' if label else ""
            out.append(
                f'<figure><div class="audit-image">'
                f'<img loading="lazy" src="data:image/png;base64,{image}" '
                f'width="{pixmap.width}" height="{pixmap.height}" '
                f'alt="原稿裁图，{self.position(target)} {label}">{marker}</div>'
                f'<figcaption>{description}{self.source_link(target)}</figcaption></figure>'
            )
        return '<div class="audit-evidence">' + "".join(out) + '</div>' if out else ""

    def item(self, item, *, full=False):
        math, highlight = item["math"], item["highlight"]
        badges = []
        if full or math in self.math_issues:
            badges.append(f'<span class="audit-badge status-{html_text(math)}">{MATH_STATUS[math]}</span>')
        if (full and highlight != "not-applicable") or highlight in HIGHLIGHT_ISSUES:
            badges.append(f'<span class="audit-badge status-{html_text(highlight)}">{HIGHLIGHT_STATUS[highlight]}</span>')
        heading = " ".join(html_text(text) for text in (item["part"], item["request"]) if text)
        printed, verified = item["printed"], item["verified"]
        old, new = html_text(printed), html_text(verified)
        has_revision = printed != verified and math in ("answer", "derivation")
        if has_revision and old and new:
            old, new = answer_diff(printed, verified)
        values = []
        if old:
            panel = ' class="audit-before"' if math == "answer" or has_revision else ""
            values.append(f'<div{panel}><dt>原答</dt><dd>{old}</dd></div>')
        if new and printed != verified:
            label = "建议改为" if has_revision else "复核结果"
            panel = ' class="audit-revision"' if has_revision else ""
            values.append(f'<div{panel}><dt>{label}</dt><dd>{new}</dd></div>')
        comparison = f'<dl class="audit-compare">{"".join(values)}</dl>' if values else ""
        highlight_note = item.get("highlight_note") or HIGHLIGHT_ISSUES.get(highlight)
        note = item.get("note")
        notes = f'<p class="audit-note">{html_text(note)}</p>' if note and note != highlight_note else ""
        if highlight_note:
            tone = f" audit-highlight-action status-{html_text(highlight)}" if highlight in HIGHLIGHT_ISSUES else ""
            notes += f'<p class="audit-note{tone}">{html_text(highlight_note)}</p>'
        original = ""
        if full and item["result_locations"]:
            original = ('<details class="audit-answer-location"><summary>原答裁图</summary>'
                        f'{self.evidence(item["result_locations"])}</details>')
        return (f'<section class="audit-part"><div class="audit-part-title"><strong>{heading}</strong>'
                f'{"".join(badges)}</div>{comparison}{notes}{original}</section>')

    def issue_card(self, question, items, findings):
        title = html_text(question["title"]) if question else "其他问题"
        location = self.source_link(question["question"]) if question else ""
        visuals = "".join(
            self.evidence(finding["locations"], mark=finding["kind"], caption=finding["title"])
            for finding in findings
        )
        if not visuals:
            crops = []
            for item in items:
                locations = item["result_locations"]
                mark = None
                if item["math"] == "answer" and len(locations) == 1:
                    mark = "answer"
                elif item["highlight"] == "missing":
                    mark = "highlight"
                crops.append(self.evidence(locations, mark=mark, caption=item["part"]))
            visuals = "".join(crops)
        evidence = (f'<section class="audit-original"><h4>原稿</h4>{visuals}</section>'
                    if visuals else "")
        layout = " audit-side-by-side" if evidence else ""
        changes = "".join(
            f'<div class="audit-change change-{html_text(finding["kind"])}" '
            f'id="finding-{html_text(finding["id"])}">'
            f'<strong>{html_text(finding["title"])}</strong>'
            f'<p class="audit-note">{html_text(finding["note"])}</p></div>'
            for finding in findings
        )
        return (
            f'<article class="audit-card"><header class="audit-card-head"><h3>{title}</h3>'
            f'{location}</header><div class="audit-review{layout}">{evidence}'
            f'<section class="audit-actions"><h4>问题与改法</h4>{changes}'
            f'{"".join(self.item(item) for item in items)}</section></div></article>'
        )

    def records(self):
        questions = self.data["questions"]
        rule = self.data.get("highlight_rule")
        chunks = [
            f'<details id="questions" class="audit-records"><summary>逐题记录'
            f'<span>{len(questions)} 题</span></summary><div class="audit-record-list">'
        ]
        if rule:
            chunks.append(f'<p class="audit-note">{html_text(rule)}</p>')
        for q in questions:
            locs = [{"caption": "题干起点", **q["question"]}]
            if q.get("answer"):
                locs.append({"caption": "解答起点", **q["answer"]})
            chunks.append(
                f'<details class="audit-record"><summary><strong>{html_text(q["title"])}</strong>'
                f'<span>{self.position(q["question"])}</span></summary>'
                f'<div class="audit-record-content">{self.evidence(locs)}'
                f'{"".join(self.item(item, full=True) for item in q["items"])}'
                '</div></details>'
            )
        return "".join(chunks) + "</div></details>"

    def render(self, has_marked_pdf):
        questions = self.data["questions"]
        findings_by_question = {}
        for finding in self.data["findings"]:
            findings_by_question.setdefault(finding.get("question_id"), []).append(finding)
        cards = []
        for q in questions:
            findings = findings_by_question.pop(q.get("id"), [])
            items = [
                item for item in q["items"] if item["math"] in self.math_issues
                or item["highlight"] in HIGHLIGHT_ISSUES
            ]
            if items or findings:
                cards.append(self.issue_card(q, items, findings))
        if findings_by_question:
            other_findings = [finding for group in findings_by_question.values() for finding in group]
            cards.append(self.issue_card(None, [], other_findings))

        open_label = "打开批注 PDF" if has_marked_pdf else "打开原 PDF"
        title = html_text(self.data.get("title", "数学试卷校对报告"))
        scope = self.data.get("scope")
        scope_text = f'<p class="audit-scope">{html_text(scope)}</p>' if scope else ""
        item_count = sum(len(q["items"]) for q in questions)
        header = (
            f'<header class="audit-header"><div><h1>{title}</h1>'
            f'<p class="audit-meta">{len(questions)} 题 · {item_count} 个作答项 · {len(self.doc)} 页</p>'
            f'{scope_text}</div><a class="audit-pdf" href="{html_text(self.url)}" '
            f'target="_blank" rel="noopener">{open_label} <span aria-hidden="true">↗</span></a></header>'
        )
        issues = "".join(cards) or '<p class="audit-empty">待处理问题 0 项</p>'
        return (f'{header}<main><section class="audit-issues"><h2>待处理问题</h2>{issues}</section>'
                f'{self.records()}</main>')



def main():
    ap = argparse.ArgumentParser(description="校对报告生成器")
    ap.add_argument("results")
    ap.add_argument("-o", "--out", default="report")
    ap.add_argument("--name", default="校对报告")
    ap.add_argument("--pdf", help="分项核查所用原 PDF")
    ap.add_argument("--marked-pdf", help="网页链接跳转的批注 PDF")
    ap.add_argument("--html-only", action="store_true", help="只生成 HTML")
    args = ap.parse_args()

    data = json.loads(Path(args.results).read_text(encoding="utf-8-sig"))
    audit_html = None
    if "questions" in data and "findings" in data:
        from answer_audit import open_audit_pdf, verify_marked_pdf

        if not args.pdf:
            ap.error("分项核查 JSON 需要 --pdf 原稿。")
        target = Path(args.marked_pdf or args.pdf)
        try:
            if not target.is_file():
                raise ValueError("PDF 链接目标文件不存在。")
            with open_audit_pdf(args.pdf, data) as doc:
                if args.marked_pdf:
                    verify_marked_pdf(doc, target, data)
                audit_html = AuditHtml(doc, data, pdf_url(target, args.out)).render(bool(args.marked_pdf))
        except (KeyError, TypeError, ValueError, OSError, RuntimeError) as error:
            ap.exit(2, f"{ap.prog}: {error}\n")
    os.makedirs(args.out, exist_ok=True)
    issues = data.get("issues", [])
    counts = {k: sum(1 for it in issues if it.get("level") == k) for k in LEVELS}
    verified = data.get("verified", [])

    # ---------------- markdown ----------------
    md = []
    md.append(f"# {data.get('title', '数学试卷校对报告')}")
    md.append("")
    md.append(f"**来源**：{data.get('source', '-')}　**模式**：{data.get('mode', '-')}　**日期**：{data.get('date', '-')}")
    md.append("")
    md.append(f"**结论**：🔴 错误 {counts['error']} 处 ｜ 🟠 存疑 {counts['doubt']} 处 ｜ 🔵 提示 {counts['hint']} 处（多解类只提示，不计错误）")
    md.append("")
    for key in ("error", "doubt", "hint"):
        group = [it for it in issues if it.get("level") == key]
        if not group:
            continue
        icon, label, *_ = LEVELS[key]
        md.append(f"## {icon} {label}（{len(group)} 处）")
        md.append("")
        md.append("| 页 | 题号 | 类型 | 错在哪（证据） | 正确答案/建议 | 依据 |")
        md.append("|---|---|---|---|---|---|")
        for it in group:
            md.append("| {} | {} | {} | {} | {} | {} |".format(
                it.get("page", ""), md_escape(it.get("qno", "")), md_escape(it.get("type", "")),
                md_escape(it.get("desc", "")), md_escape(it.get("correct", "")),
                md_escape(it.get("evidence", ""))))
        md.append("")
    if verified:
        md.append("## ✅ 已核验通过（答案清单）")
        md.append("")
        for v in verified:
            md.append(f"- {v}")
        md.append("")
    md_path = None
    if not args.html_only and audit_html is None:
        md_path = Path(args.out) / f"{args.name}.md"
        md_path.write_text("\n".join(md), encoding="utf-8")

    # ---------------- HTML ----------------
    h = []
    h.append('<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">')
    h.append(f"<title>{html_text(data.get('title', '校对报告'))}</title><style>")
    h.append("""
    body{font-family:"Microsoft YaHei","PingFang SC",sans-serif;max-width:920px;margin:0 auto;
         padding:28px 20px 60px;background:#f7f8fa;color:#222;line-height:1.65}
    h1{font-size:24px;margin:0 0 6px} h2{font-size:18px;margin:32px 0 10px;border-left:5px solid #444;padding-left:10px}
    .meta{color:#666;font-size:13.5px;margin-bottom:10px}
    .legend{background:#fff;border:1px dashed #bbb;border-radius:10px;padding:10px 14px;font-size:13px;color:#555;margin:14px 0}
    .card{border:1px solid;border-radius:12px;padding:14px 18px;margin:14px 0;background:#fff;box-shadow:0 1px 3px rgba(0,0,0,.05)}
    .badge{display:inline-block;font-size:12.5px;padding:1px 9px;border-radius:20px;color:#fff;margin-right:8px;vertical-align:1px}
    .row{margin:5px 0;font-size:14.5px}
    .label{color:#999;display:inline-block;min-width:4.2em}
    .correct{color:#1b5e20;font-weight:600}
    .desc{font-size:14.5px}
    img.shot{max-width:100%;border:1px solid #ddd;border-radius:8px;margin-top:10px;display:block}
    .verified{background:#fff;border:1px solid #c8e6c9;border-radius:12px;padding:12px 18px}
    .verified li{font-size:14px}
    footer{color:#aaa;font-size:12px;margin-top:36px;text-align:center}

    :focus-visible{outline:2px solid #214f76;outline-offset:4px}
    .audit-report{--ink:#1d2928;--muted:#56635f;--line:#d6dfda;--accent:#245b4f;
        box-sizing:border-box;max-width:1120px;padding:42px 28px 64px;background:#f4f6f3;
        color:var(--ink);line-height:1.55;overflow-wrap:anywhere}
    .audit-report a{color:var(--accent);text-underline-offset:3px}
    .audit-header{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:flex-start;
        gap:16px 24px;padding:0 0 22px;border-bottom:1px solid var(--line)}
    .audit-header h1{font-size:clamp(24px,3.5vw,38px);line-height:1.25;letter-spacing:-.025em;margin:0 0 8px}
    .audit-meta,.audit-scope{font-size:14px;color:var(--muted);margin:4px 0 0}
    .audit-header .audit-pdf{display:inline-flex;gap:8px;align-items:center;padding:8px 12px;
        border:1px solid #a8beb5;border-radius:6px;background:#fff;text-decoration:none;font-size:14px;font-weight:650}
    .audit-pdf:hover{background:#e8f1ec}
    .audit-report h2{border:0;padding:0;margin:24px 0 12px;font-size:19px}
    .audit-card,.audit-records,.audit-empty{background:#fff;border:1px solid var(--line);border-radius:10px}
    .audit-card{--issue-line:#647972;--issue-wash:#f6faf8;margin:0 0 14px;overflow:hidden}
    .audit-card:has(.status-ambiguity,.status-uncertain,.status-unverified,.change-ambiguity),.change-ambiguity{
        --issue-line:#447aae;--issue-wash:#eaf3ff}
    .audit-card:has(.status-missing,.status-partial,.change-highlight),.change-highlight{
        --issue-line:#87449c;--issue-wash:#f6eafa}
    .audit-card:has(.status-derivation,.change-derivation),.change-derivation{
        --issue-line:#bc641e;--issue-wash:#fff2de}
    .audit-card:has(.status-answer,.change-answer),.change-answer{
        --issue-line:#bd3f50;--issue-wash:#ffedf0}
    .audit-card-head{display:flex;flex-wrap:wrap;gap:6px 18px;justify-content:space-between;
        align-items:baseline;padding:12px 18px 12px 13px;border-bottom:1px solid var(--line);
        border-inline-start:5px solid var(--issue-line);background:var(--issue-wash)}
    .audit-card-head h3{font-size:17px;margin:0}
    .audit-card-head a,.audit-evidence figcaption a{font-size:13px}
    .audit-side-by-side{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr)}
    .audit-original,.audit-actions{padding:14px 18px 18px;min-width:0}
    .audit-original{background:#f8faf8;border-right:1px solid var(--line)}
    .audit-report h4{font-size:13px;margin:0 0 10px;color:var(--muted)}
    .audit-evidence{display:grid;gap:10px}
    .audit-evidence+.audit-evidence{margin-top:10px}
    .audit-evidence figure{margin:0;min-width:0}
    .audit-image{position:relative;width:fit-content;max-width:100%;overflow:hidden;
        background:#fff;border:1px solid var(--line);border-radius:5px}
    .audit-image img{display:block;max-width:100%;height:auto}
    .audit-marker{position:absolute;box-sizing:border-box;border:2px solid #a3302d;border-radius:3px;pointer-events:none}
    .marker-highlight{border-color:#7d3c82}
    .marker-derivation{border-color:#984818}
    .marker-ambiguity{border-color:#346395}
    .audit-evidence figcaption{display:flex;flex-wrap:wrap;gap:2px 10px;margin-top:4px;font-size:13px;color:var(--muted)}
    .audit-change{padding:8px 10px;border-inline-start:3px solid var(--issue-line);
        border-radius:0 6px 6px 0;background:var(--issue-wash)}
    .audit-change+.audit-change,.audit-change+.audit-part{margin-top:10px}
    .audit-part+.audit-part{border-top:1px solid var(--line);margin-top:10px;padding-top:10px}
    .audit-part-title{display:flex;align-items:baseline;flex-wrap:wrap;gap:4px 8px;font-size:14px}
    .audit-badge{padding:1px 7px;border-radius:4px;font-size:12px;font-weight:650}
    .status-answer{background:#fbd8de;color:#922435}
    .status-derivation{background:#fff1e0;color:#803a10}
    .status-ambiguity,.status-unverified,.status-uncertain{background:#e9f0fb;color:#234d7a}
    .status-marked{background:#fbefb4;color:#5c4808}
    .status-missing,.status-partial{background:#efdbf5;color:#69327b}
    .status-ok{background:#eaf2ed;color:#2e5f4f}
    .audit-compare{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,140px),1fr));
        gap:8px;margin:8px 0 0}
    .audit-compare div{min-width:0;background:#f4f5f3;border:1px solid #e2e7e3;border-radius:6px;padding:6px 10px}
    .audit-compare .audit-before{background:#fff0f2;border-color:#e9a8b2;border-inline-start:4px solid #c94c5d}
    .audit-compare .audit-revision{background:#e7f6ec;border-color:#a8d7b7;border-inline-start:4px solid #378a55}
    .audit-compare dt{font-size:12px;color:var(--muted)}
    .audit-compare .audit-before dt{color:#9c2739;font-weight:700}
    .audit-compare .audit-revision dt{color:#23613c;font-weight:700}
    .audit-compare dd{margin:2px 0 0;font-weight:650;white-space:pre-wrap}
    .audit-compare mark{padding:0 2px;border-radius:3px;font-weight:750}
    .audit-diff-old{background:#ffc4cf;color:#7c1d2d}
    .audit-diff-new{background:#b8e9c6;color:#164d2b}
    .audit-note{font-size:14px;white-space:pre-wrap;margin:5px 0 0}
    .audit-highlight-action{padding:5px 9px;border-radius:4px;border-inline-start:3px solid currentColor}
    .audit-records{margin-top:22px}
    .audit-records summary,.audit-record summary,.audit-answer-location summary{cursor:pointer}
    .audit-records>summary,.audit-record>summary{padding:12px 18px;font-weight:650}
    .audit-records summary span{float:right;color:var(--muted);font-size:13px;font-weight:400}
    .audit-record-list{padding:0 18px 12px}
    .audit-record{border-top:1px solid var(--line)}
    .audit-record>summary{padding-inline:0}
    .audit-record-content{padding:0 0 12px}
    .audit-record-content>.audit-evidence{grid-template-columns:repeat(auto-fit,minmax(min(100%,210px),1fr));margin-bottom:12px}
    .audit-answer-location{margin-top:7px;color:var(--muted);font-size:13px}
    .audit-empty{padding:12px 18px}
    @media (max-width:720px){
        .audit-report{padding:22px 14px 40px}
        .audit-side-by-side{grid-template-columns:minmax(0,1fr)}
        .audit-original{border-right:0;border-bottom:1px solid var(--line)}
        .audit-original,.audit-actions,.audit-card-head{padding-inline:12px}
        .audit-card-head{padding-inline-start:7px}
    }

    """)
    if audit_html is not None:
        h.append('</style></head><body class="audit-report">')
        h.append(audit_html)
    else:
        h.append("</style></head><body>")
        h.append(f"<h1>{html_text(data.get('title', '数学试卷校对报告'))}</h1>")
        h.append(f'<div class="meta">来源：{html_text(data.get("source", "-"))} ｜ 模式：{html_text(data.get("mode", "-"))} ｜ 日期：{html_text(data.get("date", "-"))}</div>')
        h.append(f'<div class="legend">🔴 错误＝题目/答案确实写错，必须修改　｜　🟠 存疑＝无法验证且查不到原题，待人工复核　｜　'
                 f'🔵 提示＝多解、表述建议等，<b>不算错误</b>（多解题只要答案册写全即为正确）</div>')
        h.append(f'<div class="meta"><b>结论：</b>🔴 错误 {counts["error"]} 处 ｜ 🟠 存疑 {counts["doubt"]} 处 ｜ 🔵 提示 {counts["hint"]} 处 ｜ ✅ 已核验 {len(verified)} 项</div>')

        for key in ("error", "doubt", "hint"):
            group = [it for it in issues if it.get("level") == key]
            if not group:
                continue
            icon, label, fg, bg, bd = LEVELS[key]
            h.append(f"<h2>{icon} {label}（{len(group)} 处）</h2>")
            for it in group:
                h.append(f'<div class="card" style="border-color:{bd};background:{bg}">')
                h.append(f'<div><span class="badge" style="background:{fg}">{label.split("（")[0]}</span>'
                         f'<b>第{html_text(it.get("page", "?"))}页 · {html_text(it.get("qno", ""))}</b>　<span style="color:{fg}">{html_text(it.get("type", ""))}</span></div>')
                h.append(f'<div class="row desc">📍 错在哪：{html_text(it.get("desc", ""))}</div>')
                if it.get("correct"):
                    h.append(f'<div class="row"><span class="label">✅ 正确：</span><span class="correct">{html_text(it["correct"])}</span></div>')
                if it.get("evidence"):
                    h.append(f'<div class="row"><span class="label">依据：</span>{html_text(it["evidence"])}</div>')
                if it.get("crop"):
                    h.append(img_tag(it["crop"]))
                h.append("</div>")

        if verified:
            h.append("<h2>✅ 已核验通过（答案清单）</h2>")
            h.append('<div class="verified"><ul>')
            for v in verified:
                h.append(f"<li>{html_text(v)}</li>")
            h.append("</ul></div>")

        h.append("<footer>由 math-paper-proofreading 技能生成 · 红=错误 / 橙=存疑 / 蓝=提示（多解不算错）</footer>")
    h.append("</body></html>")
    html_path = Path(args.out) / f"{args.name}.html"
    try:
        with html_path.open("x" if audit_html is not None else "w", encoding="utf-8") as output:
            output.write("\n".join(h))
    except FileExistsError:
        ap.exit(2, "输出路径已存在，请为核查报告选择新文件名。\n")

    print(f"报告已生成：\n  {html_path}")
    if md_path:
        print(f"  {md_path}")
    if audit_html is None:
        print(f"统计：错误 {counts['error']} / 存疑 {counts['doubt']} / 提示 {counts['hint']} / 已核验 {len(verified)}")


if __name__ == "__main__":
    main()
