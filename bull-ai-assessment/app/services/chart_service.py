"""Generate report charts from structured financial trends."""
from pathlib import Path
from uuid import uuid4
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from app.config import settings
from app.schemas.report_schema import PeriodValue, ReportData


def _chart(values: list[PeriodValue], title: str, color: str, filename: str) -> str | None:
    numeric = [(item.period, item.value) for item in values if item.value is not None]
    if not numeric:
        return None
    labels, data = zip(*numeric)
    figure, axis = plt.subplots(figsize=(6.5, 2.7), dpi=160)
    axis.plot(labels, data, marker="o", color=color, linewidth=2.2)
    axis.fill_between(range(len(data)), data, color=color, alpha=.12)
    axis.set_title(title, loc="left", weight="bold", fontsize=11)
    axis.spines[["top", "right"]].set_visible(False)
    axis.grid(axis="y", alpha=.18)
    axis.tick_params(labelsize=8)
    figure.tight_layout()
    path = settings.CHART_DIR / filename
    figure.savefig(path, transparent=False, bbox_inches="tight")
    plt.close(figure)
    return path.as_uri()


def generate_charts(data: ReportData) -> dict[str, str | None]:
    """Write Revenue, EBITDA, and PAT chart PNGs and return file URIs for WeasyPrint."""
    token = uuid4().hex
    return {
        "revenue": _chart(data.revenue_trend, "Revenue", "#153c65", f"{token}_revenue.png"),
        "ebitda": _chart(data.ebitda_trend, "EBITDA", "#3d8b73", f"{token}_ebitda.png"),
        "pat": _chart(data.pat_trend, "Profit after tax", "#a15b3a", f"{token}_pat.png"),
    }
