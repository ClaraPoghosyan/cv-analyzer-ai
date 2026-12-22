"""Static report charts rendered with matplotlib (Agg backend) to PNG bytes.

The same PNGs are embedded in the PDF and the DOCX report, so both formats look identical.
The object-oriented `Figure` API is used instead of `pyplot` because it keeps no global state
and is therefore safe to call from worker threads.

Colours follow a colour-vision-deficiency-validated categorical palette (slot 1 blue, slot 2
orange); identity is never conveyed by colour alone (legend + direct labels).
"""

import io
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
from matplotlib import font_manager  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402

from app.models.analysis import MatchAnalysis, ScoreComponent  # noqa: E402
from app.models.ml import RolePrediction  # noqa: E402

SERIES_1 = "#257de0"  # blue
SERIES_2 = "#f47230"  # orange
TRACK = "#e6e6e6"
TEXT_PRIMARY = "#191919"
TEXT_SECONDARY = "#666666"
DPI = 150

# DejaVu Sans ships with matplotlib and covers Latin, Cyrillic, Greek and Armenian scripts.
FONT_DIR = Path(matplotlib.get_data_path()) / "fonts" / "ttf"
FONT_REGULAR = FONT_DIR / "DejaVuSans.ttf"
FONT_BOLD = FONT_DIR / "DejaVuSans-Bold.ttf"
_FONT = font_manager.FontProperties(fname=str(FONT_REGULAR))


def _new_figure(height: float) -> tuple[Figure, object]:
    figure = Figure(figsize=(7.0, height), dpi=DPI, facecolor="white")
    axes = figure.add_subplot()
    for side in ("top", "right", "left"):
        axes.spines[side].set_visible(False)
    axes.spines["bottom"].set_color(TEXT_SECONDARY)
    axes.tick_params(colors=TEXT_SECONDARY, labelsize=9, length=0)
    axes.xaxis.grid(True, color="#f0f0f0", linewidth=0.8)
    axes.set_axisbelow(True)
    return figure, axes


def _to_png(figure: Figure) -> bytes:
    buffer = io.BytesIO()
    figure.tight_layout()
    figure.savefig(buffer, format="png", dpi=DPI, facecolor="white")
    return buffer.getvalue()


def score_breakdown_chart(components: list[ScoreComponent]) -> bytes | None:
    applicable = [c for c in components if c.applicable]
    if not applicable:
        return None
    figure, axes = _new_figure(0.55 * len(applicable) + 0.9)
    labels = [c.label for c in applicable][::-1]
    available = [c.effective_weight for c in applicable][::-1]
    achieved = [c.points for c in applicable][::-1]
    axes.barh(labels, available, color=TRACK, height=0.55, label="Available points")
    axes.barh(labels, achieved, color=SERIES_1, height=0.55, label="Points achieved")
    for y, (got, total) in enumerate(zip(achieved, available, strict=True)):
        axes.text(total + 1, y, f"{got:.1f} / {total:.1f}", va="center", fontsize=9, color=TEXT_PRIMARY)
    axes.set_xlim(0, max(available) * 1.25)
    axes.set_xlabel("Points (overall score = sum of achieved points)", fontsize=9, color=TEXT_SECONDARY)
    axes.legend(loc="lower right", fontsize=8, frameon=False)
    return _to_png(figure)


def skills_chart(match: MatchAnalysis) -> bytes | None:
    rows = [
        ("Required skills", len(match.matched_skills), len(match.missing_required_skills)),
        ("Preferred skills", len(match.matched_preferred_skills), len(match.missing_preferred_skills)),
    ]
    rows = [row for row in rows if row[1] + row[2] > 0]
    if not rows:
        return None
    figure, axes = _new_figure(0.6 * len(rows) + 1.0)
    labels = [row[0] for row in rows][::-1]
    matched = [row[1] for row in rows][::-1]
    missing = [row[2] for row in rows][::-1]
    axes.barh(labels, matched, color=SERIES_1, height=0.5, label="Matched", edgecolor="white", linewidth=2)
    axes.barh(labels, missing, left=matched, color=SERIES_2, height=0.5, label="Missing", edgecolor="white", linewidth=2)
    for y, (have, lack) in enumerate(zip(matched, missing, strict=True)):
        if have:
            axes.text(have / 2, y, str(have), ha="center", va="center", fontsize=9, color="white", fontweight="bold")
        if lack:
            axes.text(have + lack / 2, y, str(lack), ha="center", va="center", fontsize=9, color=TEXT_PRIMARY)
    axes.set_xlabel("Number of skills", fontsize=9, color=TEXT_SECONDARY)
    axes.legend(loc="lower right", fontsize=8, frameon=False, ncols=2)
    return _to_png(figure)


def role_similarity_chart(predictions: list[RolePrediction]) -> bytes | None:
    if not predictions:
        return None
    figure, axes = _new_figure(0.5 * len(predictions) + 0.9)
    labels = [p.title for p in predictions][::-1]
    values = [p.similarity for p in predictions][::-1]
    axes.barh(labels, values, color=SERIES_1, height=0.55)
    for y, value in enumerate(values):
        axes.text(value + 0.01, y, f"{value:.2f}", va="center", fontsize=9, color=TEXT_PRIMARY)
    axes.set_xlim(0, max(values) * 1.2 + 0.02 if max(values) > 0 else 1.0)
    axes.set_xlabel("Cosine similarity between candidate profile and reference role", fontsize=9, color=TEXT_SECONDARY)
    return _to_png(figure)
