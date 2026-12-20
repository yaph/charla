from charla import config


def test_settings():
    model = 'dummy'
    settings = config.settings({'model': model})
    assert settings['model'] == model
    assert isinstance(settings['multiline'], bool)


def test_settings_do_not_mutate_defaults():
    original = config.default_settings.copy()
    assert config.settings({'fullscreen': False, 'think': True}) == original
    assert config.default_settings == original
