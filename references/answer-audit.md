# 分项核查与黄标证据

## 三栏讲义定位

横向 A4 教辅通常按左、中、右顺序阅读，题干与“【解答】”交错，一题可跨栏、跨页。页眉课名和页脚页码是定位提示。预习、课堂、课后巩固等章节可重复编号，以 `qid`、物理页和栏目一起区分。“【问题情境】”“【初步探究】”等是同题内标题。题干中的新概念定义若在下一栏继续提问，仍算一个作答题。

先按 `cut_questions.py --merge` 出候选，再看图补齐小问、图形和续栏。编号可能是独立文本片段，WPS 公式文字层也会错映射变量、度号、上下标和分数。以渲染页面核对重要公式。扫描版可先 OCR，再回原 PDF 确认坐标与颜色。

## 标黄判定

- 给每个小问列出真正要交付的结果。数值填空以填入值为标黄目标。印在空外的单位或变量名可作上下文。题目要求完整关系时检查整个关系。
- 矢量黄底、PDF 高亮批注和扫描件像素都可作为证据。用 `answer_audit.py` 找黄标候选及取样，用原图判断逐值覆盖。标题、推导中间值和邻栏的黄底需与最终答案区分。
- 同一结果可在题干或解答任一处找到完整黄标。多值题只标部分值记为 `partial`。结论没有黄底记为 `missing`。原字或颜色辨不清记为 `uncertain`。记录漏标的原值及位置。
- 作图结论明确指向所求图时，可按标黄的结论语句核对。无适用答案或超出核查范围时用 `not-applicable`。

## 分项记录

保存 UTF-8 JSON。用 `answer_audit.py 原稿.pdf` 得到 `pdf_sha256`。页码、栏位从 1 起。旧切题清单的 `column` 从 0 起，写入本文件时加 1；通栏可省略 `column`。矩形是未旋转原页的左上原点坐标 `[x0,y0,x1,y1]`，单位 pt。使用 OCR 坐标时先转换并回图确认。一个答案可有多个框。

~~~json
{
  "title": "讲义答案核查",
  "scope": "按物理页和栏位定位",
  "columns": 3,
  "pdf_sha256": "<黄标索引中的 SHA-256>",
  "highlight_rule": "任一处完整标黄的最终答案即可通过。",
  "questions": [
    {
      "id": "Q001",
      "title": "预习第 1 题",
      "question": {"page": 1, "column": 1, "bbox": [40, 80, 230, 100]},
      "answer": {"page": 2, "column": 2, "bbox": [315, 50, 520, 74]},
      "items": [
        {
          "part": "（1）",
          "request": "求所有时间值",
          "printed": "2 秒或 6 秒",
          "verified": "2 秒或 6 秒",
          "math": "ok",
          "highlight": "partial",
          "highlight_note": "6 秒未标黄。",
          "result_locations": [
            {"page": 2, "column": 2, "bbox": [315, 85, 460, 104]}
          ]
        }
      ]
    }
  ],
  "findings": [
    {
      "id": "E01",
      "question_id": "Q001",
      "kind": "highlight",
      "title": "第 1（1）题部分标黄",
      "note": "补标 6 秒。",
      "locations": [
        {"page": 2, "column": 2, "bbox": [410, 85, 460, 104], "caption": "未标黄的 6 秒"}
      ]
    }
  ]
}
~~~

- `question` 和 `answer` 定位各自首行；无答时 `answer` 可用 `null`。题和问题 ID 在同一记录内唯一。`items` 按小问列出原答、复算和原答位置，数学依据可加 `note`。
- `math` 取 `ok`、`answer`、`derivation`、`ambiguity` 或 `unverified`。`highlight` 取 `marked`、`missing`、`partial`、`uncertain` 或 `not-applicable`。仅核查标黄时数学状态用 `unverified`。
- `findings` 可为空。批注类别 `answer`（红）、`derivation`（橙）、`ambiguity`（蓝）、`highlight`（紫）。可选 `label: [x,y]` 在空白位置打印编号，y 为文字基线。未标和部分标黄的逐题状态可直接写入 HTML；需要在 PDF 上框出对应值时提供 `highlight` 类位置。
- 题答分文件时，每份 PDF 分别记录坐标和哈希。在描述中引用另一份卷的页和题号。HTML 裁图需原稿，批注保存为新文件。若传入 `--marked-pdf`，使用由当前标记记录经 `draw_annotations.py` 生成的文件。报告会核对原稿哈希、批注版本和页版式。将 HTML 和批注 PDF 放在同一目录可一起移动。

## 调用示例

> 用 `$math-paper-proofreading` 逐题核对附件。定位题号、章节与页栏，独立复算终答、步骤和全部区间端点。检查每个最终答案是否完整标黄，题干或解答中的一处完整黄标即可。输出离线 HTML 和带书签的批注 PDF，注明错误的改法、漏标的值及原页位置。

> 用 `$math-paper-proofreading` 只核查附件最终答案的标黄。按小问列出未标、部分标黄和待确认项，给出页栏、漏标的值及原稿裁图，输出离线 HTML。
