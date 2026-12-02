# 数学试卷与答案核查 Skill

面向初中、高中数学的试卷、答案册与教辅讲义。支持 1–4 栏候选定位、跨栏跨页复核、答案分文件配对、数学等价验证和最终答案标黄检查。报告为离线 HTML，含逐题索引、原页裁图、复算与更正。可生成带题干、解答和问题书签的批注 PDF。

## 安装

~~~sh
git clone https://github.com/jokerXYH/math-paper-proofreading.git
cd math-paper-proofreading
python -m pip install -r requirements.txt
~~~

Python 3.10+。将整个 `math-paper-proofreading` 文件夹放进 Codex 的 `~/.codex/skills/` 或 Cursor 的 `~/.cursor/skills/`。要做代数等价验证再安装 `requirements-math.txt`。需要扫描件 OCR 时按 [识别工具链](references/recognition.md) 选择引擎。

## 核查流程

~~~sh
python scripts/cut_questions.py "原稿.pdf" --merge -o "输出/cut"
python scripts/answer_audit.py "原稿.pdf" -o "输出/黄标索引.json"
# 核对数学与黄标，填写 audit.json 后生成输出
python scripts/draw_annotations.py --src "原稿.pdf" --spec "audit.json" --dst "输出/批注.pdf"
python scripts/make_report.py "audit.json" --pdf "原稿.pdf" --marked-pdf "输出/批注.pdf" -o "输出"
~~~

[核查数据格式及提示词](references/answer-audit.md) 含完整示例。分项报告显示数学结论、未标黄或部分标黄的位置、题干与解答原页。完整黄标可出现在题干填空或解答里。

## 现有工具

| 场景 | 工具 |
|---|---|
| PDF 文本层与局部裁图 | `extract_pdf.py`、`cut_questions.py`、`locate.py` |
| 扫描、图片或 DOCX | `ocr_pdf.py`、`prepare_input.py` |
| 题答分文件或盲解对照 | `align_answers.py`、`make_solver_tasks.py`、`compare_answers.py` |
| 分数、根式、区间与解集等价 | `verify_answer.py`，详见 [数学验证](references/math-verification.md) |
| 交互审阅与题源线索 | `make_review.py`、`search_original.py`、`diff_question.py`，按需使用 |
| 题干措辞和错字候选 | `typo_scan.py`，详见 [题目核查清单](references/error-checklist.md) |

旧版 `make_report.py results.json -o 报告目录` 仍支持 Markdown 和 HTML。用 `--html-only` 只生成 HTML。旧批注 `marks` / `notes` 规格同样可用。

## 验证与打包

~~~sh
python scripts/validate_skill.py
python scripts/run_regression.py
python scripts/verify_answer.py --self-test
git archive --format=zip --prefix=math-paper-proofreading/ -o math-paper-proofreading.zip HEAD
~~~

回归使用内置合成样卷。历史变更见 [CHANGELOG.md](CHANGELOG.md)，工具选型见 [参考与致谢](references/toolchain.md)。

[MIT](LICENSE)
