"""Pictures for reviews: a label must never hide a part of the picture."""
import sys
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("PIL")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.render_review import label, words                     # noqa: E402


@pytest.mark.parametrize("text", ["v0.3  frame 0  front", "v0.2 on correct body  frame 45  front 3/4, left"])
def test_a_label_stands_above_its_picture_and_covers_nothing(text):
    img = np.random.default_rng(1).integers(0, 255, (90, 330, 3), np.uint8)
    q = label(img, text, rows=2)
    strip = len(q) - len(img)
    assert (q[strip:] == img).all() and q.shape[1] == 330                      # the picture itself is untouched
    ink = (q[:strip] < 120).all(2)
    assert ink.any() and not ink[:, -6:].any() and not ink[-2:].any()          # there are words, none cut at the right or below


def test_every_strip_of_a_sheet_has_the_same_height_and_long_labels_get_more_lines():
    img = np.zeros((20, 330, 3), np.uint8)
    short, long = "v0.3  standing  back", "v0.2 on correct body  frame 45  back 3/4, right"
    assert len(words(short, 330)[1]) == 1 and len(words(long, 330)[1]) == 2 and " ".join(words(long, 330)[1]) == long
    assert label(img, short, rows=2).shape == label(img, long, rows=2).shape and label(img, long).shape == label(img, long, rows=2).shape
