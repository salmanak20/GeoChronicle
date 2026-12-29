"""Titles, lower thirds, labels, and historical timelines, drawn with libass on a transparent frame.

Sizes are relative to 1080 lines and positions to the frame, exactly as in the editor's `titles.ts`.
"""
from app.schemas.production import HistoryRange, TextStyle
from app.services import graphics

BOX_PADDING = (0.35, 0.14)  # Horizontal and vertical, relative to the text size.
OUTLINE = 0.06
HISTORY_LEFT, HISTORY_WIDTH = 8, 84  # The bar's position, in percent of the frame's width.
LABEL_CLEARANCE = 14  # Percent of the width; closer end labels give way to the highlighted years.


def year_label(year: int) -> str:
    return f"{-year} BCE" if year < 0 else str(year)


def _with_alpha(colour: str, opacity: float) -> str:
    return f"&H{round((1 - opacity) * 255):02X}{graphics.ass_colour(colour, style=True)[4:]}"


def _text_style(style: TextStyle, unit: float, width: int, *, anchor: str | None = None, background: str | None = None) -> str:
    size, background = style.size * unit, background or style.background
    align = {"left": 1, "center": 2, "right": 3}[style.align] + {"bottom": 0, "middle": 3, "top": 6}[anchor or style.anchor]
    margin = round(width * (100 - style.width) / 200)
    return graphics._style(
        "Text", size, font=style.font, italic=style.italic, bold=style.bold, colour=style.color, align=align, margins=(margin, margin, 0),
        # Border style 4 is libass's single box behind the whole text; the event sets its padding.
        border=4 if background == "box" else 1, outline=size * OUTLINE if background == "outline" else 0,
        outline_colour=style.background_color, back=_with_alpha(style.background_color, style.background_opacity),
    )


def _body(text: str, style: TextStyle, unit: float) -> str:
    first, _, rest = text.strip().partition("\n")
    body = graphics.ass_text(first)
    if rest.strip():
        body += f"\\N{{\\fs{style.size * unit * style.detail_size / 100:.1f}}}{graphics.ass_text(rest)}"
    return body


def text_ass(text: str, style: TextStyle, width: int, height: int) -> str:
    unit = min(width, height) / 1080
    if style.history:
        return _history_ass(text, style, style.history, width, height, unit)
    size = style.size * unit
    padding = f"\\xshad{size * BOX_PADDING[0]:.1f}\\yshad{size * BOX_PADDING[1]:.1f}" if style.background == "box" else ""
    # \q1 fills lines from the start, as the preview does.
    event = graphics._event(f"{{\\q1\\pos({width * style.x / 100:.1f},{height * style.y / 100:.1f}){padding}}}{_body(text, style, unit)}", style="Text")
    return graphics._HEADER.format(width=width, height=height, styles=_text_style(style, unit, width)) + event


def _history_ass(text: str, style: TextStyle, years: HistoryRange, width: int, height: int, unit: float) -> str:
    """A bar of years with a highlighted period. The bar sits at the style's height, its text above it."""
    left, span, middle = width * HISTORY_LEFT / 100, width * HISTORY_WIDTH / 100, height * style.y / 100

    def at(year: int) -> float:
        return (year - years.start) / (years.end - years.start)

    def bar(x: float, length: float, thickness: float, colour: str, alpha: str, layer: int) -> str:
        points = f"m 0 0 l {length:.1f} 0 {length:.1f} {thickness:.1f} 0 {thickness:.1f}"
        return graphics._event(f"{{\\an7\\pos({x:.1f},{middle - thickness / 2:.1f})\\bord0\\1c{graphics.ass_colour(colour)}\\1a{alpha}\\p1}}{points}{{\\p0}}", layer=layer)

    low, high = at(years.from_year), at(years.to_year)
    thick = 14 * unit
    length = max(thick, (high - low) * span)
    begin = min(left + span - length, max(left, left + (low + high) / 2 * span - length / 2))
    centre = (begin + length / 2 - left) / span * 100
    label_size = style.size * unit * style.detail_size / 100
    label_y = middle + 22 * unit
    label = graphics._style("Label", label_size, font=style.font, bold=style.bold, italic=style.italic, colour=style.color, outline_colour=style.background_color, outline=0)
    out = [graphics._HEADER.format(width=width, height=height, styles="\n".join((graphics._style("Shape", 20), label, _text_style(style, unit, width, anchor="bottom", background="none"))))]
    out.append(bar(left, span, 4 * unit, style.color, "&H73&", 0))
    for edge in (left, left + span - 3 * unit):
        out.append(bar(edge, 3 * unit, 22 * unit, style.color, "&H40&", 1))
    out.append(bar(begin, length, thick, style.background_color, "&H00&", 2))

    def years_text(value: str, x: float, align: int) -> str:
        return graphics._event(f"{{\\an{align}\\q2\\pos({x:.1f},{label_y:.1f})}}{graphics.ass_text(value)}", layer=3, style="Label")

    if centre > LABEL_CLEARANCE:
        out.append(years_text(year_label(years.start), left, 7))
    if centre < 100 - LABEL_CLEARANCE:
        out.append(years_text(year_label(years.end), left + span, 9))
    period = year_label(years.from_year) if years.from_year == years.to_year else f"{year_label(years.from_year)} – {year_label(years.to_year)}"
    align, x = (7, left) if centre <= LABEL_CLEARANCE else (9, left + span) if centre >= 100 - LABEL_CLEARANCE else (8, begin + length / 2)
    out.append(years_text(period, x, align))
    out.append(graphics._event(f"{{\\q1\\pos({width * style.x / 100:.1f},{middle - 26 * unit:.1f})}}{_body(text, style, unit)}", layer=3, style="Text"))
    return "".join(out)
