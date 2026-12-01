import pytest

from claimstack.settings import DEFAULT_MODEL, from_env


def test_defaults_work_offline():
    settings = from_env({})
    assert settings.claude == "recorded"
    assert settings.step("extract").model == DEFAULT_MODEL == "claude-opus-5-5"
    assert settings.step("extract").effort == "high"
    assert settings.fallbacks == "default"
    assert settings.seed == "" and settings.reviewer == ""


def test_model_and_effort_can_be_set_per_step():
    settings = from_env({"CLAIMSTACK_MODEL": "claude-opus-5", "CLAIMSTACK_MODEL_CLASSIFY": "claude-sonnet-5-5",
                         "CLAIMSTACK_EFFORT_DRAFT": "xhigh"})
    assert settings.step("classify").model == "claude-sonnet-5-5"
    assert settings.step("extract").model == "claude-opus-5"
    assert settings.step("draft").effort == "xhigh"


def test_unknown_client_is_refused():
    with pytest.raises(ValueError):
        from_env({"CLAIMSTACK_CLAUDE": "openai"})
