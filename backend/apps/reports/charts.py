"""Small SVG charts for the PDF. One measure and one axis per chart."""

from html import escape

INK, MUTED, GRID, BAR = "#191919", "#666666", "#e4e4e4", "#257de0"
WIDTH, HEIGHT, LEFT, BOTTOM, TOP = 660, 170, 34, 20, 10


def _nice_max(value: float) -> int:
    if value <= 4:
        return 4
    magnitude = 10 ** (len(str(int(value))) - 1)
    return next(int(step * magnitude) for step in (1, 2, 4, 6, 8, 10) if step * magnitude >= value)


def _bar(x, y, width, height) -> str:
    """Square at the baseline, rounded at the data end."""
    r = min(3, width / 2, height)
    return (
        f'<path fill="{BAR}" d="M{x:.1f},{y + height:.1f} v{-(height - r):.1f} q0,{-r:.1f} {r:.1f},{-r:.1f} '
        f'h{width - 2 * r:.1f} q{r:.1f},0 {r:.1f},{r:.1f} v{height - r:.1f} z"/>'
    )


def column_chart(points: list[tuple[str, float | None]], *, maximum: int | None = None, unit: str = "") -> str:
    """``points`` are (label, value) pairs; None leaves a gap, which is different from zero."""
    top = maximum or _nice_max(max((value or 0 for _label, value in points), default=0))
    plot_height, plot_width = HEIGHT - BOTTOM - TOP, WIDTH - LEFT
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}" class="chart">']
    for i in range(3):
        value = top * i / 2
        y = TOP + plot_height * (1 - i / 2)
        parts.append(f'<line x1="{LEFT}" x2="{WIDTH}" y1="{y}" y2="{y}" stroke="{GRID}" stroke-width="1"/>')
        parts.append(
            f'<text x="{LEFT - 6}" y="{y + 3}" text-anchor="end" font-size="9" fill="{MUTED}">{value:g}{unit}</text>'
        )
    slot = plot_width / max(len(points), 1)
    width = min(24, max(2, slot - 2))
    every = max(1, -(-len(points) // 12))
    for i, (label, value) in enumerate(points):
        center = LEFT + slot * (i + 0.5)
        if value:
            height = plot_height * value / top
            parts.append(_bar(center - width / 2, TOP + plot_height - height, width, height))
        if i % every == 0:
            parts.append(
                f'<text x="{center:.1f}" y="{HEIGHT - 5}" text-anchor="middle" font-size="9" fill="{MUTED}">'
                f"{escape(label)}</text>"
            )
    return "".join([*parts, "</svg>"])
