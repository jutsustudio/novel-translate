"""Source cleanup: drop site boilerplate and author's notes before sending a
chapter to the model, which otherwise translates them dutifully."""

import re

_URL_JUNK = r"www\.|https?://"
# Watermarks and navigation left by Chinese web-novel mirror sites.
_SITE_JUNK = {
    "zh": (r"笔趣阁|biquge|22biqu|请记住|首发|手机阅读|本章未完|最新章节|全文免费"
           r"|纯文字在线|无弹窗|完整版|更新最快|百度搜索|加入书签|继续阅读|下一章"
           r"|上一章|目录|\.com|\.net|\.org|\.cn"),
}


def junk_pattern(source_lang):
    extra = _SITE_JUNK.get(source_lang)
    return re.compile(f"{_URL_JUNK}|{extra}" if extra else _URL_JUNK, re.IGNORECASE)


# Author's-note markers. STRONG ones alone identify a preamble; WEAK ones
# also appear in story prose and count only together with a divider line.
_PREAMBLE_STRONG = (
    "祝大家", "求票", "求推荐", "求月票", "求订阅", "求收藏", "致谢", "致敬",
    "鸣谢", "作者的话", "作者有话说", "作者说", "笔者", "码字", "ps:", "ps：",
    "p.s.", "p.s.:", "节快乐", "端午", "中秋", "春节", "国庆", "情人节",
    "本月最后", "本月底", "请假", "停更", "断更", "加更",
)
_PREAMBLE_WEAK = (
    "今天是", "明天是", "今日", "本章", "下章", "更新", "谢谢", "感谢", "节日",
    "本月", "本周", "新年",
)
_DIVIDER_CHARS = r"[─━—–\-_=*~·\.＝＊\s]"
_PREAMBLE_DIVIDER_RE = re.compile(
    rf"^\s*(?:{_DIVIDER_CHARS}{{3,}}|{_DIVIDER_CHARS}*(?:分割线|正文){_DIVIDER_CHARS}*)\s*$"
)
_PREAMBLE_MAX_LEN = 200   # author notes are short; story paragraphs aren't
_PREAMBLE_MAX_LEADING = 6


def strip_author_preamble(paragraphs):
    """Drop a leading author's-note block when one is clearly present.

    A. a short marker paragraph followed by a divider within the first few
       paragraphs: drop everything up to and including the divider;
    B. the first paragraph alone is short and has a STRONG marker: drop it;
    C. the chapter opens with a bare divider line: drop it.
    """
    while paragraphs and _PREAMBLE_DIVIDER_RE.match(paragraphs[0]):
        paragraphs = paragraphs[1:]
    if not paragraphs:
        return paragraphs

    head = paragraphs[:_PREAMBLE_MAX_LEADING]

    def has_marker(p, markers):
        low = p.lower()
        return len(p) <= _PREAMBLE_MAX_LEN and any(m in low for m in markers)

    divider = next((i for i, p in enumerate(head)
                    if _PREAMBLE_DIVIDER_RE.match(p)), None)
    if divider and any(has_marker(p, _PREAMBLE_STRONG + _PREAMBLE_WEAK)
                       for p in head[:divider]):
        return paragraphs[divider + 1:]

    if has_marker(head[0], _PREAMBLE_STRONG):
        return paragraphs[1:]
    return paragraphs


def clean_source(chapter, source_lang):
    """(title, paragraphs) of a source chapter with site junk, a duplicated
    title line and the author's preamble removed."""
    junk = junk_pattern(source_lang)
    title = (chapter.get("title") or "").strip()
    if junk.search(title):
        title = ""
    paras = [p.strip() for p in chapter.get("paragraphs", [])
             if p.strip() and not junk.search(p)]
    if paras and (not title or paras[0] == title):
        title = title or paras[0]
        paras = paras[1:]
    return title, strip_author_preamble(paras)
