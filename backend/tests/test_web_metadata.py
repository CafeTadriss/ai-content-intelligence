"""Web metadata extraction tests using inline HTML fixtures."""

from __future__ import annotations

from datetime import UTC, datetime

from app.providers.web.metadata import WebMetadataExtractor, parse_safe_datetime

URL = "https://example.com/news/story"


def test_extracts_open_graph_and_resolves_relative_urls() -> None:
    html = """
    <html>
      <head>
        <title>Fallback title</title>
        <meta property="og:title" content="OpenGraph title" />
        <meta name="description" content="Meta description" />
        <meta name="author" content="Jane Writer" />
        <meta property="og:site_name" content="Example News" />
        <meta property="article:published_time" content="2026-11-01T10:00:00Z" />
        <meta property="article:modified_time" content="2026-11-02T11:30:00+03:30" />
        <meta property="og:image" content="/images/cover.jpg" />
        <link rel="canonical" href="/news/story?utm_source=feed" />
      </head>
      <body>content</body>
    </html>
    """

    metadata = WebMetadataExtractor().extract(html, url=URL)

    assert metadata.title == "OpenGraph title"
    assert metadata.description == "Meta description"
    assert metadata.author == "Jane Writer"
    assert metadata.publisher == "Example News"
    assert metadata.published_at == datetime(2026, 11, 1, 10, tzinfo=UTC)
    assert metadata.updated_at == datetime(2026, 11, 2, 8, 0, tzinfo=UTC)
    assert metadata.thumbnail_url == "https://example.com/images/cover.jpg"
    assert metadata.canonical_url == "https://example.com/news/story?utm_source=feed"


def test_extracts_json_ld_article_from_graph() -> None:
    html = """
    <html><head>
      <script type="application/ld+json">
      {
        "@context": "https://schema.org",
        "@graph": [
          {"@type": "WebSite", "name": "Site"},
          {
            "@type": ["NewsArticle", "Article"],
            "headline": "JSON-LD headline",
            "author": [{"@type": "Person", "name": "Ada Lovelace"}, {"@type": "Person", "name": "Grace Hopper"}],
            "publisher": {"@type": "Organization", "name": "Analytical Engine"},
            "datePublished": "2026-10-05",
            "dateModified": "2026-10-06T09:15:00Z"
          }
        ]
      }
      </script>
    </head><body></body></html>
    """

    metadata = WebMetadataExtractor().extract(html, url=URL)

    assert metadata.author == "Ada Lovelace, Grace Hopper"
    assert metadata.publisher == "Analytical Engine"
    assert metadata.published_at == datetime(2026, 10, 5, tzinfo=UTC)
    assert metadata.updated_at == datetime(2026, 10, 6, 9, 15, tzinfo=UTC)
    # JSON-LD does not override the document title in this extractor.
    assert metadata.title is None


def test_missing_or_ambiguous_dates_stay_none() -> None:
    html = """
    <html><head>
      <meta property="article:published_time" content="not-a-date" />
      <meta property="article:modified_time" content="2026-11-01T10:00:00" />
    </head><body></body></html>
    """

    metadata = WebMetadataExtractor().extract(html, url=URL)

    assert metadata.published_at is None
    assert metadata.updated_at is None


def test_falls_back_to_meta_date_and_twitter_fields() -> None:
    html = """
    <html><head>
      <meta name="twitter:title" content="Twitter title" />
      <meta name="twitter:description" content="Twitter description" />
      <meta name="twitter:image" content="https://cdn.example.com/twitter.jpg" />
      <meta name="date" content="2026-09-01" />
    </head><body></body></html>
    """

    metadata = WebMetadataExtractor().extract(html, url=URL)

    assert metadata.title == "Twitter title"
    assert metadata.description == "Twitter description"
    assert metadata.thumbnail_url == "https://cdn.example.com/twitter.jpg"
    assert metadata.published_at == datetime(2026, 9, 1, tzinfo=UTC)


def test_html_title_is_capped() -> None:
    long_title = "A" * 800
    html = f"<html><head><title>{long_title}</title></head><body></body></html>"

    metadata = WebMetadataExtractor().extract(html, url=URL)

    assert metadata.title is not None
    assert len(metadata.title) == 500


def test_safe_datetime_rejects_invalid_and_naive_values() -> None:
    assert parse_safe_datetime(None) is None
    assert parse_safe_datetime("") is None
    assert parse_safe_datetime("2026-13-40") is None
    assert parse_safe_datetime("2026-11-01T10:00:00") is None
    assert parse_safe_datetime("2026-11-01T10:00:00Z") == datetime(2026, 11, 1, 10, tzinfo=UTC)
