import smtplib
from email.message import EmailMessage

from app.config import settings


def send_security_code_email(
    recipient_email: str, center_name: str, exam_name: str, security_code: str
):
    message = EmailMessage()

    message["Subject"] = "GHOST PAPER - Examination Security Code"
    message["From"] = settings.smtp_email
    message["To"] = recipient_email

    message.set_content(f"""
Hello {center_name},

Your examination security code is ready.

Examination: {exam_name}

Security Code: {security_code}

This code is valid only for your assigned examination
and authorized access window.

Please keep this code confidential.

Regards,
GHOST PAPER Administration Team
""")

    with smtplib.SMTP(settings.smtp_host, settings.smtp_port) as server:

        server.starttls()

        server.login(settings.smtp_email, settings.smtp_app_password)

        server.send_message(message)

    return True

