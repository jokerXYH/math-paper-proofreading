---
name: math-paper-proofreading
description: 用户要求检查数学 PDF、校对初高中数学试卷或讲义、核对答案及解答步骤、检查漏标黄或标出错误时使用。支持图片、DOCX、横向多栏、扫描件 OCR、同卷夹答和题答分文件。逐题定位并独立复算，输出带原稿标注和改法对照的离线 HTML，按需生成批注 PDF。
license: MIT
metadata:
  version: 2.4.0
  author: jokerXYH
  homepage: https://github.com/jokerXYH/math-paper-proofreading
---

# 数学试卷与答案核查

只有题目时检查条件、可解性、图文、题号和用词。核对答案时逐小问复算最终值、解集和解答步骤。只查标黄时按小问定位最终结果，数学状态填 `unverified`。只查数学时，标黄状态填 `not-applicable`。

## 定位题目和答案

1. 用 Python 3.10+ 和 `requirements.txt`。输入是图片或 DOCX 时用 `scripts/prepare_input.py`。扫描卷需要文字定位时用 `scripts/ocr_pdf.py`，取证仍回到原稿。
2. 用切题脚本生成题号、页码、栏位、`qid` 和裁图。核对实际版面、跨栏跨页延续、`likely_question` 候选和小问完整性。先看图确认原题，再使用文本层。
3. 卷末答案使用 `answers.json`，同题内的解答参考 `text_full` 与原页，分文件时用 `scripts/align_answers.py` 找配对候选。同号题依据章节、页栏和 `qid` 区分。局部坐标可用 `scripts/locate.py` 或 `scripts/extract_pdf.py --crop` 查找。

~~~sh
python scripts/cut_questions.py "原稿.pdf" --merge -o "输出/cut"
~~~

[横向三栏、坐标与分项证据](references/answer-audit.md) 记录教辅排法、数据格式和调用示例。

## 数学核查

- 按本地题干独立求解，再对照原答。逐项核对定义域、单位、精度、全部解、端点与几何摆位。动角题单独验证转向、停止、碰撞和 0° / 180° 的平分取向。
- 对能表达为数值、式子或解集的内容使用 `scripts/verify_answer.py` 辅助检验。安装 `requirements-math.txt` 可用 SymPy 和 Math-Verify。用 `--equation`、`--value` 或 `--solve` 时一并核对定义域和全部解。几何图示、文字证明和 OCR 模糊处结合原页判断。
- 终答错误、缺解、解答步骤问题和条件歧义分别记录。多解按题设核验是否写全。改编题以本地条件复算。参见 [数学验证](references/math-verification.md) 与 [题目核查清单](references/error-checklist.md)。

## 标黄核查

- 在原 PDF 上检查每个最终结果。题干填空或解答中一处完整黄底即可。多值和分段结果核对全部值、区间及对应关系。作图题若黄标语句明确指出所求图或结果，按该结论核对。
- 使用 `scripts/answer_audit.py` 导出整页的矢量黄底和高亮批注候选。扫描页或疑似漏标时，用 `--page` 和 `--bbox` 对最终答案框取样。对照原图逐值确认黄底覆盖，记录完整、未标、部分标黄或待确认。

~~~sh
python scripts/answer_audit.py "原稿.pdf" -o "输出/黄标索引.json"
python scripts/answer_audit.py "原稿.pdf" --page 4 --bbox 315 532 532 553
~~~

## 输出与复核

[分项核查 JSON](references/answer-audit.md) 记录每题题干、解答、两类状态、具体问题和原稿矩形。沿用 `make_report.py` 和 `draw_annotations.py`。

在 `findings.note` 写明具体改法，在 `findings.locations` 框出需要改的位置。把原答和复核结果分填 `printed` 与 `verified`，让 HTML 能直接对照。漏标时在 `highlight_note` 写明要补标的值。

~~~sh
python scripts/draw_annotations.py --src "原稿.pdf" --spec "audit.json" --dst "输出/批注.pdf"
python scripts/make_report.py "audit.json" --pdf "原稿.pdf" --marked-pdf "输出/批注.pdf" -o "输出"
~~~

分项核查默认生成单文件 HTML。只需网页时省略批注命令及 `--marked-pdf`。对照切题清单核对报告的题号和小问，列出未定位或未确认的项目及原因。重新打开输出文件核对原页裁图、页栏和批注书签。批注输到新文件。

按任务调用可选能力。多人复算使用 `scripts/make_solver_tasks.py` 与 `scripts/compare_answers.py`，独立求解时提供完整题干和图形。需要交互式复核使用 `scripts/make_review.py`。用户要求题源时参考 [原题检索与比对](references/jyeoo-workflow.md)。修改技能或发布前运行 `scripts/validate_skill.py` 和 `scripts/run_regression.py`。
