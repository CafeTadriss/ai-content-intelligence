"""Trafilatura extractor with a BeautifulSoup fallback."""

from __future__ import annotations

import logging
import re

from bs4 import BeautifulSoup

from app.providers.extraction.base import ExtractionResult

logger = logging.getLogger(__name__)

_WHITESPACE = re.compile(r"\s+")
_REMOVE_TAGS = ["script", "style", "noscript", "nav", "footer", "header", "aside", "form"]


class TrafilaturaExtractor:
    name = "trafilatura+beautifulsoup"

    def extract(self, html: str, *, url: str) -> ExtractionResult:
        text = ""
        try:
            import trafilatura

            text = (
                trafilatura.extract(
                    html,
                    url=url,
                    include_comments=False,
                    include_tables=True,
                    favor_recall=True,
                    output_format="txt",
                )
                or ""
            ).strip()
        except Exception as exc:
            logger.warning(
                "trafilatura_extraction_failed",
                extra={"extra_fields": {"url": url, "error": str(exc)}},
            )

        if len(text) >= 200:
            return ExtractionResult(
                text=_WHITESPACE.sub(" ", text),
                title=self._extract_title(html),
                method="trafilatura",
                success=True,
            )

        fallback = self._beautifulsoup_extract(html)
        if fallback:
            combined = text or fallback
            return ExtractionResult(
                text=_WHITESPACE.sub(" ", combined),
                title=self._extract_title(html),
                method="beautifulsoup",
                success=len(combined) >= 200,
                error=None if len(combined) >= 200 else "Extracted text is too short",
            )

        return ExtractionResult(
            text=text,
            title=self._extract_title(html),
            method="trafilatura",
            success=False,
            error="No usable text could be extracted",
        )

    @staticmethod
    def _beautifulsoup_extract(html: str) -> str:
        soup = BeautifulSoup(html, "html.parser")
        for tag in soup(_REMOVE_TAGS):
            tag.decompose()
        main = soup.find("article") or soup.find("main") or soup.body or soup
        paragraphs = [paragraph.get_text(" ", strip=True) for paragraph in main.find_all(["p", "h1", "h2", "h3", "li"])]
        text = "\n".join(paragraph for paragraph in paragraphs if paragraph)
        return text.strip()

    @staticmethod
    def _extract_title(html: str) -> str | None:
        soup = BeautifulSoup(html, "html.parser")
        if soup.title and soup.title.string:
            return soup.title.string.strip()[:500]
        heading = soup.find("h1")
        return heading.get_text(" ", strip=True)[:500] if heading else None
