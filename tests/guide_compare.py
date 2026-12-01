"""Whether a new guide screenshot still shows the same layout as the saved one.

The pictures are judged in squares of ``TILE_PX`` pixels. Font smoothing shifts the edges of letters a little, so their
pixels change by a moderate amount; a block that has moved, grown, gone or swapped places replaces dark text, bars and
badges with background, or the reverse, so its pixels change by a large amount. A pixel counts as different when a
colour channel changes by more than ``CHANNEL_SLACK``; a square is flagged when more than ``TILE_SHARE`` of its pixels
differ, and one flagged square is enough to call the layout changed.

The two thresholds were measured on the eleven pictures (November 2026): two retakes on the same machine differ in no
square; a 0.6 px blur over a whole picture, standing in for different font smoothing, flags at most 0.2 % of a square;
the smallest real edit tried (a chart legend removed) changes 8.1 % of one square, and most change 15 % or more.
"""

from __future__ import annotations

import io

from PIL import Image, ImageChops

SIZE_SLACK_PX = 4  # a picture this much wider or taller is still the same layout
CHANNEL_SLACK = 96  # a pixel counts as different when a channel differs by more than this
TILE_PX = 32  # the side of each square judged on its own
TILE_SHARE = 0.04  # a square is flagged when more than this share of its pixels differ


def changed_pixels(old: Image.Image, new: Image.Image) -> Image.Image:
    """A mask of the shared top-left area: 255 where a pixel differs by more than ``CHANNEL_SLACK``, else 0."""
    width, height = min(old.width, new.width), min(old.height, new.height)
    box = (0, 0, width, height)
    red, green, blue = ImageChops.difference(old.crop(box), new.crop(box)).split()
    largest = ImageChops.lighter(ImageChops.lighter(red, green), blue)  # each pixel's largest channel difference
    return largest.point(lambda value: 255 if value > CHANNEL_SLACK else 0)


def worst_tile_share(old: Image.Image, new: Image.Image) -> float:
    """The largest share of differing pixels in any square; a part square at the edge counts against a whole one."""
    mask = changed_pixels(old, new)
    worst = 0
    for top in range(0, mask.height, TILE_PX):
        for left in range(0, mask.width, TILE_PX):
            tile = mask.crop((left, top, min(left + TILE_PX, mask.width), min(top + TILE_PX, mask.height)))
            worst = max(worst, tile.histogram()[255])
    return worst / (TILE_PX * TILE_PX)


def same_layout(expected: bytes, actual: bytes) -> bool:
    old = Image.open(io.BytesIO(expected)).convert("RGB")
    new = Image.open(io.BytesIO(actual)).convert("RGB")
    if abs(old.width - new.width) > SIZE_SLACK_PX or abs(old.height - new.height) > SIZE_SLACK_PX:
        return False
    return worst_tile_share(old, new) <= TILE_SHARE
