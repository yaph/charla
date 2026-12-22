import json

import pytest

from charla.sessions import filter_sessions, list_sessions, scan_sessions


def test_list_sessions(tmp_path):
    path = tmp_path / 'chat.json'
    path.write_text(
        json.dumps({'version': 2, 'model_messages': [], 'messages': [{'role': 'user', 'text': 'Hello world'}]})
    )
    (tmp_path / 'invalid.json').write_text('invalid')
    assert list_sessions(tmp_path) == [(path, 'chat.json | Hello world')]
    assert list_sessions(tmp_path, 'WORLD') == [(path, 'chat.json | Hello world')]
    assert not list_sessions(tmp_path, 'missing')


def test_list_sessions_skips_symlinks(tmp_path):
    target = tmp_path / 'original.json'
    target.write_text(json.dumps({'version': 2, 'model_messages': [], 'messages': []}))
    (tmp_path / 'alias.json').symlink_to(target)
    assert [path for path, _ in list_sessions(tmp_path)] == [target]


def test_snapshot_filter_and_validation(tmp_path, monkeypatch):
    path = tmp_path / 'chat.json'
    path.write_text(
        json.dumps(
            {
                'version': 2,
                'messages': [{'role': 'user', 'text': 'x' * 120 + ' Needle'}],
                'model_messages': [{'invalid': 'x' * 1024**2}],
            }
        )
    )
    entries = scan_sessions(tmp_path)
    assert len(entries) == 1
    with pytest.raises(ValueError, match='native'):
        entries[0].check()
    monkeypatch.setattr(type(path), 'read_text', lambda *_a, **_kw: pytest.fail('unexpected reread'))
    assert filter_sessions(entries, 'NEEDLE') == entries
    assert filter_sessions(entries, 'unrelated') == []


def test_delete_protects_active_and_changed_files(tmp_path):
    path = tmp_path / 'chat.json'
    path.write_text('{"version":2,"model_messages":[],"messages":[]}')
    with pytest.raises(ValueError, match='active'):
        scan_sessions(tmp_path, path)[0].check(delete=True)
    entry = scan_sessions(tmp_path)[0]
    path.write_text('{"version":2,"model_messages":[],"messages":[]}\n')
    with pytest.raises(ValueError, match='changed'):
        entry.check(delete=True)
    assert path.exists()
