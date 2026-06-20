"""ReportLab font registration and Unicode-safe PDF paragraph helpers."""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Literal

from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Paragraph

_FONTS_DIR = Path(__file__).resolve().parent / "assets" / "fonts"

FONT_LATIN_REGULAR = "NotoSans-Regular"
FONT_LATIN_BOLD = "NotoSans-Bold"
FONT_ARABIC_REGULAR = "NotoSansArabic-Regular"
FONT_ARABIC_BOLD = "NotoSansArabic-Bold"

_ARABIC_RE = re.compile(r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF]")

_ALIGN_MAP = {
    "left": TA_LEFT,
    "center": TA_CENTER,
    "right": TA_RIGHT,
}


def _contains_arabic(text: str) -> bool:
    return bool(_ARABIC_RE.search(text))


def prepare_pdf_text(value: object) -> str:
    """Shape Arabic/RTL text for ReportLab rendering."""
    text = "" if value is None else str(value)
    if not text:
        return ""
    if not _contains_arabic(text):
        return _xml_escape(text)
    try:
        import arabic_reshaper
        from bidi.algorithm import get_display

        reshaped = arabic_reshaper.reshape(text)
        return _xml_escape(get_display(reshaped))
    except ImportError:
        return _xml_escape(text)


def _xml_escape(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _font_name(*, bold: bool, arabic: bool) -> str:
    if arabic:
        return FONT_ARABIC_BOLD if bold else FONT_ARABIC_REGULAR
    return FONT_LATIN_BOLD if bold else FONT_LATIN_REGULAR


@lru_cache(maxsize=1)
def register_pdf_fonts() -> None:
    """Register bundled Noto fonts once per process."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    font_files = {
        FONT_LATIN_REGULAR: "NotoSans-Regular.ttf",
        FONT_LATIN_BOLD: "NotoSans-Bold.ttf",
        FONT_ARABIC_REGULAR: "NotoSansArabic-Regular.ttf",
        FONT_ARABIC_BOLD: "NotoSansArabic-Bold.ttf",
    }
    for font_name, filename in font_files.items():
        path = _FONTS_DIR / filename
        if not path.is_file():
            raise FileNotFoundError(
                f"PDF font missing: {path}. Ensure core/assets/fonts contains Noto Sans TTF files."
            )
        if font_name not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont(font_name, str(path)))


def pdf_cell_paragraph(
    value: object,
    *,
    bold: bool = False,
    align: Literal["left", "center", "right"] = "left",
    font_size: int = 8,
) -> Paragraph:
    """Build a ReportLab Paragraph with Latin or Arabic font coverage."""
    register_pdf_fonts()
    text = prepare_pdf_text(value)
    if not text:
        text = " "
    arabic = _contains_arabic(str(value) if value is not None else "")
    font_name = _font_name(bold=bold, arabic=arabic)
    style = ParagraphStyle(
        name=f"PdfCell_{font_name}_{align}_{font_size}_{bold}",
        fontName=font_name,
        fontSize=font_size,
        alignment=_ALIGN_MAP[align],
        leading=font_size + 2,
    )
    return Paragraph(text, style)


def pdf_title_paragraph(
    value: object,
    *,
    bold: bool = False,
    align: Literal["left", "center", "right"] = "center",
    font_size: int = 12,
    text_color: str | None = None,
) -> Paragraph:
    """Header block paragraph for report PDF title area."""
    register_pdf_fonts()
    raw = "" if value is None else str(value)
    text = prepare_pdf_text(raw)
    if not text:
        text = " "
    arabic = _contains_arabic(raw)
    font_name = _font_name(bold=bold, arabic=arabic)
    kwargs: dict[str, object] = {
        "fontName": font_name,
        "fontSize": font_size,
        "alignment": _ALIGN_MAP[align],
        "leading": font_size + 4,
        "spaceAfter": 4,
    }
    if text_color:
        from reportlab.lib import colors

        kwargs["textColor"] = colors.HexColor(text_color)
    style = ParagraphStyle(name=f"PdfTitle_{font_name}_{font_size}", **kwargs)
    return Paragraph(text, style)
