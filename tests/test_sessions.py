import json

from charla.sessions import list_sessions


def test_list_sessions(tmp_path):
    path = tmp_path / 'chat.json'
    path.write_text(json.dumps({'messages': [{'role': 'user', 'text': 'Hello world'}]}))
    (tmp_path / 'invalid.json').write_text('invalid')
    assert list_sessions(tmp_path) == [(path, 'chat.json | Hello world')]
    assert list_sessions(tmp_path, 'WORLD') == [(path, 'chat.json | Hello world')]
    assert not list_sessions(tmp_path, 'missing')
