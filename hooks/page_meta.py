"""逐页元数据注入（不改教材原文）。

十七课的 description／主站对应页／相关词条在构建期注入 page.meta，模板从
page.meta 读取；正文文件的字节只承载教材原文与编者导读，元数据不落盘到正文，
免得一改元数据就把正文哈希改动。四语课页的 description 与关键词按各语自然
表达维护（description 在各自 front matter，关键词在本文件的 KEYWORDS_I18N）。

v1.0.0 的逐件 SHA256 基线存 SHA256SUMS-v1.0.0.txt（对应 Zenodo 归档版本）；
SHA256SUMS.txt 记录当前文件的哈希。

另在此生成三个机器可读文件：llms.txt（站点导读）、llms-full.txt（全书纯文本）、
index.json（结构化索引）。三者的标题与描述与本文件的 LESSONS／EXTRA 同源，
改描述只需改一处。
"""

import json
import os
import re
import subprocess

VERSION = "1.2.0"
PUBLISHED = "2026-11-26"          # v1.0.0 发布日；页面最后修订日另按 git 记录取值
DOI = "https://doi.org/10.5281/zenodo.24549949"

GLOSSARY = "https://jiayanyide.com/bazi/glossary/"
GLOSSARY_INDEX = "https://jiayanyide.com/bazi/glossary/terms/"
MAIN_LESSON = "https://jiayanyide.com/bazi/basic/lesson-%02d/"

# 词条：slug -> 显示名（主站词典实有页面）
TERMS = {
    "sizhu": "四柱",
    "rizhu": "日主",
    "yinyang": "阴阳",
    "wuxing": "五行",
    "tiangan": "天干",
    "dizhi": "地支",
    "canggan": "藏干",
    "shishen": "十神",
    "zhengguan": "正官",
    "qisha": "七杀",
    "zhengcai": "正财",
    "piancai": "偏财",
    "yongshen": "用神",
    "geju": "格局",
    "jishen": "吉神",
}

# 每课：description；主站课次；相关词条 slug
# description 以作者与书名起头，所嵌长尾词均经「词表检索结果.tsv」逐词核对，
# 只在教材 17 课原文或站内既有页面出现过的词才写入（未命中的复合词不用）。
LESSONS = {
    "L01": ("邝楚嘉（嘉言一得）《四柱八字基础教材》第1课 概论：什么是八字？本课先分清公历、农历与干支历三种记时，再讲命与运的关系、周易与八字的源流、主要门派与典籍，并排出十七课的学习路线图。",
            1, ["sizhu", "rizhu"]),
    "L02": ("邝楚嘉（嘉言一得）《四柱八字基础教材》第2课 阴阳五行：讲阴阳学说与阴阳的四大规律、四象理论、五行学说的特性与五行生克关系，并列出「一体多面」总论。",
            2, ["yinyang", "wuxing"]),
    "L03": ("邝楚嘉（嘉言一得）《四柱八字基础教材》第3课 天干及五合：十天干类象与属性逐一讲起，接着讲天干生克、天干与方位季节及人体部位的对应，最后说清天干五合的成合条件与合绊、合化。",
            3, ["tiangan"]),
    "L04": ("邝楚嘉（嘉言一得）《四柱八字基础教材》第4课 地支：十二地支的阴阳与五行属性、与四季方位时辰的对应、四孟四正四库的分组、六十甲子、地支藏干与地支生克。",
            4, ["dizhi", "canggan"]),
    "L05": ("邝楚嘉（嘉言一得）《四柱八字基础教材》第5课 地支关系：本课讲六合、六冲、六害、三合局与半合、拱合、会合、三刑、相破的构成条件及作用差别，帮助理解地支组合及其对命局结构的影响。",
            5, ["dizhi"]),
    "L06": ("邝楚嘉（嘉言一得）《四柱八字基础教材》第6课 八字排法：干支纪年如何起算、干支纪月为何以节气换月而不按农历初一、干支纪日与干支纪时的推算，五虎遁与时干推算，附完整排盘示例、大运排法与小运排法。",
            6, ["sizhu", "rizhu", "canggan"]),
    "L07": ("邝楚嘉（嘉言一得）《四柱八字基础教材》第7课 长生十二宫：长生十二宫的定义与十二宫各阶段、力量对比、四长生、四帝旺、四墓库，以及十天干在十二宫中的状态与长生十二宫表。",
            7, []),
    "L08": ("邝楚嘉（嘉言一得）《四柱八字基础教材》第8课 十神排法：先定日干，再按天干的同性与异性、五行与日干的生克关系逐一定出十神，附十神排法速查表与十神生克关系。",
            8, ["shishen", "rizhu"]),
    "L09": ("邝楚嘉（嘉言一得）《四柱八字基础教材》第9课 十神类象：正官、七杀、正偏财、印绶、食神、伤官、比肩、劫财的类象逐类讲解，每类列定义、多维类象与实战判断，并归纳五大经典矛盾。",
            9, ["shishen", "zhengguan", "qisha", "zhengcai", "piancai"]),
    "L10": ("邝楚嘉（嘉言一得）《四柱八字基础教材》第10课 十神组合（一）：立组合分析的框架——禄、刃与月劫，通根与透干，八字分析的三大步骤，以及四吉神与四凶神的划分。",
            10, ["shishen", "zhengguan"]),
    "L11": ("邝楚嘉（嘉言一得）《四柱八字基础教材》第11课 十神组合（二）：食神类象、财星类象、正官类象、印绶类象四吉神的宜忌，讲清同一本体在不同组合下结论为何不同。",
            11, ["zhengguan", "zhengcai", "piancai", "jishen"]),
    "L12": ("邝楚嘉（嘉言一得）《四柱八字基础教材》第12课 十神组合（三）：伤官类象、禄刃类象、七杀类象四凶神的宜忌，并说明四凶神逆用的思路与制化得当与否对组合分析的影响。",
            12, ["qisha", "shishen"]),
    "L13": ("邝楚嘉（嘉言一得）《四柱八字基础教材》第13课 十神实战：十神在学业、事业、婚姻三个领域的取用——各看哪些十神、在哪个位置看、怎样与岁运合看，附职业方向速查。",
            13, ["shishen"]),
    "L14": ("邝楚嘉（嘉言一得）《四柱八字基础教材》第14课 旺衰抑扶：八字流派总览、自党与异党、旺衰与强弱的区别、取用神的四大类型（扶抑用神、调候用神、通关用神、病药用神）、得令、得地与得势的判据，以及用神、忌神、喜神、仇神、闲神的定义。",
            14, ["yongshen", "geju"]),
    "L15": ("邝楚嘉（嘉言一得）《四柱八字基础教材》第15课 旺衰的用法：旺衰判断的三大标准，身旺与身弱各自的判据与宜忌——身旺宜抑、身旺忌扶，身弱宜扶、身弱忌抑。旺衰不是给命局打分，而是决定取用方向。",
            15, ["yongshen"]),
    "L16": ("邝楚嘉（嘉言一得）《四柱八字基础教材》第16课 神煞：吉神类、中性、凶神类神煞的逐项讲解，以及神煞运用的原则——以格局与旺衰为主，神煞为辅，不作单断依据。",
            16, ["jishen"]),
    "L17": ("邝楚嘉（嘉言一得）《四柱八字基础教材》第17课 大运流年：原局、大运、流年三者的关系，大运吉凶的判断，流年与大运如何合看，附岁运的具体用法与课程结语。",
            17, []),
}

# 一体多面的定义句。页面首屏、llms.txt、JSON-LD 的 DefinedTerm 三处逐字一致，
# 要改只改这一处，不要分别改三处文字。
YITI_DUOMIAN = ("一体多面，是指同一种太极之气因动静不同而分阴阳；"
                "放到具体命局中，其轻重与指向会随观察维度而改变。")

EXTRA = {
    "overview/": "嘉言一得（邝楚嘉）的四柱八字分析体系总纲：以格局为骨架，以十神及组合取象定细节。分五节：体系总貌、排盘与历法依据、十神类象与十神组合取象、子平格局与成败救应、交叉判断与奇门遁甲。",
    "exercises/": "教材十七课原有练习题 63 道，按课次编排，不附标准答案或解题过程，并标注对应教材和原题小节，供读者自学复习。",
    "exercises/exercises/": "十七课练习手册全文：按课次照录各课「练习」小节题干，未改字、未另编题，每题标注对应教材课次与原题小节。",
    "contact/": "教材交流、内容勘误与课程咨询的联系渠道：邮箱与微信；另说明受理范围，不设购买与报名入口，不受理个案批命与排盘。",
    "method/": YITI_DUOMIAN + "附定维度、看力量、观组合三步次序与原文出处。",
    "notes/": "教材十七课中的邝楚嘉按语，按课次汇总，附导读与原文位置；点条目回到正文。",
    "videos/": "教材要点的短视频讲解：强弱起点、伤官见官、同八字异结论、正官是否必定富贵、透干与通根五组，附对应课次与中文、英文口播链接。",
}

TITLES = {
    "L01": "概论", "L02": "阴阳五行", "L03": "天干及五合", "L04": "地支",
    "L05": "地支关系", "L06": "八字排法", "L07": "长生十二宫", "L08": "十神排法",
    "L09": "十神类象", "L10": "十神组合（一）", "L11": "十神组合（二）",
    "L12": "十神组合（三）", "L13": "十神实战", "L14": "旺衰抑扶",
    "L15": "旺衰的用法", "L16": "神煞", "L17": "大运流年",
}

# 四篇的分界与篇名，取自各课第二行（第一篇 · 入门篇 …）。
PARTS = [
    ("第一篇 入门篇", 1, 5),
    ("第二篇 操作篇", 6, 7),
    ("第三篇 十神篇", 8, 12),
    ("第四篇 实战篇", 13, 17),
]

# 四语的篇名（JSON-LD articleSection／hasPart 的 part 用），按篇序号 0—3。
PART_LABELS = {
    "zh": ["第一篇 入门篇", "第二篇 操作篇", "第三篇 十神篇", "第四篇 实战篇"],
    "zh-hant": ["第一篇 入門篇", "第二篇 操作篇", "第三篇 十神篇", "第四篇 實戰篇"],
    "en": ["Part 1 · Foundations", "Part 2 · Working the Chart",
           "Part 3 · The Ten Gods", "Part 4 · Applied Reading"],
    "ja": ["第一篇 入門篇", "第二篇 操作篇", "第三篇 十神篇", "第四篇 実戦篇"],
    "ko": ["제1편 입문편", "제2편 조작편", "제3편 십신편", "제4편 실전편"],
}

LOCALES = ("zh", "zh-hant", "en", "ja", "ko")
LOCALE_PREFIX = {"zh": "", "zh-hant": "zh-hant/", "en": "en/", "ja": "ja/", "ko": "ko/"}
LOCALE_SUFFIX = {"zh": "", "zh-hant": ".zh-hant", "en": ".en", "ja": ".ja", "ko": ".ko"}


def _part_index(num):
    for i, (_name, lo, hi) in enumerate(PARTS):
        if lo <= num <= hi:
            return i
    return 0


def _part_of(num):
    for name, lo, hi in PARTS:
        if lo <= num <= hi:
            return name
    return ""


# 中文课页关键词（术语＋长尾），逐词经原文核对；未命中的复合词（如「三合局成立条件」
# 「真太阳时排盘」）不收，改列原文实有词（「三合局」「排盘」「八字排盘」等）。
KEYWORDS = {
    "textbook/L01/": ["四柱八字", "八字", "四柱", "命与运", "干支历", "正官逻辑学"],
    "textbook/L02/": ["阴阳五行", "阴阳学说", "五行学说", "五行生克", "四象理论", "一体多面"],
    "textbook/L03/": ["天干", "天干类象", "天干生克", "天干五合", "合绊与合化"],
    "textbook/L04/": ["地支", "十二地支", "地支藏干", "六十甲子", "四孟四正四库", "地支生克"],
    "textbook/L05/": ["六合", "六冲", "六害", "三合局", "半合", "拱合", "三刑", "相破"],
    "textbook/L06/": ["八字排盘", "排盘", "干支纪年", "干支纪月", "干支纪日", "干支纪时", "五虎遁", "大运排法"],
    "textbook/L07/": ["长生十二宫", "十二宫", "长生十二宫表", "四长生", "四帝旺", "四墓库"],
    "textbook/L08/": ["十神", "日干", "十神排法", "十神生克", "十神排法速查表"],
    "textbook/L09/": ["十神类象", "正官类象", "七杀类象", "正偏财类象", "印绶类象", "食神类象", "伤官类象"],
    "textbook/L10/": ["十神组合", "通根", "透干", "月劫", "四吉神", "四凶神"],
    "textbook/L11/": ["四吉神", "食神类象", "财星类象", "正官类象", "印绶类象"],
    "textbook/L12/": ["四凶神", "伤官类象", "禄刃类象", "七杀类象", "逆用"],
    "textbook/L13/": ["十神实战", "学业", "事业", "婚姻", "职业方向"],
    "textbook/L14/": ["旺衰抑扶", "旺衰", "强弱", "自党与异党", "取用神",
                      "扶抑用神", "调候用神", "通关用神", "病药用神", "得令", "得地", "得势"],
    "textbook/L15/": ["旺衰判断", "身旺", "身弱", "从强", "旺衰的用法"],
    "textbook/L16/": ["神煞", "天乙贵人", "文昌", "驿马", "桃花", "空亡", "羊刃"],
    "textbook/L17/": ["大运", "流年", "岁运", "原局", "大运吉凶", "流年与大运"],
}

# 四语课页关键词：逐词在该课译文里逐字可查（英文不分大小写），不用中文词硬译。
KEYWORDS_I18N = {
    "zh-hant": {
        "L01": ["八字", "命與運", "善易者不卜", "學習路線圖", "八字門派與典籍"],
        "L02": ["陰陽學說", "四象理論", "五行學說", "一體多面"],
        "L03": ["天干", "天干類象", "天干生克", "天干五合"],
        "L04": ["地支", "地支藏干", "六十甲子", "地支生克"],
        "L05": ["六合", "六沖", "六害", "三合局", "三刑", "相破"],
        "L06": ["干支紀年", "干支紀月", "干支紀日", "干支紀時", "八字排法", "大運的排法"],
        "L07": ["長生十二宮", "十二宮各階段", "力量對比", "十天干"],
        "L08": ["十神", "日干（日元）", "十神排法", "十神生克關係"],
        "L09": ["十神類象", "正官類象", "七殺（偏官）類象", "正偏財類象", "印綬類象", "傷官類象"],
        "L10": ["祿、刃與月劫", "通根與透干", "四吉神與四凶神"],
        "L11": ["食神類象", "財星類象", "正官類象", "印綬類象"],
        "L12": ["傷官類象", "祿刃類象", "七殺類象", "四凶神之逆用"],
        "L13": ["學業", "事業", "婚姻", "十神"],
        "L14": ["旺衰", "自黨與異黨", "取用神", "得令、得地、得勢", "用神"],
        "L15": ["旺衰判斷", "身旺", "身弱", "從強"],
        "L16": ["神煞", "天乙貴人", "文昌", "驛馬", "空亡"],
        "L17": ["大運", "流年", "歲運", "原局"],
    },
    "en": {
        "L01": ["eight characters", "four pillars", "fate and luck", "Zhouyi", "schools and texts"],
        "L02": ["yin and yang", "four images", "five phases", "one body, many faces"],
        "L03": ["ten stems", "generation and check", "five combinations", "stems and the body"],
        "L04": ["branches", "sixty pairs", "hidden stems", "four beginnings", "generation and check"],
        "L05": ["six harmonies", "six clashes", "six harms", "triple harmonies", "three punishments"],
        "L06": ["stem and branch", "solar terms", "setting out a chart", "luck cycles", "small cycles"],
        "L07": ["twelve stages", "twelve stages of growth and decline", "balance of force", "ten stems"],
        "L08": ["ten gods", "day stem", "five relations", "same polarity and different polarity"],
        "L09": ["ten gods", "direct officer", "seven killings", "seal", "eating god", "wounding officer"],
        "L10": ["lu, the blade and the month rob", "rooting and showing", "four fortunate", "four unlucky"],
        "L11": ["eating god", "wealth", "direct officer", "seal", "one substance, different combinations"],
        "L12": ["wounding officer", "lu and the blade", "seven killings", "the four unlucky turned round"],
        "L13": ["study", "career", "marriage", "ten gods"],
        "L14": ["schools of the eight characters", "own party", "other party", "useful god",
                "season, ground and company", "adverse"],
        "L15": ["strength", "strong self", "weak self", "three standards", "what suits a strong self"],
        "L16": ["fortunate stars", "neutral stars", "fierce stars", "principle for using the stars"],
        "L17": ["luck cycle", "the chart, the luck and the year", "judging the year with the luck", "worked cases"],
    },
    "ja": {
        "L01": ["八字", "命と運", "周易", "学習ロードマップ", "四柱"],
        "L02": ["陰陽学説", "四象理論", "五行学説", "一体多面"],
        "L03": ["天干", "天干の類象", "天干の生剋", "天干の五合"],
        "L04": ["地支", "六十甲子", "地支蔵干", "地支の生剋"],
        "L05": ["六合", "六沖", "六害", "三合局", "三刑"],
        "L06": ["干支紀年", "干支紀月", "干支紀日", "干支紀時", "八字の排法", "大運の排法"],
        "L07": ["長生十二宮", "十二宮", "十天干"],
        "L08": ["十神", "日干", "十神の排法", "十神の生剋関係"],
        "L09": ["十神類象", "正官類象", "七殺（偏官）類象", "正偏財類象", "印綬類象"],
        "L10": ["通根と透干", "四吉神", "四凶神", "月劫"],
        "L11": ["食神類象", "財星類象", "正官類象", "印綬類象"],
        "L12": ["傷官類象", "禄刃類象", "七殺類象", "四凶神"],
        "L13": ["学業", "事業", "婚姻", "十神"],
        "L14": ["旺衰", "自党と異党", "用神", "得令", "得地", "得勢"],
        "L15": ["旺衰判断", "身旺", "身弱"],
        "L16": ["神煞", "吉神類の神煞", "中性の神煞", "凶神類の神煞"],
        "L17": ["原局", "大運", "流年", "歳運"],
    },
    "ko": {
        "L01": ["사주", "명과 운", "주역", "학습 로드맵"],
        "L02": ["음양학설", "사상이론", "오행학설", "일체다면"],
        "L03": ["천간", "천간 유상", "천간 생극", "천간 오합"],
        "L04": ["지지", "육십갑자", "지지 장간", "지지 생극"],
        "L05": ["육합", "육충", "육해", "삼합국", "삼형"],
        "L06": ["간지 기년", "간지 기월", "간지 기일", "간지 기시", "사주 세우기", "대운 세우기"],
        "L07": ["장생십이궁", "십이궁", "십천간"],
        "L08": ["십신", "일간", "십신 배열법", "십신 생극 관계"],
        "L09": ["십신유상", "정관유상", "칠살유상", "정편재유상", "인수유상"],
        "L10": ["사길신과 사흉신", "통근", "투간", "월겁"],
        "L11": ["식신유상", "재성유상", "정관유상", "인수유상"],
        "L12": ["상관유상", "록인유상", "칠살유상", "사흉신의 역용"],
        "L13": ["학업", "사업", "혼인", "십신"],
        "L14": ["왕쇠", "자당과 이당", "용신", "득령", "득지", "득세"],
        "L15": ["왕쇠 판단", "신왕", "신약"],
        "L16": ["신살", "길신류 신살", "중성 신살", "흉신류 신살"],
        "L17": ["원국", "대운", "유년", "세운"],
    },
}

# Person.knowsAbout：作者确实涉及的专业领域，按各语既有用词。
KNOWS_ABOUT = {
    "zh": ["四柱八字", "十神", "子平格局", "奇门遁甲"],
    "zh-hant": ["四柱八字", "十神", "子平格局", "奇門遁甲"],
    "en": ["BaZi", "ten gods", "Ziping pattern analysis", "Qimen Dunjia"],
    "ja": ["四柱八字", "十神", "子平格局", "奇門遁甲"],
    "ko": ["사주팔자", "십신", "자평 격국", "기문둔갑"],
}


def _build():
    desc, main, keys = {}, {}, {}
    for lid, (d, num, term_list) in LESSONS.items():
        url = "textbook/%s/" % lid
        desc[url] = d
        main[url] = {
            "num": num,
            "label": "第%d课" % num,
            "url": MAIN_LESSON % num,
            "terms": [{"name": TERMS[s], "url": "%s%s/" % (GLOSSARY, s)} for s in term_list],
            "index": GLOSSARY_INDEX,
        }
        keys[url] = list(KEYWORDS.get(url, []))
    desc.update(EXTRA)
    return desc, main, keys


DESCRIPTIONS, MAIN_SITE, KEYWORDS = _build()


def _split_locale(url):
    """把页面 url 拆成 (语种, 去前缀的相对 url)。"""
    for loc in ("zh-hant", "en", "ja", "ko"):
        if url == loc + "/":
            return loc, ""
        if url.startswith(loc + "/"):
            return loc, url[len(loc) + 1:]
    return "zh", url


def _git_date(path):
    """取该文件最后一次提交的日期（YYYY-MM-DD）。取不到就回落发布日。"""
    try:
        out = subprocess.run(
            ["git", "log", "-1", "--format=%cs", "--", path],
            cwd=os.path.dirname(os.path.abspath(__file__)),
            capture_output=True, text=True, timeout=5,
        )
        d = out.stdout.strip()
        if re.match(r"^\d{4}-\d{2}-\d{2}$", d):
            return d
    except Exception:
        pass
    return PUBLISHED


def _word_count(text):
    """中文字数口径：汉字逐字计，连续拉丁字母／数字算一个词。"""
    han = len(re.findall(r"[\u4e00-\u9fff]", text))
    latin = len(re.findall(r"[A-Za-z0-9]+", text))
    return han + latin


_NOTE_ROW = re.compile(
    r"^\|\s*\[([^\]]+)\]\(([^)]+)\)\s*\|\s*(.+?)\s*\|\s*$")
_ANCHOR_NUM = re.compile(r"#an-(\d+)$")


def _notes_items(md, base):
    """从按语索引页的表格里取条目，供 JSON-LD 的 ItemList 使用。

    直接解析页面本身，索引改一条，机器可读那份同步改，不会两边对不上。
    """
    items = []
    for line in md.split("\n"):
        m = _NOTE_ROW.match(line.strip())
        if not m:
            continue
        section, href, title = m.group(1), m.group(2), m.group(3)
        # 页内写的是 textbook/L01.md#an-01，机读链接要的是部署后的目录地址。
        href = href.replace(".md#", "/#")
        url = base + href[3:] if href.startswith("../") else base + href.lstrip("/")
        a = _ANCHOR_NUM.search(href)
        lm = re.search(r"(L\d+)/?#an-", href)
        lid = lm.group(1) if lm else ""
        num = int(lid[1:]) if lid else 0
        items.append({
            "position": len(items) + 1,
            "name": title,
            "section": section,
            "url": url,
            "anchor": "an-%s" % a.group(1) if a else "",
            "lesson": lid,
            "lessonNo": num,
        })
    return items


def _fm_title(path):
    """读一个课页译文 front matter 里的 title（没有则返回空串）。"""
    try:
        with open(path, encoding="utf-8") as f:
            t = f.read()
    except OSError:
        return ""
    if not t.startswith("---"):
        return ""
    fm = t.split("---", 2)[1]
    for line in fm.split("\n"):
        if line.startswith("title:"):
            v = line[len("title:"):].strip()
            if len(v) >= 2 and v[0] == '"' and v[-1] == '"':
                v = v[1:-1]
            return v
    return ""


def on_config(config):
    """把全书的章节清单与版本信息挂到 config.extra，模板与 JSON-LD 共用。"""
    base = config["site_url"]
    docs_dir = config["docs_dir"]
    chapters = []
    for i in range(1, 18):
        lid = "L%02d" % i
        chapters.append({
            "num": i,
            "title": "第%d课 %s" % (i, TITLES[lid]),
            "url": "%stextbook/%s/" % (base, lid),
            "part": _part_of(i),
            "description": DESCRIPTIONS["textbook/%s/" % lid],
        })
    config["extra"]["chapters"] = chapters

    # 四语章节表（hasPart 的 name/url 用各语课页自己的 title，不把中文标题带进译文页）
    by_lang = {"zh": chapters}
    for loc in ("zh-hant", "en", "ja", "ko"):
        lst = []
        pre = LOCALE_PREFIX[loc]
        for i in range(1, 18):
            lid = "L%02d" % i
            src = os.path.join(docs_dir, "textbook", lid + LOCALE_SUFFIX[loc] + ".md")
            title = _fm_title(src) or ("第%d课 %s" % (i, TITLES[lid]))
            lst.append({
                "num": i,
                "title": title,
                "url": "%s%stextbook/%s/" % (base, pre, lid),
                "part": PART_LABELS[loc][_part_index(i)],
            })
        by_lang[loc] = lst
    config["extra"]["chapters_by_lang"] = by_lang
    config["extra"]["book_version"] = VERSION
    config["extra"]["book_published"] = PUBLISHED
    config["extra"]["book_doi"] = DOI
    return config


def on_page_context(context, page, config, nav):
    loc, rel = _split_locale(page.url)
    d = DESCRIPTIONS.get(rel)
    if d and not page.meta.get("description") and loc == "zh":
        page.meta["description"] = d
    if rel in MAIN_SITE:
        page.meta["main_site"] = MAIN_SITE[rel]
        num = MAIN_SITE[rel]["num"]
        page.meta["keywords"] = list(KEYWORDS_I18N.get(loc, {}).get("L%02d" % num) or KEYWORDS.get(rel, []))
        page.meta["lesson_no"] = num
        page.meta["section"] = PART_LABELS[loc][_part_index(num)]
        if not page.meta.get("lesson_title"):
            page.meta["lesson_title"] = page.meta.get("title") or ("第%d课 %s" % (num, TITLES["L%02d" % num]))
    # 字数与修订日：JSON-LD 的 wordCount／dateModified 与页脚可见日期共用。
    page.meta["word_count"] = _word_count(page.markdown or "")
    page.meta["revised"] = _git_date(page.file.abs_src_path)
    if rel == "notes/":
        page.meta["notes_items"] = _notes_items(page.markdown or "", config["site_url"])
    if rel == "method/":
        page.meta["definition"] = YITI_DUOMIAN
    page.meta["locale"] = loc
    page.meta["rel_url"] = rel
    page.meta["knows_about"] = KNOWS_ABOUT[loc]
    return context


# ── 机器可读文件 ────────────────────────────────────────────────────

def _md_to_text(md):
    """把教材 Markdown 折成可读纯文本，供 llms-full.txt 使用。"""
    lines = []
    for raw in md.split("\n"):
        s = raw.rstrip()
        if not s:
            lines.append("")
            continue
        if s.startswith("基础教材 ·"):          # 页眉行，不是内容
            continue
        if s.startswith("???"):                  # 折叠块标题保留为小标题
            m = re.search(r'"(.*?)"', s)
            if m:
                lines.append("【%s】" % m.group(1))
            continue
        s = re.sub(r"^>\s?", "", s)              # 引用符号
        s = re.sub(r"^#{1,6}\s*", "", s)         # 标题井号
        s = re.sub(r"\*\*(.+?)\*\*", r"\1", s)   # 粗体
        s = re.sub(r"`([^`]*)`", r"\1", s)       # 行内代码
        s = re.sub(r"^\|[\s:\-|]+\|$", "", s)    # 表格分隔行
        if s.startswith("|") and s.endswith("|"):
            s = " ｜ ".join(x.strip() for x in s.strip("|").split("|"))
        s = re.sub(r"^\s*[-*]\s+", "· ", s)      # 列表
        s = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", s)
        s = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", s)
        lines.append(s)
    text = "\n".join(lines)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _write(path, content):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(content)


def on_post_build(config):
    """生成 llms.txt、llms-full.txt 与 index.json。"""
    base = config["site_url"]
    site_dir = config["site_dir"]
    docs_dir = config["docs_dir"]

    # 一 · llms.txt：站点导读（llmstxt.org 的 H1 + 摘要 + 分节链接）
    L = []
    L.append("# 四柱八字基础教材")
    L.append("")
    L.append("> 邝楚嘉（嘉言一得）著，基础班四篇十七课、12+万字，2026 年发布，现行 v%s，"
             "DOI 10.5281/zenodo.24549949。教材原文、无答案练习与结构化附录在此免费公开阅读。" % VERSION)
    L.append("")
    L.append("本站是《四柱八字基础教材》的单一内容源。正文为作者自撰，逐课原文未删改。"
             "内容属传统命理理论，书中的判断与推演是该体系内部的结论，不宣称已获现代科学确证，"
             "也不构成吉凶占卜服务，亦不构成医学、法律或投资建议。引用请标注书名、作者、版本与 DOI。")
    L.append("")
    L.append("内容出自作者二十余年的排盘实践与十余年教学；引古籍原文处随文标注书名。")
    L.append("")
    L.append("## 正文（十七课）")
    L.append("")
    for i in range(1, 18):
        lid = "L%02d" % i
        url = "textbook/%s/" % lid
        L.append("- [第%d课 · %s](%s%s): %s" % (i, TITLES[lid], base, url, DESCRIPTIONS[url]))
    L.append("")
    L.append("## 练习")
    L.append("")
    L.append("- [练习说明](%sexercises/): %s" % (base, DESCRIPTIONS["exercises/"]))
    L.append("- [练习题手册（无答案）](%sexercises/exercises/): %s" % (base, DESCRIPTIONS["exercises/exercises/"]))
    L.append("")
    L.append("## 附录数据")
    L.append("")
    L.append("- [六十甲子表 CSV](%sappendix-data/bazi-jiazi.csv): 六十甲子与纳音的对照数据。" % base)
    L.append("- [十神查法 CSV](%sappendix-data/bazi-shishen.csv): 日干对十天干取十神的对照表。" % base)
    L.append("- [长生十二宫 CSV](%sappendix-data/bazi-zhangsheng.csv): 十天干在十二地支的长生状态。" % base)
    L.append("- [神煞查法 CSV](%sappendix-data/bazi-shensha.csv): 常用神煞的起法对照。" % base)
    L.append("")
    L.append("## 方法论")
    L.append("")
    L.append("- [体系总纲](%soverview/): 以格局为骨架，以十神及组合取象定细节；五节：体系总貌、排盘与历法依据、十神类象与十神组合取象、子平格局与成败救应、交叉判断与奇门遁甲。" % base)
    L.append("- [一体多面](%smethod/): %s三步次序为定维度、看力量、观组合。" % (base, YITI_DUOMIAN))
    L.append("- [邝楚嘉按语索引](%snotes/): 十七课里作者的按语，按课次汇总，逐条回原文。" % base)
    L.append("- [配套视频](%svideos/): 教材要点的短视频讲解，中文口播与英文口播各一版。" % base)
    L.append("")
    L.append("## 作者、版本与许可")
    L.append("")
    L.append("- [关于嘉言一得](%sauthor/): 作者简介、研究方向与公开档案。" % base)
    L.append("- [版权与版本说明](%srights/): 版本记录、DOI 与分层授权。" % base)
    L.append("- [课程与教学服务](%scourses/): 教材、练习与附录免费公开；研修班另行成书。" % base)
    L.append("- [联系与勘误](%scontact/): 教材交流、内容勘误与课程咨询的联系渠道；不设购买与报名入口。" % base)
    L.append("")
    L.append("授权分层，不统一：教材与练习为 CC BY-NC-SA 4.0，附录数据为 CC BY 4.0，自编脚本为 MIT。")
    L.append("")
    L.append("## 相关站点")
    L.append("")
    L.append("- [术数网 jiayanyide.com](https://jiayanyide.com/): 同一作者的术数主站，"
             "含十七课完整原文与例题、术语词典、专题研究。")
    L.append("- [中国历法与历史天文 kuangchujia.com](https://kuangchujia.com/): 节气与岁首、干支纪日、"
             "二十八宿宿度的考据与数据，与本站分属两套体系。")
    L.append("- [潮俗网 chaoshanwiki.com](https://chaoshanwiki.com/): 潮汕民俗数字知识库，"
             "与本站无内容交叠。")
    L.append("")
    L.append("## Optional")
    L.append("")
    L.append("- [全书纯文本 llms-full.txt](%sllms-full.txt): 十七课正文与练习的纯文本，供整本检索或语料使用。" % base)
    L.append("- [结构化索引 index.json](%sindex.json): 课次、篇名、描述、关键词与字数的机读清单。" % base)
    L.append("- [全站页面清单 sitemap.xml](%ssitemap.xml)" % base)
    L.append("- [源文件与版本记录](https://github.com/Kuangchujia/bazi-textbook)")
    L.append("")
    _write(os.path.join(site_dir, "llms.txt"), "\n".join(L))

    # 二 · llms-full.txt：全书纯文本
    SEP = "=" * 60
    F = []
    F.append("四柱八字基础教材（v%s，%s）" % (VERSION, PUBLISHED))
    F.append("作者：邝楚嘉（嘉言一得）　DOI：%s" % DOI)
    F.append("来源：%s" % base)
    F.append("授权：教材与练习 CC BY-NC-SA 4.0；附录数据 CC BY 4.0。引用请标注书名、作者、版本与 DOI。")
    F.append("说明：本文件为教材正文的纯文本汇编，供检索与语料使用；正式阅读请回到上述网址。")
    F.append("内容出自作者二十余年的排盘实践与十余年教学；引古籍原文处随文标注书名。")
    F.append("")
    for i in range(1, 18):
        lid = "L%02d" % i
        path = os.path.join(docs_dir, "textbook", "%s.md" % lid)
        with open(path, encoding="utf-8") as f:
            md = f.read()
        F.append(SEP)
        F.append("第%d课　%s（%s）" % (i, TITLES[lid], _part_of(i)))
        F.append("网址：%stextbook/%s/" % (base, lid))
        F.append(SEP)
        F.append("")
        F.append(_md_to_text(md))
        F.append("")
    for name, title in (("exercises/exercises.md", "练习题手册（无答案）"),):
        path = os.path.join(docs_dir, name)
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                F.append(SEP)
                F.append(title)
                F.append("网址：%sexercises/exercises/" % base)
                F.append(SEP)
                F.append("")
                F.append(_md_to_text(f.read()))
                F.append("")
    _write(os.path.join(site_dir, "llms-full.txt"), "\n".join(F))

    # 三 · index.json：结构化索引
    pages = []
    for i in range(1, 18):
        lid = "L%02d" % i
        url = "textbook/%s/" % lid
        path = os.path.join(docs_dir, "textbook", "%s.md" % lid)
        with open(path, encoding="utf-8") as f:
            words = _word_count(f.read())
        pages.append({
            "url": base + url,
            "type": "lesson",
            "lesson": i,
            "part": _part_of(i),
            "title": "第%d课 %s" % (i, TITLES[lid]),
            "description": DESCRIPTIONS[url],
            "keywords": KEYWORDS.get(url, []),
            "mainSite": MAIN_LESSON % i,
            "words": words,
        })
    pages.insert(0, {
        "url": base,
        "type": "home",
        "title": "四柱八字基础教材",
        "description": DESCRIPTIONS.get("", "邝楚嘉（嘉言一得）《四柱八字基础教材》四篇十七课、12+万字的在线阅读与引用入口。"),
    })
    for url, kind, title in (
        ("exercises/", "exercises", "练习说明"),
        ("exercises/exercises/", "exercises", "练习题手册（无答案）"),
        ("author/", "about", "关于嘉言一得"),
        ("rights/", "about", "版权与版本说明"),
        ("courses/", "about", "课程与教学服务"),
        ("overview/", "method", "体系总纲"),
        ("method/", "method", "一体多面方法论"),
        ("notes/", "method", "邝楚嘉按语索引"),
        ("videos/", "videos", "配套视频"),
        ("contact/", "about", "联系与勘误"),
    ):
        pages.append({
            "url": base + url,
            "type": kind,
            "title": title,
            "description": DESCRIPTIONS.get(url, ""),
        })
    index = {
        "site": base,
        "name": "四柱八字基础教材",
        "version": VERSION,
        "published": PUBLISHED,
        "author": {"name": "邝楚嘉", "alternateName": "嘉言一得"},
        "license": "CC BY-NC-SA 4.0（教材与练习）；CC BY 4.0（附录数据）",
        "doi": DOI,
        "chapters": config["extra"]["chapters"],
        "pages": pages,
    }
    _write(os.path.join(site_dir, "index.json"),
           json.dumps(index, ensure_ascii=False, indent=2))
