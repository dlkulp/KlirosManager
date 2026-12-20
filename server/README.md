# Kliros Manager Server PoC

A local Flask app for importing scores, extracting text from their first page, comparing hashes, and suggesting metadata. The browser UI uses vanilla JavaScript and locally served Pico CSS. The home page shows recent works, `/search` browses the collection, and detail pages show the original, metadata, uploader profile, favorites, and collection actions. Login is a fake local demo session (email lookup, no password); no external identity provider is used. No Azure service, remote database, container configuration, or deployment tooling is included.

## Run locally

From this directory, create a virtual environment and install the Python packages:

If you moved an existing virtual environment from the old `vibe` directory, recreate it here; virtual environments are not portable.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Then launch the app with the root script:

```powershell
.\run.ps1
```

The script locates Tesseract (including standard per-user and system-wide Windows installs), sets `TESSERACT_CMD`, and starts Flask. Open `http://127.0.0.1:5000`. On macOS or Linux, activate with `source .venv/bin/activate` and run `python app.py` instead.

## Cross-origin API access

The API allows credentialed CORS requests from the exact origins in `settings.json` under `cors_allowed_origins` (an array of scheme/host/port strings). The default Vite development origins are `http://localhost:5173` and `http://127.0.0.1:5173`. Edit the array, for example to `["https://web.example.com", "http://localhost:5174"]`, then restart Flask. The optional `CORS_ALLOWED_ORIGINS` environment variable overrides the file with a comma-separated list. Origins not on the allowlist receive no `Access-Control-Allow-Origin` header; wildcard origins are not supported with credentials. CORS headers apply to `/api/*`, including API media routes and preflight requests.

The frontend must send cookies (`credentials: "include"` in fetch). A different port on `localhost` is cross-origin but same-site and works with the default `SameSite=Lax` session cookie. For a truly cross-site HTTPS frontend, set `SESSION_COOKIE_SAMESITE=None` and `SESSION_COOKIE_SECURE=true`; browser third-party-cookie restrictions may still block the session, so a same-site deployment or reverse proxy is more reliable. CORS is not authentication or CSRF protection; the local demo login is not suitable for production.

## Local prerequisites

- Python 3.10 or later.
- The packages in `requirements.txt`. PyMuPDF renders PDF pages locally, so Poppler is not required.
- PDFs exported by recognized notation software are read by a program-specific extractor in `service/ScoreExtractors.py` instead of OCR. Currently MuseScore, Sibelius and LilyPond are recognized. It returns the printed title, credits and lyrics, joining hyphenated syllables back into words, and it does not use Tesseract. Other PDFs with an embedded text layer use page body text only when `extract_pdf_text` is enabled, and PDF document metadata is ignored. All remaining PDFs fall back to Tesseract OCR.
- The Tesseract OCR executable installed separately. `run.ps1` finds standard per-user and system-wide Windows installations or a `PATH` installation; set `TESSERACT_CMD` if it is elsewhere.
  `winget install UB-Mannheim.TesseractOCR`
- Permission to write the configured upload folder, `settings.json`, and `db.json`.

If Tesseract is missing or cannot run, the upload is still stored and recorded, and its response reports OCR as unavailable or failed. The app does not claim text was extracted in that case.

## Local data and settings

The first app start creates `settings.json` and a schema-shaped `db.json` in this directory. The default settings are:

```json
{
  "storage_folder": "uploads",
  "duplicate_max_hamming_distance": 10,
  "invalid_hamming_distance": 50,
  "reference_image_path": "references",
  "extract_pdf_text": false,
  "initial_admin_email": null
}
```

Relative paths resolve from this project directory; absolute paths are also accepted. `reference_image_path` points to a folder of sheet-music examples. An upload whose dHash is farther than the 0–64 `invalid_hamming_distance` threshold from every supported image or PDF in that folder is still saved, with a `not_sheet_music` moderation flag; set the value to -1 to skip the check. Reference hashes are cached in memory until a file is added, removed, or changed. `extract_pdf_text` enables PDF page-text extraction before OCR; when false, PDFs go directly to Tesseract. Additional settings can be stored in the same JSON object. A new database seeds the SQL-defined metadata options and three demo accounts with `JoinedAt`: `Local Admin` (`admin@kliros.invalid`, admin), `Local Moderator` (`mod@kliros.invalid`, moderator) and `Local User` (`user@kliros.invalid`, regular). “Log in (demo)” asks for an email address and signs in as the matching user (case-insensitive, no password); logout clears the session. This demo session is not a security boundary.

Set `initial_admin_email` to an email address before startup to create a single administrator instead of seeding demo accounts on a fresh database. If the database already exists but has no users, startup creates the administrator there too. If the database has users, startup promotes the matching account (ignoring case and surrounding whitespace); if no account matches, nothing changes. Other accounts and roles are left alone. With `null` or the setting omitted, the default demo seeding behavior is unchanged. The configured admin still uses passwordless demo login; do not expose it as production authentication.

`db.json` and each settings update use atomic file replacement. This store is intended for one local Flask process, not concurrent writers or multiple app instances. Back up `db.json` and the upload folder together if the local library matters.

Schema version 10 adds `flag_reports` and the seeded `flag_report_reasons` lookup. Schema version 11 replaces the resource `Public`, `Reviewed` and `Deleted` booleans with `Status`, renames `GroupID` to `ParentID`, adds `ReplacedBy`, `WorkID`, rejection fields and `ModerationFlags`, and adds `work`, `work_alias`, `rejection_reasons` and `moderation_action`; existing non-deleted resources become `approved`. Schema version 12 adds the resource `UploadDate` (set to the current time on import); existing resources take their stored file's modified time, or the migration time if the file is missing. Latest works, profile uploads, the upload-date search sort and the moderation queue order by `UploadDate`, then id. Existing JSON databases migrate automatically when opened, preserving resources, users, collections, and prior schema migrations. The SQL reference schema in `db/create_db.sql` includes the same tables; the Flask PoC does not connect to or migrate a MySQL server.

## API

Browser routes `/`, `/search`, `/profile`, `/profile/<id>`, `/import`, `/moderation`, `/admin/flags`, and `/library/<id>` serve static HTML shells. Page data is provided by JSON APIs: `GET /api/session`, `/api/latest` (optionally `/api/latest/<count>`, default 3, capped at 10), `/api/library/<id>`, `/api/profile`, `/api/search` (query, `filters`, `page`, `page_size`, and `sort`), and `/api/search/facets` (metadata filter choices). `/api/library` and the `/library` page have been removed; use paginated search for library browsing. Authentication is exposed through `POST /api/login` with a JSON body such as `{"email":"user@kliros.invalid"}`, and `/api/logout`. API DTOs and the TypeScript client are documented in [.specs/api-reference.md](.specs/api-reference.md).

Import, metadata updates, favorites, collections, and deletes are API operations. `POST /api/library/import/check` accepts multipart file data and, on creation, returns the resource in `upload`, including `upload.metadata`; OCR text and hashes are in `debug`. Only an exact SHA-256 file match stops an import (`status: "duplicate"`); other checks become moderation flags. `PATCH /api/library/<id>` updates metadata and returns possible matches. `POST /api/library/<id>/favorite` and `/collections` manage the signed-in user's data, while `DELETE /api/library/<id>` soft-deletes a work by setting `Status` to `deleted`; files and relationships are retained. Admins and moderators can delete any work; regular users can delete only their own uploads. The `/import` shell checks `/api/session` and hides its form for guests; write APIs enforce login. Collection management is owner-scoped regardless of `Public`; public visibility and subscriptions are future work.

Resource visibility follows `Status`. Search, facets and latest show only approved scores. Detail, file and download routes also allow the uploader to open their unmoderated uploads, and allow moderators and admins to open any score except replaced ones; replaced scores redirect (301) to their replacement. Uploads by moderators and admins are approved immediately; others start unmoderated. Moderators and admins review the queue at `/moderation`, backed by `/api/moderation/*` (queue, rejection reasons, approve, reject, replace, link to a work), and manage works and aliases through `/api/works`. See [Resource Status and Visibility](.specs/api-reference.md#resource-status-and-visibility), [Moderation](.specs/api-reference.md#moderation) and [Works](.specs/api-reference.md#works) for details.

Users have a `UserType` of `regular`, `moderator`, or `admin`. New users default to `regular`; the seeded `Local Admin` is `admin`. An admin can switch a non-admin user between regular and moderator with `PATCH /api/admin/users/<id>/type` or `PATCH /api/admin/users/<email>/type` and a JSON body such as `{"user_type":"moderator"}`. Email lookup is case-insensitive. Neither route can grant admin or demote an admin.

`GET /library/<id>/download` lets any visitor download the original document. The sanitized attachment name uses the work title, optional tone, and composer, arranger, tradition, or `Unknown`, and preserves the original extension. Each download increments the resource's download count.

`GET /api/profile/<email>` looks up the same profile as `GET /api/profile/<id>` using a case-insensitive email address. The browser page still uses `/profile/<id>`.

Signed-in users can visit `/profile` to see their name, join date, uploads, favorites, and owned collections. `GET /api/profile` includes full score-card data in `uploads`, `favorites`, and each collection's `items`; it returns 401 for guests. Anyone can visit `/profile/<id>` to see another user's name, join date, and approved uploads; the score detail page links the uploader name there. The owner's own profile also lists unmoderated, rejected and replaced uploads, each with a `status_message`. `GET /api/profile/<id>` is also available to guests, but omits email, favorites, and collections unless the signed-in user owns the requested profile. `DELETE /api/library/<id>/favorite` removes the signed-in user's favorite without toggling it back on when repeated. From the profile users can unfavorite scores, rename or delete a collection, and remove individual items. All score lists share a vanilla JavaScript card renderer in `static/site.js`, with no frontend build step. Collection management follows ownership regardless of the `Public` flag; cross-user collection visibility and subscriptions are future features.

Latest works and profile uploads, favorites, and collection items include a flat string-valued `metadata` map, just like search results. The shared card renderer shows up to two nonblank metadata values; raw stored `MetaData` is not exposed. Detail continues to return metadata and OCR separately from its nested resource view.

`/search` displays all scores initially, with live text and metadata filters, 24/48/96-item pages, and upload-date, popularity, or name sorting. Text search covers titles and metadata values. Popularity uses download counts when present, otherwise favorites.

On detail pages, **Add to Collection** opens a selector where owners can save or remove the work from their collections or create a new collection. **Report to Moderator** loads the reason codes/display messages from `GET /api/flag-report-reasons` and stores one reason plus optional notes through `POST /api/library/<id>/flags`, including for anonymous visitors. Notes are limited to 2000 characters; confirmation is shown only after a successful save.

Admins review flags on the `/admin/flags` page (an admin-only **Flags** link in the account controls). It is backed by `GET /api/admin/flag-reports?status=pending|resolved` (pending oldest first, resolved newest first), `PATCH /api/admin/flag-reports/<id>/notes` to save draft notes without resolving, and `PATCH /api/admin/flag-reports/<id>/resolve`, which sends `is_sustained` and optional `resolution_notes` (omit it to keep the saved notes). Each flag shows the score's thumbnail and a link to its detail page, where the admin edits metadata or deletes the score. A pending flag card can also combine the flagged score into another score by number through `POST /api/moderation/resources/<id>/replace`, and records that in the flag's notes. Resolving a flag records the decision but does not change the score. Resolved reports stay in the history on the **Resolved** tab. Moderators cannot access these admin endpoints. See [.specs/api-reference.md](.specs/api-reference.md#flag-reports) for the contracts.

## Score PDF extraction

`service/ScoreExtractors.py` reads PDFs exported by notation software, where a plain text extraction mixes lyrics with garbage from music-font glyphs. `extract_score_text` tries each extractor in `SCORE_EXTRACTORS` and returns `None` when none claims the file, so `FileProcessing.process_image` falls back to the text layer or OCR.

### How the shared engine works

`LyricLayoutExtractor` holds all layout logic; each program's subclass only says how to recognize its PDFs, which fonts are music, and any join-spacing tweak.

- **Systems** are groups of five long horizontal staff lines, merged into one system when a tall vertical line (barline or bracket) spans them.
- **Lyric rows** are text rows inside a system or stacked below it, each within `max_row_gap` (40pt) of the row above. The lyric style is the most common font and size on the first (topmost) text row of each system, counting every style on that baseline. Text in other styles (tempo, dynamics, chords, measure numbers, staff names) is ignored.
- **Words** are rebuilt from syllables. Syllables are joined when a hyphen lies between them on the same row: either a `-` text glyph on the baseline or a short vector dash 1–5pt above it. Extender lines sit on the baseline and are ignored. Leading verse numbers (`1.`, `2)`) are removed. Verses continue across systems and pages.
- **Header**: on page 1, above the first system, the largest text is the title. Text centered under it is the subtitle, and text at the left or right edge is credits (composer, arranger, translator, instrument).
- **Footer**: footers are optional and do not depend on the program or the source website. On each page, the text under the last system, excluding lyric rows, is split into blocks wherever there is a gap of more than about two line heights. The lowest block is the footer; any blocks above it (such as extra stanzas printed under the music) go to other text. Don't add rules that match a specific publisher's tagline.

### Program notes

| Program | Recognized by | Music fonts (excluded) | Hyphens and quirks |
| --- | --- | --- | --- |
| MuseScore | Creator `MuseScore Studio…` or XMP `CreatorTool` | Leland, Bravura, MScore, Petaluma, MuseJazz (Private Use Area glyphs) | Vector dashes about 2pt above the baseline; lyrics usually Edwin |
| Sibelius | Creator contains `Sibelius`, or an `Opus*` font | Opus, Helsinki, Inkpen2, Reprise, Norfolk (mapped to ordinary Latin letters, so excluded by name) | `-` text on the baseline, sometimes smaller; verse number glued to the first syllable (`1.Twin`) |
| LilyPond | Creator `LilyPond …` (usually via Ghostscript), or an Emmentaler/feta font | Emmentaler, feta, parmesan, LilyJAZZ | Vector dashes; leaves out the hyphen when syllables are squeezed together, so gaps under 0.1 em also join (`tight_join_ratio`); verse numbers are separate bold spans |

Font names in PDFs often carry a subset prefix (`ABCDEF+Name`); the engine strips it before matching.

### Adding a program

1. Inspect real exports with PyMuPDF: `document.metadata`, `page.get_fonts()`, `page.get_text("rawdict")` spans, and `page.get_drawings()` near the lyric rows to see how hyphens are drawn.
2. Subclass `LyricLayoutExtractor` and set `source`, `matches()`, `music_font_prefixes` and, only if needed, `tight_join_ratio`. Keep layout fixes in the shared engine, not the subclass.
3. Register it in `SCORE_EXTRACTORS`. Re-run every sample you have from the other programs to confirm their output does not change.
4. Add a test in `tests/test_upload_processing.py` that builds a small synthetic PDF with `fitz`. Commit a real sample as a fixture only if it is public domain or freely licensed; never commit copyrighted downloads.

Known gaps: tempo markings above the first system can appear among the credits, and Sibelius lyrics sometimes lose the space between two words (`it'snearly`).

## Tests

Run the focused tests from this directory:

```powershell
python -m unittest discover -s tests -v
node --test tests\test_ui.cjs
```

The upload-route test uses a controlled processing result and does not require Tesseract. It still validates multipart handling, GUID storage, prior-row input, and database persistence.
