"""Post-shift Markdown/Telegram report rendering and JSON serialization."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from buffet_pulse.models import ShiftReport, format_minutes_to_hhmm


def report_to_dict(report: ShiftReport) -> dict[str, Any]:
    """Convert ShiftReport into a JSON-serializable dictionary."""
    return asdict(report)


def render_markdown_report(report: ShiftReport) -> str:
    """Render a concise kitchen/manager post-shift summary in Markdown."""
    guests_str = f" · Гостей: {report.guest_count}" if report.guest_count is not None else ""
    lines = [
        f"# Отчёт по смене: {report.shift_name} ({report.start_time}–{report.end_time}{guests_str})",
        "",
        "## Сводка",
        f"- **Выставлено всего:** {report.total_served_kg:.2f} кг",
        f"- **Оценка расхода:** {report.total_consumed_kg:.2f} кг",
        f"- **Остаток на закрытии (риск списания):** {report.total_residual_kg:.2f} кг "
        f"(~{report.total_residual_rub:,.0f} ₽)".replace(",", " "),
        f"- **Суммарный простой пустых/почти пустых лотков:** {report.total_low_minutes:.0f} мин",
        "",
        "## Топ остатков на закрытии",
        "",
        "| Блюдо | Тип | Докладки | Остаток % | Остаток кг | Потери ₽ | Простой <20% |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]

    sorted_trays = sorted(
        report.tray_metrics,
        key=lambda m: m.closing_residual_rub,
        reverse=True,
    )
    for m in sorted_trays:
        closing_pct_str = f"{m.closing_fill_pct:.0f}%" if m.closing_fill_pct is not None else "—"
        rub_str = f"{m.closing_residual_rub:,.0f}".replace(",", " ")
        lines.append(
            f"| {m.tray_name} | {m.pan_type} | {len(m.restock_events)} (+{m.restocked_kg:.2f} кг) "
            f"| {closing_pct_str} | {m.closing_residual_kg:.2f} | {rub_str} ₽ | {m.total_low_minutes:.0f} мин |"
        )

    all_alerts = sorted(
        (alert for m in report.tray_metrics for alert in m.alerts),
        key=lambda a: a.timestamp_min,
    )
    lines.append("")
    lines.append("## События и рекомендации за смену")
    if not all_alerts:
        lines.append("- Критичных простоев лотков не зафиксировано.")
    else:
        for alert in all_alerts:
            lines.append(f"- {alert.message}")

    restock_lines: list[str] = []
    for m in report.tray_metrics:
        for ev in m.restock_events:
            hhmm = format_minutes_to_hhmm(ev.timestamp_min)
            restock_lines.append(
                f"- [{hhmm}] **{m.tray_name}**: {ev.before_pct:.0f}% → {ev.after_pct:.0f}% "
                f"(+{ev.added_kg:.2f} кг)"
            )
    if restock_lines:
        lines.append("")
        lines.append("## Хронология докладок")
        lines.extend(restock_lines)

    return "\n".join(lines) + "\n"
