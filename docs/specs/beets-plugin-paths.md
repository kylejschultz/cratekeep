# Beets plugin paths and release types

Fix #38 for the next maintenance release.

## Required behavior

- Inbox destination preflight, actual Beets import, Library metadata editing and
  location previews must agree for configured path templates.
- Support computed inline fields, album-only fields such as atypes, aunique,
  query-specific paths, and multi-disc numbering with the proposed metadata.
- Preserve primary and secondary MusicBrainz release types in review and tagging.
  Older saved candidates without secondary evidence remain usable; a fresh match
  is required to acquire previously absent evidence.
- Keep exact destination verification, collisions, rollback, and source isolation.
  Preview must not register Inbox files or write the managed catalog or media.
- Configuration reloads must not retain stale plugin instances or inline code.
  Invalid plugins/inline expressions fail before writes with an actionable error.

## Implementation

Run each complete batch of path calculations in a fresh Beets process using the
persisted installation config. Materialize Beets defaults before applying that
config, including on first startup. Use SQLite backup to create a disposable
catalog snapshot; proposed album/item records exist only there. This gives
album-only templates and disambiguation a real catalog context without touching
managed records. Existing path, collision and execution checks remain authoritative.

## Acceptance

Regression tests compare predictions to real Beets subprocess imports and Library
preview/save paths for Album fallback, Album + Live, EPs, raw albumtype and inline
numbering. Cover configuration reload, invalid/missing plugins, destination
collisions, duplicate-album disambiguation and unchanged media/catalog on preview.
Run the existing metadata/import suites and full backend gates, then validate the
combined maintenance candidate in its production container. Native Unraid and real
MusicBrainz acceptance remain part of candidate testing.

As Is imports must also mirror FtInTitle's automatic metadata-only import stage
before formatting paths. Honor auto on/off; preserve the source files, avoid
reapplying the stage during ordinary Library edits, and do not run artwork or
external notification stages during preview.
