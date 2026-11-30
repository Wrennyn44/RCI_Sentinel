import logging

import resend
from django.conf import settings
from django.core.mail.backends.base import BaseEmailBackend

logger = logging.getLogger(__name__)


class ResendBackend(BaseEmailBackend):
    def send_messages(self, email_messages):
        key = settings.RESEND_API_KEY or ""
        resend.api_key = key

        # TEMPORARY DEBUG: tanggalin pagkatapos makumpirma
        logger.warning("RESEND key len=%s prefix=%s", len(key), key[:3])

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
                logger.exception("Resend send failed")
                if not self.fail_silently:
                    raise
        return sent