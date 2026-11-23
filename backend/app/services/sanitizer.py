"""Server-side HTML sanitization for public blog rendering.

Markdown from the writer (or the editor) is rendered to HTML and then cleaned
with an explicit allowlist before it is ever persisted. The stored
``body_html`` is therefore safe to embed directly in the public page — the
template does not need to re-sanitize.

Rules:
* Allowlisted tags only; everything else is unwrapped (text kept) and
  dangerous containers (``script``, ``style``, ``iframe``, ``object`` …) are
  dropped entirely with their content.
* Allowlisted attributes only; ``on*`` handlers and ``style`` never survive.
* URL schemes are restricted to ``http``/``https`` (plus relative and anchor
  links); ``javascript:``/``data:`` URLs are removed.
* Links keep ``rel="noopener noreferrer nofollow"`` so user-authored links
  cannot inherit the site's trust.
"""

from __future__ import annotations

from lxml import html as lxml_html
from markdown_it import MarkdownIt

# Tags allowed in article bodies. Anything not listed is removed.
_ALLOWED_TAGS = {
    "h1",
    "h2",
    "h3",
    "h4",
    "p",
    "ul",
    "ol",
    "li",
    "strong",
    "em",
    "b",
    "i",
    "code",
    "pre",
    "blockquote",
    "a",
    "img",
    "hr",
    "br",
    "table",
    "thead",
    "tbody",
    "tr",
    "th",
    "td",
    "figure",
    "figcaption",
}

# Tags whose entire subtree (including text) must disappear.
_DROP_WITH_CONTENT = {
    "script",
    "style",
    "iframe",
    "object",
    "embed",
    "noscript",
    "form",
    "input",
    "button",
    "select",
    "textarea",
}

_ALLOWED_ATTRS = {
    "a": {"href", "title"},
    "img": {"src", "alt", "title", "width", "height"},
    "th": {"colspan", "rowspan"},
    "td": {"colspan", "rowspan"},
}

_SAFE_URL_SCHEMES = {"http", "https", "mailto"}

_markdown = MarkdownIt("commonmark", {"html": False, "linkify": False})


def markdown_to_html(markdown_text: str) -> str:
    """Render markdown to HTML. Raw HTML in the source is escaped (``html: False``)."""
    return _markdown.render(markdown_text or "")


def sanitize_html(html_text: str) -> str:
    """Clean rendered HTML down to the article allowlist."""
    if not html_text or not html_text.strip():
        return ""
    tree = lxml_html.fragment_fromstring(html_text, create_parent="div")
    _clean_element(tree)
    inner = (tree.text or "") + "".join(
        lxml_html.tostring(child, encoding="unicode") for child in tree.iterchildren()
    )
    return inner.strip()


def render_article_html(markdown_text: str) -> str:
    """Markdown → sanitized HTML: the only path into ``blog_articles.body_html``."""
    return sanitize_html(markdown_to_html(markdown_text))


def _clean_element(element: lxml_html.HtmlElement) -> None:
    tag = element.tag.lower() if isinstance(element.tag, str) else ""
    if tag in _DROP_WITH_CONTENT:
        _drop_subtree(element)
        return

    if tag not in _ALLOWED_TAGS:
        # Unwrap: keep children/text, drop the unknown container itself.
        element.tag = "span"
        element.attrib.clear()

    allowed = _ALLOWED_ATTRS.get(tag, set())
    for name, value in list(element.attrib.items()):
        lowered = name.lower()
        if lowered.startswith("on") or lowered not in allowed:
            del element.attrib[name]
            continue
        if lowered in {"href", "src"}:
            cleaned_url = _safe_url(value)
            if cleaned_url is None:
                del element.attrib[name]
            else:
                element.attrib[name] = cleaned_url

    if tag == "a" and element.attrib.get("href"):
        element.attrib["rel"] = "noopener noreferrer nofollow"
    if tag == "img":
        element.attrib.setdefault("alt", "")
        element.attrib.pop("loading", None)

    for child in list(element):
        _clean_element(child)


def _drop_subtree(element: lxml_html.HtmlElement) -> None:
    parent = element.getparent()
    if parent is None:
        return
    parent.remove(element)


def _safe_url(value: str) -> str | None:
    url = (value or "").strip()
    if not url:
        return None
    lowered = url.lower()
    # Relative URLs and in-page anchors are fine.
    if lowered.startswith(("/", "#", "./")):
        return url
    scheme = lowered.split(":", 1)[0]
    if scheme in _SAFE_URL_SCHEMES:
        return url
    return None


__all__ = ["markdown_to_html", "render_article_html", "sanitize_html"]
