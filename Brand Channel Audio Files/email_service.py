import os
import smtplib

from email.message import EmailMessage

from config import (
    SMTP_SERVER,
    SMTP_PORT,
    SMTP_USER,
    SMTP_PASSWORD,
    TO_EMAIL,
    CC_EMAIL
)


def send_audio_email(zip_path, start_date, end_date):

    msg = EmailMessage()

    msg["From"] = SMTP_USER
    msg["To"] = ", ".join(TO_EMAIL)
    msg["Cc"] = ", ".join(CC_EMAIL)

    msg["Subject"] = (
        f"Audio Files - "
        f"{start_date} to {end_date}"
    )

    msg.set_content(
        f"""Hi Team,

Please find attached the audio files for the period
from {start_date} to {end_date}.

Regards,
Gopi Manikanta
"""
    )

    with open(zip_path, "rb") as file:

        msg.add_attachment(
            file.read(),
            maintype="application",
            subtype="zip",
            filename=os.path.basename(zip_path)
        )

    with smtplib.SMTP(
        SMTP_SERVER,
        SMTP_PORT,
        timeout=60
    ) as server:

        server.starttls()

        server.login(
            SMTP_USER,
            SMTP_PASSWORD
        )

        server.send_message(msg)

    return True