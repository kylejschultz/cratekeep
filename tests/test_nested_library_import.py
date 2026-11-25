"""Existing-library discovery respects album directories at arbitrary depths."""
import json
import sqlite3

import pytest
from beets.library import Library

from test_app import exact_candidate, make_app, tagged_wav, write_wav


def refresh(client):
    response = client.post('/api/library-import/queue/refresh', json={})
    assert response.status_code == 200, response.json
    return response.json


def albums(client):
    return client.get('/api/library-import/queue').json['albums']


def test_category_folders_produce_separate_albums_and_matching_queries(tmp_path):
    app = make_app(tmp_path)
    paths = []
    for category, names in {'Studio Albums': ['First', 'Second'], 'Live Albums': ['Live'],
                            'Singles': ['Single'], 'EPs': ['EP']}.items():
        for name in names:
            path = tmp_path / 'library' / 'Artist' / category / name / '01 Song.wav'
            tagged_wav(path, artist='Artist', album=name, title=name + ' song')
            paths.append(path)
    before = {p: p.read_bytes() for p in paths}
    client = app.test_client()
    refresh(client)
    queue = albums(client)
    assert {a['album'] for a in queue} == {'First', 'Second', 'Live', 'Single', 'EP'}
    assert all(a['artist'] == 'Artist' and len(a['tracks']) == 1 for a in queue)
    queries = []
    app.config['MUSICBRAINZ_PROVIDER'] = lambda query, *, limit: queries.append(query) or [exact_candidate(query)]
    assert client.post('/api/library-import/candidates', json={}).status_code == 201
    assert {q['album'] for q in queries} == {'First', 'Second', 'Live', 'Single', 'EP'}
    assert all(len(q['tracks']) == 1 for q in queries)
    assert all(p.read_bytes() == data for p, data in before.items())
    assert not list(Library(app.config['BEETS_DB'], directory=app.config['LIBRARY_PATH']).items())


def test_folder_identity_separates_editions_and_combines_disc_folders(tmp_path):
    app = make_app(tmp_path)
    relatives = ['Artist/Studio Albums/Edition A/Disc 1/01 Song.wav',
                 'Artist/Studio Albums/Edition A/CD2/02 Song.wav',
                 'Artist/Studio Albums/Edition B/01 Song.wav']
    for relative in relatives:
        tagged_wav(tmp_path / 'library' / relative, artist='Artist', album='Same title')
    client = app.test_client()
    refresh(client)
    queue = albums(client)
    assert len(queue) == 2
    assert sorted(len(a['tracks']) for a in queue) == [1, 2]
    assert all(a['album'] == 'Same title' for a in queue)
    assert any({t['path'] for t in a['tracks']} == set(relatives[:2]) for a in queue)


def test_untagged_and_conflicting_tracks_use_album_folder_and_artist_root(tmp_path):
    app = make_app(tmp_path)
    for index, album in enumerate(['Wrong A', 'Wrong B']):
        path = tmp_path / 'library' / 'Artist' / 'Any Category' / 'Real Album' / f'{index}.wav'
        tagged_wav(path, artist='Artist', album=album)
    write_wav(tmp_path / 'library' / 'Artist' / 'Any Category' / 'Untagged' / 'CD1' / '01.wav')
    client = app.test_client()
    refresh(client)
    queue = albums(client)
    assert {(a['artist'], a['album'], len(a['tracks'])) for a in queue} == {
        ('Artist', 'Real Album', 2), ('Artist', 'Untagged', 1)}


def test_unchanged_refresh_reuses_tags_and_preserves_review(tmp_path, monkeypatch):
    app = make_app(tmp_path)
    path = tmp_path / 'library' / 'Artist' / 'Album' / '01 Song.wav'
    tagged_wav(path, artist='Tagged Artist', album='Tagged Album')
    client = app.test_client()
    refresh(client)
    original = albums(client)[0]
    assert original['album'] == 'Tagged Album'
    client.patch(f"/api/library-import/albums/{original['id']}", json={'decision': 'approved', 'candidate_id': None})
    import beets_mvp
    monkeypatch.setattr(beets_mvp, '_inbox_tag_snapshot', lambda *args: pytest.fail('Unchanged refresh reread tags'))
    result = refresh(client)
    assert all(not folder['changed'] for folder in result['folders'])
    current = albums(client)[0]
    assert current['id'] == original['id'] and current['decision'] == 'approved'


def test_unchanged_refresh_splits_old_combined_review_without_approval(tmp_path):
    app = make_app(tmp_path)
    for name in ['First', 'Second']:
        tagged_wav(tmp_path / 'library' / 'Artist' / 'Studio Albums' / name / '01.wav',
                   artist='Artist', album=name)
    client = app.test_client()
    refresh(client)
    with sqlite3.connect(app.config['APP_DB']) as db:
        ids = [row[0] for row in db.execute('SELECT id FROM library_inventory')]
        db.execute('DELETE FROM album_review_tracks')
        db.execute('DELETE FROM album_reviews')
        old_id = db.execute("""INSERT INTO album_reviews(root_path,artist_key,album_key,artist,album,
            state,candidate_status,updated_at) VALUES (?,'artist' || char(31) || 'artist',
            'studio albums','Artist','Studio Albums','approved','complete','before')""",
            (app.config['LIBRARY_PATH'],)).lastrowid
        db.executemany('INSERT INTO album_review_tracks(album_review_id,inventory_id) VALUES (?,?)',
                       [(old_id, identity) for identity in ids])
        # Reproduce a v1.1 inventory that has no persisted tag snapshot.
        db.execute('UPDATE adoption_reviews SET candidates_json=?',
                   (json.dumps([{'kind': 'needs-review', 'match': None}]),))
    before = {p: p.read_bytes() for p in (tmp_path / 'library').rglob('*.wav')}
    refresh(client)
    queue = albums(client)
    assert {a['album'] for a in queue} == {'First', 'Second'}
    assert all(a['decision'] == 'pending' and a['selected_candidate_id'] is None for a in queue)
    assert all(a['id'] != old_id for a in queue)
    assert all(p.read_bytes() == data for p, data in before.items())
    refresh(client)
    assert {a['id'] for a in albums(client)} == {a['id'] for a in queue}


def test_selected_import_keeps_nested_paths_and_sibling_files(tmp_path):
    app = make_app(tmp_path)
    paths = []
    for name in ['First', 'Second']:
        path = tmp_path / 'library' / 'Artist' / 'Studio Albums' / name / '01.wav'
        tagged_wav(path, artist='Artist', album=name)
        paths.append(path)
    before = {p: p.read_bytes() for p in paths}
    client = app.test_client()
    refresh(client)
    selected = next(a for a in albums(client) if a['album'] == 'First')
    client.patch(f"/api/library-import/albums/{selected['id']}", json={'decision': 'approved', 'candidate_id': None})
    response = client.post('/api/library-import/bulk/execute', json={
        'folders': ['Artist'], 'album_ids': [selected['id']], 'mode': 'selected', 'confirmed': True})
    assert response.status_code == 201, response.json
    assert len(response.json['imported']) == 1 and not response.json['failed']
    managed = list(Library(app.config['BEETS_DB'], directory=app.config['LIBRARY_PATH']).items())
    assert len(managed) == 1 and managed[0].path.decode() == str(paths[0])
    assert all(p.read_bytes() == data for p, data in before.items())
    refresh(client)
    assert [a['album'] for a in albums(client)] == ['Second']
    with sqlite3.connect(app.config['APP_DB']) as db:
        assert db.execute('SELECT execution_status FROM album_reviews WHERE id=?', (selected['id'],)).fetchone()[0] == 'complete'


def test_new_track_after_adoption_gets_pending_review_without_altering_completed(tmp_path):
    app = make_app(tmp_path)
    folder = tmp_path / 'library' / 'Artist' / 'Studio Albums' / 'Album'
    tagged_wav(folder / '01.wav', artist='Artist', album='Album')
    client = app.test_client()
    refresh(client)
    original = albums(client)[0]
    client.patch(f"/api/library-import/albums/{original['id']}", json={'decision': 'approved', 'candidate_id': None})
    result = client.post(f"/api/library-import/albums/{original['id']}/execute", json={'dry_run': False})
    assert result.status_code == 201, result.json
    with sqlite3.connect(app.config['APP_DB']) as db:
        completed = db.execute('SELECT * FROM album_reviews WHERE id=?', (original['id'],)).fetchone()
        members = db.execute('SELECT * FROM album_review_tracks WHERE album_review_id=?', (original['id'],)).fetchall()
    tagged_wav(folder / '02.wav', artist='Artist', album='Album')
    refresh(client)
    queue = albums(client)
    assert len(queue) == 1 and queue[0]['id'] != original['id']
    assert queue[0]['decision'] == 'pending'
    assert [t['path'] for t in queue[0]['tracks']] == ['Artist/Studio Albums/Album/02.wav']
    refresh(client)
    assert albums(client)[0]['id'] == queue[0]['id']
    with sqlite3.connect(app.config['APP_DB']) as db:
        assert db.execute('SELECT * FROM album_reviews WHERE id=?', (original['id'],)).fetchone() == completed
        assert db.execute('SELECT * FROM album_review_tracks WHERE album_review_id=?', (original['id'],)).fetchall() == members


def test_membership_change_clears_old_match_approval_and_retains_exclusions(tmp_path):
    app = make_app(tmp_path)
    folder = tmp_path / 'library' / 'Artist' / 'Studio Albums' / 'Album'
    tagged_wav(folder / '01.wav', artist='Artist', album='Album')
    app.config['MUSICBRAINZ_PROVIDER'] = lambda query, *, limit: [exact_candidate(query)]
    client = app.test_client()
    refresh(client)
    client.post('/api/library-import/candidates', json={})
    original = albums(client)[0]
    client.patch(f"/api/library-import/albums/{original['id']}", json={
        'decision': 'approved', 'candidate_id': original['selected_candidate_id'],
        'track_exceptions': {str(original['tracks'][0]['id']): 'skipped'}})
    tagged_wav(folder / '02.wav', artist='Artist', album='Album')
    refresh(client)
    current = albums(client)[0]
    assert current['id'] == original['id']
    assert current['decision'] == 'pending' and current['selected_candidate_id'] is None
    assert current['candidate_status'] == 'stale'
    assert current['tracks'][0]['exception'] == 'skipped'
