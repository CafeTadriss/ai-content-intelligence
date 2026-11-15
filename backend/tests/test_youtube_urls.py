"""YouTube URL parsing tests."""

from __future__ import annotations

import pytest

from app.providers.youtube.urls import parse_youtube_video_id, youtube_watch_url

VIDEO_ID = "dQw4w9WgXcQ"


@pytest.mark.parametrize(
    "url",
    [
        f"https://www.youtube.com/watch?v={VIDEO_ID}",
        f"https://youtube.com/watch?v={VIDEO_ID}",
        f"https://m.youtube.com/watch?v={VIDEO_ID}",
        f"https://music.youtube.com/watch?v={VIDEO_ID}&feature=share",
        f"http://www.youtube.com/watch?v={VIDEO_ID}&t=42s",
        f"https://youtu.be/{VIDEO_ID}",
        f"https://youtu.be/{VIDEO_ID}?si=tracking",
        f"https://www.youtube.com/shorts/{VIDEO_ID}",
        f"https://www.youtube.com/shorts/{VIDEO_ID}?feature=share",
        f"https://www.youtube.com/embed/{VIDEO_ID}?start=5",
    ],
)
def test_parse_youtube_video_id_accepts_supported_forms(url: str) -> None:
    assert parse_youtube_video_id(url) == VIDEO_ID


@pytest.mark.parametrize(
    "url",
    [
        "",
        "   ",
        "not-a-url",
        f"ftp://youtube.com/watch?v={VIDEO_ID}",
        f"https://example.com/watch?v={VIDEO_ID}",
        "https://www.youtube.com/watch?v=short",
        f"https://www.youtube.com/watch?v={VIDEO_ID}x",
        "https://www.youtube.com/watch",
        f"https://www.youtube.com/?v={VIDEO_ID}",
        f"https://www.youtube.com/playlist?list={VIDEO_ID}",
        f"https://youtu.be/{VIDEO_ID}/extra",
        f"https://www.youtube.com/shorts/{VIDEO_ID}/extra",
    ],
)
def test_parse_youtube_video_id_rejects_other_forms(url: str) -> None:
    assert parse_youtube_video_id(url) is None


def test_youtube_watch_url_is_canonical() -> None:
    assert youtube_watch_url(VIDEO_ID) == f"https://www.youtube.com/watch?v={VIDEO_ID}"
