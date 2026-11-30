import json
import re
import tempfile
from unittest.mock import patch

from django.core import mail
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from core.models import AuditLog, Incident

User = get_user_model()


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class PasswordResetFlowTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="jdelacruz",
            email="juan@school.edu",
            password="OldPassword123!",
            student_id="2024-00099",
            first_name="Juan",
            last_name="Dela Cruz",
        )
        for key in (
            f"otp_count:{self.user.email}",
            f"otp_wait:{self.user.email}",
            f"otp:{self.user.email}",
        ):
            cache.delete(key)
            self.addCleanup(cache.delete, key)

    def test_login_page_contains_reset_password_button(self):
        response = self.client.get(reverse("login"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, reverse("password_reset"))
        self.assertContains(response, "Reset Password")

    def test_password_reset_full_flow(self):
        reset_page = self.client.get(reverse("password_reset"))
        self.assertEqual(reset_page.status_code, 200)

        resp = self.client.post(reverse("password_reset"), {"email": "juan@school.edu"})
        self.assertRedirects(resp, reverse("password_reset_done"))
        self.assertEqual(len(mail.outbox), 1)

        match = re.search(r"https?://[^/\s]+(/reset/[^\s]+)", mail.outbox[0].body)
        self.assertIsNotNone(match)
        confirm_path = match.group(1)

        confirm_get = self.client.get(confirm_path, follow=True)
        self.assertEqual(confirm_get.status_code, 200)
        self.assertTrue(confirm_get.context.get("validlink"))

        final_url = confirm_get.redirect_chain[-1][0]
        confirm_post = self.client.post(
            final_url,
            {"new_password1": "NewStrongPass456!", "new_password2": "NewStrongPass456!"},
        )
        self.assertRedirects(confirm_post, reverse("password_reset_complete"))

        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("NewStrongPass456!"))
        self.assertFalse(self.user.check_password("OldPassword123!"))
        self.assertTrue(
            AuditLog.objects.filter(
                action=AuditLog.Action.UPDATE,
                model_name="User",
                object_id=str(self.user.id),
            ).exists()
        )

    def test_unknown_email_does_not_leak_or_send_email(self):
        resp = self.client.post(reverse("password_reset"), {"email": "nobody@school.edu"})
        self.assertRedirects(resp, reverse("password_reset_done"))
        self.assertEqual(len(mail.outbox), 0)

    def test_invalid_reset_token_renders_expired_state(self):
        resp = self.client.get(
            reverse("password_reset_confirm", kwargs={"uidb64": "invalid", "token": "bad-token"})
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Invalid Reset Link")

    def test_otp_reset_accepts_email_without_username(self):
        response = self.client.post(
            reverse("otp_request"),
            {"email": self.user.email},
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse("otp_confirm"))
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, [self.user.email])

    def test_otp_reset_accepts_matching_optional_username(self):
        response = self.client.post(
            reverse("otp_request"),
            {"email": self.user.email, "username": self.user.username},
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse("otp_confirm"))
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, [self.user.email])

    def test_otp_reset_does_not_send_code_for_mismatched_username(self):
        response = self.client.post(
            reverse("otp_request"),
            {"email": self.user.email, "username": "different-user"},
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse("otp_confirm"))
        self.assertEqual(len(mail.outbox), 0)


class IncidentReportingFlowTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="reporter",
            email="reporter@school.edu",
            password="SecurePassword456!",
            student_id="2024-00100",
            first_name="Rita",
            last_name="Reporter",
        )
        self.client.force_login(self.user)

    @patch(
        "core.views.classify_incident",
        return_value={
            "category": "fire",
            "label": "Fire",
            "confidence_percent": 90.0,
        },
    )
    def test_reporter_can_submit_multiple_reports_without_ml_overwriting_type(self, _classify):
        url = reverse("report_incident_api")
        payload = {
            "category": "med",
            "description": "A student needs assistance.",
            "location": "Main Building",
            "severity": "high",
        }

        first = self.client.post(url, json.dumps(payload), content_type="application/json")
        second = self.client.post(url, json.dumps(payload), content_type="application/json")

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertNotEqual(first.json()["id"], second.json()["id"])
        self.assertEqual(
            Incident.objects.filter(reported_by=self.user, category=Incident.Category.MEDICAL).count(),
            2,
        )

    def test_chatbot_requires_authentication(self):
        self.client.logout()

        response = self.client.post(
            reverse("chatbot_api"),
            json.dumps({"message": "Hello"}),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response["Location"])

    def test_report_page_includes_repeated_reporting_resets(self):
        response = self.client.get(reverse("report"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "NEW REPORT")
        self.assertContains(response, "FILE ANOTHER")
        self.assertContains(response, "resetDrawer()")
        self.assertContains(response, "incData.ml_available")


class RegistrationAndAuthTests(TestCase):
    def setUp(self):
        self.existing_user = User.objects.create_user(
            username="existinguser",
            email="maria@school.edu",
            password="StrongPassword123!",
            student_id="2024-00001",
            first_name="Maria",
            last_name="Santos",
        )

    def test_register_accepts_incomplete_student_number(self):
        resp = self.client.post(
            reverse("register"),
            {
                "first_name": "Ana",
                "last_name": "Reyes",
                "student_id": "2024",
                "email": "ana@school.edu",
                "username": "areyes",
                "password1": "StrongPassword123!",
                "password2": "StrongPassword123!",
            },
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.json()["success"])
        created = User.objects.get(username="areyes")
        self.assertEqual(created.student_id, "2024")

    def test_register_rejects_duplicate_email_case_and_whitespace(self):
        for bad_email in ("Maria@School.EDU", "  maria@school.edu  "):
            resp = self.client.post(
                reverse("register"),
                {
                    "first_name": "Clone",
                    "last_name": "User",
                    "student_id": "2024-99999",
                    "email": bad_email,
                    "username": "cloneuser",
                    "password1": "StrongPassword123!",
                    "password2": "StrongPassword123!",
                },
                HTTP_X_REQUESTED_WITH="XMLHttpRequest",
            )
            self.assertEqual(resp.status_code, 400)
            data = resp.json()
            self.assertFalse(data["success"])
            self.assertEqual(
                data["errors"].get("email"),
                "This email address is already registered.",
            )

    def test_database_enforces_case_insensitive_unique_email(self):
        from django.db import IntegrityError

        with self.assertRaises(IntegrityError):
            User.objects.create_user(
                username="dupe_db",
                email="MARIA@SCHOOL.EDU",
                password="StrongPassword123!",
                student_id="2024-88888",
                first_name="Dupe",
                last_name="User",
            )

    def test_login_with_username_and_student_id(self):
        # Login with normal username
        resp1 = self.client.post(
            reverse("login"),
            {"username": "existinguser", "password": "StrongPassword123!"},
        )
        self.assertRedirects(resp1, reverse("report"))
        self.client.logout()

        # Login with student ID (including leading/trailing whitespace)
        resp2 = self.client.post(
            reverse("login"),
            {"username": "  2024-00001  ", "password": "StrongPassword123!"},
        )
        self.assertRedirects(resp2, reverse("report"))

    def test_guest_login_creates_and_authenticates_reporter(self):
        login_page = self.client.get(reverse("login"))
        self.assertContains(login_page, "Continue as Guest")

        resp = self.client.post(reverse("guest_login"))
        self.assertRedirects(resp, reverse("report"))
        guest = User.objects.get(username="guest")
        self.assertEqual(guest.role, User.Role.REPORTER)
        self.assertFalse(guest.has_usable_password())


class GeolocationAndFloorLocatorTests(TestCase):
    def setUp(self):
        self.reporter = User.objects.create_user(
            username="georeporter",
            email="georeporter@school.edu",
            password="SecurePassword456!",
            student_id="2024-00201",
            first_name="Geo",
            last_name="Reporter",
            role=User.Role.REPORTER,
        )
        self.admin = User.objects.create_user(
            username="geoadmin",
            email="geoadmin@school.edu",
            password="SecurePassword456!",
            student_id="2024-00202",
            first_name="Geo",
            last_name="Admin",
            role=User.Role.ADMIN,
        )

    @patch(
        "core.views.classify_incident",
        return_value={"category": "fire", "label": "Fire", "confidence_percent": 92.5},
    )
    def test_report_api_persists_geolocation_and_floor_fields(self, _classify):
        self.client.force_login(self.reporter)
        payload = {
            "category": "fire",
            "severity": "high",
            "description": "Smoke detected near the computer lab.",
            "building": "New Building",
            "floor": "3F",
            "room_or_area": "Computer Laboratory",
            "location_description": "Near the east staircase",
            "location_method": "manual_pin",
            "latitude": 14.9066,
            "longitude": 120.8946,
        }
        resp = self.client.post(
            reverse("report_incident_api"),
            json.dumps(payload),
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertTrue(body["success"])
        inc = Incident.objects.get(id=body["id"])
        self.assertEqual(inc.building, "New Building")
        self.assertEqual(inc.floor, "3F")
        self.assertEqual(inc.room_or_area, "Computer Laboratory")
        self.assertEqual(inc.location_description, "Near the east staircase")
        self.assertEqual(inc.location_method, "manual_pin")
        self.assertAlmostEqual(inc.latitude, 14.9066, places=4)
        self.assertAlmostEqual(inc.longitude, 120.8946, places=4)
        self.assertEqual(inc.severity, "high")

    def test_report_api_rejects_invalid_or_partial_coordinates(self):
        self.client.force_login(self.reporter)
        bad_payload = {
            "category": "sec",
            "description": "Suspicious activity",
            "location": "Main Building",
            "latitude": 14.9066,
        }
        resp = self.client.post(
            reverse("report_incident_api"),
            json.dumps(bad_payload),
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("coordinates", resp.json()["errors"])

        out_of_range = {
            "category": "sec",
            "description": "Suspicious activity",
            "location": "Main Building",
            "latitude": 120.0,
            "longitude": 120.8946,
        }
        resp2 = self.client.post(
            reverse("report_incident_api"),
            json.dumps(out_of_range),
            content_type="application/json",
        )
        self.assertEqual(resp2.status_code, 400)
        self.assertIn("latitude", resp2.json()["errors"])

    def test_report_and_livemap_pages_render_maplibre_and_preserved_image(self):
        self.client.force_login(self.reporter)
        report_resp = self.client.get(reverse("report"))
        self.assertEqual(report_resp.status_code, 200)
        self.assertContains(report_resp, "maplibre-gl")
        self.assertContains(report_resp, "campus-map.png")
        self.assertContains(report_resp, "campus-geolocator.js")
        self.assertContains(report_resp, "BUILDING FLOOR LOCATOR")

        self.client.force_login(self.admin)
        live_resp = self.client.get(reverse("livemap"))
        self.assertEqual(live_resp.status_code, 200)
        self.assertContains(live_resp, "maplibre-gl")
        self.assertContains(live_resp, "campus-map.png")
        self.assertContains(live_resp, "INCIDENT FLOOR INSPECTOR")

    def test_incidents_api_exposes_structured_location_fields(self):
        Incident.objects.create(
            category=Incident.Category.MEDICAL,
            description="Student fainted",
            location="Main Building",
            building="Main Building",
            floor="2F",
            room_or_area="Hallway",
            location_description="Near clinic stairs",
            location_method="gps",
            latitude=14.90658,
            longitude=120.89445,
            reported_by=self.reporter,
        )
        self.client.force_login(self.admin)
        resp = self.client.get(reverse("incidents_api"))
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["building"], "Main Building")
        self.assertEqual(data[0]["floor"], "2F")
        self.assertEqual(data[0]["room_or_area"], "Hallway")
        self.assertAlmostEqual(data[0]["latitude"], 14.90658, places=4)

    def test_report_api_allows_empty_description(self):
        self.client.force_login(self.reporter)
        payload = {
            "category": "accident",
            "description": "",
            "building": "Basketball Court",
            "floor": "G",
            "latitude": 14.90698,
            "longitude": 120.89404,
            "location_method": "manual_pin",
        }
        resp = self.client.post(
            reverse("report_incident_api"),
            json.dumps(payload),
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.json()["success"])
        inc = Incident.objects.get(id=resp.json()["id"])
        self.assertEqual(inc.description, "")
        self.assertEqual(inc.building, "Basketball Court")
        self.assertIn("reported_at_display", resp.json()["incident"])
        self.assertIn("created_at", resp.json()["incident"])

    def test_my_reports_includes_full_geolocation_and_floor_details(self):
        Incident.objects.create(
            category=Incident.Category.SECURITY,
            severity="high",
            description="",
            location="Event Center",
            building="Event Center",
            floor="G",
            room_or_area="Main Hall",
            location_description="Near entrance",
            location_method="building_preset",
            latitude=14.90700,
            longitude=120.89470,
            reported_by=self.reporter,
        )
        self.client.force_login(self.reporter)
        resp = self.client.get(reverse("my_reports"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "LAT / LNG")
        self.assertContains(resp, "Y-Axis (Floor)")
        self.assertContains(resp, "14.907")
        self.assertContains(resp, "Event Center")

    def test_report_api_supports_multi_select_categories(self):
        self.client.force_login(self.reporter)
        payload = {
            "category": "fire",
            "categories": ["fire", "med", "accident"],
            "description": "",
            "building": "Main Building",
            "floor": "2F",
            "latitude": 14.90652,
            "longitude": 120.89416,
            "location_method": "manual_pin",
        }
        resp = self.client.post(
            reverse("report_incident_api"),
            json.dumps(payload),
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["incident"]["categories"], ["fire", "med", "accident"])
        inc = Incident.objects.get(id=body["id"])
        self.assertEqual(inc.category, "fire")
        self.assertEqual(inc.categories, ["fire", "med", "accident"])


class QuickCameraReportTests(TestCase):
    def setUp(self):
        self.media_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.media_dir.cleanup)
        self.settings_override = override_settings(MEDIA_ROOT=self.media_dir.name)
        self.settings_override.enable()
        self.addCleanup(self.settings_override.disable)
        self.url = reverse("report_incident_api")
        self.image_bytes = b"\xff\xd8\xff\xe0sentinel-test-image"
        self.payload = {
            "category": "sec",
            "categories": json.dumps(["sec"]),
            "description": "Smoke near the entrance.",
            "location": "Campus Map Pin",
            "latitude": "14.9066",
            "longitude": "120.8946",
            "location_method": "manual_pin",
            "submission_token": "6a4efdfa-1394-4f07-9a7f-d3c30a055643",
        }

    def image_upload(self):
        return SimpleUploadedFile(
            "evidence.jpg",
            self.image_bytes,
            content_type="image/jpeg",
        )

    def test_public_report_page_does_not_expose_existing_incidents(self):
        Incident.objects.create(
            category=Incident.Category.SECURITY,
            description="Confidential responder detail",
            location="Restricted location",
        )

        response = self.client.get(reverse("report"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "USE CAMERA TO REPORT")
        self.assertNotContains(response, "Confidential responder detail")
        self.assertNotContains(response, "Restricted location")

    @patch(
        "core.views.classify_incident",
        return_value={"category": "sec", "label": "Security", "confidence_percent": 80.0},
    )
    def test_guest_can_submit_evidence_and_only_same_session_can_view_it(self, _classify):
        report_page = self.client.get(reverse("report"))
        self.assertEqual(report_page.status_code, 200)
        self.assertContains(report_page, "USE CAMERA TO REPORT")

        response = self.client.post(self.url, dict(self.payload, media=self.image_upload()))

        self.assertEqual(response.status_code, 200)
        incident = Incident.objects.get(id=response.json()["id"])
        self.assertIsNone(incident.reported_by)
        self.assertEqual(incident.reporter_session_id, self.client.session["quick_reporter_id"])
        self.assertEqual(incident.latitude, 14.9066)
        self.assertEqual(incident.longitude, 120.8946)
        self.assertEqual(incident.media_content_type, "image/jpeg")
        self.assertTrue(incident.media.name.startswith(f"incident_media/{incident.id}/"))
        media_url = response.json()["incident"]["media_url"]
        self.assertTrue(media_url)

        media_response = self.client.get(media_url)
        self.assertEqual(media_response.status_code, 200)
        self.assertEqual(media_response["X-Content-Type-Options"], "nosniff")
        self.assertEqual(b"".join(media_response.streaming_content), self.image_bytes)
        media_response.close()

        another_client = self.client_class()
        self.assertEqual(another_client.get(media_url).status_code, 404)

    @patch(
        "core.views.classify_incident",
        return_value={"category": "sec", "label": "Security", "confidence_percent": 80.0},
    )
    def test_submission_token_prevents_duplicate_incidents(self, _classify):
        first = self.client.post(self.url, dict(self.payload, media=self.image_upload()))
        second = self.client.post(self.url, dict(self.payload, media=self.image_upload()))

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(first.json()["id"], second.json()["id"])
        self.assertEqual(Incident.objects.count(), 1)

    @patch(
        "core.views.classify_incident",
        return_value={"category": "sec", "label": "Security", "confidence_percent": 80.0},
    )
    def test_camera_report_allows_empty_description(self, _classify):
        response = self.client.post(
            self.url,
            dict(self.payload, description="", media=self.image_upload()),
        )

        self.assertEqual(response.status_code, 200)
        incident = Incident.objects.get(id=response.json()["id"])
        self.assertEqual(incident.description, "")

    def test_quick_report_rejects_mismatched_media_and_invalid_coordinates(self):
        bad_media = SimpleUploadedFile(
            "evidence.jpg",
            b"not an image",
            content_type="image/jpeg",
        )
        invalid_media = self.client.post(self.url, dict(self.payload, media=bad_media))
        self.assertEqual(invalid_media.status_code, 400)
        self.assertIn("media", invalid_media.json()["errors"])

        invalid_location = dict(self.payload, latitude="95", media=self.image_upload())
        invalid_coordinates = self.client.post(self.url, invalid_location)
        self.assertEqual(invalid_coordinates.status_code, 400)
        self.assertIn("latitude", invalid_coordinates.json()["errors"])
        self.assertEqual(Incident.objects.count(), 0)

    @patch(
        "core.views.classify_incident",
        return_value={"category": "sec", "label": "Security", "confidence_percent": 80.0},
    )
    def test_guest_can_upload_webm_video(self, _classify):
        video = SimpleUploadedFile(
            "evidence.webm",
            b"\x1a\x45\xdf\xa3sentinel-test-video",
            content_type="video/webm",
        )
        response = self.client.post(
            self.url,
            dict(self.payload, submission_token="f1075826-8216-4d49-9e2b-12caddc4d6fd", media=video),
        )

        self.assertEqual(response.status_code, 200)
        incident = Incident.objects.get(id=response.json()["id"])
        self.assertEqual(incident.media_content_type, "video/webm")

    @patch(
        "core.views.classify_incident",
        return_value={"category": "sec", "label": "Security", "confidence_percent": 80.0},
    )
    def test_guest_account_report_uses_its_session_not_shared_guest_user(self, _classify):
        guest = User.objects.create_user(
            username="guest",
            email="guest@sentinel.local",
            student_id="GUEST",
            first_name="Guest",
            last_name="Reporter",
        )
        self.client.force_login(guest)
        response = self.client.post(
            self.url,
            dict(self.payload, submission_token="6be21863-e5b6-4678-961b-7a73b623f0b4", media=self.image_upload()),
        )

        self.assertEqual(response.status_code, 200)
        incident = Incident.objects.get(id=response.json()["id"])
        self.assertIsNone(incident.reported_by)
        self.assertEqual(incident.reporter_session_id, self.client.session["quick_reporter_id"])

    def test_camera_report_requires_coordinates_and_enforces_media_size(self):
        missing_coordinates = dict(self.payload, latitude="", longitude="", media=self.image_upload())
        response = self.client.post(self.url, missing_coordinates)
        self.assertEqual(response.status_code, 400)
        self.assertIn("coordinates", response.json()["errors"])

        with patch("core.views.MAX_INCIDENT_MEDIA_SIZE", 10):
            oversized = self.client.post(
                self.url,
                dict(self.payload, media=self.image_upload()),
            )
        self.assertEqual(oversized.status_code, 400)
        self.assertIn("media", oversized.json()["errors"])

    @patch(
        "core.views.classify_incident",
        return_value={"category": "sec", "label": "Security", "confidence_percent": 80.0},
    )
    def test_registered_reporter_is_associated_and_media_is_private(self, _classify):
        reporter = User.objects.create_user(
            username="quickreporter",
            email="quickreporter@school.edu",
            password="SecurePassword456!",
            student_id="2024-00888",
            first_name="Quick",
            last_name="Reporter",
        )
        self.client.force_login(reporter)
        response = self.client.post(self.url, dict(self.payload, media=self.image_upload()))
        self.assertEqual(response.status_code, 200)

        incident = Incident.objects.get(id=response.json()["id"])
        self.assertEqual(incident.reported_by, reporter)
        self.assertEqual(incident.reporter_session_id, "")
        media_response = self.client.get(response.json()["incident"]["media_url"])
        self.assertEqual(media_response.status_code, 200)
        media_response.close()

        another_client = self.client_class()
        self.assertEqual(another_client.get(response.json()["incident"]["media_url"]).status_code, 404)
        admin = User.objects.create_user(
            username="quickadmin",
            email="quickadmin@school.edu",
            password="SecurePassword456!",
            student_id="2024-00889",
            first_name="Quick",
            last_name="Admin",
            role=User.Role.ADMIN,
        )
        admin_client = self.client_class()
        admin_client.force_login(admin)
        incidents = admin_client.get(reverse("incidents_api")).json()
        self.assertEqual(incidents[0]["media_url"], response.json()["incident"]["media_url"])
        self.assertEqual(incidents[0]["media_content_type"], "image/jpeg")
