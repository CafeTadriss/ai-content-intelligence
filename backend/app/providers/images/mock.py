"""Deterministic local image provider for development and tests.

Produces a real, valid PNG (no network, no dependency on Pillow) so the whole
generate/store/serve path can be exercised offline. Output is intentionally
simple; the point is contract fidelity, not art.
"""

from __future__ import annotations

import hashlib
import struct
import zlib

from app.providers.images.base import (
    ImageGenerationRequest,
    ImageGenerationResult,
)


def _png_chunk(tag: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)


def _solid_png(width: int, height: int, rgb: tuple[int, int, int]) -> bytes:
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    row = b"\x00" + bytes(rgb) * width
    raw = row * height
    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", header)
        + _png_chunk(b"IDAT", zlib.compress(raw))
        + _png_chunk(b"IEND", b"")
    )


SIZE_BY_RATIO = {
    "1:1": (512, 512),
    "9:16": (288, 512),
    "16:9": (512, 288),
}


class MockImageProvider:
    name = "mock"
    model = "mock-deterministic-image-v1"

    def generate(self, request: ImageGenerationRequest) -> ImageGenerationResult:
        width, height = SIZE_BY_RATIO.get(request.aspect_ratio, (512, 512))
        # Deterministic colour derived from the prompt: same prompt+ratio,
        # same bytes, so checksums are stable in tests.
        digest = hashlib.sha256(f"{request.aspect_ratio}:{request.prompt}".encode()).digest()
        rgb = (digest[0], digest[1], digest[2])
        return ImageGenerationResult(
            image_bytes=_solid_png(width, height, rgb),
            content_type="image/png",
            provider=self.name,
            model=self.model,
            requested_size=f"{width}x{height}",
        )
