import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from flask import current_app


def send_notification(recipients, subject, body):
    try:
        app = current_app
        mail_server = app.config.get('MAIL_SERVER')
        if not mail_server:
            return False

        port = app.config.get('MAIL_PORT', 587)
        use_tls = app.config.get('MAIL_USE_TLS', True)
        username = app.config.get('MAIL_USERNAME')
        password = app.config.get('MAIL_PASSWORD')
        sender = app.config.get('MAIL_DEFAULT_SENDER', 'scheduler@example.com')

        msg = MIMEMultipart()
        msg['From'] = sender
        msg['To'] = ', '.join(recipients)
        msg['Subject'] = subject
        msg.attach(MIMEText(body, 'plain', 'utf-8'))

        with smtplib.SMTP(mail_server, port, timeout=30) as server:
            if use_tls:
                server.starttls()
            if username and password:
                server.login(username, password)
            server.sendmail(sender, recipients, msg.as_string())
        return True
    except Exception as e:
        print(f'Failed to send email notification: {e}')
        return False
