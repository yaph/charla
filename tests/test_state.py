import pytest
from prompt_toolkit.widgets import TextArea

from charla.state import LABELS, Mode, SessionState


@pytest.mark.parametrize('mode', LABELS)
def test_modal_drafts(mode, tmp_path):
    state = SessionState(multiline=True)
    prompt = TextArea(text='keep\nthis')
    state.begin(mode, prompt)
    assert prompt.text == ''
    assert state.label() == LABELS[mode]
    prompt.text = 'temporary input'
    state.pending_delete = tmp_path
    state.begin(Mode.SEARCH, prompt)
    assert state.mode is mode
    state.restore(prompt)
    assert state.available()
    assert state.pending_delete is None
    assert prompt.text == 'keep\nthis'


def test_approval_memory_is_session_local():
    session = SessionState()
    session.approved_calls.add(('read_file', 'data.txt'))
    assert not SessionState().approved_calls
