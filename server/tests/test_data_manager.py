import json
import os
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from data_manager import DataManager, METADATA_SEED, RESOURCE_COLUMNS_V10, ModerationConflictError


def _downgrade_to_schema_11(database):
    resource = database["tables"]["resource"]
    resource["columns"] = [column for column in resource["columns"] if column["name"] != "UploadDate"]
    for row in resource["rows"]:
        row.pop("UploadDate", None)


def _downgrade_to_schema_10(database):
    _downgrade_to_schema_11(database)
    for name in ("rejection_reasons", "work", "work_alias", "moderation_action"):
        database["tables"].pop(name, None)
        database["next_ids"].pop(name, None)
    resource = database["tables"]["resource"]
    resource["columns"] = json.loads(json.dumps(RESOURCE_COLUMNS_V10))
    resource["rows"] = [
        {
            **{column["name"]: row.get(column["name"]) for column in RESOURCE_COLUMNS_V10},
            "GroupID": row["ParentID"],
            "Reviewed": False,
            "Public": False,
            "Deleted": row["Status"] == "deleted",
        }
        for row in resource["rows"]
    ]


def _downgrade_to_schema_8(database):
    _downgrade_to_schema_10(database)
    for name in ("flag_reports", "flag_report_reasons"):
        database["tables"].pop(name, None)
        database["next_ids"].pop(name, None)
    resource = database["tables"]["resource"]
    resource["columns"] = [
        column for column in resource["columns"]
        if column["name"] not in {"ReviewerId", "ReviewedAt"}
    ]
    for column in resource["columns"]:
        if column["name"] == "Deleted":
            column["name"] = "Hidden"
    for row in resource["rows"]:
        row["Hidden"] = row.pop("Deleted", False)
        row.pop("ReviewerId", None)
        row.pop("ReviewedAt", None)

    collection = database["tables"]["collection"]
    collection["columns"] = [
        column for column in collection["columns"]
        if column["name"] != "CreationDate"
    ]
    for row in collection["rows"]:
        row.pop("CreationDate", None)


class DataManagerTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        self.tmp_path = Path(self.temporary_directory.name)

    def test_initializes_schema_owner_and_metadata_seeds(self):
        database_path = self.tmp_path / "db.json"

        manager = DataManager(database_path)

        self.assertEqual(manager.table("resource")["columns"][0]["name"], "id")
        owner = manager.rows("user")[0]
        self.assertEqual(owner["UserID"], 1)
        self.assertEqual(owner["Name"], "Local Admin")
        self.assertEqual(owner["Email"], "admin@kliros.invalid")
        self.assertTrue(owner["JoinedAt"])
        self.assertEqual(owner["UserType"], "admin")
        self.assertEqual(
            [(user["Name"], user["UserType"]) for user in manager.rows("user")],
            [("Local Admin", "admin"), ("Local Moderator", "moderator"), ("Local User", "regular")],
        )
        self.assertEqual(len(manager.metadata_definitions()), len(METADATA_SEED))
        tradition = next(row for row in manager.metadata_definitions() if row["Name"] == "Tradition")
        self.assertIn("Byzantine", tradition["Options"])
        self.assertTrue(manager.metadata_definitions()[0]["Core"])
        self.assertEqual(manager.metadata_definitions()[2]["Type"], "string")
        database = json.loads(database_path.read_text(encoding="utf-8"))
        self.assertEqual(database["schema_version"], 12)
        self.assertIn("FileHash", [column["name"] for column in manager.table("resource")["columns"]])
        self.assertIn("ReviewerId", [column["name"] for column in manager.table("resource")["columns"]])
        self.assertIn("CreationDate", [column["name"] for column in manager.table("collection")["columns"]])
        self.assertEqual(manager.rows("favorites"), [])

    def test_resource_rows_persist_with_stable_ids_and_valid_references(self):
        database_path = self.tmp_path / "db.json"
        manager = DataManager(database_path)
        resource = {
            "OriginalName": "service.pdf",
            "Source": "uploads/score.pdf",
            "UserID": 1,
            "VisualHash": "ff00",
            "FileHash": "a" * 64,
            "MetaData": {"Language": {"value": "Greek", "source": "ocr", "reviewed": False}},
        }

        inserted = manager.insert_resource(resource)
        reopened = DataManager(database_path)
        next_inserted = reopened.insert_resource({**resource, "OriginalName": "service-copy.pdf"})

        self.assertEqual(inserted["id"], 1)
        self.assertEqual(next_inserted["id"], 2)
        self.assertEqual([row["VisualHash"] for row in reopened.rows("resource")], ["ff00", "ff00"])
        self.assertEqual(reopened.find_resource_by_file_hash("A" * 64)["id"], 1)

    def test_rejects_resource_with_missing_owner(self):
        manager = DataManager(self.tmp_path / "db.json")

        with self.assertRaisesRegex(ValueError, "UserID"):
            manager.insert_resource({"OriginalName": "score.png", "UserID": 999})

    def test_soft_deletes_resource_and_preserves_parent_relationships(self):
        manager = DataManager(self.tmp_path / "db.json")
        first = manager.insert_resource({"OriginalName": "score.png", "UserID": 1})
        second = manager.insert_resource({"OriginalName": "part.png", "UserID": 1, "ParentID": first["id"]})

        deleted = manager.delete_resource(first["id"], 1)

        self.assertEqual(deleted["OriginalName"], "score.png")
        self.assertEqual(deleted["Status"], "deleted")
        self.assertEqual([row["id"] for row in manager.rows("resource")], [first["id"], second["id"]])
        self.assertEqual([row["id"] for row in manager.owner_uploads(1)], [second["id"]])
        self.assertEqual(manager.rows("resource")[1]["ParentID"], first["id"])
        self.assertIsNone(manager.delete_resource(first["id"], 1))

    def test_regular_users_can_delete_only_their_own_resources(self):
        manager = DataManager(self.tmp_path / "db.json")
        own = manager.insert_resource({"OriginalName": "own.pdf", "UserID": 3})
        someone_elses = manager.insert_resource({"OriginalName": "other.pdf", "UserID": 1})

        with self.assertRaisesRegex(PermissionError, "only delete resources they uploaded"):
            manager.delete_resource(someone_elses["id"], 3)

        self.assertEqual(manager.delete_resource(own["id"], 3)["Status"], "deleted")
        self.assertEqual(someone_elses["Status"], "unmoderated")

    def test_moderators_and_admins_can_delete_any_resource(self):
        manager = DataManager(self.tmp_path / "db.json")
        resource = manager.insert_resource({"OriginalName": "score.pdf", "UserID": 3})

        self.assertEqual(manager.delete_resource(resource["id"], 2)["Status"], "deleted")
        other = manager.insert_resource({"OriginalName": "other.pdf", "UserID": 3})
        self.assertEqual(manager.delete_resource(other["id"], 1)["Status"], "deleted")

    def test_migrates_joined_at_for_existing_users_without_losing_resources(self):
        database_path = self.tmp_path / "db.json"
        manager = DataManager(database_path)
        manager.insert_resource({"OriginalName": "existing.pdf", "UserID": 1})
        database = json.loads(database_path.read_text(encoding="utf-8"))
        database["schema_version"] = 5
        _downgrade_to_schema_8(database)
        user_table = database["tables"]["user"]
        user_table["rows"] = [user_table["rows"][0]]
        user_table["columns"] = [
            column for column in database["tables"]["user"]["columns"]
            if column["name"] not in {"JoinedAt", "UserType"}
        ]
        user_table["rows"][0].pop("JoinedAt")
        user_table["rows"][0].pop("UserType")
        database_path.write_text(json.dumps(database), encoding="utf-8")

        migrated = DataManager(database_path)

        self.assertEqual(migrated.rows("resource")[0]["OriginalName"], "existing.pdf")
        self.assertTrue(migrated.rows("user")[0]["JoinedAt"])
        self.assertEqual(migrated.rows("user")[0]["UserType"], "admin")
        self.assertEqual(json.loads(database_path.read_text(encoding="utf-8"))["schema_version"], 12)

    def test_migrates_user_types_and_updates_only_regular_or_moderator_users(self):
        database_path = self.tmp_path / "db.json"
        manager = DataManager(database_path)
        resource = manager.insert_resource({"OriginalName": "existing.pdf", "UserID": 1})
        database = json.loads(database_path.read_text(encoding="utf-8"))
        database["schema_version"] = 7
        _downgrade_to_schema_8(database)
        user_table = database["tables"]["user"]
        user_table["columns"] = [column for column in user_table["columns"] if column["name"] != "UserType"]
        for user in user_table["rows"]:
            user.pop("UserType")
        user_table["rows"] = [user_table["rows"][0], {
            "UserID": 2,
            "Name": "Regular user",
            "Email": "regular@example.test",
            "JoinedAt": "2026-01-01 00:00:00",
        }]
        database_path.write_text(json.dumps(database), encoding="utf-8")

        migrated = DataManager(database_path)

        self.assertEqual([user["UserType"] for user in migrated.rows("user")], ["admin", "regular"])
        self.assertEqual(migrated.rows("resource")[0]["id"], resource["id"])
        self.assertEqual(migrated.update_user_type(2, "moderator")["UserType"], "moderator")
        self.assertEqual(migrated.update_user_type(2, "regular")["UserType"], "regular")
        self.assertIsNone(migrated.update_user_type(999, "regular"))
        with self.assertRaisesRegex(ValueError, "regular or moderator"):
            migrated.update_user_type(2, "admin")
        with self.assertRaisesRegex(ValueError, "Admin users"):
            migrated.update_user_type(1, "regular")

    def test_migrates_hidden_resources_and_existing_collections_to_deleted_schema(self):
        database_path = self.tmp_path / "db.json"
        manager = DataManager(database_path)
        resource = manager.insert_resource({"OriginalName": "old.pdf", "UserID": 1})
        manager.delete_resource(resource["id"], 1)
        collection = manager.create_collection(1, "Existing")
        database = json.loads(database_path.read_text(encoding="utf-8"))
        _downgrade_to_schema_8(database)
        database["schema_version"] = 8
        database_path.write_text(json.dumps(database), encoding="utf-8")

        migrated = DataManager(database_path)

        resource_row = migrated.rows("resource")[0]
        self.assertEqual(resource_row["Status"], "deleted")
        self.assertNotIn("Hidden", resource_row)
        self.assertNotIn("Deleted", resource_row)
        self.assertIsNone(resource_row["ReviewerId"])
        self.assertIsNone(resource_row["ReviewedAt"])
        self.assertTrue(migrated.rows("collection")[0]["CreationDate"])
        self.assertEqual(migrated.rows("collection")[0]["id"], collection["id"])
        saved = json.loads(database_path.read_text(encoding="utf-8"))
        self.assertEqual(saved["schema_version"], 12)

    def test_flag_schema_migration_preserves_resources_and_seeds_reasons_once(self):
        path = self.tmp_path / "db.json"
        manager = DataManager(path)
        resource = manager.insert_resource({"OriginalName": "score.pdf", "UserID": 1, "Status": "approved"})
        database = json.loads(path.read_text(encoding="utf-8"))
        _downgrade_to_schema_10(database)
        database["schema_version"] = 9
        for name in ("flag_reports", "flag_report_reasons"):
            database["tables"].pop(name, None)
            database["next_ids"].pop(name, None)
        path.write_text(json.dumps(database), encoding="utf-8")

        migrated = DataManager(path)
        self.assertEqual(migrated.rows("resource"), [resource])
        self.assertEqual(
            [reason["Code"] for reason in migrated.flag_report_reasons()],
            ["copyright", "inappropriate", "not_church_music", "metadata_mismatch", "duplicate", "other"],
        )
        first = migrated.create_flag_report(resource["id"], None, "copyright", " Rights concern ")
        reopened = DataManager(path)
        second = reopened.create_flag_report(resource["id"], 3, "other", "")
        self.assertEqual((first["id"], second["id"]), (1, 2))
        self.assertEqual(first["Notes"], "Rights concern")
        self.assertEqual(len(reopened.flag_report_reasons()), 6)
        self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["schema_version"], 12)

    def test_flag_queue_is_oldest_first_and_resolution_preserves_the_resource(self):
        path = self.tmp_path / "db.json"
        manager = DataManager(path)
        resource = manager.insert_resource({"OriginalName": "score.pdf", "UserID": 3, "Status": "approved"})
        reports = [manager.create_flag_report(resource["id"], None, "other", "") for _ in range(3)]
        database = json.loads(path.read_text(encoding="utf-8"))
        for report, created in zip(database["tables"]["flag_reports"]["rows"], [
            "2026-01-02 00:00:00", "2026-01-01 00:00:00", "2026-01-01 00:00:00",
        ]):
            report["CreationDate"] = created
        path.write_text(json.dumps(database), encoding="utf-8")

        queue = manager.pending_flag_reports()
        self.assertEqual([report["id"] for report in queue], [2, 3, 1])
        self.assertEqual(queue[0]["resource"], resource)
        self.assertEqual(queue[0]["reason"]["Code"], "other")
        resolved = manager.resolve_flag_report(reports[1]["id"], 1, True, " Confirmed ")
        self.assertTrue(resolved["IsSustained"])
        self.assertEqual(resolved["ResolutionUserID"], 1)
        self.assertEqual(resolved["ResolutionNotes"], "Confirmed")
        self.assertTrue(resolved["ResolutionDate"])
        self.assertEqual([report["id"] for report in manager.pending_flag_reports()], [3, 1])
        self.assertEqual(DataManager(path).rows("resource"), [resource])
        with self.assertRaisesRegex(ValueError, "already resolved"):
            manager.resolve_flag_report(reports[1]["id"], 1, False, "Overwrite")

    def test_flag_draft_notes_survive_resolution_and_resolved_history_is_newest_first(self):
        path = self.tmp_path / "db.json"
        manager = DataManager(path)
        resource = manager.insert_resource({"OriginalName": "score.pdf", "UserID": 3, "Status": "approved"})
        first = manager.create_flag_report(resource["id"], 3, "other", "")
        second = manager.create_flag_report(resource["id"], None, "other", "")
        for user_id in (2, 3, None):
            with self.assertRaises(PermissionError):
                manager.save_flag_report_notes(first["id"], user_id, "x")
        with self.assertRaises(ValueError):
            manager.save_flag_report_notes(first["id"], 1, None)
        self.assertIsNone(manager.save_flag_report_notes(999, 1, ""))
        saved = manager.save_flag_report_notes(first["id"], 1, " Draft ")
        self.assertEqual(saved["ResolutionNotes"], "Draft")
        self.assertIsNone(saved["ResolutionDate"])
        self.assertIsNone(saved["ResolutionUserID"])
        self.assertEqual(manager.flag_reports("pending")[0]["reporter"], {"UserID": 3, "Name": "Local User"})

        self.assertEqual(manager.resolve_flag_report(first["id"], 1, True)["ResolutionNotes"], "Draft")
        manager.resolve_flag_report(second["id"], 1, False, "")
        database = json.loads(path.read_text(encoding="utf-8"))
        database["tables"]["flag_reports"]["rows"][0]["ResolutionDate"] = "2026-01-02 00:00:00"
        database["tables"]["flag_reports"]["rows"][1]["ResolutionDate"] = "2026-01-01 00:00:00"
        path.write_text(json.dumps(database), encoding="utf-8")
        resolved = manager.flag_reports("resolved")
        self.assertEqual([report["id"] for report in resolved], [first["id"], second["id"]])
        self.assertEqual(resolved[0]["resolver"], {"UserID": 1, "Name": "Local Admin"})
        self.assertIsNone(resolved[1]["reporter"])
        with self.assertRaisesRegex(ValueError, "already resolved"):
            manager.save_flag_report_notes(first["id"], 1, "late")
        with self.assertRaises(ValueError):
            manager.flag_reports("all")

    def test_flag_migration_does_not_rewrite_an_invalid_database(self):
        path = self.tmp_path / "db.json"
        DataManager(path)
        database = json.loads(path.read_text(encoding="utf-8"))
        database["schema_version"] = 9
        for name in ("flag_reports", "flag_report_reasons"):
            database["tables"].pop(name)
            database["next_ids"].pop(name)
        database["tables"]["resource"]["columns"][0]["name"] = "invalid"
        original = json.dumps(database)
        path.write_text(original, encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "schema for table 'resource'"):
            DataManager(path)
        self.assertEqual(path.read_text(encoding="utf-8"), original)

    def test_flag_validation_and_admin_resolution_do_not_write_invalid_reports(self):
        manager = DataManager(self.tmp_path / "db.json")
        resource = manager.insert_resource({"OriginalName": "score.pdf", "UserID": 1, "Status": "approved"})
        for user_id, reason, notes in [
            (999, "other", ""), (None, "unknown", ""), (None, "other", None),
            (None, "other", "x" * 2001),
        ]:
            with self.subTest(user_id=user_id, reason=reason, notes_type=type(notes).__name__):
                with self.assertRaises(ValueError):
                    manager.create_flag_report(resource["id"], user_id, reason, notes)
        self.assertEqual(manager.rows("flag_reports"), [])
        report = manager.create_flag_report(resource["id"], None, "other", "")
        self.assertEqual(report["id"], 1)
        for user_id in (2, 3, 999):
            with self.assertRaises(PermissionError):
                manager.resolve_flag_report(report["id"], user_id, True, "")
        for sustained in (1, "true", None):
            with self.assertRaises(ValueError):
                manager.resolve_flag_report(report["id"], 1, sustained, "")
        self.assertIsNone(manager.rows("flag_reports")[0]["ResolutionDate"])
        manager.delete_resource(resource["id"], 1)
        self.assertIsNone(manager.create_flag_report(resource["id"], None, "other", ""))
        self.assertEqual(len(manager.pending_flag_reports()), 1)

    def test_favorites_toggle_and_collection_members_are_private_and_unordered(self):
        manager = DataManager(self.tmp_path / "db.json")
        resource = manager.insert_resource({"OriginalName": "score.pdf", "UserID": 1})

        self.assertTrue(manager.toggle_favorite(1, resource["id"]))
        self.assertTrue(manager.is_favorite(1, resource["id"]))
        favorite = manager.rows("favorites")[0]
        self.assertTrue(favorite["FavoritedAt"])
        self.assertFalse(manager.toggle_favorite(1, resource["id"]))
        self.assertFalse(manager.rows("favorites"))

        collection = manager.create_collection(1, "Vespers")
        self.assertFalse(collection["Public"])
        self.assertTrue(collection["CreationDate"])
        self.assertTrue(manager.add_resource_to_collection(1, collection["id"], resource["id"]))
        self.assertFalse(manager.add_resource_to_collection(1, collection["id"], resource["id"]))
        member = manager.rows("collection_member")[0]
        self.assertIsNone(member["Order"])
        self.assertIsNone(member["Annotation"])
        self.assertEqual(manager.collections_for_user(1)[0]["Name"], "Vespers")

    def test_collection_rename_delete_and_item_removal(self):
        database_path = self.tmp_path / "db.json"
        manager = DataManager(database_path)
        resource = manager.insert_resource({"OriginalName": "score.pdf", "UserID": 1})
        collection = manager.create_collection(1, "Vespers")
        manager.add_resource_to_collection(1, collection["id"], resource["id"])
        database = json.loads(database_path.read_text(encoding="utf-8"))
        database["tables"]["collection"]["rows"][0]["Public"] = True
        database_path.write_text(json.dumps(database), encoding="utf-8")

        self.assertTrue(manager.collections_for_user(1)[0]["Public"])
        renamed = manager.rename_collection(1, collection["id"], "Liturgy")
        self.assertEqual(renamed["Name"], "Liturgy")
        self.assertIsNone(manager.rename_collection(2, collection["id"], "Other"))
        self.assertTrue(manager.remove_collection_item(1, collection["id"], resource["id"]))
        self.assertFalse(manager.remove_collection_item(1, collection["id"], resource["id"]))
        manager.add_resource_to_collection(1, collection["id"], resource["id"])
        self.assertTrue(manager.delete_collection(1, collection["id"]))
        self.assertFalse(manager.delete_collection(1, collection["id"]))
        self.assertFalse(manager.rows("collection"))
        self.assertFalse(manager.rows("collection_member"))
        self.assertEqual(len(manager.rows("resource")), 1)

    def test_status_migration_maps_booleans_and_parent_and_adds_moderation_tables(self):
        path = self.tmp_path / "db.json"
        manager = DataManager(path)
        parent = manager.insert_resource({"OriginalName": "parent.pdf", "UserID": 3})
        manager.insert_resource({"OriginalName": "part.pdf", "UserID": 3, "ParentID": parent["id"]})
        manager.delete_resource(parent["id"], 3)
        database = json.loads(path.read_text(encoding="utf-8"))
        _downgrade_to_schema_10(database)
        database["schema_version"] = 10
        path.write_text(json.dumps(database), encoding="utf-8")

        migrated = DataManager(path)

        rows = migrated.rows("resource")
        self.assertEqual([row["Status"] for row in rows], ["deleted", "approved"])
        self.assertEqual(rows[1]["ParentID"], parent["id"])
        for name in ("GroupID", "Public", "Reviewed", "Deleted"):
            self.assertNotIn(name, rows[1])
        self.assertEqual(rows[1]["ModerationFlags"], [])
        self.assertEqual(len(migrated.rejection_reasons()), 6)
        self.assertEqual(migrated.rows("work"), [])
        saved = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(saved["schema_version"], 12)
        self.assertEqual(saved["next_ids"]["moderation_action"], 1)

    def test_insert_resource_defaults_upload_date_to_now(self):
        manager = DataManager(self.tmp_path / "db.json")
        before = datetime.now().replace(microsecond=0)

        resource = manager.insert_resource({"OriginalName": "new.pdf", "UserID": 3})
        explicit = manager.insert_resource({
            "OriginalName": "old.pdf", "UserID": 3, "UploadDate": "2020-01-02 03:04:05",
        })

        uploaded = datetime.strptime(resource["UploadDate"], "%Y-%m-%d %H:%M:%S")
        self.assertTrue(before <= uploaded <= datetime.now())
        self.assertEqual(manager.rows("resource")[0]["UploadDate"], resource["UploadDate"])
        self.assertEqual(explicit["UploadDate"], "2020-01-02 03:04:05")
        with self.assertRaises(ValueError):
            manager.insert_resource({"OriginalName": "bad.pdf", "UserID": 3, "UploadDate": "yesterday"})

    def test_upload_date_migration_uses_file_time_or_migration_time(self):
        path = self.tmp_path / "db.json"
        source = self.tmp_path / "score.pdf"
        source.write_bytes(b"%PDF")
        os.utime(source, (1577934245, 1577934245))
        manager = DataManager(path)
        manager.insert_resource({"OriginalName": "score.pdf", "UserID": 3, "Source": str(source)})
        manager.insert_resource({"OriginalName": "missing.pdf", "UserID": 3, "Source": str(self.tmp_path / "gone.pdf")})
        database = json.loads(path.read_text(encoding="utf-8"))
        _downgrade_to_schema_11(database)
        database["schema_version"] = 11
        path.write_text(json.dumps(database), encoding="utf-8")
        before = datetime.now().replace(microsecond=0)

        rows = DataManager(path).rows("resource")

        self.assertEqual(rows[0]["UploadDate"], datetime.fromtimestamp(1577934245).isoformat(sep=" "))
        self.assertTrue(before <= datetime.strptime(rows[1]["UploadDate"], "%Y-%m-%d %H:%M:%S") <= datetime.now())
        self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["schema_version"], 12)

    def test_upload_date_orders_search_and_moderation_queue(self):
        manager = DataManager(self.tmp_path / "db.json")
        newer = manager.insert_resource({
            "OriginalName": "newer.pdf", "UserID": 3, "Status": "approved", "UploadDate": "2024-05-01 00:00:00",
        })
        older = manager.insert_resource({
            "OriginalName": "older.pdf", "UserID": 3, "Status": "approved", "UploadDate": "2021-05-01 00:00:00",
        })
        queued_newer = manager.insert_resource({
            "OriginalName": "q-new.pdf", "UserID": 3, "UploadDate": "2024-05-01 00:00:00",
        })
        queued_older = manager.insert_resource({
            "OriginalName": "q-old.pdf", "UserID": 3, "UploadDate": "2021-05-01 00:00:00",
        })

        results = manager.search_resources(sort="uploaded")["results"]

        self.assertEqual([row["resource"]["id"] for row in results], [newer["id"], older["id"]])
        self.assertEqual(
            [item["resource"]["id"] for item in manager.moderation_queue()],
            [queued_older["id"], queued_newer["id"]],
        )

    def test_visibility_rules_by_status_and_role(self):
        manager = DataManager(self.tmp_path / "db.json")
        statuses = ["unmoderated", "approved", "rejected", "replaced", "deleted"]
        ids = {
            status: manager.insert_resource({"OriginalName": f"{status}.pdf", "UserID": 3, "Status": status})["id"]
            for status in statuses
        }

        def visible(user_id):
            return {row["Status"] for row in manager.resources_visible_to(user_id)}

        self.assertEqual(visible(None), {"approved"})
        self.assertEqual(visible(3), {"approved", "unmoderated"})
        self.assertEqual(visible(2), {"approved", "unmoderated", "rejected", "deleted"})
        self.assertEqual([row["Status"] for row in manager.public_resources()], ["approved"])
        self.assertEqual(
            [row["Status"] for row in manager.owner_uploads(3)],
            ["unmoderated", "approved", "rejected", "replaced"],
        )
        self.assertIsNotNone(manager.thumbnail_resource(ids["rejected"], 3))
        self.assertIsNotNone(manager.thumbnail_resource(ids["replaced"], 2))
        self.assertIsNone(manager.thumbnail_resource(ids["unmoderated"], None))
        self.assertIsNone(manager.create_flag_report(ids["unmoderated"], None, "other", ""))
        with self.assertRaises(ValueError):
            manager.toggle_favorite(1, ids["replaced"])

    def test_get_user_by_email_ignores_case_and_whitespace(self):
        manager = DataManager(self.tmp_path / "db.json")

        self.assertEqual(manager.get_user_by_email("  MOD@Kliros.Invalid ")["UserID"], 2)
        self.assertIsNone(manager.get_user_by_email("missing@kliros.invalid"))
        self.assertIsNone(manager.get_user_by_email(""))

    def test_approve_and_reject_set_review_fields_and_log_actions(self):
        manager = DataManager(self.tmp_path / "db.json")
        first = manager.insert_resource({"OriginalName": "a.pdf", "UserID": 3})
        second = manager.insert_resource({"OriginalName": "b.pdf", "UserID": 3})

        with self.assertRaises(PermissionError):
            manager.approve_resource(first["id"], 3)
        approved = manager.approve_resource(first["id"], 2, "Fixed title", {"Tone": "Tone 1"})
        self.assertEqual((approved["Status"], approved["ReviewerId"]), ("approved", 2))
        self.assertTrue(approved["ReviewedAt"])
        self.assertEqual(approved["DisplayName"], "Fixed title")
        self.assertEqual(approved["MetaData"]["Tone"]["value"], "Tone 1")
        with self.assertRaises(ModerationConflictError):
            manager.approve_resource(first["id"], 2)
        with self.assertRaisesRegex(ValueError, "rejection reason"):
            manager.reject_resource(second["id"], 2, "unknown")
        rejected = manager.reject_resource(second["id"], 1, "poor_quality", " Blurry ")
        self.assertEqual(
            (rejected["Status"], rejected["RejectionReasonCode"], rejected["RejectionNotes"]),
            ("rejected", "poor_quality", "Blurry"),
        )
        with self.assertRaises(ModerationConflictError):
            manager.reject_resource(second["id"], 1, "other")
        self.assertEqual(manager.reject_resource(first["id"], 1, "copyright")["Status"], "rejected")
        self.assertEqual(
            [(row["Action"], row["ResourceID"], row["Reason"]) for row in manager.moderation_actions()],
            [("approve", 1, None), ("reject", 2, "poor_quality"), ("reject", 1, "copyright")],
        )
        self.assertIsNone(manager.approve_resource(999, 2))

    def test_replace_moves_favorites_collections_downloads_metadata_and_work(self):
        manager = DataManager(self.tmp_path / "db.json")
        work = manager.create_work(2, "Cherubic Hymn")
        old = manager.insert_resource({
            "OriginalName": "old.pdf", "UserID": 3, "Status": "approved", "DownloadCount": 4, "WorkID": work["id"],
            "MetaData": {"Tone": {"value": "Tone 8"}, "Composer": {"value": "Old"}, "OCR": {"text": "x"}},
        })
        new = manager.insert_resource({
            "OriginalName": "new.pdf", "UserID": 1, "DownloadCount": 1,
            "MetaData": {"Composer": {"value": "New"}},
        })
        manager.toggle_favorite(1, new["id"])
        manager.toggle_favorite(1, old["id"])
        manager.toggle_favorite(2, old["id"])
        collection = manager.create_collection(1, "Liturgy")
        manager.add_resource_to_collection(1, collection["id"], old["id"])
        manager.add_resource_to_collection(1, collection["id"], new["id"])
        other_collection = manager.create_collection(2, "Other")
        manager.add_resource_to_collection(2, other_collection["id"], old["id"])

        with self.assertRaisesRegex(ValueError, "itself"):
            manager.replace_resource(old["id"], old["id"], 2)
        replacement = manager.replace_resource(old["id"], new["id"], 2)

        self.assertEqual(replacement["Status"], "approved")
        self.assertEqual(replacement["DownloadCount"], 5)
        self.assertEqual(replacement["WorkID"], work["id"])
        self.assertEqual(replacement["MetaData"]["Composer"]["value"], "New")
        self.assertEqual(replacement["MetaData"]["Tone"]["value"], "Tone 8")
        self.assertNotIn("OCR", replacement["MetaData"])
        replaced = next(row for row in manager.rows("resource") if row["id"] == old["id"])
        self.assertEqual((replaced["Status"], replaced["ReplacedBy"]), ("replaced", new["id"]))
        self.assertEqual(
            sorted((row["UserID"], row["ResourceID"]) for row in manager.rows("favorites")),
            [(1, new["id"]), (2, new["id"])],
        )
        members = manager.rows("collection_member")
        self.assertEqual(
            sorted((row["CollectionID"], row["ResourceID"]) for row in members),
            [(collection["id"], new["id"]), (other_collection["id"], new["id"])],
        )
        self.assertEqual(manager.replacement_target(old["id"]), new["id"])
        self.assertIsNone(manager.replacement_target(new["id"]))
        action = manager.moderation_actions()[-1]
        self.assertEqual(action["Action"], "replace")
        self.assertEqual(action["Details"]["old"]["Status"], "approved")
        with self.assertRaises(ModerationConflictError):
            manager.replace_resource(new["id"], old["id"], 2)

    def test_queue_filters_flags_and_title_match_refreshes_on_metadata_edit(self):
        manager = DataManager(self.tmp_path / "db.json")
        approved = manager.insert_resource({
            "OriginalName": "a.pdf", "DisplayName": "O Gladsome Light", "UserID": 1, "Status": "approved",
        })
        work = manager.create_work(2, "Phos Hilaron", aliases=[{"name": "O Gladsome Light!", "language": "English"}])
        flag = manager.title_match_flag("o gladsome   light")
        self.assertEqual(flag, {"code": "title_match", "resource_ids": [approved["id"]], "work_ids": [work["id"]]})
        flagged = manager.insert_resource({
            "OriginalName": "b.pdf", "DisplayName": "O Gladsome Light", "UserID": 3,
            "ModerationFlags": [{"code": "no_text"}, flag],
        })
        clean = manager.insert_resource({"OriginalName": "c.pdf", "UserID": 3})

        queue = manager.moderation_queue()
        self.assertEqual([item["resource"]["id"] for item in queue], [flagged["id"], clean["id"]])
        self.assertEqual([row["id"] for row in queue[0]["related_resources"]], [approved["id"]])
        self.assertEqual(queue[0]["related_works"][0]["aliases"][0]["Language"], "English")
        self.assertEqual(queue[0]["uploader"], {"UserID": 3, "Name": "Local User"})
        self.assertEqual([item["resource"]["id"] for item in manager.moderation_queue("none")], [clean["id"]])
        self.assertEqual([item["resource"]["id"] for item in manager.moderation_queue("no_text")], [flagged["id"]])

        updated = manager.update_resource_metadata(flagged["id"], "Something else", {})
        self.assertEqual(updated["ModerationFlags"], [{"code": "no_text"}])

    def test_work_crud_aliases_link_and_merge(self):
        manager = DataManager(self.tmp_path / "db.json")
        with self.assertRaises(PermissionError):
            manager.create_work(3, "Trisagion")
        with self.assertRaisesRegex(ValueError, "Name"):
            manager.create_work(2, " ")
        source = manager.create_work(
            2, "Trisagion", "Holy God", {"Tone": "Tone 2"}, [{"name": "Holy God"}, {"name": "holy god!"}],
        )
        self.assertEqual([alias["Name"] for alias in source["aliases"]], ["Holy God"])
        self.assertEqual(source["MetaData"]["Tone"]["value"], "Tone 2")
        target = manager.update_work(manager.create_work(1, "Agios o Theos")["id"], 2, description="Greek")
        self.assertEqual(target["Description"], "Greek")
        alias = manager.add_work_alias(target["id"], 2, "Svyatyj Bozhe", "Church Slavonic")
        with self.assertRaises(ModerationConflictError):
            manager.add_work_alias(target["id"], 2, "svyatyj bozhe")
        self.assertTrue(manager.remove_work_alias(target["id"], alias["id"], 2))
        self.assertFalse(manager.remove_work_alias(target["id"], alias["id"], 2))
        resource = manager.insert_resource({"OriginalName": "a.pdf", "UserID": 3, "Status": "approved"})
        self.assertEqual(manager.link_resource_work(resource["id"], source["id"], 2)["WorkID"], source["id"])
        with self.assertRaisesRegex(ValueError, "work_id"):
            manager.link_resource_work(resource["id"], 999, 2)
        self.assertEqual([work["Name"] for work in manager.list_works("holy")], ["Trisagion"])

        merged = manager.merge_works(source["id"], target["id"], 2)

        self.assertEqual(sorted(alias["Name"] for alias in merged["aliases"]), ["Holy God", "Trisagion"])
        self.assertIsNone(manager.get_work(source["id"]))
        self.assertEqual(manager.rows("resource")[0]["WorkID"], target["id"])
        self.assertEqual(manager.moderation_actions()[-1]["Action"], "merge_work")
        with self.assertRaisesRegex(ValueError, "itself"):
            manager.merge_works(target["id"], target["id"], 2)


if __name__ == "__main__":
    unittest.main()
