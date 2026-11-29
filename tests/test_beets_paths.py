"""Path previews must agree with the real Beets CLI, including album plugins."""
import os
from pathlib import Path

from beets.library import Item
import pytest
import yaml

import beets_mvp as ck
from beets_mvp.musicbrainz import _normalize_release
from test_app import make_app, tagged_wav


def configure(app, *, inline=None, plugins=None):
    template = '$albumartist/%if{$atypes,$atypes,Albums}/($year) $album %aunique{}/$disc_and_track $title'
    document = {
        'directory': app.config['LIBRARY_PATH'], 'library': app.config['BEETS_DB'],
        'import': {'move': True, 'write': True, 'autotag': False, 'resume': False},
        'plugins': plugins if plugins is not None else ['inline', 'albumtypes'],
        'item_fields': {'disc_and_track': inline or "'%i-%02i' % (int(disc or 1), int(track or 0)) if int(disctotal or 0) > 1 else '%02i' % int(track or 0)"},
        'albumtypes': {'types': [{'ep': 'EP'}, {'live': 'Live'}, {'album': ''}], 'bracket': '[]'},
        'paths': {'default': template},
    }
    Path(app.config['BEETS_CONFIG']).write_text(yaml.safe_dump(document, sort_keys=False))
    ck._apply_settings(app, ck._load_settings(app.config['APP_DB']))


def source(app, tmp_path, types, *, multidisc=False, folder='Album'):
    path = tmp_path / 'inbox' / folder / '01.wav'
    tagged_wav(path, artist='Fixture Artist', album='Fixture Album', title='Song')
    item = Item.from_path(path)
    item.year = 2001
    item.albumtype = types[0]
    item.albumtypes = types
    item.disctotal = 2 if multidisc else 1
    item.write()
    return path


def preflight(app, path):
    return ck._inbox_destination_preflight(app, [{'relative_path': 'Album/01.wav'}], [path], None)


@pytest.mark.parametrize('types,folder,filename', [
    (['album'], 'Albums', '01 Song.wav'),
    (['album', 'live'], '[Live]', '01 Song.wav'),
    (['ep'], '[EP]', '1-01 Song.wav'),
])
def test_preview_matches_real_cli_and_library_metadata_save(tmp_path, types, folder, filename):
    app = make_app(tmp_path)
    configure(app)
    path = source(app, tmp_path, types, multidisc=types == ['ep'])
    before = path.read_bytes()
    planned = preflight(app, path)
    assert folder in Path(planned[0]).parts and Path(planned[0]).name == filename
    assert path.read_bytes() == before
    assert list(ck._library(app).items()) == []  # No Inbox registration during preview.
    process = ck._run_beets_import(app, path.parent)
    assert process.returncode == 0, process.stderr
    verified = ck._verify_inbox_move(app, [path], planned)
    item = ck._library(app).get_item(verified[0]['beets_item_id'])
    assert item.albumtypes == types
    album = item.get_album()
    endpoint = f'/api/library/albums/{album.id}/metadata/'
    client = app.test_client()
    opened = client.get(f'/api/library/albums/{album.id}').json
    draft = {'expected_fingerprint': opened['fingerprint'], 'album': {'year': 2002}}
    result = client.post(endpoint + 'preview', json=draft)
    assert result.status_code == 200, result.json
    planned_edit = result.json['paths'][0]['to']
    assert folder in Path(planned_edit).parts and '(2002)' in planned_edit
    original_path = Path(os.fsdecode(item.path))
    content = original_path.read_bytes()
    assert ck._library(app).get_item(item.id).year == 2001 and original_path.read_bytes() == content
    saved = client.post(endpoint + 'apply', json={**draft, 'plan_fingerprint': result.json['plan_fingerprint']})
    assert saved.status_code == 200, saved.json
    current = ck._library(app).get_item(item.id)
    assert Path(os.fsdecode(current.path)) == Path(app.config['LIBRARY_PATH']) / planned_edit
    assert current.year == 2002 and current.albumtypes == types
    location = client.get(f'/api/library/albums/{album.id}/location')
    assert location.status_code == 200 and location.json['beets_paths'][0]['to'] == planned_edit


def test_config_reload_and_plugin_failures_do_not_change_media_or_catalog(tmp_path):
    app = make_app(tmp_path)
    configure(app)
    path = source(app, tmp_path, ['album'])
    before = path.read_bytes()
    assert Path(preflight(app, path)[0]).name == '01 Song.wav'
    configure(app, inline="'%03i' % int(track or 0)")
    assert Path(preflight(app, path)[0]).name == '001 Song.wav'
    for kwargs in [{'inline': 'this is not valid python !'}, {'plugins': ['inline', 'albumtypes', 'missing_cratekeep_fixture_plugin']}]:
        configure(app, **kwargs)
        with pytest.raises(ValueError, match='configured paths'):
            preflight(app, path)
    assert path.read_bytes() == before and list(ck._library(app).items()) == []


def test_aunique_sees_existing_albums_without_registering_inbox(tmp_path):
    app = make_app(tmp_path)
    configure(app)
    first = source(app, tmp_path, ['album'], folder='First')
    assert ck._run_beets_import(app, first.parent).returncode == 0
    second = source(app, tmp_path, ['album'], folder='Second')
    item = Item.from_path(second); item.albumdisambig = 'Other edition'; item.write()
    planned = preflight(app, second)
    assert len(list(ck._library(app).albums())) == 1
    assert ck._run_beets_import(app, second.parent).returncode == 0
    ck._verify_inbox_move(app, [second], planned)
    assert len(list(ck._library(app).albums())) == 2


def test_secondary_types_survive_normalization_review_and_tag_values():
    candidate = _normalize_release({'id': 'release', 'title': 'Album', 'release-group': {
        'primary-type': 'Album', 'secondary-types': ['Live'],
    }}, exact=True)
    assert candidate['release_type'] == 'Album; Live'
    assert candidate['release_types'] == ['Album', 'Live']
    values = ck._candidate_item_values(candidate, None)
    assert values['albumtype'] == 'Album' and values['albumtypes'] == ['album', 'live']
    diff = ck._candidate_diff({'artist': '', 'album': 'Album', 'tracks': [], 'release_type': 'Album'}, candidate)
    assert diff['release_type'] == {'from': 'Album', 'to': 'Album; Live'}
    # Older saved matches still work without claiming unknown secondary types.
    legacy = ck._candidate_item_values({'release_type': 'Album'}, None)
    assert legacy['albumtype'] == 'Album' and 'albumtypes' not in legacy


@pytest.mark.parametrize('types,query,segment', [(['album'], 'albumtype:album', 'album'), (['ep'], 'albumtype:ep', 'EPs')])
def test_raw_type_and_query_specific_paths(tmp_path, types, query, segment):
    app = make_app(tmp_path)
    configure(app)
    config_path = Path(app.config['BEETS_CONFIG'])
    document = yaml.safe_load(config_path.read_text())
    middle = '$albumtype' if types == ['album'] else 'EPs'
    document['paths'] = {query: f'$albumartist/{middle}/$album/$disc_and_track $title',
                         'default': 'Fallback/$album/$track $title'}
    config_path.write_text(yaml.safe_dump(document, sort_keys=False))
    path = source(app, tmp_path, types)
    planned = preflight(app, path)
    assert segment in Path(planned[0]).parts
    assert ck._run_beets_import(app, path.parent).returncode == 0
    ck._verify_inbox_move(app, [path], planned)


def test_custom_template_collisions_are_rejected_before_any_writes(tmp_path):
    app = make_app(tmp_path)
    configure(app)
    first = source(app, tmp_path, ['album'], folder='First')
    second = source(app, tmp_path, ['album'], folder='Second')
    before = [p.read_bytes() for p in (first, second)]
    with pytest.raises(ck.LibraryImportExecutionError, match='Multiple tracks resolve'):
        ck._inbox_destination_preflight(app, [{'relative_path': 'First/01.wav'}, {'relative_path': 'Second/01.wav'}],
                                       [first, second], None)
    assert [p.read_bytes() for p in (first, second)] == before
    assert not list(ck._library(app).items())


def test_location_returns_actionable_plugin_error_without_media_changes(tmp_path):
    app = make_app(tmp_path)
    configure(app)
    path = source(app, tmp_path, ['album'])
    assert ck._run_beets_import(app, path.parent).returncode == 0
    item = next(iter(ck._library(app).items()))
    path = Path(os.fsdecode(item.path)); before = path.read_bytes()
    configure(app, plugins=['missing_cratekeep_fixture_plugin'])
    response = app.test_client().get(f'/api/library/albums/{item.album_id}/location')
    assert response.status_code == 400 and response.json['code'] == 'beets_path_invalid'
    assert 'plugins' in response.json['error']
    assert path.read_bytes() == before


def test_preview_does_not_dispatch_catalog_change_notifications(tmp_path):
    app = make_app(tmp_path)
    configure(app)
    plugins_dir = tmp_path / 'plugins'; plugins_dir.mkdir()
    marker = tmp_path / 'notified'
    (plugins_dir / 'pathnotify.py').write_text(
        'from beets.plugins import BeetsPlugin\n'
        'from pathlib import Path\n'
        'class PathNotify(BeetsPlugin):\n'
        '    def __init__(self):\n'
        '        super().__init__()\n'
        '        self.register_listener("database_change", self.changed)\n'
        '    def changed(self, **kwargs):\n'
        f'        Path({str(marker)!r}).write_text("changed")\n')
    path = Path(app.config['BEETS_CONFIG'])
    document = yaml.safe_load(path.read_text())
    document['plugins'].append('pathnotify'); document['pluginpath'] = [str(plugins_dir)]
    path.write_text(yaml.safe_dump(document, sort_keys=False))
    media = source(app, tmp_path, ['album'])
    assert 'Albums' in preflight(app, media)[0]
    assert not marker.exists() and not list(ck._library(app).items())


@pytest.mark.parametrize('auto', [True, False])
def test_as_is_import_predicts_ftintitle_import_stage(tmp_path, auto):
    app = make_app(tmp_path)
    configure(app, plugins=['inline', 'albumtypes', 'ftintitle'])
    config_path = Path(app.config['BEETS_CONFIG'])
    document = yaml.safe_load(config_path.read_text())
    document['ftintitle'] = {'auto': auto, 'drop': False, 'format': 'feat. {0}',
                            'keep_in_artist': False, 'preserve_album_artist': True}
    config_path.write_text(yaml.safe_dump(document, sort_keys=False))
    ck._apply_settings(app, ck._load_settings(app.config['APP_DB']))
    path = source(app, tmp_path, ['album', 'live'])
    item = Item.from_path(path); item.artist = 'Fixture Artist feat. Guest'; item.write()
    before = path.read_bytes()
    planned = preflight(app, path)
    title = 'Song feat. Guest' if auto else 'Song'
    assert Path(planned[0]).name == f'01 {title}.wav'
    assert path.read_bytes() == before and not list(ck._library(app).items())
    imported = ck._run_beets_import(app, path.parent)
    assert imported.returncode == 0, imported.stderr
    verified = ck._verify_inbox_move(app, [path], planned)
    saved = ck._library(app).get_item(verified[0]['beets_item_id'])
    assert saved.title == title and saved.albumartist == 'Fixture Artist'
