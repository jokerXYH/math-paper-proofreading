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
from collections import Counter
from html import escape
import json
import os
from pathlib import Path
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


def html_text(value):
    return escape(str(value)) if value is not None else ""


def pdf_url(path, output_dir):
    try:
        relative = os.path.relpath(path.resolve(), Path(output_dir).resolve())
        return quote(Path(relative).as_posix())
    except ValueError:
        return path.resolve().as_uri()


class AuditHtml:
    def __init__(self, doc, data, url):
        self.doc, self.data, self.url = doc, data, url

    def position(self, target):
        column = target.get("column")
        if self.data.get("columns") == 3 and column in (1, 2, 3):
            label = ("左栏", "中栏", "右栏")[column - 1]
        else:
            label = f"第 {column} 栏" if type(column) is int and column > 0 else ""
        return f'第 {int(target["page"])} 页{label}'

    def source_link(self, target, prefix=""):
        from answer_audit import locate

        page, _ = locate(self.doc, target)
        number = page.number + 1
        return (f'<a href="{html_text(self.url)}#page={number}" target="_blank" rel="noopener">'
                f'{prefix}{self.position(target)}</a>')

    def evidence(self, locations):
        from answer_audit import locate, render_box

        out = []
        for target in locations:
            page, box = locate(self.doc, target)
            pixmap = render_box(page, box)
            image = base64.b64encode(pixmap.tobytes("png")).decode("ascii")
            description = html_text(target.get("caption", ""))
            coords = ", ".join(f"{v:g}" for v in box)
            out.append(
                f'<figure><figcaption>{self.source_link(target)} {description} '
                f'<span class="coords">({coords})</span></figcaption>'
                f'<img class="shot" loading="lazy" src="data:image/png;base64,{image}" '
                f'width="{pixmap.width}" height="{pixmap.height}" '
                f'alt="原稿裁图，{self.position(target)} {description}"></figure>'
            )
        return '<div class="audit-evidence">' + "".join(out) + '</div>' if out else ""

    def statuses(self, item):
        math, highlight = item["math"], item["highlight"]
        return (f'<span class="audit-badge status-{html_text(math)}">{MATH_STATUS[math]}</span> '
                f'<span class="audit-badge status-{html_text(highlight)}">{HIGHLIGHT_STATUS[highlight]}</span>')

    def finding_card(self, finding, label):
        kind, targets = finding["kind"], finding["locations"]
        positions = "、".join(dict.fromkeys(map(self.position, targets)))
        open_attr = " open" if kind == "answer" else ""
        return (
            f'<details class="audit-item" id="finding-{html_text(finding["id"])}"{open_attr}>'
            f'<summary>{html_text(finding["id"])} <b>{html_text(finding["title"])}</b> '
            f'<span class="audit-badge status-{html_text(kind)}">{label}</span>'
            f'<span class="coords">{positions}</span></summary>'
            f'<p>{html_text(finding["note"])}</p>{self.evidence(targets)}</details>'
        )

    def findings(self):
        counts = Counter(item["math"] for q in self.data["questions"] for item in q["items"])
        findings = [row for row in self.data["findings"] if row["kind"] != "highlight"]
        summary = (
            '<h2 id="math">数学核查</h2>'
            f'<p>终答有误 {counts["answer"]} 项，步骤或写法 {counts["derivation"]} 项，'
            f'条件待说明 {counts["ambiguity"]} 项。具体问题标记 {len(findings)} 组。</p>'
        )
        if counts["unverified"]:
            summary += f'<p>{counts["unverified"]} 个作答项的数学结论待复核。</p>'
        return summary + "".join(self.finding_card(f, MATH_STATUS[f["kind"]]) for f in findings)

    def highlights(self):
        counts = Counter()
        gaps = []
        for q in self.data["questions"]:
            for item in q["items"]:
                state = item["highlight"]
                counts[state] += 1
                if state in ("marked", "not-applicable"):
                    continue
                places = "、".join(dict.fromkeys(map(self.position, item["result_locations"])))
                description = item.get("highlight_note") or HIGHLIGHT_STATUS[state]
                gaps.append(
                    f'<details class="audit-item"><summary>{html_text(q["title"])} '
                    f'{html_text(item["part"])} <span class="audit-badge status-{html_text(state)}">'
                    f'{HIGHLIGHT_STATUS[state]}</span><span class="coords">{places}</span></summary>'
                    f'<p>{html_text(description)}</p>{self.evidence(item["result_locations"])}</details>'
                )
        eligible = sum(counts.values()) - counts["not-applicable"]
        if not eligible:
            info = "本次没有适用的标黄核查项。"
        elif not gaps:
            info = f"{eligible} / {eligible} 项最终答案均已完整标黄。"
        else:
            info = (f'{counts["marked"]} / {eligible} 项已完整标黄，{counts["missing"]} 项未标黄，'
                    f'{counts["partial"]} 项部分标黄，{counts["uncertain"]} 项待确认。')
        rule = self.data.get("highlight_rule", "任一处完整的最终答案有黄底即可通过。")
        marks = "".join(self.finding_card(f, "黄标位置") for f in self.data["findings"]
                        if f["kind"] == "highlight")
        return (f'<h2 id="yellow">标黄核查</h2><p>{html_text(rule)}</p>'
                f'<p class="audit-summary">{info}</p>{"".join(gaps)}{marks}')

    def questions(self):
        chunks = ['<h2 id="questions">逐题定位</h2>']
        for q in self.data["questions"]:
            question = q["question"]
            locs = [{"caption": "题干起点", **question}]
            if q.get("answer"):
                locs.append({"caption": "解答起点", **q["answer"]})
            chunks.append(
                f'<details class="audit-item"><summary><b>{html_text(q["title"])}</b> '
                f'{self.position(question)}（{len(q["items"])} 项）</summary>'
                f'<details><summary>题干与解答位置</summary>{self.evidence(locs)}</details>'
            )
            for item in q["items"]:
                chunks.append(
                    f'<div class="audit-part"><b>{html_text(item["part"])} '
                    f'{html_text(item["request"])}</b> {self.statuses(item)}'
                    f'<p>原答 {html_text(item["printed"])}</p>'
                )
                if item["printed"] != item["verified"]:
                    chunks.append(f'<p>复算 {html_text(item["verified"])}</p>')
                if item.get("note"):
                    chunks.append(f'<p>{html_text(item["note"])}</p>')
                if item["result_locations"]:
                    chunks.append(
                        '<details><summary>查看原答区域</summary>'
                        f'{self.evidence(item["result_locations"])}</details>'
                    )
                chunks.append('</div>')
            chunks.append('</details>')
        return "".join(chunks)

    def render(self, has_marked_pdf):
        count = len(self.data["questions"])
        items = sum(len(q["items"]) for q in self.data["questions"])
        open_label = "打开批注 PDF" if has_marked_pdf else "打开原 PDF"
        nav = ('<nav aria-label="核查目录"><a href="#math">数学核查</a>　'
               '<a href="#yellow">标黄核查</a>　<a href="#questions">逐题定位</a></nav>')
        summary = (f'<p>{len(self.doc)} 页，{count} 道主问题，{items} 个作答项。'
                   f' <a href="{html_text(self.url)}" target="_blank" rel="noopener">{open_label}</a></p>')
        return nav + summary + self.findings() + self.highlights() + self.questions()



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
                    verify_marked_pdf(doc, target, data["pdf_sha256"])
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
    .audit-item{background:#fff;border:1px solid #d4dfeb;margin:10px 0;padding:10px 14px;border-radius:6px}
    .audit-item summary{cursor:pointer}
    .audit-item .coords{display:block;color:#555;font-size:13px}
    .audit-item p{margin:8px 0}
    .audit-part{border-top:1px solid #d4dfeb;padding:8px 0;overflow-wrap:anywhere}
    .audit-evidence{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,240px),1fr));gap:12px;margin:10px 0}
    .audit-evidence figure{min-width:0;margin:0;border-left:2px solid #d4dfeb;padding-left:8px}
    .audit-evidence img{height:auto}
    .audit-badge{display:inline-block;padding:0 6px;border-radius:4px;font-size:13px}
    .status-answer{background:#fdecea;color:#a12330}
    .status-derivation{background:#fff4e5;color:#87380d}
    .status-ambiguity,.status-unverified,.status-uncertain{background:#e8f1fc;color:#214f76}
    .status-marked,.audit-summary{background:#fff3a5;color:#524200}
    .audit-summary{padding:5px 9px}
    .status-missing,.status-partial,.status-highlight{background:#f1e9f6;color:#6e367a}
    .status-ok,.status-not-applicable{background:#eef1f4;color:#46515d}
    @media (max-width:600px){body{padding:20px 12px 40px}.audit-item{padding:8px 10px}}

    """)
    h.append("</style></head><body>")
    h.append(f"<h1>{html_text(data.get('title', '数学试卷校对报告'))}</h1>")
    if audit_html is not None:
        scope = data.get("scope")
        if scope:
            h.append(f'<p class="meta">{html_text(scope)}</p>')
        h.append(audit_html)
    else:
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
