import io
import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app import create_app
from data_manager import DataManager
from service.FileProcessing import FileProcessing


class UploadRouteTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        self.root = Path(self.temporary_directory.name)
        settings_path = self.root / "settings.json"
        reference_folder = self.root / "references"
        reference_folder.mkdir()
        from PIL import Image

        Image.new("RGB", (64, 64), "white").save(reference_folder / "reference.png")
        settings_path.write_text(json.dumps({
            "storage_folder": str(self.root / "uploads"),
            "reference_image_path": str(reference_folder),
        }), encoding="utf-8")
        self.app = create_app({
            "TESTING": True,
            "DATABASE_PATH": self.root / "db.json",
            "SETTINGS_PATH": settings_path,
        })
        self.client = self.app.test_client()

    @staticmethod
    def pdf_bytes():
        return b"%PDF-1.4\n% controlled route test\n"

    def login_demo(self):
        return self.client.post("/login", json={"email": "admin@kliros.invalid"})

    def test_initial_admin_email_creates_only_one_user_on_fresh_and_empty_databases(self):
        self.app.extensions["settings_manager"].set("initial_admin_email", "  owner@example.test  ")
        for database_path, expected_id in ((self.root / "fresh.json", 1), (self.root / "db.json", 4)):
            with self.subTest(database_path=database_path):
                if database_path.exists():
                    database = json.loads(database_path.read_text(encoding="utf-8"))
                    database["tables"]["user"]["rows"].clear()
                    database_path.write_text(json.dumps(database), encoding="utf-8")
                app = create_app({**self.app.config, "DATABASE_PATH": database_path})
                manager = app.extensions["data_manager"]
                users = manager.rows("user")
                self.assertEqual(len(users), 1)
                self.assertEqual(users[0]["Email"], "owner@example.test")
                self.assertEqual(users[0]["UserID"], expected_id)
                self.assertEqual(users[0]["UserType"], "admin")
                self.assertEqual(create_app(app.config).extensions["data_manager"].rows("user"), users)

    def test_initial_admin_email_promotes_matching_account_without_adding_users(self):
        manager = self.app.extensions["data_manager"]
        settings = self.app.extensions["settings_manager"]
        original = manager.rows("user")
        settings.set("initial_admin_email", "missing@example.test")
        create_app(self.app.config)
        self.assertEqual(manager.rows("user"), original)

        settings.set("initial_admin_email", "  USER@KLIROS.INVALID  ")
        create_app(self.app.config)
        self.assertEqual(manager.rows("user"), [*original[:2], {**original[2], "UserType": "admin"}])

    def test_flag_reports_allow_anonymous_and_session_users_without_identity_spoofing(self):
        manager = self.app.extensions["data_manager"]
        resource = manager.insert_resource({"Status": "approved", "OriginalName": "score.pdf", "UserID": 1})
        reasons = self.client.get("/api/flag-report-reasons")
        self.assertEqual(reasons.status_code, 200)
        self.assertEqual(
            [reason["Code"] for reason in reasons.get_json()["reasons"]],
            ["copyright", "inappropriate", "not_church_music", "metadata_mismatch", "duplicate", "other"],
        )
        self.assertTrue(all(reason["DisplayMessage"] for reason in reasons.get_json()["reasons"]))
        endpoint = f"/api/library/{resource['id']}/flags"
        anonymous = self.client.post(endpoint, json={"reason": "copyright", "notes": "Concern", "user_id": 1})
        self.assertEqual(anonymous.status_code, 201)
        self.assertEqual(anonymous.get_json(), {"flag_report_id": 1})
        self.assertIsNone(manager.rows("flag_reports")[0]["UserID"])
        with self.client.session_transaction() as session_data:
            session_data["user_id"] = 3
        signed_in = self.client.post(endpoint, json={"reason": "metadata_mismatch", "notes": "x" * 2000})
        self.assertEqual(signed_in.status_code, 201)
        self.assertEqual(manager.rows("flag_reports")[1]["UserID"], 3)
        with self.client.session_transaction() as session_data:
            session_data["user_id"] = 999
        self.assertEqual(self.client.post(endpoint, json={"reason": "other"}).status_code, 201)
        self.assertIsNone(manager.rows("flag_reports")[2]["UserID"])

    def test_flag_reason_codes_and_messages_come_from_the_table(self):
        manager = self.app.extensions["data_manager"]
        resource = manager.insert_resource({"Status": "approved", "OriginalName": "score.pdf", "UserID": 1})
        database_path = self.root / "db.json"
        database = json.loads(database_path.read_text(encoding="utf-8"))
        database["tables"]["flag_report_reasons"]["rows"][0]["DisplayMessage"] = "Updated rights label"
        database["tables"]["flag_report_reasons"]["rows"].append({"Code": "poor_quality", "DisplayMessage": "Poor quality"})
        database_path.write_text(json.dumps(database), encoding="utf-8")
        reasons = self.client.get("/api/flag-report-reasons").get_json()["reasons"]
        self.assertEqual(reasons[0]["DisplayMessage"], "Updated rights label")
        self.assertEqual(reasons[-1]["Code"], "poor_quality")
        response = self.client.post(f"/api/library/{resource['id']}/flags", json={"reason": "poor_quality"})
        self.assertEqual(response.status_code, 201)
        self.assertEqual(DataManager(database_path).rows("flag_reports")[0]["ReasonCode"], "poor_quality")

    def test_flag_reports_reject_invalid_requests_and_missing_or_deleted_scores(self):
        manager = self.app.extensions["data_manager"]
        resource = manager.insert_resource({"Status": "approved", "OriginalName": "score.pdf", "UserID": 1})
        endpoint = f"/api/library/{resource['id']}/flags"
        for payload in ([], {}, {"reason": ["other"]}, {"reason": "unknown"},
                        {"reason": "other", "notes": None}, {"reason": "other", "notes": "x" * 2001}):
            with self.subTest(payload_type=type(payload).__name__):
                response = self.client.post(endpoint, json=payload)
                self.assertEqual(response.status_code, 400)
                self.assertIn("error", response.get_json())
        self.assertEqual(self.client.post(endpoint, data="{", content_type="application/json").status_code, 400)
        self.assertEqual(self.client.post("/api/library/999/flags", json={"reason": "other"}).status_code, 404)
        manager.delete_resource(resource["id"], 1)
        self.assertEqual(self.client.post(endpoint, json={"reason": "other"}).status_code, 404)
        self.assertEqual(manager.rows("flag_reports"), [])

    def test_flag_review_and_resolution_are_admin_only_and_keep_resolved_history(self):
        manager = self.app.extensions["data_manager"]
        resource = manager.insert_resource({"Status": "approved", "OriginalName": "score.pdf", "UserID": 3, "MetaData": {"Language": "English"}})
        first = manager.create_flag_report(resource["id"], None, "copyright", "First")
        second = manager.create_flag_report(resource["id"], 3, "other", "Second")
        queue_url = "/api/admin/flag-reports"
        resolve_url = f"{queue_url}/{first['id']}/resolve"
        for user_id, status in ((None, 401), (2, 403), (3, 403), (999, 401)):
            with self.client.session_transaction() as session_data:
                session_data["user_id"] = user_id
            self.assertEqual(self.client.get(queue_url).status_code, status)
            self.assertEqual(self.client.patch(resolve_url, json={"is_sustained": True}).status_code, status)
        self.login_demo()
        queue = self.client.get(queue_url).get_json()["flag_reports"]
        self.assertEqual([row["id"] for row in queue], [first["id"], second["id"]])
        self.assertEqual(queue[0]["resource"]["metadata"], {"Language": "English"})
        self.assertNotIn("MetaData", queue[0]["resource"])
        self.assertEqual(queue[0]["reason"]["Code"], "copyright")
        self.assertIsNone(queue[0]["ResolutionDate"])
        self.assertFalse(queue[0]["IsSustained"])
        response = self.client.patch(resolve_url, json={"is_sustained": True, "resolution_notes": " Valid concern "})
        self.assertEqual(response.status_code, 200)
        resolved = response.get_json()["flag_report"]
        self.assertTrue(resolved["IsSustained"])
        self.assertEqual(resolved["ResolutionUserID"], 1)
        self.assertEqual(resolved["ResolutionNotes"], "Valid concern")
        self.assertTrue(resolved["ResolutionDate"])
        self.assertEqual(manager.rows("resource"), [resource])
        self.assertEqual(self.client.patch(resolve_url, json={"is_sustained": False}).status_code, 409)
        self.assertEqual(self.client.get(queue_url).get_json()["flag_reports"][0]["id"], second["id"])
        manager.delete_resource(resource["id"], 1)
        self.assertEqual(self.client.get(queue_url).get_json()["flag_reports"][0]["resource"]["Status"], "deleted")
        dismissed = self.client.patch(f"{queue_url}/{second['id']}/resolve", json={"is_sustained": False})
        self.assertEqual(dismissed.status_code, 200)
        self.assertFalse(dismissed.get_json()["flag_report"]["IsSustained"])
        self.assertEqual(self.client.get(queue_url).get_json(), {"flag_reports": []})
        self.assertEqual(len(DataManager(self.root / "db.json").rows("flag_reports")), 2)

    def test_admin_saves_flag_notes_without_resolving_and_reviews_resolved_history(self):
        manager = self.app.extensions["data_manager"]
        resource = manager.insert_resource({"Status": "approved", "OriginalName": "score.pdf", "UserID": 3})
        first = manager.create_flag_report(resource["id"], None, "copyright", "")
        second = manager.create_flag_report(resource["id"], 3, "other", "")
        notes_url = f"/api/admin/flag-reports/{first['id']}/notes"
        for user_id, status in ((None, 401), (2, 403), (3, 403)):
            with self.client.session_transaction() as session_data:
                session_data["user_id"] = user_id
            self.assertEqual(self.client.patch(notes_url, json={"resolution_notes": "x"}).status_code, status)
        self.login_demo()
        for payload in ([], {}, {"resolution_notes": None}, {"resolution_notes": "x" * 2001}):
            self.assertEqual(self.client.patch(notes_url, json=payload).status_code, 400)
        self.assertEqual(self.client.patch("/api/admin/flag-reports/999/notes", json={"resolution_notes": ""}).status_code, 404)

        saved = self.client.patch(notes_url, json={"resolution_notes": " Fixing the composer "})
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(saved.get_json()["flag_report"]["ResolutionNotes"], "Fixing the composer")
        self.assertIsNone(saved.get_json()["flag_report"]["ResolutionDate"])
        pending = self.client.get("/api/admin/flag-reports?status=pending").get_json()["flag_reports"]
        self.assertEqual([row["id"] for row in pending], [first["id"], second["id"]])
        self.assertEqual(pending[0]["ResolutionNotes"], "Fixing the composer")
        self.assertIsNone(pending[0]["reporter"])
        self.assertEqual(pending[1]["reporter"], {"UserID": 3, "Name": "Local User"})
        self.assertIsNone(pending[0]["resolver"])

        resolve_url = f"/api/admin/flag-reports/{first['id']}/resolve"
        self.assertEqual(self.client.patch(resolve_url, json={"is_sustained": True}).status_code, 200)
        self.assertEqual(manager.rows("flag_reports")[0]["ResolutionNotes"], "Fixing the composer")
        self.assertEqual(self.client.patch(notes_url, json={"resolution_notes": "late"}).status_code, 409)
        self.client.patch(f"/api/admin/flag-reports/{second['id']}/resolve", json={"is_sustained": False, "resolution_notes": ""})

        resolved = self.client.get("/api/admin/flag-reports?status=resolved").get_json()["flag_reports"]
        self.assertEqual([row["id"] for row in resolved], [second["id"], first["id"]])
        self.assertEqual(resolved[1]["resolver"], {"UserID": 1, "Name": "Local Admin"})
        self.assertTrue(resolved[1]["IsSustained"])
        self.assertIn("thumbnail_url", resolved[1]["resource"])
        self.assertEqual(resolved[1]["resource"]["detail_url"], f"/library/{resource['id']}")
        self.assertEqual(self.client.get("/api/admin/flag-reports").get_json(), {"flag_reports": []})
        self.assertEqual(self.client.get("/api/admin/flag-reports?status=other").status_code, 400)

    def test_admin_combines_a_flagged_score_and_keeps_the_flag_pending(self):
        manager = self.app.extensions["data_manager"]
        flagged = manager.insert_resource({"Status": "approved", "OriginalName": "copy.pdf", "UserID": 3})
        kept = manager.insert_resource({"Status": "approved", "OriginalName": "better.pdf", "UserID": 3})
        report = manager.create_flag_report(flagged["id"], None, "duplicate", "Same edition")
        self.login_demo()

        combined = self.client.post(
            f"/api/moderation/resources/{flagged['id']}/replace", json={"replacement_id": kept["id"]},
        )
        self.assertEqual(combined.status_code, 200)
        notes = self.client.patch(
            f"/api/admin/flag-reports/{report['id']}/notes",
            json={"resolution_notes": f"Combined into score #{kept['id']}."},
        )

        self.assertEqual(notes.status_code, 200)
        pending = self.client.get("/api/admin/flag-reports").get_json()["flag_reports"]
        self.assertEqual([row["id"] for row in pending], [report["id"]])
        self.assertEqual(pending[0]["resource"]["Status"], "replaced")
        self.assertEqual(pending[0]["resource"]["ReplacedBy"], kept["id"])
        self.assertEqual(pending[0]["ResolutionNotes"], f"Combined into score #{kept['id']}.")
        resolved = self.client.patch(f"/api/admin/flag-reports/{report['id']}/resolve", json={"is_sustained": True})
        self.assertEqual(resolved.status_code, 200)

    def test_flags_page_serves_the_admin_review_shell(self):
        response = self.client.get("/admin/flags")
        self.assertEqual(response.status_code, 200)
        page = response.get_data(as_text=True)
        response.close()
        self.assertIn('src="/static/flags.js"', page)
        self.assertIn('id="flag-reports"', page)

    def test_flag_resolution_requires_boolean_and_bounded_notes(self):
        manager = self.app.extensions["data_manager"]
        resource = manager.insert_resource({"Status": "approved", "OriginalName": "score.pdf", "UserID": 1})
        report = manager.create_flag_report(resource["id"], None, "other", "")
        self.login_demo()
        endpoint = f"/api/admin/flag-reports/{report['id']}/resolve"
        for payload in ({}, {"is_sustained": 1}, {"is_sustained": "true"}, {"is_sustained": None},
                        {"is_sustained": True, "resolution_notes": None},
                        {"is_sustained": False, "resolution_notes": "x" * 2001}):
            self.assertEqual(self.client.patch(endpoint, json=payload).status_code, 400)
        self.assertIsNone(manager.rows("flag_reports")[0]["ResolutionDate"])
        self.assertEqual(self.client.patch("/api/admin/flag-reports/999/resolve", json={"is_sustained": True}).status_code, 404)
        self.assertEqual(self.client.patch(endpoint, json={"is_sustained": False, "resolution_notes": "x" * 2000}).status_code, 200)

    def test_api_cors_allows_configured_frontends_with_credentials_and_preflight(self):
        origin = "http://localhost:5173"
        response = self.client.get("/api/session", headers={"Origin": origin})
        self.assertEqual(response.headers["Access-Control-Allow-Origin"], origin)
        self.assertEqual(response.headers["Access-Control-Allow-Credentials"], "true")
        self.assertIn("Origin", response.headers["Vary"])

        preflight = self.client.options(
            "/api/library/1/favorite",
            headers={
                "Origin": origin,
                "Access-Control-Request-Method": "DELETE",
                "Access-Control-Request-Headers": "content-type",
            },
        )
        self.assertEqual(preflight.status_code, 200)
        self.assertEqual(preflight.headers["Access-Control-Allow-Origin"], origin)
        self.assertIn("DELETE", preflight.headers["Access-Control-Allow-Methods"])
        self.assertIn("Content-Type", preflight.headers["Access-Control-Allow-Headers"])

        denied = self.client.get("/api/session", headers={"Origin": "https://unlisted.example"})
        self.assertNotIn("Access-Control-Allow-Origin", denied.headers)
        self.assertEqual(
            self.client.get("/search", headers={"Origin": origin}).headers.get("Access-Control-Allow-Origin"),
            None,
        )

    def test_api_cors_allowlist_can_be_configured_in_settings_json(self):
        settings_path = self.root / "settings.json"
        settings = json.loads(settings_path.read_text(encoding="utf-8"))
        settings["cors_allowed_origins"] = ["https://frontend.example"]
        settings_path.write_text(json.dumps(settings), encoding="utf-8")
        app = create_app({
            "TESTING": True,
            "DATABASE_PATH": self.root / "settings-cors-db.json",
            "SETTINGS_PATH": settings_path,
        })

        response = app.test_client().get(
            "/api/session",
            headers={"Origin": "https://frontend.example"},
        )
        self.assertEqual(response.headers["Access-Control-Allow-Origin"], "https://frontend.example")

    def test_admin_can_switch_regular_and_moderator_but_cannot_assign_admin(self):
        endpoint = "/api/admin/users/3/type"

        self.assertEqual(self.client.patch(endpoint, json={"user_type": "moderator"}).status_code, 401)
        self.login_demo()
        self.assertEqual(self.client.patch("/api/admin/users/1/type", json={"user_type": "regular"}).status_code, 400)
        self.assertEqual(self.client.patch(endpoint, json={"user_type": "admin"}).status_code, 400)
        self.assertEqual(self.client.patch(endpoint, json={"user_type": "unknown"}).status_code, 400)
        self.assertEqual(self.client.patch("/api/admin/users/999/type", json={"user_type": "regular"}).status_code, 404)

        moderator = self.client.patch(endpoint, json={"user_type": "moderator"})
        self.assertEqual(moderator.status_code, 200)
        self.assertEqual(moderator.get_json(), {"user_id": 3, "user_type": "moderator"})
        regular = self.client.patch(endpoint, json={"user_type": "regular"})
        self.assertEqual(regular.status_code, 200)
        self.assertEqual(self.app.extensions["data_manager"].get_user(3)["UserType"], "regular")

        with self.client.session_transaction() as session_data:
            session_data["user_id"] = 3
        forbidden = self.client.patch(endpoint, json={"user_type": "moderator"})
        self.assertEqual(forbidden.status_code, 403)
        self.assertEqual(self.app.extensions["data_manager"].get_user(3)["UserType"], "regular")

    def test_admin_can_update_user_type_by_email(self):
        endpoint = "/api/admin/users/USER@Kliros.Invalid/type"
        missing = "/api/admin/users/nobody@kliros.invalid/type"
        payload = {"user_type": "moderator"}

        self.assertEqual(self.client.patch(missing, json=payload).status_code, 401)
        self.login_demo()
        self.assertEqual(self.client.patch(missing, json=payload).status_code, 404)
        response = self.client.patch(endpoint, json=payload)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), {"user_id": 3, "user_type": "moderator"})
        self.assertEqual(self.app.extensions["data_manager"].get_user(3)["UserType"], "moderator")

        with self.client.session_transaction() as session_data:
            session_data["user_id"] = 3
        self.assertEqual(self.client.patch(missing, json=payload).status_code, 403)

    def test_session_cookie_sets_configured_samesite_and_secure_flags(self):
        local_cookie = self.client.post("/api/login", json={"email": "admin@kliros.invalid"}).headers["Set-Cookie"]
        self.assertIn("SameSite=Lax", local_cookie)
        self.assertNotIn("; Secure", local_cookie)

        with patch.dict(os.environ, {
            "SESSION_COOKIE_SAMESITE": "None",
            "SESSION_COOKIE_SECURE": "true",
            "CORS_ALLOWED_ORIGINS": "https://frontend.example",
        }):
            app = create_app({
                "TESTING": True,
                "DATABASE_PATH": self.root / "secure-db.json",
                "SETTINGS_PATH": self.root / "settings.json",
            })
            response = app.test_client().post(
                "/api/login",
                json={"email": "admin@kliros.invalid"},
                headers={"Origin": "https://frontend.example"},
            )

        secure_cookie = response.headers["Set-Cookie"]
        self.assertIn("SameSite=None", secure_cookie)
        self.assertIn("; Secure", secure_cookie)
        self.assertEqual(response.headers["Access-Control-Allow-Credentials"], "true")
        self.assertEqual(
            response.headers["Access-Control-Allow-Origin"],
            "https://frontend.example",
        )

    def test_upload_saves_guid_file_compares_previous_rows_and_persists_result(self):
        self.login_demo()
        fake_result = {
            "status": "success",
            "ocr": {"status": "success", "text": "Byzantine Tone 4", "message": ""},
            "visual_hash": "aabbccdd",
            "matches": [],
            "inferred_metadata": {"Tone Set": {"value": "Byzantine", "source": "ocr", "reviewed": False}},
            "errors": [],
        }
        processor = self.app.extensions["file_processing"]
        with patch.object(processor, "_first_page_image", return_value=(object(), None)), \
             patch.object(processor, "_perceptual_hash", return_value="aabbccdd"), \
             patch.object(processor, "process_image", return_value=fake_result) as process:
            response = self.client.post(
                "/api/library/import/check",
                data={"file": (io.BytesIO(self.pdf_bytes()), "my score.pdf")},
                content_type="multipart/form-data",
            )

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(set(payload), {"status", "upload", "matches", "debug", "errors"})
        self.assertEqual(payload["status"], "created")
        self.assertEqual(payload["upload"]["OriginalName"], "my score.pdf")
        stored_path = Path(payload["upload"]["Source"])
        self.assertEqual(stored_path.parent, (self.root / "uploads").resolve())
        self.assertTrue(stored_path.name.endswith(".pdf"))
        self.assertNotEqual(stored_path.name, "my score.pdf")
        self.assertTrue(stored_path.exists())
        self.assertIn("/thumbnail/300 232w", payload["upload"]["thumbnail_srcset"])
        self.assertIn("/thumbnail/600 464w", payload["upload"]["thumbnail_srcset"])
        for removed_field in ("resource_id", "stored_name", "original_name", "thumbnail_600_url", "MetaData"):
            self.assertNotIn(removed_field, payload["upload"])
        process.assert_called_once()
        self.assertEqual(process.call_args.args[1], [])
        self.assertFalse(process.call_args.args[7])
        rows = self.app.extensions["data_manager"].rows("resource")
        self.assertEqual(len(rows), 1)
        self.assertEqual(payload["upload"]["id"], rows[0]["id"])
        self.assertEqual(rows[0]["VisualHash"], "aabbccdd")
        self.assertEqual(rows[0]["OriginalName"], "my score.pdf")
        self.assertEqual(rows[0]["DisplayName"], "Byzantine Tone 4")
        self.assertEqual(rows[0]["UserID"], 1)
        self.assertEqual(rows[0]["FileHash"], hashlib.sha256(self.pdf_bytes()).hexdigest())
        self.assertFalse(rows[0]["MetaData"]["Tone Set"]["reviewed"])
        self.assertEqual(payload["upload"]["metadata"], {"Tone Set": "Byzantine"})
        self.assertEqual(payload["debug"]["ocr_text"], "Byzantine Tone 4")
        self.assertEqual(payload["debug"]["file_hash"], rows[0]["FileHash"])
        detail = self.client.get(f"/api/library/{rows[0]['id']}").get_json()
        self.assertEqual(payload["upload"], {**detail["resource"], "metadata": detail["metadata"]})

    def test_display_name_falls_back_to_original_filename_without_extension(self):
        self.login_demo()
        fake_result = {
            "status": "partial",
            "ocr": {"status": "unavailable", "text": "  \n\t", "message": "OCR unavailable"},
            "visual_hash": "aabbccdd",
            "matches": [],
            "inferred_metadata": {},
            "errors": ["OCR unavailable"],
        }
        processor = self.app.extensions["file_processing"]
        with patch.object(processor, "_first_page_image", return_value=(object(), None)), \
             patch.object(processor, "_perceptual_hash", return_value="aabbccdd"), \
             patch.object(processor, "process_image", return_value=fake_result):
            response = self.client.post(
                "/library/import/check",
                data={"file": (io.BytesIO(self.pdf_bytes()), "my score.pdf")},
                content_type="multipart/form-data",
            )

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload["upload"]["title"], "my score")
        self.assertEqual(payload["upload"]["metadata"], {})
        self.assertEqual(payload["debug"]["ocr_text"], "  \n\t")
        self.assertEqual(payload["errors"], ["OCR unavailable"])
        resource = self.app.extensions["data_manager"].rows("resource")[0]
        self.assertEqual(resource["OriginalName"], "my score.pdf")
        self.assertEqual(resource["DisplayName"], "my score")

    def test_exact_duplicate_is_removed_and_rejected_before_processing(self):
        self.login_demo()
        fake_result = {
            "status": "success",
            "ocr": {"status": "success", "text": "score", "message": ""},
            "visual_hash": "aabbccdd",
            "matches": [],
            "inferred_metadata": {},
            "errors": [],
        }
        processor = self.app.extensions["file_processing"]
        with patch.object(processor, "_first_page_image", return_value=(object(), None)), \
             patch.object(processor, "_perceptual_hash", return_value="aabbccdd"), \
             patch.object(processor, "process_image", return_value=fake_result) as process:
            first = self.client.post(
                "/library/import/check",
                data={"file": (io.BytesIO(self.pdf_bytes()), "first.pdf")},
                content_type="multipart/form-data",
            )
            duplicate = self.client.post(
                "/library/import/check",
                data={"file": (io.BytesIO(self.pdf_bytes()), "renamed-copy.pdf")},
                content_type="multipart/form-data",
            )

        self.assertEqual(first.status_code, 200)
        self.assertEqual(duplicate.status_code, 200)
        self.assertEqual(duplicate.get_json()["status"], "duplicate")
        self.assertEqual(duplicate.get_json()["duplicate"]["resource_id"], 1)
        self.assertEqual(duplicate.get_json()["debug"]["file_hash"], hashlib.sha256(self.pdf_bytes()).hexdigest())
        self.assertIsNone(duplicate.get_json()["debug"]["visual_hash"])
        self.assertEqual(process.call_count, 1)
        self.assertEqual(len(self.app.extensions["data_manager"].rows("resource")), 1)
        self.assertEqual(len(list((self.root / "uploads").iterdir())), 1)

    def test_exact_duplicate_of_legacy_resource_is_backfilled_and_rejected(self):
        self.login_demo()
        existing_path = self.root / "existing-score.pdf"
        existing_path.write_bytes(self.pdf_bytes())
        data_manager = self.app.extensions["data_manager"]
        data_manager.insert_resource({
            "Status": "approved",
            "OriginalName": "existing-score.pdf",
            "Source": str(existing_path),
            "UserID": 1,
        })
        processor = self.app.extensions["file_processing"]

        with patch.object(processor, "_first_page_image") as first_page, \
             patch.object(processor, "process_image") as process:
            response = self.client.post(
                "/library/import/check",
                data={"file": (io.BytesIO(self.pdf_bytes()), "reupload.pdf")},
                content_type="multipart/form-data",
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["match_type"], "sha256")
        first_page.assert_not_called()
        process.assert_not_called()
        self.assertTrue(existing_path.exists())
        self.assertEqual(len(list((self.root / "uploads").iterdir())), 0)
        self.assertEqual(len(data_manager.rows("resource")), 1)
        self.assertEqual(data_manager.rows("resource")[0]["FileHash"], hashlib.sha256(self.pdf_bytes()).hexdigest())

    def test_exact_phash_duplicate_is_flagged_and_still_imported(self):
        self.login_demo()
        unique_bytes = b"%PDF-1.4\nfirst version"
        second_bytes = b"%PDF-1.4\nsecond byte-distinct version"
        fake_result = {
            "status": "success",
            "ocr": {"status": "success", "text": "Title", "message": ""},
            "visual_hash": "aabbccdd",
            "matches": [],
            "inferred_metadata": {},
            "errors": [],
        }
        processor = self.app.extensions["file_processing"]
        with patch.object(processor, "_first_page_image", return_value=(object(), None)), \
             patch.object(processor, "_perceptual_hash", return_value="aabbccdd"), \
             patch.object(processor, "process_image", return_value=fake_result):
            first = self.client.post(
                "/library/import/check",
                data={"file": (io.BytesIO(unique_bytes), "first.pdf")},
                content_type="multipart/form-data",
            )
            second = self.client.post(
                "/library/import/check",
                data={"file": (io.BytesIO(second_bytes), "second.pdf")},
                content_type="multipart/form-data",
            )

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(second.get_json()["status"], "created")
        self.assertNotIn("ModerationFlags", second.get_json()["upload"])
        rows = self.app.extensions["data_manager"].rows("resource")
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1]["Status"], "approved")
        self.assertEqual(rows[1]["ReviewerId"], 1)
        self.assertIn({"code": "near_duplicate", "resource_ids": [1]}, rows[1]["ModerationFlags"])
        self.assertEqual(len(list((self.root / "uploads").glob("*.pdf"))), 2)

    def test_page_far_from_sheet_music_reference_is_flagged_for_review(self):
        with self.client.session_transaction() as session_data:
            session_data["user_id"] = 3
        settings = self.app.extensions["settings_manager"]
        settings.set("invalid_hamming_distance", 0)
        candidate_hash = "f" * 16
        references = [
            {"name": "first.png", "visual_hash": "0" * 16},
            {"name": "second.png", "visual_hash": "1" * 16},
        ]
        expected_distance, expected_reference = min(
            (FileProcessing.hamming_distance(candidate_hash, reference["visual_hash"]), reference["name"])
            for reference in references
        )
        fake_result = {
            "status": "success",
            "ocr": {"status": "success", "text": "", "message": ""},
            "visual_hash": candidate_hash,
            "matches": [],
            "inferred_metadata": {},
            "errors": [],
        }

        processor = self.app.extensions["file_processing"]
        with patch.object(processor, "_first_page_image", return_value=(object(), None)), \
             patch.object(processor, "_perceptual_hash", return_value=candidate_hash), \
             patch.object(processor, "reference_image_hashes", return_value=(references, None)), \
             patch.object(processor, "process_image", return_value=fake_result):
            response = self.client.post(
                "/library/import/check",
                data={"file": (io.BytesIO(b"%PDF-1.4\nnot sheet music"), "not-music.pdf")},
                content_type="multipart/form-data",
            )
            settings.set("invalid_hamming_distance", -1)
            unchecked = self.client.post(
                "/library/import/check",
                data={"file": (io.BytesIO(b"%PDF-1.4\nunchecked"), "unchecked.pdf")},
                content_type="multipart/form-data",
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(unchecked.status_code, 200)
        rows = self.app.extensions["data_manager"].rows("resource")
        self.assertEqual([row["Status"] for row in rows], ["unmoderated", "unmoderated"])
        self.assertIsNone(rows[0]["ReviewerId"])
        self.assertIn({
            "code": "not_sheet_music",
            "hamming_distance": expected_distance,
            "reference_image": expected_reference,
        }, rows[0]["ModerationFlags"])
        self.assertIn({"code": "no_text"}, rows[0]["ModerationFlags"])
        self.assertNotIn("not_sheet_music", [flag["code"] for flag in rows[1]["ModerationFlags"]])
        self.assertEqual(self.client.get(f"/api/library/{rows[0]['id']}").status_code, 200)
        with self.client.session_transaction() as session_data:
            session_data.clear()
        self.assertEqual(self.client.get(f"/api/library/{rows[0]['id']}").status_code, 404)
    def test_missing_and_invalid_uploads_return_json_errors(self):
        self.login_demo()
        missing = self.client.post("/library/import/check", data={})
        invalid = self.client.post(
            "/library/import/check",
            data={"file": (io.BytesIO(b"not an image"), "bad.png")},
            content_type="multipart/form-data",
        )

        self.assertEqual(missing.status_code, 400)
        self.assertIn("error", missing.get_json())
        self.assertEqual(invalid.status_code, 400)
        self.assertIn("error", invalid.get_json())

    def test_import_page_and_metadata_patch_endpoint(self):
        self.login_demo()
        resource = self.app.extensions["data_manager"].insert_resource({
            "Status": "approved",
            "OriginalName": "score.pdf",
            "DisplayName": "Detected title",
            "UserID": 1,
            "MetaData": {"OCR": {"text": "Detected title"}},
            "FileHash": "a" * 64,
        })
        candidate = self.app.extensions["data_manager"].insert_resource({
            "Status": "approved",
            "OriginalName": "candidate.pdf",
            "DisplayName": "Reviewed title",
            "UserID": 1,
            "MetaData": {"Composer": {"value": "Test Composer"}},
        })
        unrelated = self.app.extensions["data_manager"].insert_resource({
            "Status": "approved",
            "OriginalName": "unrelated.pdf",
            "DisplayName": "Unrelated work",
            "UserID": 1,
            "MetaData": {"Composer": {"value": "Different Composer"}},
        })

        page = self.client.get("/import")
        updated = self.client.patch(
            f"/library/{resource['id']}",
            json={"DisplayName": "Reviewed title", "metadata": {"Composer": "Test Composer"}},
        )

        self.assertEqual(page.status_code, 200)
        self.assertIn(b"Import score", page.data)
        self.assertIn(b"Additional fields", page.data)
        self.assertIn(b'id="import-debug-panel"', page.data)
        self.assertIn(b'id="matches-step"', page.data)
        self.assertIn(b'id="duplicate-preview-dialog"', page.data)
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.get_json()["detail_url"], f"/library/{resource['id']}")
        self.assertEqual(updated.get_json()["matches"][0]["resource_id"], candidate["id"])
        self.assertEqual(updated.get_json()["matches"][0]["preview_url"], f"/library/{candidate['id']}/thumbnail/600")
        self.assertFalse(updated.get_json()["import_complete"])
        updated_resource = self.app.extensions["data_manager"].rows("resource")[0]
        self.assertEqual(updated_resource["DisplayName"], "Reviewed title")
        self.assertEqual(updated_resource["MetaData"]["Composer"]["value"], "Test Composer")
        self.assertEqual(updated_resource["FileHash"], "a" * 64)
        detail = self.client.get(f"/library/{resource['id']}").get_data(as_text=True)
        detail_payload = self.client.get(f"/api/library/{resource['id']}").get_json()
        self.assertIn('id="edit-metadata-button"', detail)
        self.assertIn('id="metadata-edit-form"', detail)
        self.assertEqual(detail_payload["resource"]["title"], "Reviewed title")
        self.assertEqual(detail_payload["metadata"]["Composer"], "Test Composer")

        completion = self.client.patch(
            f"/library/{unrelated['id']}",
            json={"DisplayName": "Distinct repertoire", "metadata": {"Composer": "Another composer"}},
        )
        self.assertEqual(completion.status_code, 200)
        self.assertEqual(completion.get_json()["matches"], [])
        self.assertTrue(completion.get_json()["import_complete"])

    def test_demo_login_favorites_collections_and_uploader_profile(self):
        data_manager = self.app.extensions["data_manager"]
        resource = data_manager.insert_resource({
            "Status": "approved",
            "OriginalName": "score.pdf",
            "DisplayName": "Service Hymn",
            "UserID": 1,
            "MetaData": {"OCR": {"text": "Service Hymn"}},
        })

        detail = self.client.get(f"/library/{resource['id']}").get_data(as_text=True)
        payload = self.client.get(f"/api/library/{resource['id']}").get_json()
        self.assertIn('id="detail-title"', detail)
        self.assertIn('id="open-report-dialog"', detail)
        self.assertIn('id="report-dialog"', detail)
        self.assertIn('id="report-reason"', detail)
        self.assertIn('id="report-submit"', detail)
        self.assertEqual(payload["uploader"]["Name"], "Local Admin")
        self.assertNotIn("Email", payload["uploader"])
        self.assertEqual(
            set(payload["uploader"]),
            {"UserID", "Name", "JoinedAt", "UserType"},
        )
        self.assertEqual(payload["metadata"], {})
        self.assertEqual(self.client.post(f"/library/{resource['id']}/favorite").status_code, 401)

        login = self.client.post("/login", json={"email": "admin@kliros.invalid"})
        self.assertEqual(login.status_code, 302)
        favorite = self.client.post(f"/library/{resource['id']}/favorite")
        self.assertEqual(favorite.status_code, 200)
        self.assertTrue(favorite.get_json()["is_favorite"])

        collection_response = self.client.post(
            f"/library/{resource['id']}/collections",
            json={"new_collection_name": "Vespers"},
        )
        self.assertEqual(collection_response.status_code, 200)
        self.assertTrue(collection_response.get_json()["added"])
        self.assertTrue(collection_response.get_json()["changed"])
        self.assertEqual(collection_response.get_json()["collection_id"], data_manager.collections_for_user(1)[0]["id"])
        collection = data_manager.collections_for_user(1)[0]
        self.assertFalse(collection["Public"])
        removed = self.client.post(
            f"/library/{resource['id']}/collections",
            json={"collection_id": collection["id"], "action": "remove"},
        )
        self.assertEqual(removed.status_code, 200)
        self.assertFalse(removed.get_json()["added"])
        self.assertTrue(removed.get_json()["changed"])
        self.assertFalse(data_manager.rows("collection_member"))
        added_again = self.client.post(
            f"/library/{resource['id']}/collections",
            json={"collection_id": collection["id"], "action": "add"},
        )
        self.assertTrue(added_again.get_json()["added"])
        member = data_manager.rows("collection_member")[0]
        self.assertIsNone(member["Order"])
        self.assertIsNone(member["Annotation"])

        logout = self.client.post("/logout")
        self.assertEqual(logout.status_code, 302)
        self.assertEqual(self.client.post(f"/library/{resource['id']}/favorite").status_code, 401)

    def test_profile_lists_uploads_and_manages_owned_collections(self):
        data_manager = self.app.extensions["data_manager"]
        resource = data_manager.insert_resource({
            "Status": "approved",
            "OriginalName": "score.pdf",
            "DisplayName": "Evening Hymn",
            "UserID": 1,
        })
        collection = data_manager.create_collection(1, "Vespers")
        data_manager.add_resource_to_collection(1, collection["id"], resource["id"])

        guest_page = self.client.get("/profile")
        self.assertEqual(guest_page.status_code, 200)
        self.assertEqual(self.client.get("/api/profile").status_code, 401)
        self.assertEqual(
            self.client.post(f"/profile/collections/{collection['id']}/rename", data={"name": "Evening"}).status_code,
            401,
        )

        self.login_demo()
        page = self.client.get("/profile")
        page_html = page.get_data(as_text=True)
        profile_payload = self.client.get("/api/profile").get_json()
        self.assertEqual(page.status_code, 200)
        self.assertIn('id="profile-content"', page_html)
        self.assertEqual(profile_payload["user"]["Name"], "Local Admin")
        self.assertEqual(profile_payload["uploads"][0]["title"], "Evening Hymn")
        self.assertEqual(profile_payload["collections"][0]["Name"], "Vespers")

        renamed = self.client.post(
            f"/profile/collections/{collection['id']}/rename",
            data={"name": "Evening services"},
        )
        self.assertEqual(renamed.status_code, 302)
        self.assertEqual(data_manager.collections_for_user(1)[0]["Name"], "Evening services")
        removed = self.client.post(
            f"/profile/collections/{collection['id']}/items/{resource['id']}/delete"
        )
        self.assertEqual(removed.status_code, 302)
        self.assertFalse(data_manager.rows("collection_member"))
        data_manager.add_resource_to_collection(1, collection["id"], resource["id"])
        deleted = self.client.post(f"/profile/collections/{collection['id']}/delete")
        self.assertEqual(deleted.status_code, 302)
        self.assertFalse(data_manager.rows("collection"))
        self.assertFalse(data_manager.rows("collection_member"))

    def test_profile_by_id_hides_private_data_from_guests_and_other_users(self):
        data_manager = self.app.extensions["data_manager"]
        database = json.loads((self.root / "db.json").read_text(encoding="utf-8"))
        other_user = database["tables"]["user"]["rows"][2]
        other_user.update({"Name": "Other user", "Email": "other@example.test"})
        data_manager._write(database)
        resource = data_manager.insert_resource({"Status": "approved", "OriginalName": "other.pdf", "UserID": 3})
        data_manager.insert_resource({"Status": "approved", "OriginalName": "mine.pdf", "UserID": 1})
        data_manager.insert_resource({"OriginalName": "deleted.pdf", "UserID": 3, "Status": "deleted"})
        data_manager.toggle_favorite(3, resource["id"])
        collection = data_manager.create_collection(3, "Private collection")
        data_manager.add_resource_to_collection(3, collection["id"], resource["id"])
        database = json.loads((self.root / "db.json").read_text(encoding="utf-8"))
        database["tables"]["collection"]["rows"][0]["Public"] = True
        data_manager._write(database)

        for viewer_id in (None, 1, 999):
            with self.subTest(viewer_id=viewer_id):
                with self.client.session_transaction() as session_data:
                    session_data.clear()
                    if viewer_id is not None:
                        session_data["user_id"] = viewer_id
                with patch.object(data_manager, "collections_for_user") as collections_for_user:
                    response = self.client.get("/api/profile/3")
                collections_for_user.assert_not_called()
                self.assertEqual(response.status_code, 200)
                payload = response.get_json()
                self.assertEqual(set(payload), {"user", "initials", "uploads"})
                self.assertEqual(payload["user"], {
                    key: other_user[key] for key in ("UserID", "Name", "JoinedAt", "UserType")
                })
                self.assertEqual(payload["initials"], "OU")
                self.assertEqual(self.client.get("/api/profile/OTHER@example.test").get_json(), payload)
                self.assertEqual([work["id"] for work in payload["uploads"]], [resource["id"]])
                self.assertEqual(self.client.get("/api/profile/9999").status_code, 404)
                if viewer_id != 1:
                    self.assertEqual(self.client.get("/api/profile").status_code, 401)

    def test_profile_by_id_returns_private_data_to_its_owner(self):
        data_manager = self.app.extensions["data_manager"]
        resource = data_manager.insert_resource({"Status": "approved", "OriginalName": "mine.pdf", "UserID": 1})
        data_manager.toggle_favorite(1, resource["id"])
        collection = data_manager.create_collection(1, "Saved")
        data_manager.add_resource_to_collection(1, collection["id"], resource["id"])
        self.login_demo()

        response = self.client.get("/api/profile/1")

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload, self.client.get("/api/profile").get_json())
        self.assertEqual(payload, self.client.get("/api/profile/admin@kliros.invalid").get_json())
        self.assertEqual(self.client.get("/api/profile/missing@kliros.invalid").status_code, 404)
        self.assertEqual(payload["user"]["Email"], "admin@kliros.invalid")
        self.assertEqual([work["id"] for work in payload["favorites"]], [resource["id"]])
        self.assertEqual([item["id"] for item in payload["collections"]], [collection["id"]])
        self.assertEqual(payload["collections"][0]["items"][0]["id"], resource["id"])

    def test_profile_update_sets_display_name(self):
        endpoint = "/api/profile"
        self.assertEqual(self.client.patch(endpoint, json={"name": "New Name"}).status_code, 401)

        self.login_demo()
        self.assertIn(b'id="profile-name-form"', self.client.get("/profile").data)
        self.assertEqual(self.client.patch(endpoint, json={"name": "   "}).status_code, 400)
        self.assertEqual(self.client.patch(endpoint, json={"name": "x" * 256}).status_code, 400)

        response = self.client.patch(endpoint, json={"name": "  Choir Director  "})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["user"]["Name"], "Choir Director")
        self.assertEqual(self.client.get(endpoint).get_json()["user"]["Name"], "Choir Director")

    def test_profile_favorites_are_owner_scoped_and_unfavorite_is_idempotent(self):
        data_manager = self.app.extensions["data_manager"]
        database_path = self.root / "db.json"
        database = json.loads(database_path.read_text(encoding="utf-8"))
        other_user = database["tables"]["user"]["rows"][2]
        other_user.update({"Name": "Other user", "Email": "other@example.test", "ProfileID": "other"})
        database_path.write_text(json.dumps(database), encoding="utf-8")
        resource = data_manager.insert_resource({
            "Status": "approved",
            "OriginalName": "favorite.pdf", "DisplayName": "Favorite Hymn", "UserID": 1,
        })
        other_resource = data_manager.insert_resource({"Status": "approved", "OriginalName": "other.pdf", "UserID": 3})
        data_manager.toggle_favorite(1, resource["id"])
        data_manager.toggle_favorite(3, resource["id"])
        data_manager.toggle_favorite(3, other_resource["id"])
        endpoint = f"/api/library/{resource['id']}/favorite"
        self.assertEqual(self.client.delete(endpoint).status_code, 401)

        self.login_demo()
        payload = self.client.get("/api/profile").get_json()
        self.assertEqual([work["id"] for work in payload["favorites"]], [resource["id"]])
        self.assertEqual(payload["favorites"][0]["title"], "Favorite Hymn")
        self.assertEqual(payload["favorites"][0]["detail_url"], f"/library/{resource['id']}")
        with self.client.get("/profile") as page:
            self.assertIn(b'id="profile-favorites"', page.data)
            self.assertIn(b'id="profile-no-favorites"', page.data)
        for _ in range(2):
            response = self.client.delete(endpoint)
            self.assertEqual(response.status_code, 200)
            self.assertFalse(response.get_json()["is_favorite"])
        self.assertEqual(self.client.get("/api/profile").get_json()["favorites"], [])
        self.assertTrue(data_manager.is_favorite(3, resource["id"]))
        self.assertTrue(data_manager.is_favorite(3, other_resource["id"]))
        self.assertIsNotNone(data_manager.get_user(1))
        self.assertEqual(len(data_manager.rows("resource")), 2)
        self.assertEqual(self.client.delete("/api/library/9999/favorite").status_code, 404)

    def test_search_page_shows_all_works_and_metadata_filter_data(self):
        data_manager = self.app.extensions["data_manager"]
        data_manager.insert_resource({
            "Status": "approved",
            "OriginalName": "vespers.pdf",
            "DisplayName": "Evening Hymn",
            "UserID": 1,
            "MetaData": {
                "Service": {"value": "Vespers", "source": "user", "reviewed": True},
                "Composer": {"value": "John Doe", "source": "user", "reviewed": True},
            },
        })

        response = self.client.get("/search")
        page = response.get_data(as_text=True)

        self.assertEqual(response.status_code, 200)
        self.assertIn('id="search-query"', page)
        self.assertNotIn('"works"', page)
        self.assertNotIn('"Name": "Composer"', page)
        self.assertIn('id="search-pagination"', page)
        with patch.object(data_manager, "metadata_values", wraps=data_manager.metadata_values) as metadata_values:
            initial = self.client.get("/api/search", query_string={"page_size": 24}).get_json()
        metadata_values.assert_not_called()
        self.assertEqual(initial["total"], 1)
        self.assertEqual(len(initial["results"]), 1)
        self.assertNotIn("facets", initial)
        facets_response = self.client.get("/api/search/facets")
        self.assertEqual(facets_response.status_code, 200)
        facets = facets_response.get_json()["facets"]
        self.assertIn("Service", facets)
        self.assertNotIn("Composer", facets)
        text_match = self.client.get("/api/search", query_string={"q": "John Doe"}).get_json()
        self.assertEqual(text_match["total"], 1)
        self.assertEqual(text_match["results"][0]["title"], "Evening Hymn")
        metadata_match = self.client.get(
            "/api/search",
            query_string={"filters": json.dumps({"Service": "Vespers"})},
        ).get_json()
        self.assertEqual(metadata_match["total"], 1)
        ignored_filter = self.client.get(
            "/api/search",
            query_string={"filters": json.dumps({"Composer": "John Doe"})},
        ).get_json()
        self.assertEqual(ignored_filter["total"], 1)

        for number in range(25):
            data_manager.insert_resource({
                "Status": "approved",
                "OriginalName": f"other-{number}.pdf",
                "DisplayName": f"Other Hymn {number:02d}",
                "UserID": 1,
            })
        first_page = self.client.get("/api/search", query_string={"page_size": 24}).get_json()
        second_page = self.client.get("/api/search", query_string={"page_size": 24, "page": 2}).get_json()
        self.assertEqual(first_page["total"], 26)
        self.assertEqual(len(first_page["results"]), 24)
        self.assertEqual(len(second_page["results"]), 2)

    def test_search_and_detail_return_the_same_formatted_metadata(self):
        data_manager = self.app.extensions["data_manager"]
        cases = [
            (
                {
                    "Service": {"value": "Vespers", "source": "user", "reviewed": True},
                    "Voicing": ["SATB", "SSA"],
                    "Parts": 4,
                    "Reviewed": True,
                    "Composer": None,
                    "Arranger": {"value": None},
                    "Custom": {"source": "user"},
                    "OCR": {"text": "System OCR"},
                    "FileHash": "system-hash",
                },
                {
                    "Service": "Vespers",
                    "Voicing": '["SATB", "SSA"]',
                    "Parts": "4",
                    "Reviewed": "True",
                    "Composer": "",
                    "Arranger": "None",
                    "Custom": "{'source': 'user'}",
                },
            ),
            (None, {}),
        ]
        for index, (metadata, expected) in enumerate(cases):
            with self.subTest(metadata=metadata):
                resource = data_manager.insert_resource({
                    "Status": "approved",
                    "OriginalName": f"metadata-view-{index}.pdf",
                    "UserID": 1,
                    "MetaData": metadata,
                })
                detail = self.client.get(f"/api/library/{resource['id']}")
                search = self.client.get("/api/search", query_string={"q": resource["OriginalName"]})

                self.assertEqual(detail.status_code, 200)
                self.assertEqual(search.status_code, 200)
                self.assertEqual(detail.get_json()["metadata"], expected)
                self.assertEqual(detail.get_json()["ocr"], (metadata or {}).get("OCR", {}))
                self.assertNotIn("MetaData", detail.get_json()["resource"])
                latest = self.client.get("/api/latest/1").get_json()["recent_works"][0]
                self.assertEqual(latest["metadata"], expected)
                self.assertNotIn("MetaData", latest)
                results = search.get_json()["results"]
                self.assertEqual(len(results), 1)
                self.assertEqual(results[0]["metadata"], expected)
                self.assertNotIn("MetaData", results[0])

    def test_resource_lists_include_display_metadata_and_omit_raw_metadata(self):
        data_manager = self.app.extensions["data_manager"]
        resource = data_manager.insert_resource({
            "Status": "approved",
            "OriginalName": "score.pdf",
            "UserID": 1,
            "MetaData": {"Composer": {"value": "Composer", "source": "user", "reviewed": True}},
        })
        data_manager.toggle_favorite(1, resource["id"])
        collection = data_manager.create_collection(1, "Saved")
        data_manager.add_resource_to_collection(1, collection["id"], resource["id"])
        self.login_demo()

        profile = self.client.get("/api/profile").get_json()
        lists = [
            self.client.get("/api/latest").get_json()["recent_works"],
            profile["uploads"],
            profile["favorites"],
            profile["collections"][0]["items"],
            self.client.get("/api/profile/1").get_json()["uploads"],
        ]
        for works in lists:
            with self.subTest(works=works):
                self.assertEqual([work["id"] for work in works], [resource["id"]])
                self.assertNotIn("MetaData", works[0])
                self.assertEqual(works[0]["metadata"], {"Composer": "Composer"})

        self.client.post("/api/logout")
        public_uploads = self.client.get("/api/profile/1").get_json()["uploads"]
        self.assertEqual(public_uploads[0]["metadata"], {"Composer": "Composer"})
        self.assertNotIn("MetaData", public_uploads[0])

    def test_latest_endpoint_defaults_caps_and_excludes_deleted_resources(self):
        manager = self.app.extensions["data_manager"]
        self.assertEqual(self.client.get("/api/latest/10").get_json(), {"recent_works": []})
        resources = [
            manager.insert_resource({"Status": "approved", "OriginalName": f"score-{number}.pdf", "UserID": 1})
            for number in range(12)
        ]
        manager.insert_resource({"OriginalName": "deleted.pdf", "UserID": 1, "Status": "deleted"})
        expected = [resource["id"] for resource in reversed(resources)]
        for path, count in (("/api/latest", 3), ("/api/latest/3", 3), ("/api/latest/1", 1), ("/api/latest/0", 0),
                            ("/api/latest/10", 10), ("/api/latest/20", 10)):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertEqual([row["id"] for row in response.get_json()["recent_works"]], expected[:count])
        self.assertEqual(self.client.get("/api/latest/-1").status_code, 404)
        self.assertEqual(self.client.get("/api/latest/not-a-number").status_code, 404)
        self.assertEqual(self.client.get("/api/home").status_code, 404)

    def test_download_uses_display_metadata_in_filename_and_counts_downloads(self):
        data_manager = self.app.extensions["data_manager"]
        source = self.root / "score.pdf"
        source.write_bytes(self.pdf_bytes())
        cases = [
            ({"Tone": "2", "Composer": {"value": "A Composer"}, "Arranger": "A Arranger"}, "Work-2-A_Composer.pdf"),
            ({"Arranger": "A Arranger", "Tradition": "A Tradition"}, "Work-A_Arranger.pdf"),
            ({"Tradition": "A Tradition"}, "Work-A_Tradition.pdf"),
            ({}, "Work-Unknown.pdf"),
        ]
        for metadata, filename in cases:
            with self.subTest(metadata=metadata):
                resource = data_manager.insert_resource({
                    "Status": "approved",
                    "OriginalName": "score.pdf",
                    "DisplayName": "Work",
                    "UserID": 1,
                    "Source": str(source),
                    "MetaData": metadata,
                })
                response = self.client.get(f"/api/library/{resource['id']}/download")
                self.assertEqual(response.status_code, 200)
                self.assertIn(f"filename={filename}", response.headers["Content-Disposition"])
                response.close()
                detail = self.client.get(f"/api/library/{resource['id']}").get_json()
                self.assertEqual(detail["resource"]["DownloadCount"], 1)

    def test_search_facets_include_only_searchable_visible_values(self):
        data_manager = self.app.extensions["data_manager"]
        service_options = next(
            definition["Options"] for definition in data_manager.metadata_definitions()
            if definition["Name"] == "Service"
        )
        data_manager.insert_resource({
            "Status": "approved",
            "OriginalName": "visible.pdf",
            "UserID": 1,
            "MetaData": {
                "Service": {"value": ["vespers", "Choir Rehearsal", {"value": "Feast Vigil"}]},
                "Language": "Choir Language",
                "Composer": "Not searchable",
            },
        })
        data_manager.insert_resource({
            "Status": "approved",
            "OriginalName": "duplicate.pdf",
            "UserID": 1,
            "MetaData": {"Service": "CHOIR REHEARSAL"},
        })
        data_manager.insert_resource({
            "OriginalName": "hidden.pdf",
            "UserID": 1,
            "Status": "deleted",
            "MetaData": {"Service": "Hidden-only service", "Language": "Hidden-only language"},
        })

        response = self.client.get("/api/search/facets")

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(set(payload), {"facets"})
        facets = payload["facets"]
        self.assertEqual(facets["Service"], service_options + ["Choir Rehearsal", "Feast Vigil"])
        self.assertEqual(facets["Language"][-1], "Choir Language")
        self.assertNotIn("Hidden-only service", facets["Service"])
        self.assertNotIn("Hidden-only language", facets["Language"])
        self.assertNotIn("Composer", facets)
        self.assertEqual(facets["Liturgical Date"], [])

    def test_page_routes_are_static_and_data_is_available_from_json_apis(self):
        for path in ("/", "/search", "/profile", "/profile/1", "/import"):
            with self.subTest(path=path):
                response = self.client.get(path)
                page = response.get_data(as_text=True)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.mimetype, "text/html")
                self.assertNotIn("{{", page)
                self.assertNotIn("{%", page)
                self.assertNotIn('href="/library"', page)
                response.close()

        self.assertEqual(self.client.get("/library").status_code, 404)
        self.assertEqual(self.client.get("/api/library").status_code, 404)
        self.assertFalse(self.client.get("/api/session").get_json()["logged_in"])
        self.assertIn("recent_works", self.client.get("/api/latest").get_json())
        self.assertIn("results", self.client.get("/api/search").get_json())
        self.assertEqual(self.client.get("/api/profile").status_code, 401)
        self.assertEqual(self.client.get("/api/library/987").status_code, 404)

        self.assertEqual(self.client.post("/api/login", json={"email": "admin@kliros.invalid"}).status_code, 200)
        self.assertEqual(self.client.get("/api/profile").status_code, 200)
        self.assertEqual(self.client.post("/api/logout").status_code, 200)
        self.assertFalse(self.client.get("/api/session").get_json()["logged_in"])

    def test_home_and_pico_stylesheet_are_served_locally(self):
        page = self.client.get("/")
        stylesheet = self.client.get("/static/pico.min.css")

        self.assertEqual(page.status_code, 200)
        self.assertIn(b'href="/import"', page.data)
        self.assertNotIn(b'id="upload-form"', page.data)
        self.login_demo()
        signed_in_page = self.client.get("/")
        self.assertIn(b'id="account-controls"', signed_in_page.data)
        self.assertEqual(stylesheet.status_code, 200)
        self.assertIn(b"Pico CSS", stylesheet.data)
        stylesheet.close()
        page.close()
        signed_in_page.close()

    def test_home_library_detail_thumbnail_and_delete_flow(self):
        self.login_demo()
        from PIL import Image

        upload_folder = self.root / "uploads"
        upload_folder.mkdir(exist_ok=True)
        data_manager = self.app.extensions["data_manager"]
        resources = []
        for number in range(1, 5):
            source = upload_folder / f"score-{number}.pdf"
            source.write_bytes(b"%PDF-1.4\nscore")
            Image.new("RGB", (232, 300), (number * 20, 50, 70)).save(
                source.with_name(f"{source.stem}_300px.png")
            )
            Image.new("RGB", (464, 600), (number * 20, 50, 70)).save(
                source.with_name(f"{source.stem}_600px.png")
            )
            resources.append(data_manager.insert_resource({
                "Status": "approved",
                "OriginalName": f"score-{number}.pdf",
                "DisplayName": f"Work {number}",
                "Source": str(source),
                "UserID": 1,
                "MetaData": {"Style": {"value": "Byzantine", "source": "ocr", "reviewed": False}},
            }))

        home = self.client.get("/")
        home_html = home.get_data(as_text=True)
        recent_works = self.client.get("/api/latest").get_json()["recent_works"]
        self.assertIn('id="recent-works"', home_html)
        self.assertEqual([work["title"] for work in recent_works], ["Work 4", "Work 3", "Work 2"])
        self.assertIn("thumbnail/300 232w", recent_works[0]["thumbnail_srcset"])
        self.assertIn("thumbnail/600 464w", recent_works[0]["thumbnail_srcset"])
        self.assertIn('href="/search"', home_html)
        self.assertEqual(self.client.get("/library/987").status_code, 404)

        library = self.client.get("/search")
        library_html = library.get_data(as_text=True)
        library_works = self.client.get("/api/search").get_json()["results"]
        self.assertIn('id="search-results"', library_html)
        self.assertEqual(len(library_works), 4)

        resource_id = resources[1]["id"]
        detail = self.client.get(f"/library/{resource_id}")
        detail_html = detail.get_data(as_text=True)
        detail_payload = self.client.get(f"/api/library/{resource_id}").get_json()
        self.assertIn('id="original-score"', detail_html)
        self.assertEqual(detail_payload["resource"]["title"], "Work 2")
        self.assertEqual(detail_payload["metadata"]["Style"], "Byzantine")
        self.assertEqual(detail_payload["file_url"], f"/api/library/{resource_id}/file")

        original = self.client.get(f"/library/{resource_id}/file")
        download = self.client.get(f"/library/{resource_id}/download")
        thumbnail_response = self.client.get(f"/library/{resource_id}/thumbnail")
        thumbnail_600_response = self.client.get(f"/library/{resource_id}/thumbnail/600")
        self.assertEqual(original.mimetype, "application/pdf")
        self.assertIn("inline", original.headers["Content-Disposition"])
        byte_range = self.client.get(f"/library/{resource_id}/file", headers={"Range": "bytes=0-4"})
        self.assertEqual(byte_range.status_code, 206)
        self.assertEqual(byte_range.data, b"%PDF-")
        self.assertIn("filename=Work_2-Unknown.pdf", download.headers["Content-Disposition"])
        self.assertEqual(download.data, b"%PDF-1.4\nscore")
        self.assertEqual(thumbnail_response.mimetype, "image/png")
        with Image.open(io.BytesIO(thumbnail_response.data)) as thumbnail_image:
            self.assertEqual(thumbnail_image.size, (232, 300))
        with Image.open(io.BytesIO(thumbnail_600_response.data)) as thumbnail_image:
            self.assertEqual(thumbnail_image.size, (464, 600))
        original.close()
        byte_range.close()
        download.close()
        thumbnail_response.close()
        thumbnail_600_response.close()

        deleted_source = Path(resources[1]["Source"])
        deleted_thumbnails = [
            deleted_source.with_name(f"{deleted_source.stem}_{height}px.png")
            for height in (300, 600)
        ]
        deleted = self.client.post(f"/library/{resource_id}/delete")
        self.assertEqual(deleted.status_code, 303)
        self.assertEqual(deleted.headers["Location"], "/")
        self.assertTrue(deleted_source.exists())
        self.assertTrue(all(path.exists() for path in deleted_thumbnails))
        deleted_row = next(
            row for row in self.app.extensions["data_manager"].rows("resource")
            if row["id"] == resource_id
        )
        self.assertEqual(deleted_row["Status"], "deleted")
        self.assertIsNone(self.app.extensions["data_manager"].delete_resource(resource_id, 1))

    def test_deleted_resources_are_omitted_from_reads_but_keep_relationships(self):
        with self.client.session_transaction() as session_data:
            session_data["user_id"] = 3
        data_manager = self.app.extensions["data_manager"]
        upload_folder = self.root / "uploads"
        upload_folder.mkdir(exist_ok=True)
        source = upload_folder / "hidden-score.pdf"
        source.write_bytes(self.pdf_bytes())
        hidden = data_manager.insert_resource({
            "Status": "approved",
            "OriginalName": source.name,
            "DisplayName": "Hidden score title",
            "Source": str(source),
            "UserID": 3,
            "FileHash": "hidden-file-hash",
            "MetaData": {"Language": {"value": "Hidden-only language"}},
        })
        visible = data_manager.insert_resource({
            "Status": "approved",
            "OriginalName": "visible-score.pdf",
            "DisplayName": "Visible score title",
            "UserID": 3,
            "MetaData": {"Language": {"value": "English"}},
        })
        data_manager.toggle_favorite(3, hidden["id"])
        collection = data_manager.create_collection(3, "Saved")
        data_manager.add_resource_to_collection(3, collection["id"], hidden["id"])
        data_manager.add_resource_to_collection(3, collection["id"], visible["id"])

        deleted = self.client.delete(f"/api/library/{hidden['id']}")

        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(deleted.get_json(), {"deleted": True, "resource_id": hidden["id"]})
        self.assertTrue(source.exists())
        self.assertEqual(self.client.get(f"/library/{hidden['id']}").status_code, 404)
        self.assertEqual(data_manager.find_resource_by_file_hash("hidden-file-hash"), None)
        self.assertEqual(
            [(row["ResourceID"], row["UserID"]) for row in data_manager.rows("favorites")],
            [(hidden["id"], 3)],
        )
        self.assertEqual(
            [row["ResourceID"] for row in data_manager.rows("collection_member")],
            [hidden["id"], visible["id"]],
        )

        home = self.client.get("/api/latest").get_json()["recent_works"]
        library = self.client.get("/api/search").get_json()["results"]
        search = self.client.get("/api/search", query_string={"q": "Hidden score title"}).get_json()
        self.assertNotIn(hidden["id"], [row["id"] for row in home])
        self.assertEqual([row["id"] for row in library], [visible["id"]])
        self.assertEqual(search["total"], 0)
        facets = self.client.get("/api/search/facets").get_json()["facets"]
        self.assertNotIn("Hidden-only language", facets["Language"])

        profile = self.client.get("/api/profile").get_json()
        self.assertEqual([row["id"] for row in profile["uploads"]], [visible["id"]])
        self.assertEqual(profile["favorites"], [])
        self.assertEqual([row["id"] for row in profile["collections"][0]["items"]], [visible["id"]])

        hidden_resource_paths = [
            f"/api/library/{hidden['id']}",
            f"/api/library/{hidden['id']}/file",
            f"/api/library/{hidden['id']}/download",
            f"/api/library/{hidden['id']}/thumbnail",
            f"/api/library/{hidden['id']}/thumbnail/600",
        ]
        for path in hidden_resource_paths:
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 404)
        self.assertEqual(self.client.patch(
            f"/api/library/{hidden['id']}",
            json={"DisplayName": "No longer visible", "metadata": {}},
        ).status_code, 404)
        self.assertEqual(self.client.post(
            f"/api/library/{hidden['id']}/favorite",
        ).status_code, 404)
        self.assertEqual(self.client.post(
            f"/api/library/{hidden['id']}/collections",
            json={"collection_id": collection["id"]},
        ).status_code, 404)
        self.assertEqual(self.client.delete(f"/api/library/{hidden['id']}").status_code, 404)
        with self.client.session_transaction() as session_data:
            session_data["user_id"] = 1
        self.assertEqual(self.client.get(f"/api/library/{hidden['id']}").status_code, 200)

    def test_import_delete_and_metadata_updates_require_demo_login(self):
        upload_folder = self.root / "uploads"
        upload_folder.mkdir(exist_ok=True)
        source = upload_folder / "protected-score.pdf"
        source.write_bytes(self.pdf_bytes())
        resource = self.app.extensions["data_manager"].insert_resource({
            "Status": "approved",
            "OriginalName": source.name,
            "DisplayName": "Protected score",
            "Source": str(source),
            "UserID": 1,
            "MetaData": {"Composer": {"value": "Some Composer"}},
        })

        import_page = self.client.get("/import")
        import_post = self.client.post("/library/import/check", data={})
        download = self.client.get(f"/library/{resource['id']}/download")
        metadata_update = self.client.patch(
            f"/library/{resource['id']}",
            json={"DisplayName": "Changed title", "metadata": {}},
        )
        delete = self.client.post(f"/library/{resource['id']}/delete")
        detail = self.client.get(f"/library/{resource['id']}").get_data(as_text=True)

        self.assertEqual(import_page.status_code, 200)
        self.assertIn(b'id="import-form"', import_page.data)
        self.assertEqual(import_post.status_code, 401)
        self.assertEqual(download.status_code, 200)
        self.assertEqual(download.mimetype, "application/pdf")
        self.assertIn('filename=Protected_score-Some_Composer.pdf', download.headers["Content-Disposition"])
        self.assertEqual(download.data, self.pdf_bytes())
        self.assertEqual(metadata_update.status_code, 401)
        self.assertEqual(delete.status_code, 401)
        self.assertTrue(source.exists())
        self.assertTrue(any(
            row["id"] == resource["id"]
            for row in self.app.extensions["data_manager"].rows("resource")
        ))
        self.assertIn('id="delete-resource-form"', detail)
        self.assertIn('id="edit-metadata-button"', detail)
        session_response = self.client.get("/api/session").get_json()
        self.assertFalse(session_response["logged_in"])
        detail_payload = self.client.get(f"/api/library/{resource['id']}").get_json()
        self.assertEqual(detail_payload["download_url"], f"/api/library/{resource['id']}/download")

        self.login_demo()
        self.assertEqual(self.client.get("/import").status_code, 200)
        signed_in_detail = self.client.get(f"/library/{resource['id']}").get_data(as_text=True)
        self.assertIn('id="delete-resource-form"', signed_in_detail)
        self.assertIn('id="edit-metadata-button"', signed_in_detail)

    def test_resource_delete_permissions_are_role_aware(self):
        data_manager = self.app.extensions["data_manager"]
        owner_resource = data_manager.insert_resource({"Status": "approved", "OriginalName": "owner.pdf", "UserID": 3})
        admin_resource = data_manager.insert_resource({"Status": "approved", "OriginalName": "admin.pdf", "UserID": 1})

        self.assertEqual(self.client.delete(f"/api/library/{owner_resource['id']}").status_code, 401)

        with self.client.session_transaction() as session_data:
            session_data["user_id"] = 3
        self.assertEqual(self.client.delete(f"/api/library/{admin_resource['id']}").status_code, 403)
        self.assertEqual(data_manager.rows("resource")[1]["Status"], "approved")
        self.assertEqual(self.client.delete(f"/api/library/{owner_resource['id']}").status_code, 200)

        with self.client.session_transaction() as session_data:
            session_data["user_id"] = 2
        self.assertEqual(self.client.delete(f"/api/library/{admin_resource['id']}").status_code, 200)


    def sign_in_as(self, user_id):
        with self.client.session_transaction() as session_data:
            session_data["user_id"] = user_id

    def test_login_looks_up_users_by_email(self):
        for path in ("/login", "/api/login"):
            with self.subTest(path=path):
                self.assertEqual(self.client.post(path, json={}).status_code, 400)
                self.assertEqual(self.client.post(path, json={"email": "not-an-email"}).status_code, 400)
                self.assertEqual(self.client.post(path, json={"email": "nobody@kliros.invalid"}).status_code, 401)
        self.assertEqual(self.client.post("/api/login", data="email=user@kliros.invalid").status_code, 400)
        response = self.client.post("/api/login", json={"email": "  MOD@Kliros.Invalid "})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["user"]["UserID"], 2)
        form = self.client.post("/login", data={"email": "user@kliros.invalid"})
        self.assertEqual(form.status_code, 302)
        self.assertEqual(self.client.get("/api/session").get_json()["user"]["UserID"], 3)

    def test_moderation_routes_require_a_moderator_and_change_status(self):
        manager = self.app.extensions["data_manager"]
        pending = manager.insert_resource({"OriginalName": "pending.pdf", "DisplayName": "Pending", "UserID": 3})
        rejected = manager.insert_resource({"OriginalName": "bad.pdf", "DisplayName": "Bad", "UserID": 3})
        approve_url = f"/api/moderation/resources/{pending['id']}/approve"
        for user_id, status in ((None, 401), (3, 403)):
            self.sign_in_as(user_id)
            self.assertEqual(self.client.get("/api/moderation/queue").status_code, status)
            self.assertEqual(self.client.get("/api/moderation/rejection-reasons").status_code, status)
            self.assertEqual(self.client.post(approve_url, json={}).status_code, status)
        self.assertEqual(self.client.get(f"/api/library/{pending['id']}").status_code, 200)

        self.sign_in_as(2)
        queue = self.client.get("/api/moderation/queue").get_json()["items"]
        self.assertEqual([item["resource"]["id"] for item in queue], [pending["id"], rejected["id"]])
        self.assertEqual(queue[0]["uploader"], {"UserID": 3, "Name": manager.get_user(3)["Name"]})
        reason_codes = [row["Code"] for row in self.client.get("/api/moderation/rejection-reasons").get_json()["reasons"]]
        self.assertIn("not_sheet_music", reason_codes)
        self.assertEqual(self.client.post(approve_url, json={"DisplayName": " "}).status_code, 400)
        self.assertEqual(self.client.post(approve_url, json={"metadata": {"Unknown": "x"}}).status_code, 400)
        approved = self.client.post(approve_url, json={"DisplayName": "Fixed title", "metadata": {"Language": "English"}})
        self.assertEqual(approved.status_code, 200)
        self.assertEqual(approved.get_json()["resource"]["Status"], "approved")
        self.assertEqual(approved.get_json()["resource"]["DisplayName"], "Fixed title")
        self.assertEqual(self.client.post(approve_url, json={}).status_code, 409)
        reject_url = f"/api/moderation/resources/{rejected['id']}/reject"
        self.assertEqual(self.client.post(reject_url, json={"reason": "unknown"}).status_code, 400)
        response = self.client.post(reject_url, json={"reason": "poor_quality", "notes": "Blurry scan"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["resource"]["Status"], "rejected")
        self.assertEqual(self.client.post("/api/moderation/resources/999/approve", json={}).status_code, 404)
        self.assertEqual(self.client.get("/api/moderation/queue").get_json(), {"items": []})

        self.sign_in_as(3)
        self.assertEqual(self.client.get(f"/api/library/{rejected['id']}").status_code, 404)
        self.assertEqual(self.client.get(f"/api/library/{rejected['id']}/thumbnail").status_code, 404)
        uploads = {row["id"]: row for row in self.client.get("/api/profile").get_json()["uploads"]}
        self.assertIsNone(uploads[pending["id"]]["status_message"])
        self.assertEqual(uploads[rejected["id"]]["status_message"], "Rejected: Unreadable or poor quality. Blurry scan")
        self.sign_in_as(None)
        public_uploads = self.client.get("/api/profile/3").get_json()["uploads"]
        self.assertEqual([row["id"] for row in public_uploads], [pending["id"]])

    def test_replaced_scores_redirect_and_owners_see_why(self):
        manager = self.app.extensions["data_manager"]
        old = manager.insert_resource({"Status": "approved", "OriginalName": "old.pdf", "UserID": 3})
        new = manager.insert_resource({"OriginalName": "new.pdf", "UserID": 3})
        manager.toggle_favorite(3, old["id"])
        self.sign_in_as(2)
        url = f"/api/moderation/resources/{old['id']}/replace"
        self.assertEqual(self.client.post(url, json={"replacement_id": "2"}).status_code, 400)
        self.assertEqual(self.client.post(url, json={"replacement_id": old["id"]}).status_code, 400)
        response = self.client.post(url, json={"replacement_id": new["id"]})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["resource"]["id"], new["id"])
        self.assertEqual(response.get_json()["resource"]["Status"], "approved")
        self.assertEqual(manager.rows("resource")[0]["Status"], "replaced")
        self.assertEqual(self.client.post(url, json={"replacement_id": new["id"]}).status_code, 409)

        self.sign_in_as(None)
        detail = self.client.get(f"/library/{old['id']}")
        self.assertEqual(detail.status_code, 301)
        self.assertEqual(detail.headers["Location"], f"/library/{new['id']}")
        api_detail = self.client.get(f"/api/library/{old['id']}")
        self.assertEqual(api_detail.status_code, 301)
        self.assertEqual(api_detail.headers["Location"], f"/api/library/{new['id']}")
        self.assertEqual(self.client.get(f"/api/library/{new['id']}").status_code, 200)
        self.sign_in_as(3)
        profile = self.client.get("/api/profile").get_json()
        uploads = {row["id"]: row for row in profile["uploads"]}
        self.assertEqual(uploads[old["id"]]["status_message"], f"Replaced by score #{new['id']}.")
        self.assertEqual([row["id"] for row in profile["favorites"]], [new["id"]])

    def test_works_api_reads_publicly_and_writes_for_moderators(self):
        manager = self.app.extensions["data_manager"]
        resource = manager.insert_resource({"Status": "approved", "OriginalName": "cherubic.pdf", "UserID": 3})
        self.assertEqual(self.client.post("/api/works", json={"name": "Cherubic Hymn"}).status_code, 401)
        self.sign_in_as(3)
        self.assertEqual(self.client.post("/api/works", json={"name": "Cherubic Hymn"}).status_code, 403)

        self.sign_in_as(2)
        self.assertEqual(self.client.post("/api/works", json={"name": " "}).status_code, 400)
        created = self.client.post("/api/works", json={
            "name": "Cherubic Hymn",
            "description": "Liturgy of St John Chrysostom",
            "aliases": [{"name": "Херувимская", "language": "Church Slavonic"}],
        })
        self.assertEqual(created.status_code, 201)
        work = created.get_json()["work"]
        self.assertEqual([alias["Name"] for alias in work["aliases"]], ["Херувимская"])
        alias = self.client.post(f"/api/works/{work['id']}/aliases", json={"name": "Hymn of the Cherubim", "language": "English"})
        self.assertEqual(alias.status_code, 201)
        self.assertEqual(self.client.post(f"/api/works/{work['id']}/aliases", json={"name": "hymn of the cherubim"}).status_code, 409)
        renamed = self.client.patch(f"/api/works/{work['id']}", json={"description": "Great Entrance"})
        self.assertEqual(renamed.get_json()["work"]["Description"], "Great Entrance")
        linked = self.client.put(f"/api/moderation/resources/{resource['id']}/work", json={"work_id": work["id"]})
        self.assertEqual(linked.status_code, 200)
        self.assertEqual(linked.get_json()["resource"]["WorkID"], work["id"])
        other = self.client.post("/api/works", json={"name": "Cherubikon"}).get_json()["work"]
        self.assertEqual(self.client.post(f"/api/works/{other['id']}/merge", json={"into_id": "1"}).status_code, 400)
        merged = self.client.post(f"/api/works/{other['id']}/merge", json={"into_id": work["id"]})
        self.assertEqual(merged.status_code, 200)
        self.assertIn("Cherubikon", [row["Name"] for row in merged.get_json()["work"]["aliases"]])
        alias_id = alias.get_json()["alias"]["id"]
        self.assertEqual(self.client.delete(f"/api/works/{work['id']}/aliases/{alias_id}").status_code, 200)
        self.assertEqual(self.client.delete(f"/api/works/{work['id']}/aliases/{alias_id}").status_code, 404)

        self.sign_in_as(None)
        self.assertEqual([row["id"] for row in self.client.get("/api/works", query_string={"q": "херувимская"}).get_json()["works"]], [work["id"]])
        self.assertEqual(self.client.get(f"/api/works/{other['id']}").status_code, 404)
        detail = self.client.get(f"/api/works/{work['id']}").get_json()
        self.assertEqual([row["id"] for row in detail["resources"]], [resource["id"]])

class FileProcessingTests(unittest.TestCase):
    def test_tesseract_uses_standard_windows_install_when_env_is_unset(self):
        import os
        from PIL import Image

        local_install = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Tesseract-OCR" / "tesseract.exe"
        if not local_install.is_file():
            self.skipTest("Standard per-user Tesseract install is not available.")
        with patch.dict(os.environ, {"TESSERACT_CMD": ""}):
            result = FileProcessing._extract_ocr(Image.new("RGB", (160, 80), "white"))

        self.assertEqual(result["status"], "success")

    def test_tesseract_uses_standard_system_windows_install_when_env_is_unset(self):
        import os
        from PIL import Image

        system_install = Path(os.environ.get("ProgramFiles", "")) / "Tesseract-OCR" / "tesseract.exe"
        if not system_install.is_file():
            self.skipTest("Standard system-wide Tesseract install is not available.")
        with patch.dict(os.environ, {"TESSERACT_CMD": "", "LOCALAPPDATA": ""}):
            result = FileProcessing._extract_ocr(Image.new("RGB", (160, 80), "white"))

        self.assertEqual(result["status"], "success")

    def test_pdf_body_text_is_used_without_reading_file_metadata_or_running_ocr(self):
        import fitz

        pdf_path = Path(tempfile.gettempdir()) / "body-text-score.pdf"
        with fitz.open() as document:
            page = document.new_page()
            page.insert_text((72, 72), "Printable score body")
            document.set_metadata({"title": "Metadata title only", "author": "Metadata author"})
            document.save(pdf_path)

        with patch.object(FileProcessing, "_generate_thumbnails", return_value=({}, None)), \
             patch.object(FileProcessing, "_perceptual_hash", return_value="0" * 16), \
             patch.object(FileProcessing, "_extract_ocr") as ocr:
            result = FileProcessing().process_image(object(), [], [], 10, pdf_path, extract_pdf_text=True)

        self.assertEqual(result["ocr"]["status"], "success")
        self.assertIn("Printable score body", result["ocr"]["text"])
        self.assertNotIn("Metadata title only", result["ocr"]["text"])
        self.assertNotIn("Metadata author", result["ocr"]["text"])
        ocr.assert_not_called()
        pdf_path.unlink(missing_ok=True)

    def test_image_only_pdf_falls_back_to_tesseract(self):
        import fitz

        pdf_path = Path(tempfile.gettempdir()) / "image-only-score.pdf"
        with fitz.open() as document:
            document.new_page()
            document.save(pdf_path)

        tesseract_result = {"status": "success", "text": "OCR score text", "message": ""}
        with patch.object(FileProcessing, "_generate_thumbnails", return_value=({}, None)), \
             patch.object(FileProcessing, "_perceptual_hash", return_value="0" * 16), \
             patch.object(FileProcessing, "_extract_ocr", return_value=tesseract_result) as ocr:
            result = FileProcessing().process_image(object(), [], [], 10, pdf_path)

        self.assertEqual(result["ocr"], tesseract_result)
        ocr.assert_called_once()
        pdf_path.unlink(missing_ok=True)

    def test_pdf_text_layer_can_be_disabled(self):
        import fitz

        pdf_path = Path(tempfile.gettempdir()) / "disabled-text-score.pdf"
        with fitz.open() as document:
            page = document.new_page()
            page.insert_text((72, 72), "Embedded text is disabled")
            document.save(pdf_path)

        tesseract_result = {"status": "success", "text": "Tesseract fallback", "message": ""}
        with patch.object(FileProcessing, "_generate_thumbnails", return_value=({}, None)), \
             patch.object(FileProcessing, "_perceptual_hash", return_value="0" * 16), \
             patch.object(FileProcessing, "_extract_ocr", return_value=tesseract_result) as ocr:
            result = FileProcessing().process_image(object(), [], [], 10, pdf_path, extract_pdf_text=False)

        self.assertEqual(result["ocr"], tesseract_result)
        ocr.assert_called_once()
        pdf_path.unlink(missing_ok=True)

    def test_musescore_pdf_uses_lyric_extractor_instead_of_ocr(self):
        pdf_path = Path(__file__).parent / "fixtures" / "musescore-we-have-seen-the-true-light.pdf"

        with patch.object(FileProcessing, "_generate_thumbnails", return_value=({}, None)), \
             patch.object(FileProcessing, "_perceptual_hash", return_value="0" * 16), \
             patch.object(FileProcessing, "_extract_ocr") as ocr:
            result = FileProcessing().process_image(object(), [], [], 10, pdf_path)

        ocr.assert_not_called()
        self.assertEqual(result["ocr"]["status"], "success")
        self.assertEqual(result["ocr"]["source"], "musescore")
        # The PDF metadata title is stale ("Let Our Mouths be Filled"); the printed title wins.
        self.assertEqual(result["ocr"]["text"].splitlines()[0], "We Have Seen the True Light")
        self.assertIn("Arr. D Kulp", result["ocr"]["text"])
        lyrics = result["ocr"]["lyrics"]
        self.assertEqual(len(lyrics), 1)
        self.assertTrue(lyrics[0].startswith("We have seen the true light. We have received the heavenly Spirit."))
        self.assertIn("worthy to partake of Thy Holy, Divine, Immortal", lyrics[0])
        self.assertIn("worshiping the undivided Trinity", lyrics[0])
        self.assertNotIn("-", lyrics[0])
        self.assertFalse(any(0xE000 <= ord(character) <= 0xF8FF for character in result["ocr"]["text"]))

    def test_pdf_from_other_notation_software_falls_back_to_ocr(self):
        import fitz

        pdf_path = Path(tempfile.gettempdir()) / "other-creator-score.pdf"
        with fitz.open() as document:
            page = document.new_page()
            page.insert_text((72, 72), "Some score")
            document.set_metadata({"creator": "Finale v27"})
            document.save(pdf_path)
        self.addCleanup(pdf_path.unlink, missing_ok=True)

        tesseract_result = {"status": "success", "text": "OCR score text", "message": ""}
        with patch.object(FileProcessing, "_generate_thumbnails", return_value=({}, None)), \
             patch.object(FileProcessing, "_perceptual_hash", return_value="0" * 16), \
             patch.object(FileProcessing, "_extract_ocr", return_value=tesseract_result) as ocr:
            result = FileProcessing().process_image(object(), [], [], 10, pdf_path)

        self.assertEqual(result["ocr"], tesseract_result)
        ocr.assert_called_once()

    def test_sibelius_pdf_joins_text_hyphens_and_separates_verses(self):
        import fitz

        pdf_path = Path(tempfile.gettempdir()) / "sibelius-like-score.pdf"
        with fitz.open() as document:
            page = document.new_page()
            page.insert_text((200, 60), "Little Song", fontsize=30)
            for staff_line in range(5):
                y = 100 + staff_line * 6
                page.draw_line((50, y), (550, y))
            # Sibelius writes hyphens as "-" text and prefixes verse numbers to the first syllable.
            for x, text in ((60, "1.Twin"), (112, "-"), (124, "kle,"), (170, "twin"), (204, "-"), (216, "kle")):
                page.insert_text((x, 150), text, fontsize=13)
            for x, text in ((60, "2.When"), (124, "the"), (170, "sun")):
                page.insert_text((x, 165), text, fontsize=13)
            page.insert_text((60, 260), "Spoken stanza below the music", fontsize=11)
            document.set_metadata({"creator": "Sibelius"})
            document.save(pdf_path)
        self.addCleanup(pdf_path.unlink, missing_ok=True)

        with patch.object(FileProcessing, "_generate_thumbnails", return_value=({}, None)), \
             patch.object(FileProcessing, "_perceptual_hash", return_value="0" * 16), \
             patch.object(FileProcessing, "_extract_ocr") as ocr:
            result = FileProcessing().process_image(object(), [], [], 10, pdf_path)

        ocr.assert_not_called()
        self.assertEqual(result["ocr"]["source"], "sibelius")
        self.assertEqual(result["ocr"]["title"], "Little Song")
        self.assertEqual(result["ocr"]["lyrics"], ["Twinkle, twinkle", "When the sun"])
        self.assertIn("Spoken stanza below the music", result["ocr"]["text"])
        self.assertEqual(FileProcessing.hamming_distance("0000", "0001"), 1)
        self.assertEqual(FileProcessing.hamming_distance("ffff", "0000"), 16)
        self.assertEqual(FileProcessing.hamming_distance("0000", "00001"), 1)
        self.assertIsNone(FileProcessing.hamming_distance("nope", "0000"))

    def test_lilypond_pdf_joins_drawn_and_dropped_hyphens_and_lowest_block_is_footer(self):
        import fitz

        pdf_path = Path(tempfile.gettempdir()) / "lilypond-like-score.pdf"
        with fitz.open() as document:
            page = document.new_page()
            page.insert_text((200, 60), "Swallows", fontsize=30)
            for staff_line in range(5):
                y = 100 + staff_line * 6
                page.draw_line((50, y), (550, y))
            # Verse numbers are separate bold spans; hyphens are short dashes above the baseline.
            page.insert_text((40, 150), "1.", fontsize=9, fontname="hebo")
            for x, text in ((60, "When"), (100, "swal"), (140, "lows"), (190, "im")):
                page.insert_text((x, 150), text, fontsize=10)
            page.draw_line((128, 148), (130.3, 148))
            # LilyPond drops the hyphen when the syllables are squeezed together.
            page.insert_text((190 + fitz.get_text_length("im", fontsize=10) + 0.5, 150), "part", fontsize=10)
            page.insert_text((60, 260), "Second stanza below the music", fontsize=11)
            page.insert_text((60, 700), "Engraved 2024, free to copy", fontsize=8)
            document.set_metadata({"creator": "LilyPond 2.24.0"})
            document.save(pdf_path)
        self.addCleanup(pdf_path.unlink, missing_ok=True)

        with patch.object(FileProcessing, "_generate_thumbnails", return_value=({}, None)), \
             patch.object(FileProcessing, "_perceptual_hash", return_value="0" * 16), \
             patch.object(FileProcessing, "_extract_ocr") as ocr:
            result = FileProcessing().process_image(object(), [], [], 10, pdf_path)

        ocr.assert_not_called()
        self.assertEqual(result["ocr"]["source"], "lilypond")
        self.assertEqual(result["ocr"]["lyrics"], ["When swallows impart"])
        self.assertTrue(result["ocr"]["text"].endswith(
            "Second stanza below the music\n\nEngraved 2024, free to copy"
        ))

    def test_reference_hashes_are_cached_until_folder_contents_change(self):
        reference_folder = Path(tempfile.gettempdir()) / "kliros-reference-cache-test"
        reference_folder.mkdir(exist_ok=True)
        reference_file = reference_folder / "reference.png"
        reference_file.write_bytes(b"first reference")
        processor = FileProcessing()
        with patch.object(processor, "_first_page_image", return_value=(object(), None)) as load_image, \
             patch.object(processor, "_perceptual_hash", return_value="a" * 16) as hash_image:
            first_hashes, first_error = processor.reference_image_hashes(reference_folder)
            cached_hashes, cached_error = processor.reference_image_hashes(reference_folder)
            reference_file.write_bytes(b"updated reference file")
            updated_hashes, updated_error = processor.reference_image_hashes(reference_folder)

        self.assertIsNone(first_error)
        self.assertIsNone(cached_error)
        self.assertIsNone(updated_error)
        self.assertEqual(first_hashes, cached_hashes)
        self.assertEqual(updated_hashes, first_hashes)
        self.assertEqual(load_image.call_count, 2)
        self.assertEqual(hash_image.call_count, 2)
        reference_file.unlink()
        reference_folder.rmdir()

    def test_ranks_reasonable_matches_by_hash_title_and_composer(self):
        resource = {
            "id": 10,
            "DisplayName": "Our Father",
            "VisualHash": "0000",
            "MetaData": {"Composer": {"value": "Strochnoi"}},
        }
        candidates = [
            {
                "id": 1,
                "OriginalName": "our-father-a.pdf",
                "DisplayName": "Our Father",
                "VisualHash": "0001",
                "MetaData": {"Composer": {"value": "Strochnoi"}},
            },
            {"id": 2, "OriginalName": "our-father-b.pdf", "DisplayName": "Our Father", "VisualHash": "ffff", "MetaData": {}},
            {
                "id": 3,
                "OriginalName": "unrelated.pdf",
                "DisplayName": "Unrelated Chant",
                "VisualHash": "ffff",
                "MetaData": {"Composer": {"value": "Strochnoi"}},
            },
        ]

        matches = FileProcessing.rank_similar_resources(resource, candidates, duplicate_max_hamming_distance=2)

        self.assertEqual([match["resource_id"] for match in matches], [1, 2])
        self.assertEqual(matches[0]["hamming_distance"], 1)
        self.assertEqual(matches[0]["composer_similarity"], 1.0)
        self.assertIsNone(matches[1]["composer_similarity"])

    def test_process_image_generates_300_and_600px_letter_portrait_thumbnails(self):
        from PIL import Image

        source_path = Path(tempfile.gettempdir()) / "score-upload.pdf"
        image = Image.new("RGB", (600, 900), "black")
        ocr = {"status": "success", "text": "Score", "message": ""}
        processor = FileProcessing()
        with patch.object(processor, "_perceptual_hash", return_value="0" * 16), \
             patch.object(processor, "_extract_ocr", return_value=ocr):
            result = processor.process_image(image, [], [], 10, source_path)

        thumbnail_names = result["thumbnail_names"]
        self.assertEqual(thumbnail_names, {300: "score-upload_300px.png", 600: "score-upload_600px.png"})
        for height, width in ((300, 232), (600, 464)):
            thumbnail_path = source_path.with_name(thumbnail_names[height])
            with Image.open(thumbnail_path) as thumbnail:
                self.assertEqual(thumbnail.size, (width, height))
            thumbnail_path.unlink()

    def test_ocr_cleanup_replaces_underscore_runs_and_removes_spaced_dashes(self):
        cleaned = FileProcessing._clean_ocr_text("  Psalm__Tone_4 - Feast–Rank _Name  ")

        self.assertEqual(cleaned, "Psalm Tone 4FeastRank  Name")

    def test_matches_respect_hamming_threshold_and_exclude_current_file(self):
        current_path = Path("C:/library/current.pdf")
        resources = [
            {"id": 1, "OriginalName": "near-a.pdf", "VisualHash": "0001", "Source": "C:/library/a.pdf"},
            {"id": 2, "OriginalName": "near-b.pdf", "VisualHash": "0010", "Source": "C:/library/b.pdf"},
            {"id": 3, "OriginalName": "far.pdf", "VisualHash": "ffff", "Source": "C:/library/far.pdf"},
            {"id": 4, "OriginalName": "current.pdf", "VisualHash": "0000", "Source": str(current_path)},
        ]

        matches = FileProcessing._find_matches("0000", resources, current_path, 1)

        self.assertEqual([match["resource_id"] for match in matches], [1, 2])
        self.assertEqual([match["hamming_distance"] for match in matches], [1, 1])
        inferred = FileProcessing._infer_metadata(
            "A Byzantine service in tone 4",
            [{"Name": "Tone Set", "Type": "string", "Options": ["Byzantine"]},
             {"Name": "Tone", "Type": "number", "Options": [1, 2, 3, 4]}],
        )
        self.assertEqual(inferred["Tone"]["value"], "4")
        self.assertFalse(inferred["Tone"]["reviewed"])


if __name__ == "__main__":
    unittest.main()