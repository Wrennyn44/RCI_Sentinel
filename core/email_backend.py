import resend
from django.conf import settings
from django.core.mail.backends.base import BaseEmailBackend


class ResendBackend(BaseEmailBackend):
    def send_messages(self, email_messages):
        resend.api_key = settings.RESEND_API_KEY
        sent = 0
        for m in email_messages:
            params = {
                "from": m.from_email,
                "to": m.to,
                "subject": m.subject,
                "text": m.body,
            }
            if m.content_subtype == "html":
                params["html"] = params.pop("text")
            for content, mimetype in getattr(m, "alternatives", []):
                if mimetype == "text/html":
                    params["html"] = content
            try:
                resend.Emails.send(params)
                sent += 1
            except Exception:
                if not self.fail_silently:
                    raise
        return sent