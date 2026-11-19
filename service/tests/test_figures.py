"""Figure-region detection: the picture a caption refers to.

The reading view is reflowed text, so a figure has to be cut out of the page
bitmap. These tests pin the rules that decide where the cut is.
"""

from __future__ import annotations

from paperloom_service.pdf.figures import (
    FIGURE_EDGE_PAD,
    detect_figures,
    insert_figures,
)

PAD = FIGURE_EDGE_PAD


def seg(seg_id: str, page: int, kind: str, text: str, bbox: list[float]) -> dict:
    return {"id": seg_id, "page": page, "kind": kind, "text": text, "bbox": bbox}


def test_figure_above_its_caption_is_found():
    segments = [
        seg("p1-s0", 1, "body", "Text at the top of the page.", [40, 640, 560, 660]),
        seg("p1-s1", 1, "caption", "Fig. 1: A generated image.", [40, 380, 560, 400]),
        seg("p1-s2", 1, "body", "Text below the caption.", [40, 300, 560, 360]),
    ]
    figures = detect_figures(segments, {1: (595.0, 792.0)})
    assert len(figures) == 1
    figure = figures[0]
    assert figure["before"] == "p1-s1"
    assert figure["kind"] == "figure"
    # From the caption's top edge up to the bottom edge of the paragraph above,
    # with a margin on both sides so the drawing's edges are not flush.
    assert figure["bbox"] == [40.0 - PAD, 400.0, 560.0 + PAD, 640.0]


def test_gap_too_thin_is_not_a_figure():
    segments = [
        seg("p1-s0", 1, "body", "Text above.", [40, 420, 560, 440]),
        seg("p1-s1", 1, "caption", "Fig. 1: Tiny.", [40, 400, 560, 415]),
    ]
    assert detect_figures(segments, {1: (595.0, 792.0)}) == []


def test_prose_inside_the_region_disqualifies_it():
    """A crop that would cover a paragraph is worse than no picture."""
    segments = [
        seg(
            "p1-s0",
            1,
            "body",
            "A paragraph that must stay visible.",
            [40, 500, 560, 520],
        ),
        seg("p1-s1", 1, "body", "Text above.", [40, 420, 560, 440]),
        seg("p1-s2", 1, "caption", "Fig. 1: Something.", [40, 380, 560, 400]),
    ]
    assert detect_figures(segments, {1: (595.0, 792.0)}) == []


def test_table_body_is_absorbed_cell_by_cell():
    """A table is a run of cells, not one block: it must not be clipped."""
    segments = [
        seg("p1-s0", 1, "caption", "Table 1: Results.", [40, 380, 560, 400]),
        seg("p1-s1", 1, "table", "Model", [60, 420, 140, 432]),
        seg("p1-s2", 1, "table", "Score", [300, 420, 360, 432]),
        seg("p1-s3", 1, "table", "CogView3", [60, 432, 140, 444]),
        seg("p1-s4", 1, "table", "0.77", [300, 432, 360, 444]),
        seg("p1-s5", 1, "table", "SDXL", [60, 444, 140, 456]),
        seg("p1-s6", 1, "table", "0.43", [300, 444, 360, 456]),
        seg(
            "p1-s7", 1, "body", "Prose below the table stays out.", [40, 300, 560, 360]
        ),
    ]
    figures = detect_figures(segments, {1: (595.0, 792.0)})
    assert len(figures) == 1
    # Down from the caption, through every row, stopping before the prose.
    assert figures[0]["bbox"] == [40.0 - PAD, 400.0, 560.0 + PAD, 456.0]


def test_the_closer_side_wins_for_stacked_tables():
    """Regression from a real paper: two tables on one page.

    The lower table's caption also had a valid-looking area *below* it — its own
    rows — while its real body sat above. The tighter crop wins, and each table
    keeps its own rows instead of swallowing the other's.
    """
    segments = [
        seg("p1-s0", 1, "caption", "Table 2: Upper.", [40, 620, 560, 640]),
        seg("p1-s1", 1, "table", "Row A", [60, 560, 200, 572]),
        seg("p1-s2", 1, "table", "Row B", [60, 572, 200, 584]),
        seg("p1-s3", 1, "caption", "Table 1: Lower.", [40, 500, 560, 520]),
        seg("p1-s4", 1, "table", "Row C", [60, 440, 200, 452]),
        seg("p1-s5", 1, "table", "Row D", [60, 452, 200, 464]),
    ]
    figures = detect_figures(segments, {1: (595.0, 792.0)})
    by_caption = {figure["before"]: figure["bbox"] for figure in figures}
    assert by_caption["p1-s0"] == [40.0 - PAD, 560.0, 560.0 + PAD, 620.0]
    assert by_caption["p1-s3"] == [40.0 - PAD, 440.0, 560.0 + PAD, 500.0]


def test_prose_that_mentions_a_table_is_not_a_caption():
    segments = [
        seg(
            "p1-s0",
            1,
            "body",
            "Table 1 shows the results on DrawBench.",
            [40, 700, 560, 720],
        ),
        seg("p1-s1", 1, "body", "More prose.", [40, 660, 560, 680]),
    ]
    assert detect_figures(segments, {1: (595.0, 792.0)}) == []


def test_figures_are_placed_before_their_caption():
    segments = [
        seg("p1-s0", 1, "body", "Intro.", [40, 640, 560, 660]),
        seg("p1-s1", 1, "caption", "Fig. 1: A picture.", [40, 380, 560, 400]),
        seg("p1-s2", 1, "body", "After.", [40, 300, 560, 360]),
    ]
    ordered = insert_figures(segments, {1: (595.0, 792.0)})
    kinds = [item["kind"] for item in ordered]
    # picture first, caption underneath — the order a reader expects.
    assert kinds == ["body", "figure", "caption", "body"]


def test_narrow_outer_cells_are_included_in_the_crop():
    """The column span is measured on wide blocks, so a table's outermost
    columns — narrow cells — used to fall outside it and be cut off.

    The cell row reaches 520 while every wide block (the caption, the prose)
    stops at 500; the picture must still contain the cells.
    """
    segments = [
        seg("p1-s0", 1, "caption", "Table 2: Scores.", [40, 380, 500, 400]),
        seg("p1-s1", 1, "table", "Category", [40, 410, 120, 422]),
        seg("p1-s2", 1, "table", "RGB-IR", [200, 425, 260, 437]),
        seg("p1-s3", 1, "table", "RGB-Paint", [500, 440, 520, 452]),
        seg("p1-s4", 1, "table", "Retina", [40, 455, 120, 467]),
        seg("p1-s5", 1, "body", "Prose that stays outside.", [40, 300, 500, 360]),
    ]
    figures = detect_figures(segments, {1: (595.0, 792.0)})
    assert len(figures) == 1
    x0, _y0, x1, _y1 = figures[0]["bbox"]
    assert x1 >= 520.0
    assert x0 <= 40.0


def test_widening_never_swallows_a_neighbouring_column():
    """Growth is limited to blocks that touch the region already."""
    segments = [
        seg("p1-s0", 1, "caption", "Table 2: Scores.", [40, 380, 500, 400]),
        seg("p1-s1", 1, "table", "Category", [40, 410, 120, 422]),
        seg("p1-s2", 1, "table", "Row two", [40, 425, 120, 437]),
        seg("p1-s3", 1, "table", "Row three", [40, 440, 120, 452]),
        seg("p1-s4", 1, "table", "Row four", [40, 455, 120, 467]),
        # A cell a whole gutter away: it belongs to another table.
        seg("p1-s5", 1, "table", "Distant", [580, 430, 595, 442]),
        seg("p1-s6", 1, "body", "Prose that stays outside.", [40, 300, 500, 360]),
    ]
    figures = detect_figures(segments, {1: (595.0, 792.0)})
    assert len(figures) == 1
    # The far cell is not absorbed; only the breathing margin is added.
    assert figures[0]["bbox"][2] == 500.0 + PAD


def test_a_long_caption_still_belongs_to_a_picture():
    """Real captions list their sub-figures and run to several hundred chars.

    A 400-character ceiling treated those as prose and dropped the picture: one
    of the papers this was reported against lost four of its ten figures.
    """
    caption = "Fig. 2: (a) Absolute Recovery: " + "solid lines depict the trend. " * 24
    assert len(caption) > 400
    segments = [
        seg("p1-s0", 1, "caption", caption, [40, 380, 560, 500]),
        seg("p1-s1", 1, "body", "Text below the caption.", [40, 300, 560, 360]),
    ]
    figures = detect_figures(segments, {1: (595.0, 792.0)})
    assert len(figures) == 1
    assert figures[0]["before"] == "p1-s0"


def test_prose_that_mentions_a_table_is_still_rejected_when_it_is_long():
    """The length ceiling used to hide this case; the wording rule must hold."""
    prose = "Table 1 shows the results on DrawBench. " * 20
    assert len(prose) > 400
    segments = [
        seg("p1-s0", 1, "body", prose, [40, 700, 560, 720]),
        seg("p1-s1", 1, "body", "More prose.", [40, 660, 560, 680]),
    ]
    assert detect_figures(segments, {1: (595.0, 792.0)}) == []


def test_a_running_head_does_not_end_the_picture():
    """The author line at the top of the page is not content.

    Treating it as the boundary cut a plot down to its axis labels; the crop
    must reach the page margin instead.
    """
    segments = [
        seg("p1-s0", 1, "body", "W. Zhou et al.", [40, 762, 300, 772]),
        seg("p1-s1", 1, "noise", "DINOv2", [80, 700, 140, 710]),
        seg("p1-s2", 1, "noise", "iBOT", [80, 680, 140, 690]),
        seg("p1-s3", 1, "caption", "Fig. 2: Absolute Recovery.", [40, 500, 560, 520]),
    ]
    figures = detect_figures(segments, {1: (595.0, 792.0)})
    assert len(figures) == 1
    # Reaches past the labels, up to the page's top text margin (792 - 72).
    assert figures[0]["bbox"][3] >= 719.0


def test_a_picture_beside_a_paragraph_is_still_found():
    """One column of a two-column page: the wide span covers the prose beside it.

    Half the column — the side the caption sits on — is the answer, and refusing
    the wide span must not mean refusing the picture.
    """
    segments = [
        seg(
            "p1-s0",
            1,
            "body",
            "Prose that runs the full height of the left column.",
            [40, 200, 200, 700],
        ),
        seg("p1-s1", 1, "caption", "Fig. 8: Subspace Stability.", [300, 380, 560, 420]),
        seg("p1-s2", 1, "body", "Text under the right column.", [300, 200, 560, 260]),
    ]
    figures = detect_figures(segments, {1: (595.0, 792.0)})
    assert len(figures) == 1
    x0, _y0, x1, _y1 = figures[0]["bbox"]
    # The crop stays on the caption's side of the gutter (300, less the margin).
    assert x0 >= 280.0
    assert x1 <= 560.0 + PAD


def ink_with(span: tuple[float, float], height: float = 792.0):
    """An InkMap whose only ink is inside ``span`` (PDF points, y up)."""
    from paperloom_service.pdf.ink import InkMap

    grid = []
    for row in range(int(height)):
        bottom = height - (row + 1)
        top = height - row
        inside = span[0] < top and span[1] > bottom
        grid.append((3 if inside else 0,))
    return InkMap(grid=tuple(grid), scale=1.0, width_pt=595.0, height_pt=height)


def test_a_band_that_had_to_use_the_page_margin_is_trimmed_to_the_ink():
    """With no text above it, only the ink can say where the drawing stops.

    This is the appendix case: a caption with nothing above it, so the band ran
    to the page margin and a third of the page of white space was included.
    """
    segments = [
        seg("p1-s0", 1, "caption", "Figure A8: Qualitative results.", [40, 380, 560, 400]),
    ]
    ink = ink_with((450.0, 600.0))
    figures = detect_figures(segments, {1: (595.0, 792.0)}, ink=lambda _page: ink)
    assert len(figures) == 1
    y0, y1 = figures[0]["bbox"][1], figures[0]["bbox"][3]
    # The band ran from 400 to the page margin (727); the drawing is 450..600.
    assert y1 < 620.0
    assert (y1 - y0) < 200.0


def test_a_margin_band_with_no_ink_is_not_a_picture():
    """Empty space above a caption is not a figure, however tall the band."""
    segments = [
        seg("p1-s0", 1, "caption", "Figure A8: Qualitative results.", [40, 380, 560, 400]),
    ]
    ink = ink_with((200.0, 300.0))  # the only ink sits below the caption
    figures = detect_figures(segments, {1: (595.0, 792.0)}, ink=lambda _page: ink)
    assert figures == []


def test_a_text_bounded_band_keeps_its_text_geometry():
    """Ink only refines the case the text layer could not answer.

    A band closed by a real text block is already an answer; trimming it by ink
    once cut multi-panel drawings in half, because a gap between two rows of
    sub-figures is the same size as a gap between two separate objects.
    """
    segments = [
        seg("p1-s0", 1, "body", "Prose above.", [40, 620, 560, 660]),
        seg("p1-s1", 1, "caption", "Fig. 4: Two panels.", [40, 380, 560, 400]),
        seg("p1-s2", 1, "body", "Prose below.", [40, 300, 560, 340]),
    ]
    # Ink only in the middle of the band: refused as a trim, so the text band
    # survives in full.
    ink = ink_with((500.0, 560.0))
    figures = detect_figures(segments, {1: (595.0, 792.0)}, ink=lambda _page: ink)
    assert len(figures) == 1
    assert figures[0]["bbox"] == [40.0 - PAD, 400.0, 560.0 + PAD, 620.0]


def test_appendix_numbering_is_a_caption():
    """Appendix figures are numbered separately ("Figure A5", "Table A1").

    A rule that only accepted digits read them as ordinary paragraphs, so every
    appendix picture was missing — eight of them in the paper that reported it.
    """
    for text in (
        "Figure A5. Qualitative Results on Real RGB-IR Image Pairs.",
        "Fig. S3: Supplementary ablation on the masking ratio.",
        "Table A1. Quantitative Evaluation of Infrared Generation.",
        "Figure B.12 - A dotted sub-number.",
    ):
        segments = [
            seg("p1-s0", 1, "body", "A paragraph above the picture.", [40, 700, 560, 740]),
            seg("p1-s1", 1, "body", text, [40, 380, 560, 400]),
        ]
        figures = detect_figures(segments, {1: (595.0, 792.0)})
        assert len(figures) == 1, text
        assert figures[0]["before"] == "p1-s1", text


def test_a_sentence_about_a_numbered_figure_is_still_prose():
    """The appendix prefix must not turn prose into captions.

    "Figure 3a sweeps the parameter space" and "Tab. 5, we additionally ..."
    both start with a label; neither is a caption.
    """
    for text in (
        "Figure 3a sweeps the corruption parameter space over four masks.",
        "Tab. 5, we additionally include SpatialVID, a large internal set.",
        "Fig. A5 compares the two backbones on the same pairs",
    ):
        segments = [
            seg("p1-s0", 1, "body", text, [40, 700, 560, 720]),
            seg("p1-s1", 1, "body", "More prose below it.", [40, 660, 560, 680]),
        ]
        assert detect_figures(segments, {1: (595.0, 792.0)}) == [], text

