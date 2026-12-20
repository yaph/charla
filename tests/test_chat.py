from charla import chat


def test_get_content_error(tmp_path):
    assert chat.get_content(str(tmp_path / 'missing')) == ''


def test_get_content_file(tmp_path):
    path = tmp_path / 'example.txt'
    path.write_text('hello')
    assert chat.get_content(str(path)) == 'hello'
