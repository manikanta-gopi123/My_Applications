"""emailer.py - sends the report. config.json  "email_method": "auto" (SMTP, then Outlook) | "smtp" | "outlook" """
import smtplib
import ssl
import tempfile
from email.message import EmailMessage
from pathlib import Path

import settings as S
import reports as R


def _subject(snap):
    return 'GM Credit Report - ' + snap['title']


def send_smtp(snap, recipients):
    smtp = S.load_config()['smtp']
    msg = EmailMessage()
    msg['Subject'], msg['From'], msg['To'] = _subject(snap), smtp['from'], ', '.join(recipients)
    msg.set_content(R.to_tsv(snap))
    msg.add_alternative(R.to_html(snap), subtype='html')
    msg.add_attachment(R.to_tsv(snap, ',').encode('utf-8'), maintype='text', subtype='csv', filename='credit_report.csv')
    try:
        with smtplib.SMTP(smtp['host'], int(smtp.get('port', 587)), timeout=30) as s:
            s.ehlo()
            if smtp.get('starttls', True):
                s.starttls(context=ssl.create_default_context())
                s.ehlo()
            if smtp.get('user'):
                s.login(smtp['user'], smtp['password'])
            s.send_message(msg)
    except smtplib.SMTPAuthenticationError as e:
        raise RuntimeError(f'SMTP login rejected: {e}\n(Office 365: "SMTP AUTH" must be enabled for the mailbox, '
                           'and an App Password is needed if MFA is on.)') from e


def send_outlook(snap, recipients):
    """Sends through the Outlook desktop app already signed in on this PC - no password needed."""
    try:
        import pythoncom
        import win32com.client
    except ImportError as e:
        raise RuntimeError('Outlook sending needs:  pip install pywin32') from e
    tmp = Path(tempfile.gettempdir()) / 'credit_report.csv'
    tmp.write_text(R.to_tsv(snap, ','), encoding='utf-8')
    pythoncom.CoInitialize()
    try:
        mail = win32com.client.Dispatch('Outlook.Application').CreateItem(0)
        mail.To = '; '.join(recipients)
        mail.Subject = _subject(snap)
        mail.HTMLBody = R.to_html(snap)
        mail.Attachments.Add(str(tmp))
        mail.Send()
    finally:
        pythoncom.CoUninitialize()


def send_mail(snap, recipients):
    method = (S.load_config().get('email_method') or 'auto').lower()
    if method == 'smtp':
        return send_smtp(snap, recipients)
    if method == 'outlook':
        return send_outlook(snap, recipients)
    try:
        return send_smtp(snap, recipients)
    except Exception as smtp_err:
        try:
            send_outlook(snap, recipients)
        except Exception as outlook_err:
            raise RuntimeError(f'SMTP failed:\n{smtp_err}\n\nOutlook fallback failed:\n{outlook_err}') from outlook_err
