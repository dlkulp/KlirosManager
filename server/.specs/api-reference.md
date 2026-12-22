# Kliros Manager Backend API

Reference for the current Flask PoC in `server/app.py`. The dependency-free TypeScript client and request/response DTOs are in [api-client.ts](api-client.ts). Field casing matches the wire format, including `UserID`, collection `UserId`, and response and update request `metadata`.

## Transport and Authentication

- Base URL: the running app origin, by default `http://127.0.0.1:5000`. Paths below include `/api`; do not append `/api` to the client's `baseUrl`.
- Responses are JSON except file, download, and thumbnail responses, which are binary.
- Login is a demo session, not real identity-provider authentication: `POST /api/login` takes `{"email": "..."}` and signs in the user with that email (trimmed, case-insensitive) without a password. Non-JSON bodies and values without `@` return 400; unknown emails return 401. By default, fresh databases seed `admin@kliros.invalid` (admin), `mod@kliros.invalid` (moderator), and `user@kliros.invalid` (regular). Setting `initial_admin_email` replaces those demo accounts on fresh databases. Logout takes no request body.
- Flask uses a session cookie, not a bearer token. The wrapper sends `credentials: "include"`; a native/mobile client must maintain an equivalent cookie jar through its fetch adapter.
- `/api/*` allows credentialed CORS from the `cors_allowed_origins` array in `settings.json`; the default entries are `http://localhost:5173` and `http://127.0.0.1:5173`. The optional `CORS_ALLOWED_ORIGINS` environment variable overrides the array with a comma-separated list; Flask app config can also override it. Entries must be exact origins (scheme/host/port); wildcard values are ignored or rejected by settings validation. Allowed origins receive GET/POST/PUT/PATCH/DELETE/OPTIONS, `Content-Type`/`Authorization` request headers, exposed `Content-Disposition`/`ETag`/`Last-Modified`, and a 600-second preflight cache. Denied origins receive no allow-origin header. `OPTIONS` is handled by Flask's automatic route preflight. Restart Flask after changing settings.
- The TypeScript client sends `credentials: "include"`; cross-origin browser clients must retain/send Flask's session cookie. Different localhost ports work with `SameSite=Lax`. For a cross-site HTTPS frontend, set `SESSION_COOKIE_SAMESITE=None` and `SESSION_COOKIE_SECURE=true`; third-party cookie blocking may still require same-site hosting or a reverse proxy.
- JSON mutations use `Content-Type: application/json`. Import uses multipart form data; let fetch set the multipart boundary.
- IDs are integers. Returned URLs are server-relative, including some legacy URLs in import responses; resolve against the backend origin, not a separately hosted frontend origin.
- DTOs provide compile-time typing, not runtime schema validation. Metadata is flexible JSON, and metadata definitions/options should be read from responses rather than hard-coded.

## Endpoint Index

Successful responses use HTTP 200 except flag-report, work, and alias creation, which use HTTP 201. `Auth` means a signed-in cookie session is required; `Moderator` means a moderator or admin.

| Method | Path | Auth | Request | Response DTO |
| --- | --- | --- | --- | --- |
| GET | `/api/session` | No | None | `SessionResponseDto` |
| POST | `/api/login` | No | `LoginRequestDto` JSON | `LoginResponseDto` |
| POST | `/api/logout` | No | None | `LogoutResponseDto` |
| GET | `/api/latest` or `/api/latest/{count}` | No | Optional non-negative integer count; defaults to 3, capped at 10 | `LatestResponseDto` |
| GET | `/api/search` | No | `SearchRequestDto` as query parameters | `SearchResponseDto` |
| GET | `/api/search/facets` | No | None | `SearchFacetsResponseDto` |
| GET | `/api/profile` | Yes | None | `ProfileResponseDto` |
| GET | `/api/profile/{id}` | No | User ID | `PublicProfileResponseDto` or `ProfileResponseDto` for the signed-in owner |
| GET | `/api/profile/{email}` | No | Email address | `PublicProfileResponseDto` or `ProfileResponseDto` for the signed-in owner |
| PATCH | `/api/profile` | Yes | `UpdateProfileRequestDto` JSON | `UpdateProfileResponseDto` |
| GET | `/api/site/metadata` | No | None | `SiteMetadataResponseDto` |
| GET | `/api/library/{id}` | No | Resource ID | `ResourceDetailResponseDto` |
| PATCH | `/api/library/{id}` | Yes | `UpdateResourceRequestDto` JSON | `UpdateResourceResponseDto` |
| DELETE | `/api/library/{id}` | Yes | Resource ID; no body | `DeleteResourceResponseDto` |
| POST | `/api/library/{id}/favorite` | Yes | Resource ID; no body | `FavoriteResponseDto` |
| DELETE | `/api/library/{id}/favorite` | Yes | Resource ID; no body | `UnfavoriteResponseDto` |
| POST | `/api/library/{id}/collections` | Yes | `ResourceCollectionRequestDto` JSON | `ResourceCollectionResponseDto` |
| PATCH | `/api/profile/collections/{collectionId}` | Yes | `RenameCollectionRequestDto` JSON | `RenameCollectionResponseDto` |
| DELETE | `/api/profile/collections/{collectionId}` | Yes | Collection ID; no body | `DeleteCollectionResponseDto` |
| DELETE | `/api/profile/collections/{collectionId}/items/{resourceId}` | Yes | IDs; no body | `RemoveCollectionItemResponseDto` |
| PATCH | `/api/admin/users/{userId}/type` | Admin | `UpdateUserTypeRequestDto` JSON | `UpdateUserTypeResponseDto` |
| PATCH | `/api/admin/users/{email}/type` | Admin | `UpdateUserTypeRequestDto` JSON | `UpdateUserTypeResponseDto` |
| GET | `/api/flag-report-reasons` | No | None | `FlagReportReasonsResponseDto` |
| POST | `/api/library/{id}/flags` | No | `CreateFlagReportRequestDto` JSON | `CreateFlagReportResponseDto` (201) |
| GET | `/api/admin/flag-reports` | Admin | Optional `status` query: `pending` (default) or `resolved` | `FlagReportsResponseDto` |
| PATCH | `/api/admin/flag-reports/{reportId}/notes` | Admin | `SaveFlagReportNotesRequestDto` JSON | `FlagReportResponseDto` |
| PATCH | `/api/admin/flag-reports/{reportId}/resolve` | Admin | `ResolveFlagReportRequestDto` JSON | `FlagReportResponseDto` |
| GET | `/api/moderation/queue` | Moderator | Optional `flag` query (a flag code or `none`) | `ModerationQueueResponseDto` |
| GET | `/api/moderation/rejection-reasons` | Moderator | None | `RejectionReasonsResponseDto` |
| POST | `/api/moderation/resources/{id}/approve` | Moderator | `ApproveResourceRequestDto` JSON | `ModeratedResourceResponseDto` |
| POST | `/api/moderation/resources/{id}/reject` | Moderator | `RejectResourceRequestDto` JSON | `ModeratedResourceResponseDto` |
| POST | `/api/moderation/resources/{id}/replace` | Moderator | `ReplaceResourceRequestDto` JSON | `ModeratedResourceResponseDto` (the replacement) |
| PUT | `/api/moderation/resources/{id}/work` | Moderator | `LinkResourceWorkRequestDto` JSON | `ModeratedResourceResponseDto` |
| GET | `/api/works` | No | Optional `q` query | `WorksResponseDto` |
| GET | `/api/works/{workId}` | No | Work ID | `WorkDetailResponseDto` |
| POST | `/api/works` | Moderator | `CreateWorkRequestDto` JSON | `WorkResponseDto` (201) |
| PATCH | `/api/works/{workId}` | Moderator | `UpdateWorkRequestDto` JSON | `WorkResponseDto` |
| POST | `/api/works/{workId}/aliases` | Moderator | `AddWorkAliasRequestDto` JSON | `WorkAliasResponseDto` (201) |
| DELETE | `/api/works/{workId}/aliases/{aliasId}` | Moderator | IDs; no body | `DeleteWorkAliasResponseDto` |
| POST | `/api/works/{workId}/merge` | Moderator | `MergeWorkRequestDto` JSON | `WorkResponseDto` (the surviving work) |
| POST | `/api/library/import/check` | Yes | `ImportCheckRequestDto` as multipart | `ImportCheckResponseDto` |
| GET | `/api/library/{id}/file` | No | Resource ID | Binary original; `BinaryResponseDto` in wrapper |
| GET | `/api/library/{id}/download` | No | Resource ID | Binary attachment; `BinaryResponseDto` in wrapper |
| GET | `/api/library/{id}/thumbnail` | No | Resource ID | PNG at height 300; `BinaryResponseDto` in wrapper |
| GET | `/api/library/{id}/thumbnail/{height}` | No | Height 300 or 600 | PNG; `BinaryResponseDto` in wrapper |

## Response Models

Full TypeScript declarations are in [api-client.ts](api-client.ts).

| DTO | Fields / Meaning |
| --- | --- |
| `UserDto` | `UserID`, `Name`, `Email`, `JoinedAt` (local date/time string, no timezone), `UserType` (`regular`, `moderator`, `admin`) |
| `SessionResponseDto` | `{logged_in: true, user: UserDto}` or `{logged_in: false, user: null}` |
| `ResourceDto` | Visible resource fields `id`, `DisplayName`, `OriginalName`, `ParentID`, `Source`, `UserID`, `UploadDate` (local `YYYY-MM-DD HH:MM:SS`, set when the score is imported), `Status` (`unmoderated`, `approved`, `rejected`, `replaced`, `deleted`), `ReviewerId`, `ReviewedAt`, `ReplacedBy`, `WorkID`, `RejectionReasonCode`, `RejectionNotes`, `VisualHash`, `FileHash`; optional `DownloadCount`; derived `title`, `thumbnail_url`, `thumbnail_srcset`, `thumbnail_sizes`, `detail_url`, `api_url`. Raw `MetaData` and internal `ModerationFlags` are omitted |
| `ResourceWithMetadataDto` | `ResourceDto` plus `metadata: Record<string, string>` |
| `LatestResponseDto` | `recent_works: ResourceWithMetadataDto[]`, visible resources in descending ID order |
| `SearchResponseDto` | `results: SearchResourceDto[]`, `total`, `page`, `page_size`, `page_count` |
| `SearchResourceDto` | `ResourceWithMetadataDto` plus `uploaded_at` and `popularity` |
| `SearchFacetsResponseDto` | `facets: Record<string, string[]>`, searchable metadata fields and their choices |
| `CollectionDto` | `id`, `Name`, `Public`, `UserId`, `CreationDate` |
| `PublicProfileResponseDto` | `user` with `UserID`, `Name`, `JoinedAt`, `UserType` (no `Email`), `initials`, `uploads: ResourceWithMetadataDto[]`; no `favorites` or `collections` keys |
| `ProfileResponseDto` | Owner response: public profile fields plus `user.Email`, `favorites: ResourceWithMetadataDto[]`, `collections`; each collection adds `items: ResourceWithMetadataDto[]`. Owner `uploads` are `OwnerUploadDto` (adds `status_message`) |
| `OwnerUploadDto` | `ResourceWithMetadataDto` plus `status_message`: `Waiting for moderator review.`, `Rejected: <reason>. <notes>`, `Replaced by score #<id>.`, or null for approved uploads |
| `UpdateProfileResponseDto` | `user: UserDto`, the updated current user |
| `SiteMetadataResponseDto` | `metadata_fields: MetadataDefinitionDto[]` |
| `MetadataDefinitionDto` | `id`, `Name`, `Type`, `Options` (string array or null), `Core`, `Extracted`, `Searchable`, optional `Required` |
| `MetadataFieldDto` | Metadata definition plus `value: string` |
| `ResourceDetailResponseDto` | `resource`, `original_name`, `uploader` (`Name`, `JoinedAt`, and, for known users, `UserID` and `UserType`; never `Email`), `uploader_initials`, `is_favorite`, `ocr`, `metadata`, `file_url`, `download_url` |
| `OcrDto` | `status` (`success`, `unavailable`, `error`), `text`, `message`; when a notation-software extractor read the PDF, also `source` (e.g. `musescore`), `title`, and `lyrics` (one string per verse). Detail's `ocr` may be empty when absent |
| `RankedMatchDto` | `resource_id`, `title`, `original_name`, `composer`, nullable `hamming_distance`, `title_similarity`, `composer_similarity`, numeric `confidence`, `detail_url`, `preview_url` |
| `FlagReportReasonDto` | `Code`, `DisplayMessage`; reason codes and user-facing labels come from `flag_report_reasons` |
| `FlagReportDto` | `id`, `ResourceID`, nullable reporter `UserID`, `ReasonCode`, `Notes`, `CreationDate`, nullable `ResolutionDate`, `IsSustained`, nullable `ResolutionUserID`, `ResolutionNotes` |
| `FlagReportReviewDto` | `FlagReportDto` plus `reason: FlagReportReasonDto`, `resource: ResourceWithMetadataDto` (includes `thumbnail_url` and `detail_url`), and nullable `reporter` and `resolver` (`UserID`, `Name`) |
| `FlagReportsResponseDto` | `flag_reports: FlagReportReviewDto[]`; pending reports oldest first, resolved reports most recently resolved first |
| `ModerationFlagDto` | Import-time review hint, discriminated by `code`: `not_sheet_music` (`hamming_distance`, `reference_image`), `near_duplicate` (`resource_ids`), `no_text`, or `title_match` (`resource_ids`, `work_ids`) |
| `ModerationQueueItemDto` | `resource: ResourceWithMetadataDto`, `flags: ModerationFlagDto[]`, `uploader` (`UserID`, `Name`), `related_resources` (resources named by flags, any status), `related_works`, nullable linked `work` |
| `WorkDto` | `id`, `Name`, `Description`, `CreatedAt`, `metadata` (display map), `aliases: {id, Name, Language}[]` |
| `RejectionReasonDto` | `Code`, `DisplayMessage` from `rejection_reasons` |
| `BinaryResponseDto` | Client-side envelope: `body: Blob`, `content_type`, `content_disposition`; these are not server JSON fields |

Nullable resource fields follow the local database schema; thumbnail URLs/srcset are null when the source file is absent. `Source` exposes a backend-local path, not a URL clients should fetch. Resource views in latest, profiles, search, detail, and imports omit the stored `MetaData` field. Latest works, profile uploads/favorites/collection items, search results, created imports, and detail's top-level `metadata` use the same flat string-valued display map, excluding `OCR` and `FileHash`. Detail's nested `resource` remains a `ResourceDto`; its metadata is supplied separately. The display map unwraps `value` wrappers before string conversion, JSON-encodes top-level arrays, converts bare null to an empty string, and stringifies other values. Missing or null stored `MetaData` produces `{}`; the stored data is unchanged. Detail exposes OCR separately in `ocr`. The detail endpoint's `uploader` excludes `Email`; known uploaders include `UserID`, `Name`, `JoinedAt`, and `UserType`, while unknown uploaders fall back to `{Name: "Unknown user", JoinedAt: ""}`. File type detection (PDF vs image) is determined client-side by checking the file extension.

`GET /api/library` has been removed and returns 404. Use paginated `GET /api/search` to browse the library; the client exposes `search()` instead of `getLibrary()`. The PoC links library browsing to `/search`; `/library` no longer serves a page.

`GET /api/latest` returns up to three works; `/api/latest/{count}` returns up to the requested count, capped at 10. Zero returns an empty list. Negative or non-integer path values return 404. The wrapper exposes `getLatest(count?, options?)`.

## Search

| Query Parameter | Default | Behavior |
| --- | --- | --- |
| `q` | Empty | Trimmed, case-insensitive substring match across derived title, original filename, and all metadata values, including non-searchable fields |
| `filters` | `{}` | JSON-encoded object, e.g. `{"Service":"Vespers","Language":"English"}`; selected fields combine with AND; values use case-insensitive exact matching |
| `page` | `1` | Minimum 1; clamped to the last available page; empty results still return page 1 |
| `page_size` | `24` | Allowed values: 24, 48, 96; other values fall back to 24 |
| `sort` | `uploaded` | `uploaded`, `popularity`, or `name`; unknown values fall back to `uploaded` |

Malformed/non-object `filters` returns 400. Unknown/non-searchable filter names, non-string values, and blank values are ignored. If either numeric pagination parameter is not an integer, both reset to their defaults.

Fetch `GET /api/search/facets` separately for metadata filter choices; `/api/search` does not return or compute facets. Facets include only definitions with `Searchable: true`; configured options retain their order, followed by distinct stored values from visible resources, deduplicated case-insensitively against existing choices. Facets cover the whole visible library, not just the filtered page; some can be empty.

Upload sorting uses source-file modification time in epoch seconds, falling back to resource ID. Popularity uses numeric download count when present, otherwise favorites count. Name sorting is ascending/case-insensitive; popularity/upload sorts are descending. An empty result has `total: 0`, `page_count: 0`, `page: 1`, and `results: []`.

## Profile, Favorites, and Collections

`GET /api/profile` defaults to the current user and returns 401 when not signed in, including sessions for deleted users. `GET /api/profile/{id}` and `GET /api/profile/{email}` look up a user by numeric ID or case-insensitive email without requiring login and return 404 if that user does not exist.

Both routes return the requested user's profile and uploads, sorted by descending resource ID. Other viewers see only approved uploads; the owner sees every non-deleted upload, including unmoderated, rejected, and replaced ones, each with a `status_message`. Only a signed-in user requesting their own profile receives their email, favorites, and collections. For guests, invalid sessions, and other-user requests, the `Email` field and the `favorites` and `collections` keys are omitted entirely, regardless of collection `Public` flags.

Owner favorites sort by `FavoritedAt` descending; collections sort by name; collection items sort by membership ID. The profile payload omits favorite timestamps and collection-member order/annotation fields. The TypeScript client preserves `getProfile()` and `getProfile(options)` for the owner response; `getProfile(userIdOrEmail, options)` returns the public or owner response according to the session.

- Profile PATCH uses `{name}` to set the current user's display name and returns `{user: UserDto}`. A trimmed nonempty name of at most 255 characters is required. Invalid names return 400; logged-out requests return 401; a missing current user returns 404.
- Favorite POST toggles and returns `{is_favorite: boolean}`. It is not safe to blindly retry.
- Favorite DELETE is idempotent and returns `{is_favorite: false}`. It removes only the current user's favorite, not the score or other users' favorites.
- Collection POST either uses `{collection_id, action?: "add" | "remove"}` or creates and populates a new collection with `{new_collection_name, action?: "add"}`. Default action is `add`; new collections are private.
- Collection POST returns `{collection, collection_id, is_public, added, changed}`. Re-adding an existing member yields `added: false, changed: false`. Removal always has `added: false`; `changed` indicates an actual removal. Invalid action/collection/new-name combinations return 400.
- Rename uses `{name}` and returns `{collection: CollectionDto}`. A trimmed nonempty name of at most 255 characters is required. Invalid names return 400; unowned/missing collections return 404.
- Delete collection returns `{deleted: true, collection_id}` and removes memberships, not scores. Unowned/missing collections return 404.
- Delete collection item returns `{removed: boolean, resource_id}`. Missing membership is not an error (`removed: false`); unowned/missing collection returns 404.

Collection authorization is ownership-based regardless of `Public`. There are no standalone create/list collection APIs: use profile to list, and resource collection POST to create and add a work.

## User Types

The SQL and JSON schemas use a `UserType` enum with `regular`, `moderator`, and `admin`; new database users default to `regular`, while the seeded `Local Admin` is `admin`. Existing JSON database schema-version-7 accounts migrate to `regular`, except user ID 1, which remains/becomes `admin`.

`PATCH /api/admin/users/{userId}/type` also accepts a case-insensitive email address in place of the numeric ID. Both routes accept `{"user_type":"moderator"}` or `{"user_type":"regular"}` and return `{ "user_id": number, "user_type": "regular" | "moderator" }`. Only a signed-in admin can call them. Anonymous requests return 401, signed-in non-admin requests return 403, unknown users return 404, and invalid input returns 400. Neither route can demote an admin or grant admin status.

The TypeScript client's `updateUserType(userIdOrEmail, request, options)` accepts either identifier.

## Flag Reports

Each report has one reason. `GET /api/flag-report-reasons` is public and returns `{reasons: [{Code, DisplayMessage}]}`. Starter codes are `copyright`, `inappropriate`, `not_church_music`, `metadata_mismatch`, `duplicate`, and `other`. Clients should use the table's display messages rather than hard-code labels or a closed list of codes. There is no reason-management API.

`POST /api/library/{id}/flags` accepts:

```json
{"reason": "copyright", "notes": "Please verify the sharing rights."}
```

It returns HTTP 201 with `{flag_report_id: number}`. Anonymous reports store `UserID: null`; signed-in reports use the session user, never a client-supplied ID. An invalid/deleted-user session is treated as anonymous. No reporter or resolution details are exposed by this public response. Missing/deleted resources return 404. Missing or unknown reasons, non-object JSON, and invalid notes return 400. `notes` is optional (default `""`), must be a string of at most 2000 characters, and is trimmed before storage. Multiple reports may target the same resource; this write should not be blindly retried.

`GET /api/admin/flag-reports?status=pending` (the default) returns unresolved reports, ordered by `CreationDate` ascending and then report `id` ascending for ties. `?status=resolved` returns resolved reports, most recent `ResolutionDate` first (then higher `id`). Any other `status` returns 400. Each entry includes the report, its reason/display message, the resource view with display metadata, thumbnail and detail URL, and `reporter`/`resolver` (`{UserID, Name}`, or `null` for anonymous reporters and unresolved reports). Reports remain listed even if their score is later soft-deleted; the resource's `Status` is included. The list does not expose raw resource `MetaData`.

`PATCH /api/admin/flag-reports/{reportId}/notes` saves draft admin notes on a pending report without resolving it:

```json
{"resolution_notes": "Corrected the composer; checking the arrangement."}
```

`resolution_notes` is required, must be a string of at most 2000 characters, and is trimmed. It returns `{flag_report: FlagReportDto}` with `ResolutionDate` still `null`. A resolved report returns 409.

`PATCH /api/admin/flag-reports/{reportId}/resolve` accepts:

```json
{"is_sustained": true, "resolution_notes": "The concern was confirmed."}
```

`is_sustained` must be a JSON boolean. `resolution_notes` is optional; when present it must be a string of at most 2000 characters (not `null`) and is trimmed. When omitted, notes saved with the notes endpoint are kept. The server records `ResolutionDate`, `ResolutionUserID` from the admin session, `IsSustained`, and `ResolutionNotes`, returning `{flag_report: FlagReportDto}`. It does **not** modify, delete, or hide the score; admins edit metadata or delete from the score's detail page. Resolved reports are retained for history; repeated resolution returns 409 without overwriting the first decision. Missing report IDs return 404. Unresolved reports start with `IsSustained: false`; `ResolutionDate: null`, not the boolean, identifies them as pending.

All admin flag endpoints return 401 without a valid session and 403 for regular users and moderators. The client exposes `getFlagReportReasons()`, `reportResource(id, request)`, `getFlagReports(status)`, `saveFlagReportNotes(id, request)`, and `resolveFlagReport(id, request)`. The vanilla-JS detail page's **Report to Moderator** dialog works for guests, loads these reason labels, submits the report, and shows confirmation only after a successful response. Errors retain the draft for retry.

Admins review flags at `/admin/flags` (linked as **Flags** in the account controls for admins only). The **Pending** tab shows each report with the score's thumbnail and title (both open the detail page in a new tab), the score's status, the reason, the reporter (or "Anonymous"), the report date and notes, plus an admin-notes box with **Save notes**, **Sustain** and **Dismiss**. Each pending card also has a **Combine into score** control. It takes the number of the score to keep, calls `POST /api/moderation/resources/{id}/replace` with `{replacement_id}` (both scores must be `unmoderated` or `approved`, otherwise 409), and then saves the notes with "Combined into score #N." appended. The flag stays pending until the admin sustains or dismisses it. The **Resolved** tab shows the decision, resolving admin, date and notes.

## Resource Status and Visibility

Every resource has one `Status`. New imports start `unmoderated`, except imports by moderators and admins, which start `approved`.

| Viewer | Can open (detail, file, download, thumbnail) |
| --- | --- |
| Anyone | `approved` |
| The uploader | Their own `unmoderated` uploads; thumbnails also for their `rejected` and `replaced` uploads |
| Moderators and admins | Every status except `replaced` (thumbnails include `replaced`) |

Search, facets, latest works, work detail, and other users' profiles list `approved` resources only. Everything else returns 404. `replaced` resources redirect: `GET /library/{id}` and `GET /api/library/{id}` return 301 to the end of the `ReplacedBy` chain. DELETE sets `Status: "deleted"`.

## Moderation

All moderation endpoints require a moderator or admin: 401 when signed out, 403 for regular users. Every change is recorded in the `moderation_action` log with the moderator and enough detail to review it.

- `GET /api/moderation/queue` lists `unmoderated` resources, oldest (lowest id) first. `?flag=<code>` keeps items with that flag; `?flag=none` keeps items with no flags.
- `approve` accepts optional `DisplayName` (1–255 characters after trimming) and `metadata` (defined fields only; merged like the metadata PATCH). Only `unmoderated` resources can be approved; others return 409.
- `reject` requires a `reason` code from `GET /api/moderation/rejection-reasons` and optional `notes` (string, at most 2000 characters). Only `unmoderated` resources can be rejected.
- `replace` on `{id}` with `{replacement_id}` marks `{id}` as `replaced` and points `ReplacedBy` at the replacement. Both must be `unmoderated` or `approved` (409 otherwise). Favorites and collection entries move to the replacement (merging duplicates), download counts are added together, metadata fields the replacement lacks are copied, the work link is inherited when the replacement has none, and an unmoderated replacement is approved. The response is the replacement.
- `PUT .../work` with `{work_id}` links the resource to a work, or unlinks it with `null`. Unknown work IDs return 400.

Missing or deleted resources return 404; invalid input returns 400.

### Import flags

Uploads are no longer rejected for looking unlike sheet music or for matching an existing first page. Instead the import stores review flags (`ModerationFlagDto`) on the resource for the moderation queue; they are not returned by the import response. Only an exact SHA-256 file match stops an import. `invalid_hamming_distance` in `settings.json` may be `-1` to skip the sheet-music reference check.

## Works

A work is the piece of music; resources are scores of it. Reads are public; writes require a moderator.

- `GET /api/works?q=` lists works whose name or an alias contains `q`, compared as normalized titles (the same normalization as import title matching). `GET /api/works/{id}` returns the work and its approved resources.
- `POST /api/works` accepts `{name, description?, metadata?, aliases?: [{name, language?}]}`. Names are 1–255 characters, descriptions at most 2000.
- `PATCH /api/works/{id}` updates any of `name`, `description`, and `metadata`.
- Aliases: `POST .../aliases` with `{name, language?}`; a name whose normalized form is already an alias of the work returns 409. `DELETE .../aliases/{aliasId}` removes one.
- `POST /api/works/{id}/merge` with `{into_id}` moves resources and aliases into `into_id`, adds the merged work's name as an alias, deletes the merged work, and returns the surviving work.

## Metadata Definitions

`GET /api/site/metadata` returns the centralized metadata field definitions available for all resources:

```json
{
  "metadata_fields": [
    {
      "id": 1,
      "Name": "Service",
      "Type": "select",
      "Options": ["Vespers", "Matins", "Divine Liturgy"],
      "Core": true,
      "Extracted": false,
      "Searchable": true,
      "Required": false
    }
  ]
}
```

All `Options` are strings or null. The `Type` field describes the expected value kind but is not enforced by the backend; the client determines how to display and validate metadata. `Core`, `Extracted`, and `Searchable` fields indicate the nature of each definition; `Required` is optional.

## Import and Metadata Update

Import-check is a **write operation**, not a preview. It validates and compares the file, then stores a resource immediately unless the exact file already exists. Review/save is a subsequent PATCH; there is no transaction spanning both requests.

Send multipart field `file` with its original filename. Extensions: `.pdf`, `.png`, `.jpg`, `.jpeg`, `.tif`, `.tiff`, `.bmp`, `.webp`, `.gif`. Filename must be at most 255 characters; content must match the extension. Maximum request body is 25 MiB (the server error text calls it 25 MB).

| Status | HTTP | Response |
| --- | --- | --- |
| `created` | 200 | `ImportCreatedResponseDto`: `upload: ResourceWithMetadataDto`, initial `matches`, `debug`, `errors` |
| `duplicate` | 200 | `ImportDuplicateResponseDto`: `match_type: "sha256"`, `message`, `debug`, and `duplicate` only when the uploader can open the existing score; no new copy stored |
| `error` | 400/401/413/415/500/503 | `{status: "error", error: string}`; thrown as `ApiError` by the client |

`upload` is a resource view with `id`, `OriginalName`, `Source`, `title`, thumbnail URLs/srcset, `detail_url`, `api_url`, and `metadata`. Use `upload.id` for the metadata PATCH; `upload.metadata` is the stored resource's display-string metadata after import, with `OCR` and `FileHash` omitted. The stored values are still marked `source: "ocr"` and `reviewed: false` internally, but those flags are not returned. `debug` contains `file_hash`, nullable `visual_hash`, and `ocr_text`. The created response no longer has top-level `ocr`, `visual_hash`, or `inferred_metadata`, or the former upload aliases such as `resource_id`, `stored_name`, and `original_name`. Initial import matches have only `resource_id`, `original_name`, `visual_hash`, and `hamming_distance`; they are **not** `RankedMatchDto` and do not contain preview/detail URLs. A created response may contain non-fatal OCR/thumbnail errors; do not treat `errors.length > 0` as a failed import.

PATCH `/api/library/{id}` accepts:

```json
{
  "DisplayName": "Evening Hymn",
  "metadata": {"Service": "Vespers", "Language": "English", "Composer": ""}
}
```

Title is required, trimmed, and limited to 255 characters. `metadata` is an optional object (default `{}`); keys must be defined metadata fields. Only submitted metadata keys change; empty string/null clears a field. Other JSON values are stored as `{value, source: "user", reviewed: true}`. The backend does not enforce metadata type/option choices; read values are returned as display strings, not necessarily in their submitted form. Response: `{status: "updated", resource_id, title, detail_url, matches: RankedMatchDto[], import_complete}`. `import_complete` is true when no ranked matches exist. Match confirmation is currently browser-only; there is no merge/confirmation endpoint.

## Files, Thumbnails, and Soft Deletion

- `/file` returns the original inline with its detected media type (fallback `application/octet-stream`).
- `/download` returns the original attachment. `Content-Disposition` uses a sanitized filename built from the title, optional Tone, and the first truthy Composer, Arranger, or Tradition (or `Unknown`), preserving the original extension. A download increments the resource's `DownloadCount`.
- `/thumbnail` and `/thumbnail/{height}` return PNGs at height 300 or 600, with approximate widths 232 or 464. Missing thumbnails may be generated lazily. Unsupported height, missing record/source, or generation failure returns 404.
- Media endpoints follow the visibility rules in [Resource Status and Visibility](#resource-status-and-visibility).
- DELETE resource soft-deletes by setting `Status: "deleted"` and returns `{deleted: true, resource_id}`. It keeps the row, source and thumbnails, parent references, favorites, and collection memberships. Repeating DELETE returns 404. Only moderators and admins can still open deleted resources.
- Admins and moderators can delete any resource. Regular users can delete only resources whose `UserID` matches their own; a signed-in non-owner receives 403. The delete control is shown only when the current user has permission.
- File/thumbnail routes can return conditional HTTP 304; the wrapper does not send conditional headers by default. A custom fetch that returns an uncached 304 will be treated as an error.

## Errors and PoC Limits

Most API errors contain `{error: string}` with optional `status: "error"`, but Flask `abort()` responses and unexpected exceptions can be HTML. Common codes are 400 (invalid input), 401 (login required), 403 (insufficient permission), 404 (missing/unowned resource or collection), 409 (moderation conflict or duplicate alias), 413 (request too large), 415 (unsupported/mismatched upload), 500 (processing/internal failure), and 503 (image validation dependency unavailable).

`KlirosApi` throws `ApiError` with `status` and the parsed error JSON or raw response text in `body`. Network failures and aborts propagate fetch's native errors. The wrapper does not retry mutations. Any injected fetch adapter must also avoid blind retries of POST/PATCH operations.

Current authorization limits: metadata updates require login but do not require uploader ownership. The `/moderation` and `/admin/flags` HTML shells are served to anyone; their APIs enforce moderator and admin access. The local JSON store supports one process, not concurrent multi-instance writers. CORS is an origin-sharing policy, not authentication or CSRF protection; the demo login and other production security controls remain unsuitable for production.

## Legacy and Static Routes

These routes are not used by the typed client:

| Route | Behavior |
| --- | --- |
| GET `/`, `/search`, `/profile`, `/profile/{id}`, `/import`, `/moderation`, `/admin/flags` | Static HTML shells |
| GET `/library/{id}` | Detail HTML shell for a resource the viewer can open; replaced resources return 301 to their replacement; others return 404 |
| POST `/login`, `/logout` | Demo session actions followed by 302 redirect; `/login` takes `email` as JSON or form data |
| POST `/library/import/check`, PATCH `/library/{id}` | Aliases of the API import/update routes |
| POST `/library/{id}/favorite`, `/library/{id}/collections` | Aliases of API mutations; no legacy DELETE favorite alias |
| GET `/library/{id}/file`, `/download`, `/thumbnail`, `/thumbnail/{height}` | Under `/library/{id}`; aliases of the corresponding API media routes |
| POST `/library/{id}/delete` | Soft-delete work, then 303 redirect to home |
| POST `/profile/collections/{id}/rename` | Form field `name`, then 302 redirect to profile |
| POST `/profile/collections/{id}/delete` | Delete owned collection, then 302 redirect |
| POST `/profile/collections/{id}/items/{resourceId}/delete` | Remove owned collection member, then 302 redirect |
| GET `/static/{path}` | Flask static CSS/JS/assets; not a data API |

## TypeScript Usage

```ts
import { ApiError, KlirosApi } from "./api-client";

const api = new KlirosApi({ baseUrl: "http://127.0.0.1:5004" });
await api.login({ email: "user@kliros.invalid" });
const { metadata_fields } = await api.getSiteMetadata();
const { facets } = await api.getSearchFacets();
const page = await api.search({ q: "hymn", filters: { Service: "Vespers" }, page_size: 24 });
const profile = await api.getProfile();
if (profile.favorites.length) await api.unfavorite(profile.favorites[0].id);

async function importScore(file: File) {
  try {
    const result = await api.checkImport({ file, filename: file.name });
    if (result.status === "created") {
      return api.updateResource(result.upload.id, {
        DisplayName: result.upload.title,
        metadata: { Language: "English" },
      });
    }
    return result.message;
  } catch (error) {
    if (error instanceof ApiError) console.error(error.status, error.message, error.body);
    throw error;
  }
}

const download = await api.downloadResource(1);
const objectUrl = URL.createObjectURL(download.body);
// Use the blob URL, then release it when no longer needed.
URL.revokeObjectURL(objectUrl);
```

The wrapper requires standard fetch, FormData, Blob, URLSearchParams, and AbortSignal APIs (modern browsers or a compatible native/Node adapter). Pass an `AbortSignal` as the method's options argument for cancellation. The TypeScript source is a handoff artifact for another frontend; the existing vanilla-JS PoC does not import it and still has no frontend build step. Validate with TypeScript using `--strict --noEmit --target ES2022 --module ES2022 --lib ES2022,DOM api-client.ts`. With frontend dependencies installed, run `.\frontend\node_modules\.bin\tsc.cmd --strict --noEmit --target ES2022 --module ES2022 --lib ES2022,DOM server\tests\test_api_client.ts` from the repository root to check the import response type in both client copies.