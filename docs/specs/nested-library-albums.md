# Nested existing-library album discovery

Issue: https://github.com/kylejschultz/cratekeep/issues/36

Library Import must discover album directories at arbitrary depth, including
`Artist/Studio Albums/Album/Track`, without treating organizational folders as albums.
This is a local candidate for the next version; no release or deployment is implied.

## Acceptance

- Separate physical album folders stay separate even with identical tags.
- Conventional numbered CD/disc/disk subfolders belong to their parent album.
- Prefer tag consensus for album/artist labels; use album folder and artist root
  fallbacks for missing or tied metadata. Mixed tagged/untagged tracks stay together.
- Loose root files retain metadata-based grouping.
- Cache source tags; stat-identical refreshes do not reread them or contact providers.
- Refresh upgrades old combined pending groups even if no file stat changed.
- Retain review IDs and decisions only when membership and metadata are unchanged.
  Changed memberships clear approval, selected matches, and duplicate choices.
  Preserve track exclusions and completed import records/membership.
- Adoption preserves nested paths. Discovery never writes media or registers files
  in Beets; importing one review cannot act on a sibling album.

## Validation

Regression coverage: `tests/test_nested_library_import.py`, existing folder/adoption
tests, complete backend suite and frontend gates. Package an isolated linux/amd64
candidate for Unraid testing, with source SHA, checksum, and load instructions.
Kyle verifies the real-library interaction using an unimported artist or copies.
