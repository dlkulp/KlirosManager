# Moderation

Early thinking on how uploaded scores get reviewed before they are public. This is a companion to [newScoreFlow.md](newScoreFlow.md). The `Status` column, the moderation queue (`/moderation`), the audit log and user flag reports are implemented in the Flask PoC as described below. Uploader proposals, undo and restore are still proposals. API details are in [the API reference](../server/.specs/api-reference.md#moderation).

## Roles

Users already have a `UserType` of `regular`, `moderator` or `admin`. An admin can switch a user between regular and moderator.


|                                        | Regular                      | Moderator             | Admin                 |
| ---------------------------------------- | ------------------------------ | ----------------------- | ----------------------- |
| Upload                                 | Yes                          | Yes                   | Yes                   |
| See own private uploads                | Yes (tagged **Unmoderated**) | Yes                   | Yes                   |
| See others' private uploads            | No                           | Yes                   | Yes                   |
| Approve, reject, replace, manage works | No                           | Yes                   | Yes                   |
| Delete own upload                      | Yes                          | Yes                   | Yes                   |
| Delete anyone's upload                 | No                           | Yes (already allowed) | Yes (already allowed) |
| Change user roles                      | No                           | No                    | Yes                   |
| Restore a rejected or deleted upload   | No                           | ?                     | Yes                   |

## Resource states (implemented)

`Public`, `Reviewed` and `Deleted` have been replaced by a single `Status` column (`unmoderated`, `approved`, `rejected`, `replaced`, `deleted`). `ReviewerId` and `ReviewedAt` remain, and rejected resources also store `RejectionReasonCode` and `RejectionNotes`. Older JSON databases are migrated automatically. Uploads by moderators and admins start as `approved`; everyone else's start as `unmoderated`.


| Status        | Who can open it                                         | Notes                                                                                                         |
| --------------- | --------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------- |
| `unmoderated` | Uploader, moderators, admins                            | Tagged **Unmoderated**. Not in search, facets, latest, or other people's views of profiles and collections.     |
| `approved`    | Everyone                                                |                                                                                                               |
| `rejected`    | Moderators and admins                                   | The uploader's profile shows the thumbnail and "Rejected: {reason}. {notes}", but not the details page.         |
| `deleted`     | Moderators and admins                                   | Set by the owner or a moderator deleting the score.                                                           |
| `replaced`    | Nobody directly; links redirect (301) to the replacement | `ReplacedBy` is set. The uploader's profile shows the thumbnail and "Replaced by score #{id}."                  |

Original notes: the `replaced` status is used when a better copy is found and linked. Replaced items cannot be searched or viewed by anonymous or regular users (viewing redirects to new). Uploader still sees their thumbnail but a message like "this has been replaced." Similarly, for "rejected", uploader can see thumbnail with message "this upload has been rejected" but can't view details (though moderator and admin still can). Need to determine how long rejected/replaced thumbnails appear to uploader and if they can be dismissed from uploader's view somehow.

## Actions


| Action           | Effect                                                                                                                                                                                                                    |
| ------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Approve**      | `Status = approved`, sets `ReviewerId` and `ReviewedAt`. The moderator can fix the title (`DisplayName`) at the same time.                                                                                                 |
| **Reject**       | `Status = rejected`, sets the reviewer, a required reason code and optional notes. The file stays on disk.                                                                                                                 |
| **Replace**      | `Status = replaced` with `ReplacedBy`, and moves favorites and collection entries to the better copy. See [newScoreFlow.md](newScoreFlow.md#replacing-a-score-with-a-better-copy).                                          |
| **Link to work** | Sets or clears `WorkID` (`PUT /api/moderation/resources/<id>/work`). Aliases and merges use `/api/works`.                                                                                                                   |
| **Undo**         | Not implemented. Every action is logged with enough detail (see [Audit log](#audit-log-implemented)) to add it later.                                                                                                       |

Rejection reasons, a fixed list (`GET /api/moderation/rejection-reasons`) plus free-text notes:

- `not_sheet_music`: Not sheet music.
- `duplicate`: Duplicate of an existing score. Use **Replace** instead when the new upload is the better copy.
- `copyright`: Copyrighted, or not allowed to be shared.
- `poor_quality`: Unreadable or poor quality.
- `inappropriate`: Inappropriate.
- `other`: Other.

## Queue (implemented)

Moderators work from `GET /api/moderation/queue` (the `/moderation` page): unmoderated uploads, oldest first by `UploadDate` (then id), optionally filtered with `?flag=<code>`. Each item shows:

- the thumbnail, title, file name and uploader;
- the flags from import: `not_sheet_music`, `near_duplicate`, `no_text` and `title_match` (see [newScoreFlow.md](newScoreFlow.md#proposed-flow));
- related scores and works from those flags, with buttons to replace either copy with the other, and a work picker;
- *not yet:* the uploader's proposals ("same work as…" and "better copy of…").

Filters by flag let a moderator handle the easy cases quickly. For example, approve everything with no flags, then work through `near_duplicate` with side-by-side previews.

## Visibility rules (implemented)

Every place that lists or serves resources applies the same check: *approved, or unmoderated and owned by the current user, or the current user is a moderator or admin* (moderators can't open replaced scores either; they are redirected). The rule lives in `DataManager._can_view` and `resources_visible_to`. Where it applies:

- Search, search facets and `/api/latest` show approved scores only, even to the owner and moderators. Owners see their other uploads on their profile.
- The detail page, file and download endpoints use the rule above. Thumbnails also allow the uploader to see their rejected and replaced uploads.
- Profiles: another user's profile shows only approved uploads. The owner sees all non-deleted uploads, with a `status_message`.
- Collections and favorites hide items the viewer can't open.
- Exact (SHA-256) duplicate checks look at all non-deleted rows but don't reveal a score the uploader can't open: "This file has already been uploaded and is not available to you."

## User flag reports (implemented)

The Flask PoC stores one report per submission in `flag_reports`: `id`, `ResourceID`, nullable reporter `UserID`, `ReasonCode`, `Notes`, `CreationDate`, nullable `ResolutionDate`, `IsSustained`, nullable `ResolutionUserID`, and `ResolutionNotes`.

`flag_report_reasons` maps `Code` to `DisplayMessage`. The codes are `copyright`, `inappropriate`, `not_church_music`, `metadata_mismatch`, `duplicate`, and `other`. These user reports are separate from automatic import flags and from the upload-approval queue.

- Guests and signed-in users can report a non-deleted score through `POST /api/library/{id}/flags`. The reporter comes from the session or is null for an anonymous report. The existing **Report to Moderator** dialog loads reasons from `GET /api/flag-report-reasons` and now sends the report.
- Admins, not moderators, review reports on the `/admin/flags` page, backed by `GET /api/admin/flag-reports`. The **Pending** tab lists unresolved reports oldest creation date first, with report ID breaking ties; the **Resolved** tab (`?status=resolved`) lists decisions newest first with the resolving admin. Each report shows the score's thumbnail and a link to its detail page, the reason, the reporter (or "Anonymous") and the notes. Reported scores that are subsequently deleted remain reviewable.
- Admins can save draft notes without resolving (`PATCH /api/admin/flag-reports/{id}/notes`) and resolve through `PATCH /api/admin/flag-reports/{id}/resolve` with a boolean `is_sustained` and optional `resolution_notes` (omitted keeps the saved notes). Both notes fields are limited to 2000 characters.
- Sustaining a report records the decision only; it does not change the score. The admin edits metadata or deletes the score from its detail page, then records what they did in the notes. To combine a flagged score with a better copy, the admin enters the number of the score to keep on the flag card. This uses the same `replace` action as the moderation queue, so both scores must be `unmoderated` or `approved`. The page appends "Combined into score #N." to the saved notes and leaves the flag pending for the admin to sustain. Resolved reports remain stored and cannot have their resolution overwritten.

The SQL reference schema and automatic JSON schema-version-10 migration include both tables. Contracts and client methods are in [the API reference](../server/.specs/api-reference.md#flag-reports).

## Audit log (implemented)

The `moderation_action` table has `id`, `ResourceID`, `ModeratorID`, `Action`, `Reason`, `Details` (JSON, for example the moved favorite and collection rows for a replacement) and `CreatedAt`. Approve, reject, replace and work-link actions are logged against their resource; creating, renaming and merging works and adding or removing aliases are logged with a null `ResourceID`. It gives a history per resource, makes Undo possible later, and lets an admin review what moderators have done. There's no endpoint to read it yet.

## Notifying uploaders

Uploaders should learn what happened to their upload. In order of effort:

1. The status and rejection reason on the user's own profile. *Implemented: owner profile uploads include `status_message`.*
2. In-app notifications.
3. Email.

Starting with the first is enough.

## Open questions

- Q: Do uploads by moderators and admins skip the queue, or does someone else still have to review them?
  A: These should skip the queue.
- Q: Can a user withdraw an unmoderated upload, or choose to keep it private for good?
  A: They can delete their own upload regardless of status. We do not allow private scores.
- Q: How long are rejected files kept before they are purged from disk?
  A: TBD
- Q: Can trusted regular users have their uploads approved automatically after a number of approvals?
  A: TBD
- Q: Who can edit the metadata of an approved, public score? The owner only, moderators, or anyone through a suggestion that is then moderated?
  A: Owner, moderator, admin. Another user could flag the score and choose a reason indicating metadata mismatch.
- Q: Copyright: do we need a takedown request process separate from moderation?
  A: This should be one of the reasons for flagging.
- Q: What happens when a flag is sustained (found to be valid)?
  A: This should probably lead to the item being soft-deleted, but also removed from favorites and collections. Or, like YouTube, collections sometimes contain items which are no longer available. TBD

[<- Back](README.md)
