"""
suspicion_grid.py  -  Phase 7 (forensic heatmap), step 1: the shared grid.

WHAT IT IS:
    Each map-making tool (ELA, noise, copy-move, JPEG ghost) already splits
    the photo into a grid of cells and decides, cell by cell, how much that
    cell stands out. Until now it only returned a preview picture and up to
    3 hotspots. A `SuspicionGrid` hands over the WHOLE grid, so the heatmap
    (step 2) can lay the tools on top of each other and see where they agree.

    Every tool speaks the same language here:
        0.0  = this cell looks like the rest of the photo (nothing to see)
        1.0  = this cell stands out as strongly as the tool's own hotspot
               rule asks for, or more
        in between = somewhat raised
    So "0.7 in ELA" and "0.7 in noise" mean roughly the same thing, even
    though the two tools measure very different things.

WHERE THE GRID SITS ON THE PHOTO:
    Tools use whole cells, so a thin strip at the right and bottom edge is
    often left over. `covered_width` / `covered_height` say how much of the
    photo the grid covers (0-1). `left` / `top` say where its top-left
    corner sits (0-1, usually 0: the photo's own corner). A tool that only
    checks part of a big photo (JPEG ghost checks a centre crop) sets them.
    The heatmap uses all four to put every tool's grid in the right place,
    even when two tools use different cell sizes.
    Positions are always on the UPRIGHT photo, the way the browser shows
    it (EXIF "rotate me" flag applied), like the tools' markers.

WHEN THERE IS NO GRID:
    A tool leaves its grid empty (None) when its result means nothing
    locally: it could not run, the image was too small, or the whole image
    stands out (resized / screenshot / PNG). A missing grid can never cause
    a false alarm on the heatmap.

NOT SENT TO THE BROWSER:
    The grid field on each tool's result is marked `exclude=True`, so it is
    left out of the API's JSON, the OpenAPI types and the JSON report. It is
    only used inside the server, by the heatmap.
"""

import numpy as np
from pydantic import BaseModel, Field


class SuspicionGrid(BaseModel):
    """One tool's cell-by-cell "how much does this stand out" map."""

    rows: int
    cols: int
    # row by row, top to bottom; each value 0.0 (normal) to 1.0 (stands out)
    values: list[list[float]]
    covered_width: float = Field(1.0, gt=0, le=1)   # share of the photo's width the grid covers
    covered_height: float = Field(1.0, gt=0, le=1)  # share of the photo's height the grid covers
    left: float = Field(0.0, ge=0, lt=1)            # grid's left edge, 0-1 of the photo's width
    top: float = Field(0.0, ge=0, lt=1)             # grid's top edge, 0-1 of the photo's height

    def as_array(self) -> np.ndarray:
        """The values as a (rows, cols) NumPy array, for the heatmap maths."""
        return np.asarray(self.values, dtype=np.float32).reshape(self.rows, self.cols)


def make_grid(
    scores: np.ndarray,
    covered_width: float = 1.0,
    covered_height: float = 1.0,
    left: float = 0.0,
    top: float = 0.0,
) -> SuspicionGrid:
    """Build a SuspicionGrid from a 2-D array of 0-1 scores.

    Values are clipped to 0-1 (a tool's maths can overshoot), NaN becomes 0
    (never a false alarm), and they are rounded to 3 decimals to keep the
    grid small. The position is kept inside the photo: left + width and
    top + height never pass 1.
    """
    clean = np.clip(np.nan_to_num(np.asarray(scores, dtype=np.float32), nan=0.0), 0.0, 1.0)
    rows, cols = clean.shape
    left = min(max(0.0, left), 1 - 1e-6)
    top = min(max(0.0, top), 1 - 1e-6)
    return SuspicionGrid(
        rows=rows,
        cols=cols,
        values=np.round(clean, 3).tolist(),
        covered_width=min(1.0 - left, max(1e-6, covered_width)),
        covered_height=min(1.0 - top, max(1e-6, covered_height)),
        left=left,
        top=top,
    )
