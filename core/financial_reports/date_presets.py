"""Resolve named date presets to concrete from/to dates."""

from __future__ import annotations

from datetime import date, timedelta

from core.financial_reports.schemas import ReportDatePreset


def _week_start(anchor: date) -> date:
    """Monday as start of week."""
    return anchor - timedelta(days=anchor.weekday())


def _quarter_start(anchor: date) -> date:
    quarter_month = ((anchor.month - 1) // 3) * 3 + 1
    return date(anchor.year, quarter_month, 1)


def _quarter_end(anchor: date) -> date:
    start = _quarter_start(anchor)
    if start.month == 10:
        return date(start.year, 12, 31)
    next_quarter = date(start.year, start.month + 3, 1)
    return next_quarter - timedelta(days=1)


def resolve_date_preset(
    preset: ReportDatePreset | str | None,
    *,
    from_date: date | None = None,
    to_date: date | None = None,
    today: date | None = None,
) -> tuple[date, date]:
    """Return (from_date, to_date) for a preset or explicit custom range."""
    anchor = today or date.today()
    preset_value = ReportDatePreset(preset) if preset else ReportDatePreset.THIS_MONTH

    if preset_value == ReportDatePreset.CUSTOM:
        if from_date is None or to_date is None:
            raise ValueError("Custom preset requires from_date and to_date.")
        if from_date > to_date:
            raise ValueError("from_date must be on or before to_date.")
        return from_date, to_date

    if preset_value == ReportDatePreset.TODAY:
        return anchor, anchor

    if preset_value == ReportDatePreset.THIS_WEEK:
        return _week_start(anchor), anchor

    if preset_value == ReportDatePreset.THIS_MONTH:
        return anchor.replace(day=1), anchor

    if preset_value == ReportDatePreset.LAST_MONTH:
        first_this_month = anchor.replace(day=1)
        last_day_prev = first_this_month - timedelta(days=1)
        return last_day_prev.replace(day=1), last_day_prev

    if preset_value == ReportDatePreset.THIS_QUARTER:
        return _quarter_start(anchor), anchor

    if preset_value == ReportDatePreset.LAST_QUARTER:
        this_q_start = _quarter_start(anchor)
        last_q_end = this_q_start - timedelta(days=1)
        return _quarter_start(last_q_end), last_q_end

    if preset_value == ReportDatePreset.THIS_YEAR:
        return date(anchor.year, 1, 1), date(anchor.year, 12, 31)

    if preset_value == ReportDatePreset.THIS_YEAR_TO_DATE:
        return anchor.replace(month=1, day=1), anchor

    if preset_value == ReportDatePreset.LAST_YEAR:
        year = anchor.year - 1
        return date(year, 1, 1), date(year, 12, 31)

    if preset_value == ReportDatePreset.ALL_DATES:
        return date(2024, 1, 1), anchor

    raise ValueError(f"Unknown date preset: {preset!r}")
