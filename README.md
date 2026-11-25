<div align="center">

<img src="beets_mvp/static/cratekeep-logo.png" alt="Cratekeep logo" width="128">

# Cratekeep

[![Build](https://github.com/kylejschultz/cratekeep/actions/workflows/container.yml/badge.svg?branch=dev)](https://github.com/kylejschultz/cratekeep/actions/workflows/container.yml)
[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](LICENSE)
[![Discord](https://img.shields.io/badge/Discord-join%20the%20community-5865F2?logo=discord&logoColor=white)](https://discord.gg/QgkUzqa2Mw)
[![GitHub Sponsors](https://img.shields.io/github/sponsors/kylejschultz?label=Sponsor&logo=githubsponsors&color=ea4aaa)](https://github.com/sponsors/kylejschultz)
[![Ko-fi](https://img.shields.io/badge/Ko--fi-support%20the%20project-FF5E5B?logo=ko-fi&logoColor=white)](https://ko-fi.com/kylejschultz)

</div>

Cratekeep is a self-hosted app for organizing a music collection with [Beets](https://beets.io/) and [MusicBrainz](https://musicbrainz.org/). Match albums, correct tags and artwork, and check the changes before they reach your music player.

![Browse albums and view their tracks in Cratekeep](docs/images/library.png)

Downloads arrive through named Inbox folders. Cratekeep copies them into your Library and tags the copies, leaving the originals available until you remove them. You can also bring an existing collection into Cratekeep without moving its files.

Matching works with complete albums or just a few tracks. Choose a MusicBrainz result, enter a release ID, or keep the existing tags. The review panel lets you compare track names and metadata before importing one album or a selected batch.

![Match an Inbox album and inspect its metadata](docs/images/inbox.png)

## Install

Cratekeep runs in Docker on Linux/amd64 and Linux/arm64.

> Cratekeep can change tags and delete files when requested. It has no built-in authentication or CSRF protection, so use a trusted network or an authenticating reverse proxy. Start with copies of a few albums.

### Docker Compose

Replace the host paths with your own folders and save as `compose.yaml`:

```yaml
services:
  app:
    image: ghcr.io/kylejschultz/cratekeep:latest
    user: "1000:1000" # UID:GID with write access to your folders
    ports:
      - "8788:8788"
    environment:
      STATE_PATH: /data/config
    volumes:
      - /path/to/inbox:/data/inbox     # Inbox location
      - /path/to/music:/data/library  # Library path, new or existing
      - /path/to/config:/data/config  # Persistent settings and database
    restart: unless-stopped
```

Start Cratekeep:

```sh
docker compose up -d
```

<details>
<summary>Plain Docker</summary>

Use your own folder paths and the same UID:GID permissions as above:

```sh
docker run -d \
  --name cratekeep \
  --restart unless-stopped \
  --user 1000:1000 \
  -p 8788:8788 \
  -e STATE_PATH=/data/config \
  -v /path/to/inbox:/data/inbox \
  -v /path/to/music:/data/library \
  -v /path/to/config:/data/config \
  ghcr.io/kylejschultz/cratekeep:latest
```

</details>

### Unraid

Available in Unraid Community Applications.

## Getting started

Open **http://localhost:8788**, or use your server's address. During setup, choose `/data/inbox` and `/data/library` for the example mounts. Add more Inbox folders in Settings.

The main **Library** page lists albums registered in Cratekeep. Choose the flow
that matches where your files are now.

### New downloads in Inbox

1. Put the files in a configured Inbox folder. Open **Inbox** and click **Refresh**
   to discover them immediately, or wait for the Inbox’s configured discovery.
2. Select albums and choose **Match Selected**, or open an album to review its
   suggestions. Choose the release that matches your copy, including its track
   count and edition. You can enter a MusicBrainz release ID to find a specific
   release, or choose **As Is** to keep the existing tags.
3. Compare the proposed album and track metadata, then choose **Import to Library**
   for that album or **Import selected** for a batch. Import copies the audio into
   Library, writes the chosen tags to the copies and names them using your Beets
   configuration. The Inbox originals remain available.
4. Check the imported album in **Library**. Use **Remove imported** when you are
   ready to delete its Inbox originals.

### Music already in your Library folder

1. Open **Library → Import existing files**. Use **Refresh** to scan the configured
   Library path and watch **Activity** for progress.
2. Review the discovered albums. Match them against MusicBrainz, enter a release
   ID, or choose **As Is** to keep existing tags, then import the reviewed albums.
3. This registers the existing files in Cratekeep, applying the tags you confirmed
   while preserving their current locations. The albums now appear in **Library**.
   To organize their paths afterward, open the album’s **Edit metadata → File
   location**, choose **Use Beets naming**, then review and save the moves.

### Matching, tags and file names

Matching retrieves suggestions for review. Scanning and matching leave audio tags
and file locations unchanged. The match score measures similarity to the current
tags and tracks; check the release and track comparison before accepting it.
Keeping existing tags is available when you want to register an album as it is.

Tags and paths are separate. Inbox import uses the chosen metadata and the
`paths:` rules in your Beets configuration to name the Library copies. The default
layout is `$albumartist/$album/$track $title`. Library Import registers files in
place. Later metadata edits and **Use Beets naming** show the exact resulting tag
and path changes under **Review changes** before **Save changes** applies them.

Library Import supports nested album folders such as `Artist/Studio Albums/Album`. Numbered `CD1` or `Disc 1` subfolders stay together as one album, and existing files stay in place.

The header's **Activity** monitor shows active and recent work from any page. Scans
and refreshes report their current stage and measured counts; an unknown file total
stays indeterminate. Matching shows provider cooldowns rather than looking stuck.
Confirmed matching/import batches run on the server: choose **Continue in background**
or navigate elsewhere, then reopen Activity to check progress and results. **Stop
after current album** preserves completed work. After a server restart, interrupted
runs require checking saved results; uncertain imports are never retried automatically.

Each Inbox has its own discovery mode in Settings: Manual only, Instant, or a timed interval (five minutes by default). Choose an interval or Manual only for clients that download an album one file at a time. Instant briefly lets files settle and keeps a five-minute safety scan for missed events. It cannot tell whether a downloader has finished an album. Enabled Inboxes scan once at startup, and arrivals update the open Inbox after discovery. Background scans honor each Inbox's automatic matching setting without importing or tagging files. Manual Refresh remains available in every mode.

Eligible copy imports can be undone; replacements cannot. **Remove imported** deletes the Inbox originals and keeps the Library copies.

Library metadata saves update the music files and catalog together, keeping
Artist/Artists and Album Artist/Album Artists consistent. Artist and Album Artist
remain separate credits. In Edit metadata, use **Album artist credits** to remove
an extra credited name; each track's **Track artist credits** list can be edited too.
The editor keeps album and track drafts together. Choose **Review changes** to
inspect tag updates and exact Beets file destinations, then **Save changes** to
apply them together. **File location** shows existing files and configured Beets
destinations. Browse Library folders to select an exact album folder, or stage a
new folder; nothing is created until save. Manual folders are remembered for the
album, preserving filenames and disc subfolders during relocation. Later metadata
edits can rename track files inside that folder. Choose **Use Beets naming** to
return to your configured layout, including for already-renamed albums.
Cancel asks before discarding unsaved work; switching between
tracks keeps the draft. **Stored details** shows read-only IDs and file paths.
Explicit list changes update associated credit/sort tags and retain known IDs for
kept names. Display-name edits alone preserve collaborators. Saves and rematches also update folder/file names using
`paths:` in your Beets configuration: album/artist fields control folders and title/
track fields control filenames wherever your template uses them. Owned lyric
sidecars and artwork follow the audio; existing destination files are never overwritten.
Re-saving a corrected name repairs older companion tags and paths. Existing files
are not automatically reorganized just by upgrading or changing configuration.

## Analytics

Optional [Beacon analytics](https://github.com/kylejschultz/beacon) is off by default. It reports a random installation ID, build/platform details and collection totals at most once a day, without track names, media paths or listening history. The receiving server also sees the connection IP address. You can opt in under Settings → About.

## Updates and help

Stop Cratekeep with `docker compose stop app`, then back up your config directory and music before updating. Keep the same mounts and user settings:

```sh
docker compose pull app
docker compose up -d app
```

For questions, [join the Discord](https://discord.gg/QgkUzqa2Mw). Report bugs and feature requests in [GitHub Issues](https://github.com/kylejschultz/cratekeep/issues), including your build identifier and relevant logs with private details removed.

## License

Cratekeep is licensed under the [GNU General Public License v3.0](LICENSE).
