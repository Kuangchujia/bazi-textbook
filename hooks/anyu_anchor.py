# -*- coding: utf-8 -*-
"""
按语锚点构建期注入（层 1）

背景：简体教材页正文里带 <a id="an-NN"></a> 空锚点，按语索引页（notes）与方法论页（method）
      共 144 条链接跳到这些锚点。繁、英、日、韩四语教材页一个锚点都没有，链接只能落到页首。

做法：不改源文件，在 on_page_markdown 阶段按 hooks/anyu_map.json 注入。
      映射表由 i18n/publish/_build_anyu_map.py 生成（人工逐条核过的 111 处），
      格式：{ "textbook/L01.ja.md": [["an-01", 174, "邝楚嘉記：命と運は八字の…"], …] }
      第三项是目标行前 60 字指纹，用于定位；行号仅供参考、不参与匹配，
      故 front matter 剥离、行数变化都不会失准。

三条硬规矩：
  1. 找不到指纹、或指纹命中多行 → 抛异常让构建失败（--strict 下不允许静默漏插）。
  2. 同一页内锚点号不得重复；已存在同名锚点则跳过（幂等）。
  3. 只插空锚点，不碰任何文字。
"""
import json
import os

_MAP = None
MAP_NAME = 'anyu_map.json'


def _load_map():
    global _MAP
    if _MAP is None:
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), MAP_NAME)
        if os.path.exists(path):
            with open(path, encoding='utf-8') as f:
                _MAP = json.load(f)
        else:
            _MAP = {}
    return _MAP


def on_page_markdown(markdown, page, config, files):
    # Windows 下 src_path 用反斜杠（textbook\\L01.ja.md），GitHub Actions 用正斜杠；
    # 映射表统一记正斜杠，这里先归一，避免本地能建、线上不建。
    src = (getattr(page.file, 'src_path', '') or '').replace('\\', '/')
    rows = _load_map().get(src)
    if not rows:
        return markdown

    lines = markdown.split('\n')
    inserts = []          # (行下标, 锚点号)
    for row in rows:
        anchor, _src_line, fp = row[0], row[1], row[2]
        if '<a id="%s">' % anchor in markdown:
            continue                                   # 幂等
        fp = fp.strip()
        idx = [i for i, ln in enumerate(lines) if ln.strip().startswith(fp)]
        if len(idx) != 1:
            raise RuntimeError(
                '[anyu_anchor] %s 锚点 %s 定位失败：指纹命中 %d 行（应为 1）。'
                '指纹=%r。源文件或译文改动后须重跑 _build_anyu_map.py。'
                % (src, anchor, len(idx), fp[:40]))
        inserts.append((idx[0], anchor))

    if not inserts:
        return markdown

    seen = set()
    for _i, a in inserts:
        if a in seen:
            raise RuntimeError('[anyu_anchor] %s 锚点 %s 重复登记' % (src, a))
        seen.add(a)

    # 自下而上插，避免下标位移
    for i, anchor in sorted(inserts, key=lambda x: -x[0]):
        lines[i:i] = ['<a id="%s"></a>' % anchor, '']

    return '\n'.join(lines)
