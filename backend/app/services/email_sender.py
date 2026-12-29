import logging
from email.message import EmailMessage
from email.utils import formataddr

import aiosmtplib

from app.core.config import get_settings

logger = logging.getLogger("messora.email")


def build_otp_email(*, to_email: str, otp: str, from_email: str, from_name: str) -> EmailMessage:
    msg = EmailMessage()
    msg["Subject"] = f"Your Messora verification code: {otp}"
    msg["From"] = formataddr((from_name, from_email))
    msg["To"] = to_email

    plain = (
        f"Your Messora verification code is: {otp}\n\n"
        "This verification code expires in 5 minutes. Do not share it with anyone.\n"
    )
    html = f"""<!doctype html>
<html>
<body style="font-family:'Plus Jakarta Sans',system-ui,sans-serif;background:#FAFBF9;padding:24px;color:#111827;">
  <div style="max-width:480px;margin:0 auto;background:#FFFFFF;border:1px solid #E5E7EB;border-radius:16px;padding:28px;">
    <div style="color:#0F3D2E;font-size:20px;font-weight:800;margin-bottom:12px;">Messora Verification</div>
    <p style="font-size:14px;color:#4B5563;margin:0 0 18px;">Use the 6-digit code below to verify your email address:</p>
    <div style="background:#F0FDF4;border:1px solid #BBF7D0;border-radius:12px;padding:16px;text-align:center;font-size:28px;font-weight:800;letter-spacing:6px;color:#15803D;">
      {otp}
    </div>
    <p style="font-size:13px;color:#6B7280;margin:18px 0 0;">
      This verification code expires in 5 minutes. Do not share it with anyone.
    </p>
  </div>
</body>
</html>"""
    msg.set_content(plain)
    msg.add_alternative(html, subtype="html")
    return msg


async def send_verification_email(*, to_email: str, otp: str, purpose: str) -> None:
    settings = get_settings()
    if settings.EMAIL_OTP_PROVIDER != "smtp":
        print(f"[MESSORA DEV EMAIL OTP] email={to_email} purpose={purpose} otp={otp}", flush=True)
        return

    from_email = (settings.SMTP_FROM_EMAIL or settings.SMTP_USERNAME).strip()
    msg = build_otp_email(
        to_email=to_email,
        otp=otp,
        from_email=from_email,
        from_name=settings.SMTP_FROM_NAME.strip() or "Messora",
    )

    use_tls = bool(settings.SMTP_USE_TLS)
    start_tls = False if use_tls else bool(settings.SMTP_USE_STARTTLS)
    kwargs: dict = {
        "hostname": settings.SMTP_HOST.strip(),
        "port": int(settings.SMTP_PORT),
        "start_tls": start_tls,
        "use_tls": use_tls,
        "timeout": 15,
    }
    username = settings.SMTP_USERNAME.strip()
    password = settings.SMTP_PASSWORD.strip()
    if username and password:
        kwargs["username"] = username
        kwargs["password"] = password

    try:
        await aiosmtplib.send(msg, **kwargs)
    except Exception as exc:
        logger.error(
            "SMTP delivery failed host=%s port=%s start_tls=%s use_tls=%s err=%s: %s",
            kwargs["hostname"],
            kwargs["port"],
            start_tls,
            use_tls,
            exc.__class__.__name__,
            exc,
        )
        raise


async def send_transactional_email(
    *,
    to_email: str,
    subject: str,
    body_text: str,
    title: str = "Messora Reminder",
) -> bool:
    """Send a notification/reminder email via configured SMTP transport (prints cleanly in dev mode)."""
    settings = get_settings()
    if settings.EMAIL_OTP_PROVIDER != "smtp":
        print(f"[MESSORA DEV REMINDER EMAIL] to={to_email} subject={subject!r} body={body_text!r}", flush=True)
        return True

    from_email = (settings.SMTP_FROM_EMAIL or settings.SMTP_USERNAME).strip()
    if not from_email:
        return False

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = formataddr((settings.SMTP_FROM_NAME.strip() or "Messora", from_email))
    msg["To"] = to_email
    msg.set_content(body_text)
    html = f"""<!doctype html>
<html>
<body style="font-family:'Plus Jakarta Sans',system-ui,sans-serif;background:#FAFBF9;padding:24px;color:#0F172A;">
  <div style="max-width:480px;margin:0 auto;background:#FFFFFF;border:1px solid #E5E7EB;border-radius:16px;padding:24px;">
    <div style="color:#0F3D2E;font-size:18px;font-weight:800;margin-bottom:10px;">{title}</div>
    <p style="font-size:14px;line-height:1.55;color:#1E293B;margin:0;">{body_text}</p>
  </div>
</body>
</html>"""
    msg.add_alternative(html, subtype="html")

    use_tls = bool(settings.SMTP_USE_TLS)
    start_tls = False if use_tls else bool(settings.SMTP_USE_STARTTLS)
    kwargs: dict = {
        "hostname": settings.SMTP_HOST.strip(),
        "port": int(settings.SMTP_PORT),
        "start_tls": start_tls,
        "use_tls": use_tls,
        "timeout": 15,
    }
    username = settings.SMTP_USERNAME.strip()
    password = settings.SMTP_PASSWORD.strip()
    if username and password:
        kwargs["username"] = username
        kwargs["password"] = password

    try:
        await aiosmtplib.send(msg, **kwargs)
        return True
    except Exception as exc:
        logger.warning("Transactional email failed to=%s err=%s", to_email, exc.__class__.__name__)
        return False
