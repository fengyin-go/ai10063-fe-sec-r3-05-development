"""受限富文本：剪贴板粘贴预览与落库前的统一清洗。

只保留段落与普通强调（p / br / strong / em），其它元素要么被拆掉外壳、
要么整段丢弃。清洗过程中不解析外部资源，也不会产生任何网络请求。
同时提供纯文本序列化（强调写回 ``**`` / ``*``），用于导出与找回字面内容。
"""
from __future__ import annotations

from html import escape
from html.parser import HTMLParser
import re
from typing import Any

ALLOWED_TAGS = ["p", "br", "strong", "em"]
ALLOWED_TAG_SET = set(ALLOWED_TAGS)

# 会被整段丢弃的元素（脚本、样式、联网/嵌入型元素、表单控件等）。
DANGEROUS_TAGS = {
    "script", "style", "iframe", "frame", "frameset", "applet", "object",
    "embed", "img", "image", "link", "meta", "base", "form", "input",
    "textarea", "select", "option", "button", "svg", "math", "video",
    "audio", "source", "track", "picture", "template", "noscript", "canvas",
    "xml", "html", "head", "body", "title",
}
# 没有保留为元素、但可以当作段落边界的常见外壳。
BLOCK_TAGS = {
    "p", "div", "section", "article", "li", "ul", "ol", "header", "footer",
    "table", "tbody", "thead", "tr", "td", "th", "blockquote", "pre",
    "h1", "h2", "h3", "h4", "h5", "h6", "figure", "figcaption",
}
ALIASES = {"b": "strong", "i": "em"}
VOID_ELEMENTS = {"img", "image", "embed", "input", "link", "meta", "base",
                 "source", "track", "frame", "applet"}
# 只是透明外壳、不需要段落分隔的未知元素会保留里层内容。


def _esc(text: str) -> str:
    return escape(text, quote=False)


def _normalise_newlines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def plain_inline_to_html(text: str) -> str:
    """把纯文本片段转成受限 HTML：转义字面量，只识别普通强调标记。"""
    escaped = _esc(text)
    # 旧式纯文本粘贴里的强调标记；标记本身不进入正文。
    escaped = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", escaped, flags=re.S)
    escaped = re.sub(r"__([^_]+?)__", r"<strong>\1</strong>", escaped, flags=re.S)
    escaped = re.sub(r"(?<!\*)\*([^*\n]+?)\*(?!\*)", r"<em>\1</em>", escaped, flags=re.S)
    return escaped.replace("\n", "<br>")


class _PlainWriter(HTMLParser):
    """把已清洗的段落内部 HTML 序列化回纯文本（强调保留标记）。"""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if tag == "strong":
            self.out.append("**")
        elif tag == "em":
            self.out.append("*")
        elif tag == "br":
            self.out.append("\n")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() == "br":
            self.out.append("\n")

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag == "strong":
            self.out.append("**")
        elif tag == "em":
            self.out.append("*")

    def handle_data(self, data: str) -> None:
        self.out.append(data)


def html_fragment_to_plain(fragment: str) -> str:
    writer = _PlainWriter()
    writer.feed(fragment)
    writer.close()
    return "".join(writer.out).strip()


class _BlockBuilder(HTMLParser):
    """把任意 HTML 拆成只含允许元素的段落内部 HTML 列表。"""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.blocks: list[str] = []
        self.current: list[str] = []
        # 每个打开标签记 (原始名, 实际输出名或 None 表示透明外壳)
        self.open_tags: list[tuple[str, str | None]] = []
        self.danger_tag: str | None = None
        self.danger_matches = 0
        self.unknown_names: set[str] = set()
        # 显式段落外壳的嵌套深度；未知元素只有位于段落内部时才作为透明外壳保留文字。
        self.block_depth = 0
        # 未知透明外壳的嵌套数：段落外的未知内容不进入预览树。
        self.transparent_depth = 0

    # -- helpers ----------------------------------------------------------
    def flush(self) -> None:
        while self.open_tags:
            _original, emitted = self.open_tags.pop()
            if emitted:
                self.current.append(f"</{emitted}>")
        raw = "".join(self.current).strip()
        if raw and html_fragment_to_plain(raw).strip():
            self.blocks.append(raw)
        self.current = []
        self.block_depth = 0
        self.transparent_depth = 0

    def close_open_to(self, tag: str) -> None:
        for index in range(len(self.open_tags) - 1, -1, -1):
            original, emitted = self.open_tags[index]
            if original == tag:
                break
        else:
            return
        while len(self.open_tags) > index:
            _original, emitted = self.open_tags.pop()
            if emitted:
                self.current.append(f"</{emitted}>")

    # -- parser callbacks -------------------------------------------------
    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if self.danger_tag is not None:
            if tag == self.danger_tag:
                self.danger_matches += 1
            # 丢弃危险元素内部的全部内容和标签。
            return
        if tag in DANGEROUS_TAGS:
            self.danger_tag = tag
            self.danger_matches = 1
            self.unknown_names.add(tag)
            if tag in VOID_ELEMENTS:
                # img / embed 等空元素没有结束标签，不能吞掉后续段落。
                self.danger_tag = None
                self.danger_matches = 0
            return
        if tag in BLOCK_TAGS:
            self.flush()
            self.open_tags.append((tag, None))
            self.block_depth = 1
            return
        if tag == "br":
            self.current.append("<br>")
            return
        emitted = ALIASES.get(tag, tag)
        if emitted in ALLOWED_TAG_SET:
            self.current.append(f"<{emitted}>")
            self.open_tags.append((tag, emitted))
            return
        # 无害的未知元素：拆掉外壳保留里层内容，不复制任何属性。
        self.unknown_names.add(tag)
        self.open_tags.append((tag, None))
        self.transparent_depth += 1

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if self.danger_tag is not None:
            return
        if tag == "br":
            if self.block_depth > 0:
                self.current.append("<br>")
            return
        if tag not in ALLOWED_TAG_SET and tag not in BLOCK_TAGS:
            self.unknown_names.add(tag)

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if self.danger_tag is not None:
            if tag == self.danger_tag:
                self.danger_matches -= 1
                if self.danger_matches <= 0:
                    self.danger_tag = None
            return
        if tag in BLOCK_TAGS:
            self.flush()
            return
        self.close_open_to(tag)

    def handle_data(self, data: str) -> None:
        if self.danger_tag is not None:
            return
        if self.block_depth == 0:
            if self.transparent_depth > 0 or not data.strip():
                # 段落外、未知元素里的散落文字：不进入预览树。
                return
            # 没有 <p> 外壳的合法内容（例如纯 <strong> 片段）按一段处理。
            self.block_depth = 1
        self.current.append(_esc(data))

    def finish(self) -> list[str]:
        self.close()
        while self.open_tags:
            _original, emitted = self.open_tags.pop()
            if emitted:
                self.current.append(f"</{emitted}>")
        self.flush()
        return self.blocks


def build_blocks(html_text: str) -> tuple[list[str], list[str]]:
    builder = _BlockBuilder()
    builder.feed(html_text)
    blocks = builder.finish()
    return blocks, sorted(builder.unknown_names)


def _plain_to_blocks(plain_text: str) -> list[str]:
    text = _normalise_newlines(plain_text).strip("\n")
    if not text.strip():
        return []
    # 空行分段；段内的单个换行保留成 br。
    chunks = re.split(r"\n[ \t]*\n", text)
    blocks: list[str] = []
    for chunk in chunks:
        if not chunk.strip():
            continue
        blocks.append(plain_inline_to_html(chunk.strip("\n")))
    return blocks


def _plain_to_single_block(plain_text: str) -> list[str]:
    text = _normalise_newlines(plain_text).strip("\n")
    return [plain_inline_to_html(text)] if text.strip() else []


def sanitize_clipboard(raw_html: str | None, plain: str | None,
                       *, combined: bool = True) -> dict[str, Any]:
    """清洗一次剪贴板粘贴，返回段落、规范 HTML 与纯文本。

    ``raw_html`` 是剪贴板的 text/html 风味，``plain`` 是 text/plain 风味。
    两者同时存在时以 HTML 为准保留强调；原始纯文本会原样保存以便找回。
    ``combined=False`` 用于单段编辑：不把单个换行拆成多个段落。
    """
    html_text = (raw_html or "").strip()
    plain_text = plain or ""
    unknown: list[str] = []
    if html_text:
        blocks, unknown = build_blocks(html_text)
        if not blocks:
            blocks = (_plain_to_blocks(plain_text) if combined
                      else _plain_to_single_block(plain_text))
    else:
        blocks = (_plain_to_blocks(plain_text) if combined
                  else _plain_to_single_block(plain_text))

    paragraphs: list[dict[str, str]] = []
    for index, inner in enumerate(blocks, start=1):
        paragraphs.append({
            "pid": f"p{index}",
            "html": f"<p>{inner}</p>",
            "text": html_fragment_to_plain(inner),
        })

    canonical_html = "".join(item["html"] for item in paragraphs)
    canonical_plain = "\n\n".join(item["text"] for item in paragraphs)
    return {
        "paragraphs": paragraphs,
        "html": canonical_html,
        "plain": canonical_plain,
        "source_plain": plain_text,
        "allowed_tags": list(ALLOWED_TAGS),
        "dropped_elements": unknown,
        "external_requests": [],
    }


def _inner_html(paragraph_html: str) -> str:
    match = re.match(r"\s*<p>(.*)</p>\s*$", paragraph_html, flags=re.S)
    return match.group(1) if match else paragraph_html


def sanitize_paragraph(raw_html: str | None, plain: str | None) -> dict[str, Any]:
    """清洗单个段落的编辑结果；多段会被合并为同一段里的换行。"""
    result = sanitize_clipboard(raw_html, plain, combined=False)
    blocks = [item["html"] for item in result["paragraphs"]]
    inner = "<br>".join(_inner_html(item) for item in blocks)
    return {
        "html": f"<p>{inner}</p>",
        "text": html_fragment_to_plain(inner),
        "source_plain": result["source_plain"],
        "allowed_tags": result["allowed_tags"],
        "dropped_elements": result["dropped_elements"],
        "external_requests": [],
    }


def canonical_text(paragraphs: list[dict[str, Any]]) -> str:
    """段落列表 → 导出纯文本（强调写回标记，段落之间空行）。"""
    return "\n\n".join(
        html_fragment_to_plain(_inner_html(str(item.get("html", ""))))
        for item in paragraphs
        if item.get("html")
    )
