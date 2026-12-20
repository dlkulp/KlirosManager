"""Schema-shaped, single-process JSON persistence for the local PoC."""

from __future__ import annotations

import copy
import json
import os
import re
import tempfile
import threading
from datetime import datetime
from pathlib import Path
from typing import Any


TABLE_COLUMNS: dict[str, list[dict[str, Any]]] = {
    "user": [
        {"name": "UserID", "type": "int", "nullable": False, "primary_key": True},
        {"name": "Name", "type": "varchar(255)", "nullable": False},
        {"name": "Email", "type": "varchar(255)", "nullable": False},
        {"name": "JoinedAt", "type": "datetime", "nullable": False, "default": "CURRENT_TIMESTAMP"},
        {"name": "UserType", "type": "enum('regular','moderator','admin')", "nullable": False, "default": "regular"},
    ],
    "federated_credential": [
        {"name": "RowID", "type": "int", "nullable": False, "primary_key": True},
        {"name": "UserID", "type": "int", "nullable": False, "references": ["user", "UserID"]},
        {"name": "Provider", "type": "varchar(255)", "nullable": False},
        {"name": "ProfileID", "type": "varchar(255)", "nullable": False},
    ],
    "favorites": [
        {"name": "UserID", "type": "int", "nullable": False, "references": ["user", "UserID"], "primary_key": True},
        {"name": "ResourceID", "type": "int", "nullable": False, "references": ["resource", "id"], "primary_key": True},
        {"name": "FavoritedAt", "type": "datetime", "nullable": False, "default": "CURRENT_TIMESTAMP"},
    ],
    "resource": [
        {"name": "id", "type": "int", "nullable": False, "primary_key": True},
        {"name": "DisplayName", "type": "varchar(255)", "nullable": True, "default": None},
        {"name": "OriginalName", "type": "varchar(255)", "nullable": False},
        {"name": "MetaData", "type": "json", "nullable": True, "default": None},
        {"name": "ParentID", "type": "int", "nullable": True, "default": None, "references": ["resource", "id"]},
        {"name": "Source", "type": "varchar(255)", "nullable": True, "default": None},
        {"name": "UserID", "type": "int", "nullable": False, "references": ["user", "UserID"]},
        {"name": "UploadDate", "type": "datetime", "nullable": False, "default": "CURRENT_TIMESTAMP"},
        {
            "name": "Status",
            "type": "enum('unmoderated','approved','rejected','replaced','deleted')",
            "nullable": False,
            "default": "unmoderated",
        },
        {"name": "ReviewerId", "type": "int", "nullable": True, "default": None, "references": ["user", "UserID"]},
        {"name": "ReviewedAt", "type": "datetime", "nullable": True, "default": None},
        {"name": "ReplacedBy", "type": "int", "nullable": True, "default": None, "references": ["resource", "id"]},
        {"name": "WorkID", "type": "int", "nullable": True, "default": None, "references": ["work", "id"]},
        {"name": "ModerationFlags", "type": "json", "nullable": False, "default": []},
        {
            "name": "RejectionReasonCode",
            "type": "varchar(64)",
            "nullable": True,
            "default": None,
            "references": ["rejection_reasons", "Code"],
        },
        {"name": "RejectionNotes", "type": "varchar(2000)", "nullable": True, "default": None},
        {"name": "VisualHash", "type": "varchar(255)", "nullable": True, "default": None},
        {"name": "FileHash", "type": "varchar(64)", "nullable": True, "default": None},
        {"name": "DownloadCount", "type": "int", "nullable": True, "default": 0},
    ],
    "metadata": [
        {"name": "id", "type": "int", "nullable": False, "primary_key": True},
        {"name": "Name", "type": "varchar(255)", "nullable": False},
        {"name": "Type", "type": "varchar(255)", "nullable": False},
        {"name": "Options", "type": "json", "nullable": True, "default": None},
        {"name": "Core", "type": "boolean", "nullable": True, "default": False},
        {"name": "Extracted", "type": "boolean", "nullable": True, "default": False},
        {"name": "Searchable", "type": "boolean", "nullable": True, "default": False},
    ],
    "collection": [
        {"name": "id", "type": "int", "nullable": False, "primary_key": True},
        {"name": "Name", "type": "varchar(255)", "nullable": False},
        {"name": "Public", "type": "boolean", "nullable": True, "default": False},
        {"name": "UserId", "type": "int", "nullable": True, "default": None, "references": ["user", "UserID"]},
        {"name": "CreationDate", "type": "datetime", "nullable": True, "default": "CURRENT_TIMESTAMP"},
    ],
    "collection_member": [
        {"name": "id", "type": "int", "nullable": False, "primary_key": True},
        {"name": "CollectionID", "type": "int", "nullable": False, "references": ["collection", "id"]},
        {"name": "ResourceID", "type": "int", "nullable": False, "references": ["resource", "id"]},
        {"name": "Order", "type": "int", "nullable": True, "default": None},
        {"name": "Annotation", "type": "varchar(255)", "nullable": True, "default": None},
    ],
    "flag_report_reasons": [
        {"name": "Code", "type": "varchar(64)", "nullable": False, "primary_key": True},
        {"name": "DisplayMessage", "type": "varchar(255)", "nullable": False},
    ],
    "flag_reports": [
        {"name": "id", "type": "int", "nullable": False, "primary_key": True},
        {"name": "ResourceID", "type": "int", "nullable": False, "references": ["resource", "id"]},
        {"name": "UserID", "type": "int", "nullable": True, "default": None, "references": ["user", "UserID"]},
        {"name": "ReasonCode", "type": "varchar(64)", "nullable": False, "references": ["flag_report_reasons", "Code"]},
        {"name": "Notes", "type": "varchar(2000)", "nullable": False, "default": ""},
        {"name": "CreationDate", "type": "datetime", "nullable": False, "default": "CURRENT_TIMESTAMP"},
        {"name": "ResolutionDate", "type": "datetime", "nullable": True, "default": None},
        {"name": "IsSustained", "type": "boolean", "nullable": False, "default": False},
        {"name": "ResolutionUserID", "type": "int", "nullable": True, "default": None, "references": ["user", "UserID"]},
        {"name": "ResolutionNotes", "type": "varchar(2000)", "nullable": False, "default": ""},
    ],
    "rejection_reasons": [
        {"name": "Code", "type": "varchar(64)", "nullable": False, "primary_key": True},
        {"name": "DisplayMessage", "type": "varchar(255)", "nullable": False},
    ],
    "work": [
        {"name": "id", "type": "int", "nullable": False, "primary_key": True},
        {"name": "Name", "type": "varchar(255)", "nullable": False},
        {"name": "Description", "type": "varchar(2000)", "nullable": False, "default": ""},
        {"name": "MetaData", "type": "json", "nullable": True, "default": None},
        {"name": "CreatedAt", "type": "datetime", "nullable": False, "default": "CURRENT_TIMESTAMP"},
    ],
    "work_alias": [
        {"name": "id", "type": "int", "nullable": False, "primary_key": True},
        {"name": "WorkID", "type": "int", "nullable": False, "references": ["work", "id"]},
        {"name": "Name", "type": "varchar(255)", "nullable": False},
        {"name": "NormalizedName", "type": "varchar(255)", "nullable": False},
        {"name": "Language", "type": "varchar(64)", "nullable": True, "default": None},
    ],
    "moderation_action": [
        {"name": "id", "type": "int", "nullable": False, "primary_key": True},
        {"name": "ResourceID", "type": "int", "nullable": True, "default": None, "references": ["resource", "id"]},
        {"name": "ModeratorID", "type": "int", "nullable": False, "references": ["user", "UserID"]},
        {"name": "Action", "type": "varchar(64)", "nullable": False},
        {"name": "Reason", "type": "varchar(64)", "nullable": True, "default": None},
        {"name": "Details", "type": "json", "nullable": True, "default": None},
        {"name": "CreatedAt", "type": "datetime", "nullable": False, "default": "CURRENT_TIMESTAMP"},
    ],
}

# Resource layout used by schema versions 9 and 10; older migrations derive their layouts from it.
RESOURCE_COLUMNS_V10: list[dict[str, Any]] = [
    {"name": "id", "type": "int", "nullable": False, "primary_key": True},
    {"name": "DisplayName", "type": "varchar(255)", "nullable": True, "default": None},
    {"name": "OriginalName", "type": "varchar(255)", "nullable": False},
    {"name": "MetaData", "type": "json", "nullable": True, "default": None},
    {"name": "GroupID", "type": "int", "nullable": True, "default": None, "references": ["resource", "id"]},
    {"name": "Source", "type": "varchar(255)", "nullable": True, "default": None},
    {"name": "UserID", "type": "int", "nullable": False, "references": ["user", "UserID"]},
    {"name": "Reviewed", "type": "boolean", "nullable": True, "default": False},
    {"name": "ReviewerId", "type": "int", "nullable": True, "default": None, "references": ["user", "UserID"]},
    {"name": "ReviewedAt", "type": "datetime", "nullable": True, "default": None},
    {"name": "Public", "type": "boolean", "nullable": True, "default": False},
    {"name": "VisualHash", "type": "varchar(255)", "nullable": True, "default": None},
    {"name": "FileHash", "type": "varchar(64)", "nullable": True, "default": None},
    {"name": "Deleted", "type": "boolean", "nullable": True, "default": False},
    {"name": "DownloadCount", "type": "int", "nullable": True, "default": 0},
]

SCHEMA_VERSION = 12
# Resource layout used by schema version 11, before UploadDate was added.
RESOURCE_COLUMNS_V11: list[dict[str, Any]] = [
    column for column in TABLE_COLUMNS["resource"] if column["name"] != "UploadDate"
]
RESOURCE_STATUSES = ("unmoderated", "approved", "rejected", "replaced", "deleted")
MODERATOR_TYPES = frozenset({"moderator", "admin"})

REJECTION_REASONS_SEED = [
    {"Code": "not_sheet_music", "DisplayMessage": "Not sheet music"},
    {"Code": "duplicate", "DisplayMessage": "Duplicate of an existing score"},
    {"Code": "copyright", "DisplayMessage": "Copyrighted, or not allowed to be shared"},
    {"Code": "poor_quality", "DisplayMessage": "Unreadable or poor quality"},
    {"Code": "inappropriate", "DisplayMessage": "Inappropriate"},
    {"Code": "other", "DisplayMessage": "Other"},
]

FLAG_REPORT_REASONS_SEED = [
    {"Code": "copyright", "DisplayMessage": "Copyright or sharing rights concern"},
    {"Code": "inappropriate", "DisplayMessage": "Inappropriate content"},
    {"Code": "not_church_music", "DisplayMessage": "Not church music"},
    {"Code": "metadata_mismatch", "DisplayMessage": "Incorrect or mismatched metadata"},
    {"Code": "duplicate", "DisplayMessage": "Duplicate resource"},
    {"Code": "other", "DisplayMessage": "Other"},
]

METADATA_SEED = [
    {"Name": "Composer", "Type": "string", "Options": None, "Core": True, "Extracted": False, "Required": False, "Searchable": False},
    {"Name": "Arranger", "Type": "string", "Options": None, "Core": True, "Extracted": False, "Required": False, "Searchable": False},
    {"Name": "Style", "Type": "string", "Options": None, "Core": False, "Extracted": False, "Required": False, "Searchable": False},
    {"Name": "Tone", "Type": "string", "Options": ["Tone 1", "Tone 2", "Tone 3", "Tone 4", "Tone 5", "Tone 6", "Tone 7", "Tone 8"], "Core": False, "Extracted": True, "Required": False, "Searchable": True},
    {"Name": "Tradition", "Type": "string", "Options": ["Byzantine", "Kievan", "Obikhod", "Znamenny", "Georgian", "Bulgarian", "Byzantine", "Serbian", "Romanian", "Carpatho-Rusyn", "Ruthenian", "Strochnoi"], "Core": False, "Extracted": True, "Required": False, "Searchable": True},
    {"Name": "Feast", "Type": "string", "Options": None, "Core": False, "Extracted": False, "Required": False, "Searchable": True},
    {"Name": "Feast Rank", "Type": "string", "Options": ["Ordinary", "Double", "Six Stichera", "Great Doxology", "Polyeleos", "Vigil", "Great Feast"], "Core": False, "Extracted": False, "Required": False, "Searchable": True},
    {"Name": "Service", "Type": "string", "Options": ["Vespers","Matins","Liturgy","Presanctified Liturgy","Compline","Hours","Midnight Office","Services of Need"], "Core": False, "Extracted": True, "Required": False, "Searchable": True},
	{"Name": "Part of Service", "Type": "string", "Options": None, "Core": False, "Extracted": False, "Required": False, "Searchable": False},
    {"Name": "Parts", "Type": "number", "Options": ["Unison","One Part","Two Parts","Three Parts","Four Parts","Five+ Parts"], "Core": False, "Extracted": False, "Required": False, "Searchable": True},
    {"Name": "Chorus Type", "Type": "string", "Options": ["male", "female", "mixed"], "Core": False, "Extracted": True, "Required": False, "Searchable": True},
    {"Name": "Voicing", "Type": "string", "Options": ["SATB","SA","SSA","SSAA"], "Core": False, "Extracted": True, "Required": False, "Searchable": True},
    {"Name": "Difficulty", "Type": "string", "Options": ["Difficulty 1", "Difficulty 2", "Difficulty 3", "Difficulty 4", "Difficulty 5"], "Core": False, "Extracted": False, "Required": False, "Searchable": True},
    {"Name": "Liturgical Date", "Type": "date", "Options": None, "Core": False, "Extracted": False, "Required": False, "Searchable": True},
    {"Name": "Copyright", "Type": "string", "Options": None, "Core": False, "Extracted": False, "Required": False, "Searchable": False},
    {"Name": "Language", "Type": "string", "Options": ["English","Greek","Church Slavonic","Georgian","Bulgarian","Serbian","Romanian","Carpatho-Rusyn","Ruthenian"], "Core": True, "Extracted": False, "Required": False, "Searchable": True},
    {"Name": "English Title", "Type": "string", "Options": None, "Core": False, "Extracted": False, "Required": False, "Searchable": False},
]

ID_COLUMNS = {
    "user": ("UserID", "UserID"),
    "federated_credential": ("RowID", "RowID"),
    "resource": ("id", "id"),
    "metadata": ("id", "id"),
    "collection": ("id", "id"),
    "collection_member": ("id", "id"),
    "flag_reports": ("id", "id"),
    "work": ("id", "id"),
    "work_alias": ("id", "id"),
    "moderation_action": ("id", "id"),
}


class FlagReportConflictError(ValueError):
    """A report's recorded resolution cannot be overwritten."""


class ModerationConflictError(ValueError):
    """A moderation action does not apply to the resource's current status."""


def normalize_title(value: str) -> str:
    """Normalizes titles and aliases the same way rank_similar_resources compares titles."""
    return " ".join(re.sub(r"[^\w\s]", " ", str(value).casefold()).split())


def _now() -> str:
    return datetime.now().replace(microsecond=0).isoformat(sep=" ")


class DataManager:
    """Persists schema definitions and table rows in one atomic JSON file."""

    def __init__(self, path: str | Path, *, initial_admin_email: str | None = None):
        self.path = Path(path).resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        new_database = not self.path.exists()
        database = (
            self._empty_database(seed_demo_users=initial_admin_email is None)
            if new_database else self._read()
        )
        admin_changed = initial_admin_email is not None and self._initialize_admin(database, initial_admin_email)
        if new_database or admin_changed:
            self._write(database)

    @staticmethod
    def _empty_database(*, seed_demo_users: bool) -> dict[str, Any]:
        tables = {
            name: {"columns": copy.deepcopy(columns), "rows": []}
            for name, columns in TABLE_COLUMNS.items()
        }
        database = {
            "schema_version": SCHEMA_VERSION,
            "tables": tables,
            "next_ids": {name: 1 for name in TABLE_COLUMNS},
        }
        if seed_demo_users:
            joined_at = _now()
            database["tables"]["user"]["rows"].extend([
                {
                    "UserID": 1,
                    "Name": "Local Admin",
                    "Email": "admin@kliros.invalid",
                    "JoinedAt": joined_at,
                    "UserType": "admin",
                },
                {
                    "UserID": 2,
                    "Name": "Local Moderator",
                    "Email": "mod@kliros.invalid",
                    "JoinedAt": joined_at,
                    "UserType": "moderator",
                },
                {
                    "UserID": 3,
                    "Name": "Local User",
                    "Email": "user@kliros.invalid",
                    "JoinedAt": joined_at,
                    "UserType": "regular",
                },
            ])
            database["next_ids"]["user"] = 4
        for row_id, metadata in enumerate(METADATA_SEED, start=1):
            database["tables"]["metadata"]["rows"].append({"id": row_id, **copy.deepcopy(metadata)})
        database["next_ids"]["metadata"] = len(METADATA_SEED) + 1
        database["tables"]["flag_report_reasons"]["rows"] = copy.deepcopy(FLAG_REPORT_REASONS_SEED)
        database["tables"]["rejection_reasons"]["rows"] = copy.deepcopy(REJECTION_REASONS_SEED)
        return database

    def _read(self) -> dict[str, Any]:
        try:
            database = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise ValueError(f"Could not read local database {self.path}: {error}") from error
        if not isinstance(database, dict) or not isinstance(database.get("tables"), dict):
            raise ValueError("Local database must contain a tables object.")
        legacy_user_columns = [
            column for column in TABLE_COLUMNS["user"]
            if column["name"] not in {"JoinedAt", "UserType"}
        ]
        legacy_user_columns_with_joined_at = [
            column for column in TABLE_COLUMNS["user"]
            if column["name"] != "UserType"
        ]
        if database.get("schema_version") == 5:
            user_table = database["tables"].get("user")
            if (
                isinstance(user_table, dict)
                and user_table.get("columns") == legacy_user_columns
                and isinstance(user_table.get("rows"), list)
            ):
                joined_at = datetime.now().replace(microsecond=0).isoformat(sep=" ")
                for user in user_table["rows"]:
                    user.setdefault("JoinedAt", joined_at)
                user_table["columns"] = copy.deepcopy(legacy_user_columns_with_joined_at)
                database["schema_version"] = 6
                self._write(database)
        if database.get("schema_version") == 6:
            metadata_table = database["tables"].get("metadata")
            legacy_columns = [column for column in TABLE_COLUMNS["metadata"] if column["name"] != "Searchable"]
            legacy_columns_with_required = [
                *legacy_columns,
                {"name": "Required", "type": "boolean", "nullable": True, "default": False},
            ]
            if (
                isinstance(metadata_table, dict)
                and isinstance(metadata_table.get("rows"), list)
                and metadata_table.get("columns") in (legacy_columns, legacy_columns_with_required)
            ):
                searchable_by_name = {row["Name"]: row["Searchable"] for row in METADATA_SEED}
                for row in metadata_table["rows"]:
                    row["Searchable"] = searchable_by_name.get(row.get("Name"), False)
                metadata_table["columns"] = copy.deepcopy(TABLE_COLUMNS["metadata"])
            if isinstance(metadata_table, dict) and metadata_table.get("columns") == TABLE_COLUMNS["metadata"]:
                database["schema_version"] = 7
                self._write(database)
        if database.get("schema_version") == 7:
            user_table = database["tables"].get("user")
            if (
                isinstance(user_table, dict)
                and user_table.get("columns") == legacy_user_columns_with_joined_at
                and isinstance(user_table.get("rows"), list)
            ):
                for user in user_table["rows"]:
                    user["UserType"] = "admin" if user.get("UserID") == 1 else "regular"
                user_table["columns"] = copy.deepcopy(TABLE_COLUMNS["user"])
                database["schema_version"] = 8
                self._write(database)
        if database.get("schema_version") == 8:
            resource_table = database["tables"].get("resource")
            collection_table = database["tables"].get("collection")
            legacy_resource_columns = copy.deepcopy([
                column for column in RESOURCE_COLUMNS_V10
                if column["name"] not in {"ReviewerId", "ReviewedAt"}
            ])
            for column in legacy_resource_columns:
                if column["name"] == "Deleted":
                    column["name"] = "Hidden"
            legacy_collection_columns = copy.deepcopy([
                column for column in TABLE_COLUMNS["collection"]
                if column["name"] != "CreationDate"
            ])
            if (
                isinstance(resource_table, dict)
                and resource_table.get("columns") == legacy_resource_columns
                and isinstance(resource_table.get("rows"), list)
                and isinstance(collection_table, dict)
                and collection_table.get("columns") == legacy_collection_columns
                and isinstance(collection_table.get("rows"), list)
            ):
                migrated_at = datetime.now().replace(microsecond=0).isoformat(sep=" ")
                for resource in resource_table["rows"]:
                    resource["ReviewerId"] = None
                    resource["ReviewedAt"] = None
                    resource["Deleted"] = bool(resource.pop("Hidden", False))
                resource_table["columns"] = copy.deepcopy(RESOURCE_COLUMNS_V10)
                for collection in collection_table["rows"]:
                    collection["CreationDate"] = migrated_at
                collection_table["columns"] = copy.deepcopy(TABLE_COLUMNS["collection"])
                database["schema_version"] = 9
                self._write(database)
        migrated = database.get("schema_version") in {9, 10, 11}
        if database.get("schema_version") == 9:
            for name in ("flag_report_reasons", "flag_reports"):
                if name not in database["tables"]:
                    database["tables"][name] = {
                        "columns": copy.deepcopy(TABLE_COLUMNS[name]),
                        "rows": copy.deepcopy(FLAG_REPORT_REASONS_SEED) if name == "flag_report_reasons" else [],
                    }
                table = database["tables"][name]
                if (
                    not isinstance(table, dict)
                    or table.get("columns") != TABLE_COLUMNS[name]
                    or not isinstance(table.get("rows"), list)
                ):
                    raise ValueError(f"Local database table '{name}' is malformed.")
            database["next_ids"].setdefault(
                "flag_reports",
                max((row["id"] for row in database["tables"]["flag_reports"]["rows"]), default=0) + 1,
            )
            database["next_ids"].setdefault("flag_report_reasons", 1)
            database["schema_version"] = 10
        if database.get("schema_version") == 10:
            self._migrate_to_status_schema(database)
        if database.get("schema_version") == 11:
            self._migrate_to_upload_date_schema(database)
        for name, columns in TABLE_COLUMNS.items():
            table = database["tables"].get(name)
            if not isinstance(table, dict) or not isinstance(table.get("rows"), list):
                raise ValueError(f"Local database table '{name}' is missing or malformed.")
            if table.get("columns") != columns:
                raise ValueError(f"Local database schema for table '{name}' does not match this app version.")
        if migrated:
            self._write(database)
        return database

    @staticmethod
    def _migrate_to_status_schema(database: dict[str, Any]) -> None:
        """Replaces the resource visibility booleans with Status and adds moderation and work tables."""
        resource_table = database["tables"].get("resource")
        if (
            not isinstance(resource_table, dict)
            or resource_table.get("columns") != RESOURCE_COLUMNS_V10
            or not isinstance(resource_table.get("rows"), list)
        ):
            raise ValueError("Local database schema for table 'resource' does not match this app version.")
        new_names = [column["name"] for column in RESOURCE_COLUMNS_V11]
        migrated_rows = []
        for row in resource_table["rows"]:
            values = {
                **row,
                "ParentID": row.get("GroupID"),
                "Status": "deleted" if row.get("Deleted") else "approved",
                "ReplacedBy": None,
                "WorkID": None,
                "ModerationFlags": [],
                "RejectionReasonCode": None,
                "RejectionNotes": None,
            }
            migrated_rows.append({name: values.get(name) for name in new_names})
        resource_table["rows"] = migrated_rows
        resource_table["columns"] = copy.deepcopy(RESOURCE_COLUMNS_V11)
        for name in ("rejection_reasons", "work", "work_alias", "moderation_action"):
            database["tables"].setdefault(name, {
                "columns": copy.deepcopy(TABLE_COLUMNS[name]),
                "rows": copy.deepcopy(REJECTION_REASONS_SEED) if name == "rejection_reasons" else [],
            })
            database["next_ids"].setdefault(name, 1)
        database["schema_version"] = 11

    @staticmethod
    def _migrate_to_upload_date_schema(database: dict[str, Any]) -> None:
        """Adds resource UploadDate, using the stored file's modified time when it still exists."""
        resource_table = database["tables"].get("resource")
        if (
            not isinstance(resource_table, dict)
            or resource_table.get("columns") != RESOURCE_COLUMNS_V11
            or not isinstance(resource_table.get("rows"), list)
        ):
            raise ValueError("Local database schema for table 'resource' does not match this app version.")
        migrated_at = _now()
        names = [column["name"] for column in TABLE_COLUMNS["resource"]]
        migrated_rows = []
        for row in resource_table["rows"]:
            source = row.get("Source")
            try:
                uploaded = (
                    datetime.fromtimestamp(Path(source).stat().st_mtime).replace(microsecond=0).isoformat(sep=" ")
                    if source else migrated_at
                )
            except OSError:
                uploaded = migrated_at
            values = {**row, "UploadDate": uploaded}
            migrated_rows.append({name: values.get(name) for name in names})
        resource_table["rows"] = migrated_rows
        resource_table["columns"] = copy.deepcopy(TABLE_COLUMNS["resource"])
        database["schema_version"] = SCHEMA_VERSION

    def _write(self, database: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary_path: str | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self.path.parent,
                prefix=f".{self.path.name}.",
                suffix=".tmp",
                delete=False,
            ) as temporary_file:
                temporary_path = temporary_file.name
                json.dump(database, temporary_file, ensure_ascii=False, indent=2)
                temporary_file.write("\n")
                temporary_file.flush()
                os.fsync(temporary_file.fileno())
            os.replace(temporary_path, self.path)
        finally:
            if temporary_path and os.path.exists(temporary_path):
                os.unlink(temporary_path)

    def table(self, name: str) -> dict[str, Any]:
        with self._lock:
            database = self._read()
            if name not in database["tables"]:
                raise KeyError(f"Unknown table: {name}")
            return copy.deepcopy(database["tables"][name])

    def rows(self, name: str) -> list[dict[str, Any]]:
        return self.table(name)["rows"]

    @staticmethod
    def _user_row(tables: dict[str, Any], user_id: Any) -> dict[str, Any] | None:
        if type(user_id) is not int:
            return None
        return next((row for row in tables["user"]["rows"] if row["UserID"] == user_id), None)

    @staticmethod
    def _can_view(resource: dict[str, Any], user: dict[str, Any] | None) -> bool:
        """The single visibility rule for opening a resource (detail, file, download)."""
        status = resource.get("Status")
        if status == "approved":
            return True
        if user is None:
            return False
        if user.get("UserType") in MODERATOR_TYPES:
            return status != "replaced"
        return status == "unmoderated" and resource.get("UserID") == user["UserID"]

    def is_moderator(self, user_id: Any) -> bool:
        user = self.get_user(user_id) if type(user_id) is int else None
        return user is not None and user.get("UserType") in MODERATOR_TYPES

    def public_resources(self) -> list[dict[str, Any]]:
        """Approved resources: the only rows shown in search, facets, latest and other people's profiles."""
        return [resource for resource in self.rows("resource") if resource["Status"] == "approved"]

    def resources_visible_to(self, user_id: int | None) -> list[dict[str, Any]]:
        with self._lock:
            tables = self._read()["tables"]
        user = self._user_row(tables, user_id)
        return copy.deepcopy([row for row in tables["resource"]["rows"] if self._can_view(row, user)])

    def resource_visible_to(self, resource_id: int, user_id: int | None) -> dict[str, Any] | None:
        return next((row for row in self.resources_visible_to(user_id) if row["id"] == resource_id), None)

    def owner_uploads(self, user_id: int) -> list[dict[str, Any]]:
        """An uploader's own non-deleted uploads, including unmoderated, rejected and replaced ones."""
        return [
            row for row in self.rows("resource")
            if row["UserID"] == user_id and row["Status"] != "deleted"
        ]

    def thumbnail_resource(self, resource_id: int, user_id: int | None) -> dict[str, Any] | None:
        """Thumbnails follow the detail rule, plus the uploader may see rejected and replaced uploads."""
        with self._lock:
            tables = self._read()["tables"]
        user = self._user_row(tables, user_id)
        resource = next((row for row in tables["resource"]["rows"] if row["id"] == resource_id), None)
        if resource is None:
            return None
        if self._can_view(resource, user) or (
            user is not None
            and user.get("UserType") in MODERATOR_TYPES
            and resource["Status"] == "replaced"
        ) or (
            user is not None
            and resource["UserID"] == user["UserID"]
            and resource["Status"] in {"rejected", "replaced"}
        ):
            return copy.deepcopy(resource)
        return None

    def replacement_target(self, resource_id: int) -> int | None:
        """Follows a ReplacedBy chain to its end; returns None when the resource is not replaced."""
        with self._lock:
            resources = {row["id"]: row for row in self._read()["tables"]["resource"]["rows"]}
        resource = resources.get(resource_id)
        if resource is None or resource["Status"] != "replaced":
            return None
        seen = {resource_id}
        while resource["Status"] == "replaced" and resource.get("ReplacedBy") in resources:
            if resource["ReplacedBy"] in seen:
                return None
            seen.add(resource["ReplacedBy"])
            resource = resources[resource["ReplacedBy"]]
        return resource["id"]

    def metadata_definitions(self) -> list[dict[str, Any]]:
        return self.rows("metadata")

    def flag_report_reasons(self) -> list[dict[str, Any]]:
        return self.rows("flag_report_reasons")

    @staticmethod
    def _flag_notes(notes: str) -> str:
        if not isinstance(notes, str) or len(notes) > 2000:
            raise ValueError("Notes must be a string of at most 2000 characters.")
        return notes.strip()

    def create_flag_report(
        self, resource_id: int, user_id: int | None, reason_code: str, notes: str = "",
    ) -> dict[str, Any] | None:
        notes = self._flag_notes(notes)
        with self._lock:
            database = self._read()
            tables = database["tables"]
            if not isinstance(reason_code, str) or not any(
                row["Code"] == reason_code for row in tables["flag_report_reasons"]["rows"]
            ):
                raise ValueError("Choose a valid flag reason.")
            if user_id is not None and (
                type(user_id) is not int
                or not any(row["UserID"] == user_id for row in tables["user"]["rows"])
            ):
                raise ValueError("UserID must reference an existing user.")
            reporter = self._user_row(tables, user_id)
            if not any(
                row["id"] == resource_id and self._can_view(row, reporter)
                for row in tables["resource"]["rows"]
            ):
                return None
            report = {
                "id": database["next_ids"]["flag_reports"],
                "ResourceID": resource_id,
                "UserID": user_id,
                "ReasonCode": reason_code,
                "Notes": notes,
                "CreationDate": datetime.now().replace(microsecond=0).isoformat(sep=" "),
                "ResolutionDate": None,
                "IsSustained": False,
                "ResolutionUserID": None,
                "ResolutionNotes": "",
            }
            tables["flag_reports"]["rows"].append(report)
            database["next_ids"]["flag_reports"] += 1
            self._write(database)
            return copy.deepcopy(report)

    FLAG_REPORT_STATUSES = ("pending", "resolved")

    def pending_flag_reports(self) -> list[dict[str, Any]]:
        return self.flag_reports("pending")

    def flag_reports(self, status: str = "pending") -> list[dict[str, Any]]:
        """Pending reports oldest first; resolved reports most recently resolved first."""
        if status not in self.FLAG_REPORT_STATUSES:
            raise ValueError("Status must be pending or resolved.")
        resolved = status == "resolved"
        with self._lock:
            tables = self._read()["tables"]
            resources = {row["id"]: row for row in tables["resource"]["rows"]}
            reasons = {row["Code"]: row for row in tables["flag_report_reasons"]["rows"]}

            def person(user_id: Any) -> dict[str, Any] | None:
                user = self._user_row(tables, user_id)
                return {"UserID": user["UserID"], "Name": user["Name"]} if user else None

            reports = sorted(
                (row for row in tables["flag_reports"]["rows"] if (row["ResolutionDate"] is not None) == resolved),
                key=lambda row: (row["ResolutionDate"], row["id"]) if resolved else (row["CreationDate"], row["id"]),
                reverse=resolved,
            )
            return copy.deepcopy([
                {
                    **row,
                    "resource": resources[row["ResourceID"]],
                    "reason": reasons[row["ReasonCode"]],
                    "reporter": person(row["UserID"]),
                    "resolver": person(row["ResolutionUserID"]),
                }
                for row in reports
            ])

    def _pending_report_for_admin(self, tables: dict[str, Any], report_id: int, user_id: Any) -> dict[str, Any] | None:
        user = self._user_row(tables, user_id)
        if user is None or user.get("UserType") != "admin":
            raise PermissionError("Admin access is required.")
        report = next((row for row in tables["flag_reports"]["rows"] if row["id"] == report_id), None)
        if report is not None and report["ResolutionDate"] is not None:
            raise FlagReportConflictError("Flag report is already resolved.")
        return report

    def save_flag_report_notes(self, report_id: int, user_id: int, notes: str) -> dict[str, Any] | None:
        """Save an admin's draft notes on a pending report without resolving it."""
        notes = self._flag_notes(notes)
        with self._lock:
            database = self._read()
            report = self._pending_report_for_admin(database["tables"], report_id, user_id)
            if report is None:
                return None
            report["ResolutionNotes"] = notes
            self._write(database)
            return copy.deepcopy(report)

    def resolve_flag_report(
        self, report_id: int, user_id: int, is_sustained: bool, notes: str | None = None,
    ) -> dict[str, Any] | None:
        """Resolve a pending report. Notes of None keep any saved draft notes."""
        if not isinstance(is_sustained, bool):
            raise ValueError("is_sustained must be a boolean.")
        if notes is not None:
            notes = self._flag_notes(notes)
        with self._lock:
            database = self._read()
            report = self._pending_report_for_admin(database["tables"], report_id, user_id)
            if report is None:
                return None
            report.update({
                "ResolutionDate": datetime.now().replace(microsecond=0).isoformat(sep=" "),
                "IsSustained": is_sustained,
                "ResolutionUserID": user_id,
                "ResolutionNotes": report["ResolutionNotes"] if notes is None else notes,
            })
            self._write(database)
            return copy.deepcopy(report)

    SEARCH_SORTS = ("uploaded", "popularity", "name")
    SEARCH_PAGE_SIZES = (24, 48, 96)

    @staticmethod
    def resource_title(resource: dict[str, Any]) -> str:
        return resource.get("DisplayName") or Path(resource.get("OriginalName") or "Untitled").stem

    @classmethod
    def metadata_values(cls, value: Any) -> list[str]:
        if value is None:
            return []
        if isinstance(value, dict):
            if "value" in value:
                return cls.metadata_values(value["value"])
            return [item for child in value.values() for item in cls.metadata_values(child)]
        if isinstance(value, list):
            return [item for child in value for item in cls.metadata_values(child)]
        text = str(value).strip()
        return [text] if text else []

    def search_facets(self) -> dict[str, list[str]]:
        with self._lock:
            database = self._read()
        tables = database["tables"]
        resources = [row for row in tables["resource"]["rows"] if row["Status"] == "approved"]
        facets: dict[str, list[str]] = {}
        for definition in tables["metadata"]["rows"]:
            if definition.get("Searchable") is not True:
                continue
            options = [str(option) for option in definition.get("Options") or []]
            seen = {option.casefold() for option in options}
            for resource in resources:
                for value in self.metadata_values((resource.get("MetaData") or {}).get(definition["Name"])):
                    if value.casefold() not in seen:
                        seen.add(value.casefold())
                        options.append(value)
            facets[definition["Name"]] = options
        return facets

    def search_resources(
        self,
        query: str = "",
        filters: dict[str, Any] | None = None,
        sort: str = "uploaded",
        page: int = 1,
        page_size: int = 24,
    ) -> dict[str, Any]:
        """Filter, sort, and page visible resources; returns raw resource rows plus search fields."""
        with self._lock:
            database = self._read()
        tables = database["tables"]
        definitions = [
            definition for definition in tables["metadata"]["rows"]
            if definition.get("Searchable") is True
        ]
        searchable_names = {definition["Name"] for definition in definitions}
        selected_filters = {
            name: value.strip().casefold()
            for name, value in (filters or {}).items()
            if name in searchable_names and isinstance(value, str) and value.strip()
        }
        normalized_query = query.strip().casefold()
        sort = sort if sort in self.SEARCH_SORTS else "uploaded"
        page_size = page_size if page_size in self.SEARCH_PAGE_SIZES else 24
        page = max(1, page)

        resources = [row for row in tables["resource"]["rows"] if row["Status"] == "approved"]
        favorites_by_resource: dict[int, int] = {}
        for favorite in tables["favorites"]["rows"]:
            resource_id = favorite.get("ResourceID")
            if isinstance(resource_id, int):
                favorites_by_resource[resource_id] = favorites_by_resource.get(resource_id, 0) + 1

        results = []
        for resource in resources:
            metadata = resource.get("MetaData") or {}
            if normalized_query:
                search_text = " ".join([
                    self.resource_title(resource),
                    str(resource.get("OriginalName") or ""),
                    *(item for value in metadata.values() for item in self.metadata_values(value)),
                ]).casefold()
                if normalized_query not in search_text:
                    continue
            if any(
                selected not in {value.casefold() for value in self.metadata_values(metadata.get(name))}
                for name, selected in selected_filters.items()
            ):
                continue

            download_count = resource.get("DownloadCount")
            popularity = (
                float(download_count)
                if isinstance(download_count, (int, float)) and not isinstance(download_count, bool)
                else favorites_by_resource.get(resource["id"], 0)
            )
            results.append({
                "resource": copy.deepcopy(resource),
                "uploaded_at": resource["UploadDate"],
                "popularity": popularity,
            })

        if sort == "name":
            results.sort(key=lambda row: (self.resource_title(row["resource"]).casefold(), row["resource"]["id"]))
        elif sort == "popularity":
            results.sort(
                key=lambda row: (row["popularity"], row["uploaded_at"], row["resource"]["id"]),
                reverse=True,
            )
        else:
            results.sort(key=lambda row: (row["uploaded_at"], row["resource"]["id"]), reverse=True)

        total = len(results)
        page_count = (total + page_size - 1) // page_size
        page = min(page, max(page_count, 1))
        start = (page - 1) * page_size
        return {
            "results": results[start:start + page_size],
            "total": total,
            "page": page,
            "page_size": page_size,
            "page_count": page_count,
        }

    def find_resource_by_file_hash(self, file_hash: str) -> dict[str, Any] | None:
        normalized_hash = file_hash.casefold()
        with self._lock:
            database = self._read()
            for row in database["tables"]["resource"]["rows"]:
                if row["Status"] != "deleted" and self.resource_file_hash(row) == normalized_hash:
                    return copy.deepcopy(row)
        return None

    @staticmethod
    def resource_file_hash(resource: dict[str, Any]) -> str:
        file_hash = resource.get("FileHash")
        return file_hash.casefold() if isinstance(file_hash, str) else ""

    def update_resource_file_hash(self, resource_id: int, file_hash: str) -> None:
        with self._lock:
            database = self._read()
            for row in database["tables"]["resource"]["rows"]:
                if row["id"] == resource_id:
                    row["FileHash"] = file_hash
                    self._write(database)
                    return
            raise ValueError(f"Resource id {resource_id} does not exist.")

    def delete_resource(self, resource_id: int, user_id: int) -> dict[str, Any] | None:
        with self._lock:
            database = self._read()
            tables = database["tables"]
            resource = next((
                row for row in tables["resource"]["rows"]
                if row["id"] == resource_id and row["Status"] != "deleted"
            ), None)
            if resource is None:
                return None
            user = next((row for row in tables["user"]["rows"] if row["UserID"] == user_id), None)
            if user is None:
                return None
            if user.get("UserType") not in MODERATOR_TYPES and resource["UserID"] != user_id:
                raise PermissionError("Users may only delete resources they uploaded.")
            resource["Status"] = "deleted"
            self._write(database)
            return copy.deepcopy(resource)

    def insert_resource(self, values: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            database = self._read()
            tables = database["tables"]
            row = {column["name"]: copy.deepcopy(column.get("default")) for column in TABLE_COLUMNS["resource"]}
            row.update(copy.deepcopy(values))
            if row.get("UploadDate") == "CURRENT_TIMESTAMP":
                row["UploadDate"] = _now()
            try:
                datetime.strptime(str(row.get("UploadDate")), "%Y-%m-%d %H:%M:%S")
            except ValueError as error:
                raise ValueError("Resource UploadDate must be formatted as YYYY-MM-DD HH:MM:SS.") from error
            if not row.get("OriginalName"):
                raise ValueError("Resource OriginalName is required.")
            if row.get("UserID") not in {user["UserID"] for user in tables["user"]["rows"]}:
                raise ValueError("Resource UserID must reference an existing user.")
            if row.get("ParentID") is not None and row["ParentID"] not in {
                item["id"] for item in tables["resource"]["rows"] if item["Status"] != "deleted"
            }:
                raise ValueError("Resource ParentID must reference an existing resource.")
            if row.get("Status") not in RESOURCE_STATUSES:
                raise ValueError("Resource Status is invalid.")
            if row.get("WorkID") is not None and row["WorkID"] not in {
                work["id"] for work in tables["work"]["rows"]
            }:
                raise ValueError("Resource WorkID must reference an existing work.")
            if not isinstance(row.get("ModerationFlags"), list):
                raise ValueError("Resource ModerationFlags must be a list.")
            if row.get("ReviewerId") is not None and row["ReviewerId"] not in {
                user["UserID"] for user in tables["user"]["rows"]
            }:
                raise ValueError("Resource ReviewerId must reference an existing user.")
            if row.get("MetaData") is not None and not isinstance(row["MetaData"], dict):
                raise ValueError("Resource MetaData must be an object or null.")
            unknown_columns = set(values) - {column["name"] for column in TABLE_COLUMNS["resource"]}
            if unknown_columns:
                raise ValueError(f"Unknown resource columns: {', '.join(sorted(unknown_columns))}")
            row["id"] = database["next_ids"]["resource"]
            tables["resource"]["rows"].append(row)
            database["next_ids"]["resource"] += 1
            self._write(database)
            return copy.deepcopy(row)

    def track_download(self, resource_id: int) -> None:
        with self._lock:
            database = self._read()
            for row in database["tables"]["resource"]["rows"]:
                if row["id"] == resource_id and row["Status"] != "deleted":
                    row["DownloadCount"] = (row.get("DownloadCount") or 0) + 1
                    self._write(database)
                    return

    def update_resource_metadata(
        self,
        resource_id: int,
        display_name: str,
        metadata_values: dict[str, Any],
    ) -> dict[str, Any] | None:
        with self._lock:
            database = self._read()
            tables = database["tables"]
            for row in tables["resource"]["rows"]:
                if row["id"] != resource_id:
                    continue
                row["DisplayName"] = display_name
                row["MetaData"] = self._merge_metadata(row.get("MetaData"), metadata_values)
                if row["Status"] == "unmoderated":
                    self._refresh_title_match(tables, row)
                self._write(database)
                return copy.deepcopy(row)
            return None

    @staticmethod
    def _merge_metadata(metadata: Any, metadata_values: dict[str, Any]) -> dict[str, Any]:
        metadata = copy.deepcopy(metadata) if isinstance(metadata, dict) else {}
        for name, value in metadata_values.items():
            if value is None or (isinstance(value, str) and not value.strip()):
                metadata.pop(name, None)
            else:
                metadata[name] = {"value": value, "source": "user", "reviewed": True}
        return metadata

    @classmethod
    def _title_matches(
        cls, tables: dict[str, Any], title: str, exclude_resource_id: int | None = None,
    ) -> dict[str, Any] | None:
        normalized = normalize_title(title)
        if not normalized:
            return None
        resource_ids = [
            row["id"] for row in tables["resource"]["rows"]
            if row["Status"] == "approved"
            and row["id"] != exclude_resource_id
            and normalize_title(cls.resource_title(row)) == normalized
        ]
        work_ids = {
            row["id"] for row in tables["work"]["rows"] if normalize_title(row["Name"]) == normalized
        } | {
            row["WorkID"] for row in tables["work_alias"]["rows"] if row["NormalizedName"] == normalized
        }
        if not resource_ids and not work_ids:
            return None
        return {"code": "title_match", "resource_ids": resource_ids, "work_ids": sorted(work_ids)}

    def title_match_flag(self, title: str) -> dict[str, Any] | None:
        """The title_match moderation flag for a new upload, or None when nothing matches."""
        with self._lock:
            return self._title_matches(self._read()["tables"], title)

    @classmethod
    def _refresh_title_match(cls, tables: dict[str, Any], row: dict[str, Any]) -> None:
        flags = [flag for flag in row.get("ModerationFlags") or [] if flag.get("code") != "title_match"]
        match = cls._title_matches(tables, cls.resource_title(row), row["id"])
        row["ModerationFlags"] = flags + ([match] if match else [])

    def get_user(self, user_id: int) -> dict[str, Any] | None:
        return next((row for row in self.rows("user") if row["UserID"] == user_id), None)

    def get_user_by_email(self, email: str) -> dict[str, Any] | None:
        return self._find_user_by_email(self.rows("user"), email)

    @staticmethod
    def _find_user_by_email(rows: list[dict[str, Any]], email: str) -> dict[str, Any] | None:
        normalized_email = email.strip().casefold() if isinstance(email, str) else ""
        if not normalized_email:
            return None
        return next((
            row for row in rows
            if isinstance(row.get("Email"), str) and row["Email"].strip().casefold() == normalized_email
        ), None)

    @classmethod
    def _initialize_admin(cls, database: dict[str, Any], email: str) -> bool:
        users = database["tables"]["user"]["rows"]
        if not users:
            user_id = database["next_ids"]["user"]
            users.append({
                "UserID": user_id,
                "Name": "Local Admin",
                "Email": email.strip(),
                "JoinedAt": _now(),
                "UserType": "admin",
            })
            database["next_ids"]["user"] = user_id + 1
            return True

        user = cls._find_user_by_email(users, email)
        if user is None or user["UserType"] == "admin":
            return False
        user["UserType"] = "admin"
        return True

    def update_user_name(self, user_id: int, name: str) -> dict[str, Any] | None:
        normalized_name = name.strip() if isinstance(name, str) else ""
        if not normalized_name or len(normalized_name) > 255:
            raise ValueError("Display name must contain 1 to 255 characters.")
        with self._lock:
            database = self._read()
            user = next((row for row in database["tables"]["user"]["rows"] if row["UserID"] == user_id), None)
            if user is None:
                return None
            user["Name"] = normalized_name
            self._write(database)
            return copy.deepcopy(user)

    def update_user_type(self, user_id: int, user_type: str) -> dict[str, Any] | None:
        if user_type not in {"regular", "moderator"}:
            raise ValueError("UserType must be regular or moderator.")
        with self._lock:
            database = self._read()
            user = next((row for row in database["tables"]["user"]["rows"] if row["UserID"] == user_id), None)
            if user is None:
                return None
            if user["UserType"] == "admin":
                raise ValueError("Admin users cannot be changed through this endpoint.")
            user["UserType"] = user_type
            self._write(database)
            return copy.deepcopy(user)

    def count_resources_for_user(self, user_id: int) -> int:
        return sum(1 for row in self.public_resources() if row["UserID"] == user_id)

    def is_favorite(self, user_id: int, resource_id: int) -> bool:
        return any(
            row["UserID"] == user_id and row["ResourceID"] == resource_id
            for row in self.rows("favorites")
        )

    def toggle_favorite(self, user_id: int, resource_id: int) -> bool:
        with self._lock:
            database = self._read()
            users = {row["UserID"] for row in database["tables"]["user"]["rows"]}
            user = self._user_row(database["tables"], user_id)
            resources = {
                row["id"] for row in database["tables"]["resource"]["rows"]
                if self._can_view(row, user)
            }
            if user_id not in users or resource_id not in resources:
                raise ValueError("Favorite must reference an existing user and resource.")
            favorites = database["tables"]["favorites"]["rows"]
            existing = next((
                row for row in favorites
                if row["UserID"] == user_id and row["ResourceID"] == resource_id
            ), None)
            if existing:
                favorites.remove(existing)
                is_favorite = False
            else:
                favorites.append({
                    "UserID": user_id,
                    "ResourceID": resource_id,
                    "FavoritedAt": datetime.now().replace(microsecond=0).isoformat(sep=" "),
                })
                is_favorite = True
            self._write(database)
            return is_favorite

    def remove_favorite(self, user_id: int, resource_id: int) -> None:
        with self._lock:
            database = self._read()
            favorites = database["tables"]["favorites"]["rows"]
            favorites[:] = [
                row for row in favorites
                if not (row["UserID"] == user_id and row["ResourceID"] == resource_id)
            ]
            self._write(database)

    def collections_for_user(self, user_id: int) -> list[dict[str, Any]]:
        collections = [row for row in self.rows("collection") if row.get("UserId") == user_id]
        return sorted(collections, key=lambda row: row["Name"].casefold())

    def collection_resource_ids(self, collection_ids: list[int], resource_id: int) -> list[int]:
        collection_id_set = set(collection_ids)
        return [
            row["CollectionID"]
            for row in self.rows("collection_member")
            if row["ResourceID"] == resource_id and row["CollectionID"] in collection_id_set
        ]

    def create_collection(self, user_id: int, name: str) -> dict[str, Any]:
        normalized_name = name.strip()
        if not normalized_name:
            raise ValueError("Collection name is required.")
        with self._lock:
            database = self._read()
            if user_id not in {row["UserID"] for row in database["tables"]["user"]["rows"]}:
                raise ValueError("Collection UserId must reference an existing user.")
            collection = {
                "id": database["next_ids"]["collection"],
                "Name": normalized_name,
                "Public": False,
                "UserId": user_id,
                "CreationDate": datetime.now().replace(microsecond=0).isoformat(sep=" "),
            }
            database["tables"]["collection"]["rows"].append(collection)
            database["next_ids"]["collection"] += 1
            self._write(database)
            return copy.deepcopy(collection)

    def add_resource_to_collection(self, user_id: int, collection_id: int, resource_id: int) -> bool:
        with self._lock:
            database = self._read()
            collection = next((
                row for row in database["tables"]["collection"]["rows"]
                if row["id"] == collection_id and row.get("UserId") == user_id
            ), None)
            if collection is None:
                raise ValueError("Collection does not belong to this user.")
            user = self._user_row(database["tables"], user_id)
            if resource_id not in {
                row["id"] for row in database["tables"]["resource"]["rows"]
                if self._can_view(row, user)
            }:
                raise ValueError("Resource does not exist.")
            members = database["tables"]["collection_member"]["rows"]
            if any(row["CollectionID"] == collection_id and row["ResourceID"] == resource_id for row in members):
                return False
            members.append({
                "id": database["next_ids"]["collection_member"],
                "CollectionID": collection_id,
                "ResourceID": resource_id,
                "Order": None,
                "Annotation": None,
            })
            database["next_ids"]["collection_member"] += 1
            self._write(database)
            return True

    def rename_collection(self, user_id: int, collection_id: int, name: str) -> dict[str, Any] | None:
        normalized_name = name.strip()
        if not normalized_name or len(normalized_name) > 255:
            raise ValueError("Collection name must contain 1 to 255 characters.")
        with self._lock:
            database = self._read()
            collection = next((
                row for row in database["tables"]["collection"]["rows"]
                if row["id"] == collection_id and row.get("UserId") == user_id
            ), None)
            if collection is None:
                return None
            collection["Name"] = normalized_name
            self._write(database)
            return copy.deepcopy(collection)

    def delete_collection(self, user_id: int, collection_id: int) -> bool:
        with self._lock:
            database = self._read()
            collections = database["tables"]["collection"]["rows"]
            collection = next((
                row for row in collections
                if row["id"] == collection_id and row.get("UserId") == user_id
            ), None)
            if collection is None:
                return False
            collections.remove(collection)
            database["tables"]["collection_member"]["rows"] = [
                row for row in database["tables"]["collection_member"]["rows"]
                if row["CollectionID"] != collection_id
            ]
            self._write(database)
            return True

    def remove_collection_item(self, user_id: int, collection_id: int, resource_id: int) -> bool:
        with self._lock:
            database = self._read()
            collection = next((
                row for row in database["tables"]["collection"]["rows"]
                if row["id"] == collection_id and row.get("UserId") == user_id
            ), None)
            if collection is None:
                raise ValueError("Collection does not belong to this user.")
            members = database["tables"]["collection_member"]["rows"]
            remaining = [
                row for row in members
                if not (row["CollectionID"] == collection_id and row["ResourceID"] == resource_id)
            ]
            if len(remaining) == len(members):
                return False
            database["tables"]["collection_member"]["rows"] = remaining
            self._write(database)
            return True

    # Moderation

    def rejection_reasons(self) -> list[dict[str, Any]]:
        return self.rows("rejection_reasons")

    @staticmethod
    def _require_moderator(tables: dict[str, Any], user_id: Any) -> dict[str, Any]:
        user = DataManager._user_row(tables, user_id)
        if user is None or user.get("UserType") not in MODERATOR_TYPES:
            raise PermissionError("Moderator access is required.")
        return user

    @staticmethod
    def _log_action(
        database: dict[str, Any],
        moderator_id: int,
        action: str,
        resource_id: int | None = None,
        reason: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        database["tables"]["moderation_action"]["rows"].append({
            "id": database["next_ids"]["moderation_action"],
            "ResourceID": resource_id,
            "ModeratorID": moderator_id,
            "Action": action,
            "Reason": reason,
            "Details": copy.deepcopy(details),
            "CreatedAt": _now(),
        })
        database["next_ids"]["moderation_action"] += 1

    @staticmethod
    def _mark_reviewed(resource: dict[str, Any], moderator_id: int, status: str) -> None:
        resource.update({"Status": status, "ReviewerId": moderator_id, "ReviewedAt": _now()})

    def moderation_actions(self) -> list[dict[str, Any]]:
        return self.rows("moderation_action")

    def moderation_queue(self, flag: str | None = None) -> list[dict[str, Any]]:
        """Unmoderated uploads oldest first, with uploader, flagged resources and linked works."""
        with self._lock:
            tables = self._read()["tables"]
        resources = {row["id"]: row for row in tables["resource"]["rows"]}
        users = {row["UserID"]: row for row in tables["user"]["rows"]}
        works = {row["id"]: row for row in tables["work"]["rows"]}
        items = []
        for row in sorted(resources.values(), key=lambda item: (item["UploadDate"], item["id"])):
            if row["Status"] != "unmoderated":
                continue
            flags = row.get("ModerationFlags") or []
            codes = {item.get("code") for item in flags}
            if flag == "none" and codes or flag not in {None, "none"} and flag not in codes:
                continue
            related_ids = []
            work_ids = []
            for item in flags:
                related_ids += [rid for rid in item.get("resource_ids", []) if rid not in related_ids]
                work_ids += [wid for wid in item.get("work_ids", []) if wid not in work_ids]
            uploader = users.get(row["UserID"])
            items.append(copy.deepcopy({
                "resource": row,
                "uploader": {"UserID": row["UserID"], "Name": uploader["Name"] if uploader else ""},
                "related_resources": [resources[rid] for rid in related_ids if rid in resources],
                "related_works": [self._work_with_aliases(tables, works[wid]) for wid in work_ids if wid in works],
                "work": self._work_with_aliases(tables, works[row["WorkID"]]) if row.get("WorkID") in works else None,
            }))
        return items

    @staticmethod
    def _resource_for_moderation(tables: dict[str, Any], resource_id: int) -> dict[str, Any] | None:
        return next((
            row for row in tables["resource"]["rows"]
            if row["id"] == resource_id and row["Status"] != "deleted"
        ), None)

    def approve_resource(
        self,
        resource_id: int,
        moderator_id: int,
        display_name: str | None = None,
        metadata_values: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        with self._lock:
            database = self._read()
            tables = database["tables"]
            self._require_moderator(tables, moderator_id)
            resource = self._resource_for_moderation(tables, resource_id)
            if resource is None:
                return None
            if resource["Status"] != "unmoderated":
                raise ModerationConflictError("Only unmoderated resources can be approved.")
            before = copy.deepcopy(resource)
            if display_name is not None:
                resource["DisplayName"] = display_name
            if metadata_values:
                resource["MetaData"] = self._merge_metadata(resource.get("MetaData"), metadata_values)
            self._mark_reviewed(resource, moderator_id, "approved")
            self._log_action(database, moderator_id, "approve", resource_id, details={"before": before})
            self._write(database)
            return copy.deepcopy(resource)

    def reject_resource(
        self, resource_id: int, moderator_id: int, reason_code: str, notes: str = "",
    ) -> dict[str, Any] | None:
        notes = self._flag_notes(notes)
        with self._lock:
            database = self._read()
            tables = database["tables"]
            self._require_moderator(tables, moderator_id)
            if not isinstance(reason_code, str) or not any(
                row["Code"] == reason_code for row in tables["rejection_reasons"]["rows"]
            ):
                raise ValueError("Choose a valid rejection reason.")
            resource = self._resource_for_moderation(tables, resource_id)
            if resource is None:
                return None
            if resource["Status"] not in {"unmoderated", "approved"}:
                raise ModerationConflictError("Only unmoderated or approved resources can be rejected.")
            previous_status = resource["Status"]
            resource.update({"RejectionReasonCode": reason_code, "RejectionNotes": notes or None})
            self._mark_reviewed(resource, moderator_id, "rejected")
            self._log_action(
                database, moderator_id, "reject", resource_id, reason_code,
                {"previous_status": previous_status, "notes": notes},
            )
            self._write(database)
            return copy.deepcopy(resource)

    def replace_resource(
        self, resource_id: int, replacement_id: int, moderator_id: int,
    ) -> dict[str, Any] | None:
        """Replaces a resource, moving its favorites, collection entries, downloads and missing metadata."""
        if resource_id == replacement_id:
            raise ValueError("A resource cannot replace itself.")
        with self._lock:
            database = self._read()
            tables = database["tables"]
            self._require_moderator(tables, moderator_id)
            old = self._resource_for_moderation(tables, resource_id)
            if old is None:
                return None
            new = self._resource_for_moderation(tables, replacement_id)
            if new is None:
                raise ValueError("replacement_id must reference an existing resource.")
            for resource in (old, new):
                if resource["Status"] not in {"unmoderated", "approved"}:
                    raise ModerationConflictError(
                        "Only unmoderated or approved resources can replace or be replaced."
                    )
            details = {
                "old": copy.deepcopy(old),
                "new": copy.deepcopy(new),
                "favorites": copy.deepcopy([
                    row for row in tables["favorites"]["rows"] if row["ResourceID"] in {resource_id, replacement_id}
                ]),
                "collection_members": copy.deepcopy([
                    row for row in tables["collection_member"]["rows"]
                    if row["ResourceID"] in {resource_id, replacement_id}
                ]),
            }

            favorites = tables["favorites"]["rows"]
            kept_favorites = {row["UserID"]: row for row in favorites if row["ResourceID"] == replacement_id}
            for favorite in [row for row in favorites if row["ResourceID"] == resource_id]:
                existing = kept_favorites.get(favorite["UserID"])
                if existing is None:
                    favorite["ResourceID"] = replacement_id
                else:
                    existing["FavoritedAt"] = min(existing["FavoritedAt"], favorite["FavoritedAt"])
                    favorites.remove(favorite)

            members = tables["collection_member"]["rows"]
            for member in [row for row in members if row["ResourceID"] == resource_id]:
                other = next((
                    row for row in members
                    if row["CollectionID"] == member["CollectionID"] and row["ResourceID"] == replacement_id
                ), None)
                if other is None:
                    member["ResourceID"] = replacement_id
                    continue
                keep, drop = (member, other) if member["id"] < other["id"] else (other, member)
                annotations = [text for text in (keep.get("Annotation"), drop.get("Annotation")) if text]
                keep["ResourceID"] = replacement_id
                keep["Annotation"] = "\n".join(annotations)[:255] or None
                members.remove(drop)

            new["DownloadCount"] = (new.get("DownloadCount") or 0) + (old.get("DownloadCount") or 0)
            old_metadata = old.get("MetaData") if isinstance(old.get("MetaData"), dict) else {}
            new_metadata = copy.deepcopy(new.get("MetaData")) if isinstance(new.get("MetaData"), dict) else {}
            for name, value in old_metadata.items():
                if name not in {"OCR", "FileHash"} and name not in new_metadata:
                    new_metadata[name] = copy.deepcopy(value)
            new["MetaData"] = new_metadata
            if new.get("WorkID") is None:
                new["WorkID"] = old.get("WorkID")
            if new["Status"] == "unmoderated":
                self._mark_reviewed(new, moderator_id, "approved")
            old["ReplacedBy"] = replacement_id
            self._mark_reviewed(old, moderator_id, "replaced")
            self._log_action(database, moderator_id, "replace", resource_id, details=details)
            self._write(database)
            return copy.deepcopy(new)

    def link_resource_work(
        self, resource_id: int, work_id: int | None, moderator_id: int,
    ) -> dict[str, Any] | None:
        with self._lock:
            database = self._read()
            tables = database["tables"]
            self._require_moderator(tables, moderator_id)
            resource = self._resource_for_moderation(tables, resource_id)
            if resource is None:
                return None
            if work_id is not None and not any(row["id"] == work_id for row in tables["work"]["rows"]):
                raise ValueError("work_id must reference an existing work.")
            previous = resource.get("WorkID")
            resource["WorkID"] = work_id
            self._log_action(
                database, moderator_id, "link_work", resource_id,
                details={"previous_work_id": previous, "work_id": work_id},
            )
            self._write(database)
            return copy.deepcopy(resource)

    # Works

    @staticmethod
    def _work_with_aliases(tables: dict[str, Any], work: dict[str, Any]) -> dict[str, Any]:
        return {
            **copy.deepcopy(work),
            "aliases": copy.deepcopy([row for row in tables["work_alias"]["rows"] if row["WorkID"] == work["id"]]),
        }

    @staticmethod
    def _work_text(value: Any, field: str, limit: int, required: bool) -> str:
        text = value.strip() if isinstance(value, str) else None
        if text is None or len(text) > limit or (required and not text):
            qualifier = f"1 to {limit}" if required else f"at most {limit}"
            raise ValueError(f"{field} must contain {qualifier} characters.")
        return text

    @classmethod
    def _alias_values(cls, name: Any, language: Any) -> tuple[str, str, str | None]:
        name = cls._work_text(name, "Alias name", 255, True)
        normalized = normalize_title(name)
        if not normalized:
            raise ValueError("Alias name must contain letters or digits.")
        if language is not None:
            language = cls._work_text(language, "Alias language", 64, False) or None
        return name, normalized, language

    @staticmethod
    def _append_alias(
        database: dict[str, Any], work_id: int, name: str, normalized: str, language: str | None,
    ) -> dict[str, Any] | None:
        aliases = database["tables"]["work_alias"]["rows"]
        if any(row["WorkID"] == work_id and row["NormalizedName"] == normalized for row in aliases):
            return None
        alias = {
            "id": database["next_ids"]["work_alias"],
            "WorkID": work_id,
            "Name": name,
            "NormalizedName": normalized,
            "Language": language,
        }
        aliases.append(alias)
        database["next_ids"]["work_alias"] += 1
        return alias

    def list_works(self, query: str = "") -> list[dict[str, Any]]:
        normalized = normalize_title(query or "")
        with self._lock:
            tables = self._read()["tables"]
        works = []
        for work in tables["work"]["rows"]:
            item = self._work_with_aliases(tables, work)
            names = [normalize_title(work["Name"])] + [alias["NormalizedName"] for alias in item["aliases"]]
            if not normalized or any(normalized in name for name in names):
                works.append(item)
        return sorted(works, key=lambda item: (item["Name"].casefold(), item["id"]))

    def get_work(self, work_id: int) -> dict[str, Any] | None:
        with self._lock:
            tables = self._read()["tables"]
        work = next((row for row in tables["work"]["rows"] if row["id"] == work_id), None)
        return self._work_with_aliases(tables, work) if work else None

    def create_work(
        self,
        moderator_id: int,
        name: str,
        description: str = "",
        metadata_values: dict[str, Any] | None = None,
        aliases: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        name = self._work_text(name, "Name", 255, True)
        description = self._work_text(description, "Description", 2000, False)
        if aliases is not None and not isinstance(aliases, list):
            raise ValueError("aliases must be a list.")
        alias_values = [
            self._alias_values(item.get("name"), item.get("language")) if isinstance(item, dict)
            else self._alias_values(None, None)
            for item in aliases or []
        ]
        with self._lock:
            database = self._read()
            self._require_moderator(database["tables"], moderator_id)
            work = {
                "id": database["next_ids"]["work"],
                "Name": name,
                "Description": description,
                "MetaData": self._merge_metadata(None, metadata_values or {}) or None,
                "CreatedAt": _now(),
            }
            database["tables"]["work"]["rows"].append(work)
            database["next_ids"]["work"] += 1
            for values in alias_values:
                self._append_alias(database, work["id"], *values)
            self._log_action(database, moderator_id, "create_work", details={"work_id": work["id"]})
            self._write(database)
            return self._work_with_aliases(database["tables"], work)

    def update_work(
        self,
        work_id: int,
        moderator_id: int,
        name: str | None = None,
        description: str | None = None,
        metadata_values: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        if name is not None:
            name = self._work_text(name, "Name", 255, True)
        if description is not None:
            description = self._work_text(description, "Description", 2000, False)
        with self._lock:
            database = self._read()
            tables = database["tables"]
            self._require_moderator(tables, moderator_id)
            work = next((row for row in tables["work"]["rows"] if row["id"] == work_id), None)
            if work is None:
                return None
            before = copy.deepcopy(work)
            if name is not None:
                work["Name"] = name
            if description is not None:
                work["Description"] = description
            if metadata_values:
                work["MetaData"] = self._merge_metadata(work.get("MetaData"), metadata_values) or None
            self._log_action(database, moderator_id, "update_work", details={"work_id": work_id, "before": before})
            self._write(database)
            return self._work_with_aliases(tables, work)

    def add_work_alias(
        self, work_id: int, moderator_id: int, name: str, language: str | None = None,
    ) -> dict[str, Any] | None:
        values = self._alias_values(name, language)
        with self._lock:
            database = self._read()
            tables = database["tables"]
            self._require_moderator(tables, moderator_id)
            if not any(row["id"] == work_id for row in tables["work"]["rows"]):
                return None
            alias = self._append_alias(database, work_id, *values)
            if alias is None:
                raise ModerationConflictError("This work already has that alias.")
            self._log_action(database, moderator_id, "add_alias", details={"work_id": work_id, "alias": alias})
            self._write(database)
            return copy.deepcopy(alias)

    def remove_work_alias(self, work_id: int, alias_id: int, moderator_id: int) -> bool:
        with self._lock:
            database = self._read()
            tables = database["tables"]
            self._require_moderator(tables, moderator_id)
            aliases = tables["work_alias"]["rows"]
            alias = next((row for row in aliases if row["id"] == alias_id and row["WorkID"] == work_id), None)
            if alias is None:
                return False
            aliases.remove(alias)
            self._log_action(database, moderator_id, "remove_alias", details={"work_id": work_id, "alias": alias})
            self._write(database)
            return True

    def merge_works(self, source_id: int, into_id: int, moderator_id: int) -> dict[str, Any] | None:
        """Moves a work's resources and aliases into another work, keeps its name as an alias, then deletes it."""
        if source_id == into_id:
            raise ValueError("A work cannot be merged into itself.")
        with self._lock:
            database = self._read()
            tables = database["tables"]
            self._require_moderator(tables, moderator_id)
            works = tables["work"]["rows"]
            source = next((row for row in works if row["id"] == source_id), None)
            target = next((row for row in works if row["id"] == into_id), None)
            if source is None:
                return None
            if target is None:
                raise ValueError("into_id must reference an existing work.")
            details = {"source": copy.deepcopy(self._work_with_aliases(tables, source)), "resource_ids": []}
            for resource in tables["resource"]["rows"]:
                if resource.get("WorkID") == source_id:
                    resource["WorkID"] = into_id
                    details["resource_ids"].append(resource["id"])
            source_aliases = [row for row in tables["work_alias"]["rows"] if row["WorkID"] == source_id]
            tables["work_alias"]["rows"] = [row for row in tables["work_alias"]["rows"] if row["WorkID"] != source_id]
            source_name = normalize_title(source["Name"])
            if source_name and source_name != normalize_title(target["Name"]):
                self._append_alias(database, into_id, source["Name"], source_name, None)
            for alias in source_aliases:
                if alias["NormalizedName"] != normalize_title(target["Name"]):
                    self._append_alias(database, into_id, alias["Name"], alias["NormalizedName"], alias["Language"])
            works.remove(source)
            self._log_action(database, moderator_id, "merge_work", details={**details, "into_id": into_id})
            self._write(database)
            return self._work_with_aliases(tables, target)
