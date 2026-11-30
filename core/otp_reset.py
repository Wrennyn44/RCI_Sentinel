import logging
import secrets
import time

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.password_validation import validate_password
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.shortcuts import redirect, render


def otp_request(request):
    if request.method == "POST":
        email = request.POST.get("email", "").strip().lower()
        username = request.POST.get("username", "").strip()
        if not email:
            return redirect("otp_request")
        request.session["reset_email"] = email

        count = cache.get(f"otp_count:{email}", 0)
        # 60 segundo ang pagitan, hanggang 5 request kada email
        if count < 5 and cache.add(f"otp_wait:{email}", 1, 60):
            cache.set(f"otp_count:{email}", count + 1, 3600)
            users = get_user_model().objects.filter(email__iexact=email, is_active=True)
            if username:
                users = users.filter(username__iexact=username)
            user = users.first()
            logging.warning("OTP: may account = %s", bool(user))
            if user:
                code = f"{secrets.randbelow(1_000_000):06d}"
                cache.set(f"otp:{email}", {
                    "user": user.pk,
                    "hash": make_password(code),
                    "tries": 0,
                    "expires": time.time() + 600,
                }, 600)
                try:
                    send_mail(
                        "Sentinel RCI password reset code",
                        f"Your Code is {code}. Valid ito sa loob ng 10 minuto. "
                        "Kung hindi ito saiyo, Pakawalan mo na",
                        None,
                        [user.email],
                    )
                    logging.warning("OTP: tinanggap ng Resend ang email")
                except Exception:
                    logging.exception("OTP: pumalya ang pagpapadala")
        else:
            logging.warning("OTP: naka-limit pa, maghintay muna")
        # pareho ang mensahe may account man o wala
        messages.info(request, "Kung rehistrado ang email, may code kang matatanggap.")
        return redirect("otp_confirm")
    return render(request, "otp_request.html")


def otp_confirm(request):
    email = request.session.get("reset_email")
    if not email:
        return redirect("otp_request")

    errors = []
    if request.method == "POST":
        key = f"otp:{email}"
        data = cache.get(key)
        code = request.POST.get("code", "").strip()
        password = request.POST.get("password", "")

        if not data or data["tries"] >= 5:
            errors = ["Mali o expired ang code. Humiling ng bago."]
        elif not check_password(code, data["hash"]):
            data["tries"] += 1
            cache.set(key, data, max(1, int(data["expires"] - time.time())))
            errors = ["Mali o expired ang code."]
        elif password != request.POST.get("password2", ""):
            errors = ["Hindi magkapareho ang password."]
        else:
            user = get_user_model().objects.get(pk=data["user"])
            try:
                validate_password(password, user)
            except ValidationError as e:
                errors = e.messages
            else:
                user.set_password(password)
                user.save(update_fields=["password"])
                cache.delete(key)
                del request.session["reset_email"]
                messages.success(request, "Napalitan na ang password. Mag-login ka na.")
                return redirect("login")
    return render(request, "otp_confirm.html", {"errors": errors})