# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import html
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from loamgrid_core.adapters.email import EmailMessage


@dataclass(frozen=True, slots=True)
class DigestAdvisorySummary:
    """Concise evidence-linked advisory row for operational email digests."""

    title: str
    severity: str
    epistemic_badge: str
    parcel_name: str | None
    summary: str
    evidence_citation: str


@dataclass(frozen=True, slots=True)
class DigestTaskSummary:
    """Concise due or overdue field task row for operational email digests."""

    title: str
    priority: str
    status: str
    due_date: date | None
    parcel_name: str | None
    is_overdue: bool


@dataclass(frozen=True, slots=True)
class DigestLowStockSummary:
    """Concise low-stock or expiring inventory lot row for operational email digests."""

    input_item_name: str
    batch_code: str
    quantity_remaining: str
    quantity_initial: str
    unit: str
    expires_at: date | None


@dataclass(frozen=True, slots=True)
class DigestEmailContext:
    """Normalized inputs for rendering a daylight operational digest email."""

    to_email: str
    display_name: str
    farm_name: str
    farm_timezone: str
    digest_local_date: date
    delivery_kind: str
    web_base_url: str
    advisories: Sequence[DigestAdvisorySummary] = ()
    tasks: Sequence[DigestTaskSummary] = ()
    low_stock_lots: Sequence[DigestLowStockSummary] = ()


def _badge_styles(badge: str) -> tuple[str, str, str]:
    upper = badge.upper()
    if upper == "MEASURED":
        return "#E7F6EE", "#A7DFC1", "#14532D"
    if upper == "PROVISIONAL":
        return "#FEF6E6", "#F3D18C", "#8A5300"
    return "#EEF2F8", "#CBD5E1", "#334155"


def _escape(value: object) -> str:
    return html.escape(str(value), quote=True)


def render_farm_digest_email(ctx: DigestEmailContext) -> EmailMessage:
    """Render daylight HTML + plain-text operational digest email using Python stdlib only."""
    base_url = ctx.web_base_url.strip().rstrip("/")
    if not base_url.startswith(("http://", "https://")):
        raise ValueError("web_base_url must use http:// or https:// scheme.")
    inbox_url = f"{base_url}/app/advisories"
    settings_url = f"{base_url}/app/settings/profile"
    date_label = ctx.digest_local_date.isoformat()
    kind_tag = "[TEST DIGEST] " if ctx.delivery_kind == "test" else ""
    subject = f"{kind_tag}{ctx.farm_name} inspection & task digest ({date_label})"

    # Plain-text body
    text_lines: list[str] = [
        f"Hello {ctx.display_name},",
        "",
        f"Here is your LoamGrid operational digest for {ctx.farm_name} ({date_label}, {ctx.farm_timezone}).",
        "",
    ]

    if ctx.advisories:
        text_lines.append(f"OPEN INSPECTION ADVISORIES ({len(ctx.advisories)}):")
        for adv in ctx.advisories:
            parcel_part = f" [{adv.parcel_name}]" if adv.parcel_name else ""
            text_lines.append(
                f"- [{adv.epistemic_badge}] ({adv.severity.upper()}){parcel_part} {adv.title}"
            )
            text_lines.append(f"  {adv.summary}")
            text_lines.append(f"  Evidence: {adv.evidence_citation}")
        text_lines.append("")
    else:
        text_lines.append("OPEN INSPECTION ADVISORIES: None currently open.")
        text_lines.append("")

    if ctx.tasks:
        text_lines.append(f"DUE & OVERDUE FIELD TASKS ({len(ctx.tasks)}):")
        for task in ctx.tasks:
            due_part = task.due_date.isoformat() if task.due_date else "No due date"
            overdue_tag = "OVERDUE " if task.is_overdue else ""
            parcel_part = f" [{task.parcel_name}]" if task.parcel_name else ""
            text_lines.append(
                f"- {overdue_tag}[{task.priority.upper()}]{parcel_part} {task.title} "
                f"(Due: {due_part}, Status: {task.status})"
            )
        text_lines.append("")
    else:
        text_lines.append("DUE & OVERDUE FIELD TASKS: None due in the next 7 days.")
        text_lines.append("")

    if ctx.low_stock_lots:
        text_lines.append(f"LOW-STOCK & EXPIRING INVENTORY ({len(ctx.low_stock_lots)}):")
        for lot in ctx.low_stock_lots:
            exp_part = f", expires {lot.expires_at.isoformat()}" if lot.expires_at else ""
            text_lines.append(
                f"- {lot.input_item_name} (Batch {lot.batch_code}): "
                f"{lot.quantity_remaining}/{lot.quantity_initial} {lot.unit}{exp_part}"
            )
        text_lines.append("")

    text_lines.extend(
        [
            f"Open Action Inbox: {inbox_url}",
            f"Manage or turn off email digests: {settings_url}",
            "",
            "Decision-support boundary: LoamGrid advisories help prioritize field inspection; "
            "always verify conditions in-field before agronomic or chemical action.",
        ]
    )
    text_body = "\n".join(text_lines)

    # Daylight HTML body
    safe_farm = _escape(ctx.farm_name)
    safe_name = _escape(ctx.display_name)
    safe_tz = _escape(ctx.farm_timezone)
    safe_date = _escape(date_label)
    safe_inbox_url = _escape(inbox_url)
    safe_settings_url = _escape(settings_url)

    advisory_blocks: list[str] = []
    for adv in ctx.advisories:
        bg, border, ink = _badge_styles(adv.epistemic_badge)
        parcel_html = (
            f" <span style=\"color:#5F6B63;\">&middot; {_escape(adv.parcel_name)}</span>"
            if adv.parcel_name
            else ""
        )
        advisory_blocks.append(
            f"""
            <div style="border:1px solid #E2E5DD;border-radius:8px;padding:12px;
                        margin-bottom:10px;background-color:#FFFFFF;">
              <div style="margin-bottom:6px;">
                <span style="display:inline-block;background-color:{bg};border:1px solid {border};color:{ink};
                             font-size:11px;font-weight:600;padding:2px 8px;border-radius:9999px;">
                  [{_escape(adv.epistemic_badge)}]
                </span>
                <span style="font-size:11px;font-weight:600;color:#4A554E;margin-left:6px;text-transform:uppercase;">
                  {_escape(adv.severity)}
                </span>{parcel_html}
              </div>
              <div style="font-size:14px;font-weight:600;color:#141C16;margin-bottom:4px;">
                {_escape(adv.title)}
              </div>
              <div style="font-size:13px;line-height:1.5;color:#4A554E;margin-bottom:4px;">
                {_escape(adv.summary)}
              </div>
              <div style="font-size:12px;color:#5F6B63;font-family:'JetBrains Mono',ui-monospace,monospace;">
                Evidence: {_escape(adv.evidence_citation)}
              </div>
            </div>
            """
        )

    task_blocks: list[str] = []
    for task in ctx.tasks:
        due_str = task.due_date.isoformat() if task.due_date else "No due date"
        overdue_html = (
            '<span style="color:#9F2B1C;font-weight:600;">OVERDUE &middot; </span>'
            if task.is_overdue
            else ""
        )
        parcel_html = (
            f" &middot; {_escape(task.parcel_name)}" if task.parcel_name else ""
        )
        task_blocks.append(
            f"""
            <div style="border:1px solid #E2E5DD;border-radius:8px;padding:10px 12px;
                        margin-bottom:8px;background-color:#FFFFFF;">
              <div style="font-size:13px;font-weight:600;color:#141C16;">
                {overdue_html}{_escape(task.title)}
              </div>
              <div style="font-size:12px;color:#5F6B63;margin-top:3px;
                          font-family:'JetBrains Mono',ui-monospace,monospace;">
                Priority: {_escape(task.priority.upper())} &middot; Due: {_escape(due_str)}{parcel_html}
              </div>
            </div>
            """
        )

    stock_blocks: list[str] = []
    for lot in ctx.low_stock_lots:
        exp_html = (
            f" &middot; Expires {_escape(lot.expires_at.isoformat())}"
            if lot.expires_at
            else ""
        )
        stock_blocks.append(
            f"""
            <div style="border:1px solid #E2E5DD;border-radius:8px;padding:10px 12px;
                        margin-bottom:8px;background-color:#FFFFFF;">
              <div style="font-size:13px;font-weight:600;color:#141C16;">
                {_escape(lot.input_item_name)} ({_escape(lot.batch_code)})
              </div>
              <div style="font-size:12px;color:#5F6B63;margin-top:3px;
                          font-family:'JetBrains Mono',ui-monospace,monospace;">
                {_escape(lot.quantity_remaining)} / {_escape(lot.quantity_initial)}
                {_escape(lot.unit)}{exp_html}
              </div>
            </div>
            """
        )

    advisories_section = (
        "".join(advisory_blocks)
        if advisory_blocks
        else (
            '<p style="margin:0 0 14px 0;font-size:13px;color:#5F6B63;">'
            "No open inspection advisories.</p>"
        )
    )
    tasks_section = (
        "".join(task_blocks)
        if task_blocks
        else (
            '<p style="margin:0 0 14px 0;font-size:13px;color:#5F6B63;">'
            "No field tasks due in the next 7 days.</p>"
        )
    )
    stock_section = (
        f"""
        <h2 style="margin:18px 0 8px 0;font-size:15px;font-weight:600;color:#141C16;">
          Low-Stock &amp; Expiring Inventory ({len(ctx.low_stock_lots)})
        </h2>
        {''.join(stock_blocks)}
        """
        if stock_blocks
        else ""
    )

    test_banner = (
        '<div style="margin-bottom:14px;padding:8px 12px;border-radius:8px;'
        'background-color:#FEF6E6;border:1px solid #F3D18C;color:#8A5300;'
        'font-size:12px;font-weight:600;">'
        "Test Digest Preview — Scheduled delivery cadence is unaffected.</div>"
        if ctx.delivery_kind == "test"
        else ""
    )

    html_body = f"""<!DOCTYPE html>
<html lang="en">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>{_escape(subject)}</title>
  </head>
  <body style="margin:0;padding:24px;background-color:#F7F8F5;color:#141C16;
               font-family:Inter,system-ui,-apple-system,sans-serif;">
    <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:600px;margin:0 auto;">
      <tr>
        <td style="padding-bottom:16px;font-size:18px;font-weight:600;color:#141C16;letter-spacing:-0.02em;">
          LoamGrid &middot; Operational Digest
        </td>
      </tr>
      <tr>
        <td style="background-color:#FFFFFF;border:1px solid #E2E5DD;border-radius:12px;padding:24px;">
          {test_banner}
          <h1 style="margin:0 0 8px 0;font-size:19px;line-height:1.3;font-weight:600;color:#141C16;">
            {safe_farm}
          </h1>
          <p style="margin:0 0 18px 0;font-size:13px;line-height:1.5;color:#4A554E;">
            Hello {safe_name}, here is your inspection and field task summary for {safe_date} ({safe_tz}).
          </p>

          <h2 style="margin:0 0 8px 0;font-size:15px;font-weight:600;color:#141C16;">
            Open Inspection Advisories ({len(ctx.advisories)})
          </h2>
          {advisories_section}

          <h2 style="margin:18px 0 8px 0;font-size:15px;font-weight:600;color:#141C16;">
            Due &amp; Overdue Field Tasks ({len(ctx.tasks)})
          </h2>
          {tasks_section}

          {stock_section}

          <p style="margin:20px 0 16px 0;">
            <a href="{safe_inbox_url}" style="display:inline-block;background-color:#155734;color:#FFFFFF;
               text-decoration:none;font-size:14px;font-weight:600;padding:11px 20px;border-radius:8px;">
              Open Action Inbox
            </a>
          </p>

          <hr style="border:none;border-top:1px solid #E2E5DD;margin:16px 0;" />
          <p style="margin:0 0 8px 0;font-size:12px;line-height:1.5;color:#5F6B63;">
            Decision-support boundary: Advisories help prioritize what to inspect next and never
            replace field verification or certified local agronomic advice.
          </p>
          <p style="margin:0;font-size:12px;line-height:1.5;color:#5F6B63;">
            Manage or turn off digest emails anytime in
            <a href="{safe_settings_url}" style="color:#155734;">Profile &amp; Digest Settings</a>.
          </p>
        </td>
      </tr>
    </table>
  </body>
</html>
"""

    return EmailMessage(
        to=ctx.to_email,
        subject=subject,
        text_body=text_body,
        html_body=html_body,
    )
