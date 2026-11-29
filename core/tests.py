import json
import re
from unittest.mock import patch

from django.core import mail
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
