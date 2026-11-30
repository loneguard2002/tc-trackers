"""Whether a new guide screenshot still shows the same layout as the saved one.

Fonts are smoothed a little differently from one machine to the next, so a few pixels always differ; a block that has
moved, grown or gone changes many. The thresholds sit between the two.
"""

from __future__ import annotations

import io

from PIL import Image, ImageChops

SIZE_SLACK_PX = 4  # a picture this much wider or taller is still the same layout
CHANNEL_SLACK = 48  # a pixel counts as different when a channel differs by more than this
CHANGED_SHARE = 0.015  # the layout is the same while at most this share of pixels differ


def same_layout(expected: bytes, actual: bytes) -> bool:
    old = Image.open(io.BytesIO(expected)).convert("RGB")
    new = Image.open(io.BytesIO(actual)).convert("RGB")
    if abs(old.width - new.width) > SIZE_SLACK_PX or abs(old.height - new.height) > SIZE_SLACK_PX:
        return False
    if new.size != old.size:
        new = new.resize(old.size)
    red, green, blue = ImageChops.difference(old, new).split()
    largest = ImageChops.lighter(ImageChops.lighter(red, green), blue)  # each pixel's largest channel difference
    changed = largest.point(lambda value: 255 if value > CHANNEL_SLACK else 0).histogram()[255]
    return changed <= CHANGED_SHARE * old.width * old.height
