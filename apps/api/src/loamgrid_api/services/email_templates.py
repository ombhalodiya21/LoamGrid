# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import html

from loamgrid_core.adapters.email import EmailMessage


def _render_daylight_card(
    *,
    heading: str,
    greeting: str,
    body_line: str,
    cta_label: str,
    cta_url: str,
    expiry_note: str,
    security_note: str,
) -> str:
    safe_heading = html.escape(heading)
    safe_greeting = html.escape(greeting)
    safe_body = html.escape(body_line)
    safe_cta = html.escape(cta_label)
    safe_url = html.escape(cta_url, quote=True)
    safe_expiry = html.escape(expiry_note)
    safe_security = html.escape(security_note)

    return f"""<!DOCTYPE html>
<html lang="en">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>{safe_heading}</title>
  </head>
  <body style="margin:0;padding:24px;background-color:#F7F8F5;color:#141C16;
               font-family:Inter,system-ui,-apple-system,sans-serif;">
    <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:560px;margin:0 auto;">
      <tr>
        <td style="padding-bottom:16px;font-size:18px;font-weight:600;color:#141C16;letter-spacing:-0.02em;">
          LoamGrid
        </td>
      </tr>
      <tr>
        <td style="background-color:#FFFFFF;border:1px solid #E2E5DD;border-radius:12px;padding:28px;">
          <h1 style="margin:0 0 12px 0;font-size:20px;line-height:1.3;font-weight:600;color:#141C16;">
            {safe_heading}
          </h1>
          <p style="margin:0 0 12px 0;font-size:14px;line-height:1.55;color:#4A554E;">
            {safe_greeting}
          </p>
          <p style="margin:0 0 20px 0;font-size:14px;line-height:1.55;color:#4A554E;">
            {safe_body}
          </p>
          <p style="margin:0 0 20px 0;">
            <a href="{safe_url}" style="display:inline-block;background-color:#155734;color:#FFFFFF;
               text-decoration:none;font-size:14px;font-weight:600;padding:11px 20px;border-radius:8px;">
              {safe_cta}
            </a>
          </p>
          <p style="margin:0 0 12px 0;font-size:12px;line-height:1.5;color:#5F6B63;">
            {safe_expiry}
          </p>
          <p style="margin:0 0 12px 0;font-size:12px;line-height:1.5;color:#5F6B63;word-break:break-all;">
            Direct link: <a href="{safe_url}" style="color:#155734;">{safe_url}</a>
          </p>
          <hr style="border:none;border-top:1px solid #E2E5DD;margin:16px 0;" />
          <p style="margin:0;font-size:12px;line-height:1.5;color:#5F6B63;">
            {safe_security}
          </p>
        </td>
      </tr>
    </table>
  </body>
</html>
"""


def build_verify_email(
    *,
    to_email: str,
    display_name: str,
    verify_url: str,
    ttl_hours: int,
) -> EmailMessage:
    """Build transactional email verification message in daylight styling."""
    expiry_note = f"This single-use verification link expires in {ttl_hours} hours."
    security_note = "If you did not create a LoamGrid account, you can ignore this email."
    text_body = (
        f"Hello {display_name},\n\n"
        "Verify your email address to activate your LoamGrid workspace:\n"
        f"{verify_url}\n\n"
        f"{expiry_note}\n"
        f"{security_note}\n"
    )
    html_body = _render_daylight_card(
        heading="Verify your LoamGrid email",
        greeting=f"Hello {display_name},",
        body_line="Confirm this email address to activate sign-in for your LoamGrid account.",
        cta_label="Verify email address",
        cta_url=verify_url,
        expiry_note=expiry_note,
        security_note=security_note,
    )
    return EmailMessage(
        to=to_email,
        subject="Verify your LoamGrid email",
        text_body=text_body,
        html_body=html_body,
    )


def build_password_reset_email(
    *,
    to_email: str,
    display_name: str,
    reset_url: str,
    ttl_minutes: int,
) -> EmailMessage:
    """Build transactional password reset email in daylight styling."""
    expiry_note = f"This single-use password reset link expires in {ttl_minutes} minutes."
    security_note = (
        "If you did not request a password reset, your current password and sessions remain unchanged."
    )
    text_body = (
        f"Hello {display_name},\n\n"
        "Reset your LoamGrid password using this single-use link:\n"
        f"{reset_url}\n\n"
        f"{expiry_note}\n"
        f"{security_note}\n"
    )
    html_body = _render_daylight_card(
        heading="Reset your LoamGrid password",
        greeting=f"Hello {display_name},",
        body_line="Use the button below to choose a new password for your LoamGrid account.",
        cta_label="Reset password",
        cta_url=reset_url,
        expiry_note=expiry_note,
        security_note=security_note,
    )
    return EmailMessage(
        to=to_email,
        subject="Reset your LoamGrid password",
        text_body=text_body,
        html_body=html_body,
    )


def build_farm_invitation_email(
    *,
    to_email: str,
    farm_name: str,
    inviter_name: str,
    role: str,
    accept_url: str,
    ttl_days: int,
) -> EmailMessage:
    """Build cooperative farm invitation email in daylight styling."""
    expiry_note = f"This single-use invitation expires in {ttl_days} days."
    security_note = (
        "You must sign in or create an account with this exact email address to accept. "
        "If you did not expect this invitation, you can ignore this email."
    )
    text_body = (
        f"Hello,\n\n"
        f"{inviter_name} invited you to join '{farm_name}' on LoamGrid with the role '{role}'.\n\n"
        "Review and accept the invitation here:\n"
        f"{accept_url}\n\n"
        f"{expiry_note}\n"
        f"{security_note}\n"
    )
    html_body = _render_daylight_card(
        heading=f"Invitation to join {farm_name}",
        greeting="Hello,",
        body_line=(
            f"{inviter_name} invited you to collaborate on {farm_name} on LoamGrid "
            f"with the {role} role."
        ),
        cta_label="Review invitation",
        cta_url=accept_url,
        expiry_note=expiry_note,
        security_note=security_note,
    )
    return EmailMessage(
        to=to_email,
        subject=f"Invitation to join {farm_name} on LoamGrid",
        text_body=text_body,
        html_body=html_body,
    )
