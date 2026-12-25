"""docs/MandiScreen_Deck.pptx must say what the result files say."""
import sys
from pathlib import Path

import pytest

pptx = pytest.importorskip("pptx", reason="python-pptx is in requirements-extra.txt")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "docs"))
import deck


def test_the_saved_slides_say_what_a_new_build_says():
    saved, fresh = deck.said(pptx.Presentation(str(deck.OUT))), deck.said(deck.build())
    assert saved == fresh, "Run python docs/deck.py"
    assert len({line.split()[0] for line in saved}) == 13


def test_every_picture_has_words_and_every_slide_has_notes():
    for slide in pptx.Presentation(str(deck.OUT)).slides:
        assert slide.notes_slide.notes_text_frame.text.strip()
        for shape in slide.shapes:
            if shape.shape_type == pptx.enum.shapes.MSO_SHAPE_TYPE.PICTURE:
                assert shape._element.nvPicPr.cNvPr.get("descr"), shape.name
