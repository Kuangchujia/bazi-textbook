# -*- coding: utf-8 -*-
"""构建期修 Markdown 的两类渲染缺陷（不动正文文件一个字节）。

为什么在构建期修、不改源文件：
docs/textbook/*.md 的字节承载教材原文，逐件 SHA256 记在 SHA256SUMS.txt，
与 Zenodo 归档包 v1.1.0 对齐。改源文件会破这套校验，也会让「原文未动」这句话不成立。
而 `**` 多一个空格、表格前少一个空行，都只是排版写法问题，改的是呈现，不是文字。

三类缺陷与判据（2026-11-30 实测，全站命中 6 个文件 24 处）：
1. 加粗不生效：`**` 紧跟空白，Python-Markdown 不认作强调起始标记，星号原样输出。
   例 `> ** 《三命通会》论正官**：` → 页面显示 `** 《三命通会》论正官**`。
2. 四星连写：`**甲。**** 乙**`，空格落在第二对上；去掉空格即可，四星本就能解成两个 <strong>。
3. 表格不渲染：管道表紧贴上一段文字、中间无空行，整表退化为一段竖线文字。
   例 `答案` 下一行直接 `| 维度 | 判断 | 依据 |`。

另有一类：整段只有奇数个 `**`（原文漏了收尾）。按段落统计，补在引号内或首个句末标点后；
段落内成对的（如跨两个 `>` 行）不动，避免把正常加粗切断。

三类都只在非代码区生效：围栏代码块与行内代码原样保留。
"""

import re

# `**` 前只认行首与空白。**不能**把中文标点算进来：`**《子平真詮》定其宗：** 沈孝瞻曰`
# 这类是「闭合标记＋空格」，星号前面正是「：」，一并收进来就会把标点后的字距吃掉。
_BOLD_LEAD = re.compile(r'(^|\s)\*\*[ \t\u3000]+(?=\S)', re.M)
# `**甲。**** 乙**`：闭合紧跟开启，四星连写。
_BOLD_QUAD = re.compile(r'\*\*\*\*[ \t\u3000]+(?=\S)')
_FENCE = re.compile(r'^\s{0,3}(```|~~~)')
_CODE_SPAN = re.compile(r'`[^`\n]*`')
_SENT_END = re.compile(r'[。！？!?]')
_QUOTE_END = re.compile(r'["”」』]')

# 全角标点两侧的多余空格：`十神 ，是`、`之本 ：明`、`， 实误`。这类空格是转写残留，
# 中文排版里不该有。只认全角标点与汉字相邻的情形，英文页里 `word : word` 不受影响。
_SP_BEFORE = re.compile(r'(?<=[\u4e00-\u9fff\u3000-\u303f\uff01-\uff60])[ \t\u3000]+'
                        r'(?=[：，。；！？、）】》」』])')
_SP_AFTER = re.compile(r'(?<=[：，。；！？、])[ \t\u3000]+(?=[\u4e00-\u9fff])')
# 开括号前的空格：`经典四忌口诀 （《三命通会》）`。必须要求空格前是汉字，
# 否则会把 `> 《三命通会》` 里引用块的标记空格也吃掉。
_SP_BEFORE_OPEN = re.compile(r'(?<=[\u4e00-\u9fff])[ \t\u3000]+(?=[（【《「『])')


def _fix_run(seg):
    """单个代码区外的片段：修前导空格、四星连写、全角标点旁空格。"""
    seg, k1 = _BOLD_LEAD.subn(r'\1**', seg)
    seg, k2 = _BOLD_QUAD.subn('****', seg)
    seg, k3 = _SP_BEFORE.subn('', seg)
    seg, k4 = _SP_AFTER.subn('', seg)
    seg, k5 = _SP_BEFORE_OPEN.subn('', seg)
    return seg, k1 + k2 + k3 + k4 + k5


def _fix_line(line):
    out, last, n = [], 0, 0
    for m in _CODE_SPAN.finditer(line):
        seg, k = _fix_run(line[last:m.start()])
        n += k
        out.append(seg)
        out.append(m.group(0))
        last = m.end()
    seg, k = _fix_run(line[last:])
    n += k
    out.append(seg)
    return ''.join(out), n


def _balance_block(lines):
    """段落内 `**` 个数为奇数时补一个收尾标记。返回 (新行列表, 补的个数)。

    收尾位置：优先收在开头之后第一个后引号之前（引文类加粗的天然边界），
    没有引号则收在第一处句末标点之后。这样 `"**注福注禄…为卿为相？"` 补成
    `"**…为卿为相？**"`，而 `**预测结果只是手段，不是目的。` 补成 `**…不是目的。**`。
    """
    joined = '\n'.join(lines)
    if joined.count('**') % 2 == 0:
        return lines, 0

    i = joined.rfind('**')
    q = _QUOTE_END.search(joined, i + 2)
    if q:
        pos = q.start()
    else:
        s = _SENT_END.search(joined, i + 2)
        pos = s.end() if s else len(joined)

    # 把块级偏移换算回行内偏移
    off = 0
    out = list(lines)
    for idx, ln in enumerate(lines):
        if pos <= off + len(ln):
            out[idx] = ln[:pos - off] + '**' + ln[pos - off:]
            break
        off += len(ln) + 1
    return out, 1


def _fix_tables(lines):
    """管道表前补空行。只在非代码区、且上一行确实是一般段落时补。"""
    out, n, in_fence = [], 0, False
    for line in lines:
        if _FENCE.match(line):
            in_fence = not in_fence
            out.append(line)
            continue
        if (not in_fence
                and line.lstrip().startswith('|')
                and out
                and out[-1].strip()
                and not out[-1].lstrip().startswith('|')
                and not out[-1].lstrip().startswith('>')):
            out.append('')
            n += 1
        out.append(line)
    return out, n


def _apply(markdown):
    lines = markdown.split('\n')
    n_fix = 0
    in_fence = False

    # 第一遍：逐行修空格与四星；同时记下哪些行属于同一段落
    blocks, cur = [], []
    for i, line in enumerate(lines):
        if _FENCE.match(line):
            in_fence = not in_fence
            if cur:
                blocks.append(cur)
                cur = []
            continue
        if in_fence:
            if cur:
                blocks.append(cur)
                cur = []
            continue
        lines[i], k = _fix_line(line)
        n_fix += k
        if line.strip():
            cur.append(i)
        elif cur:
            blocks.append(cur)
            cur = []
    if cur:
        blocks.append(cur)

    # 第二遍：按段落补收尾
    for idxs in blocks:
        fixed, k = _balance_block([lines[i] for i in idxs])
        if k:
            for j, i in enumerate(idxs):
                lines[i] = fixed[j]
            n_fix += k

    lines, tables = _fix_tables(lines)
    return '\n'.join(lines), n_fix, tables


def on_page_markdown(markdown, **kwargs):
    out, n_fix, tables = _apply(markdown)
    if n_fix or tables:
        page = kwargs.get('page')
        src = getattr(page, 'file', None)
        print('[md_fix] %-28s fix=%d table=%d' % (getattr(src, 'src_uri', '?'), n_fix, tables))
    return out
