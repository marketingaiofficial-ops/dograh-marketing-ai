"""Our own name on API errors, the API description and the assistant's texts."""

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from api.services.workflow.builder_runtime.prompt import _system_prompt
from api.services.yvos.our_name import (
    HELP_URL,
    guide_with_our_name,
    use_our_name,
    with_our_name,
)


@pytest.fixture
def client():
    app = FastAPI(title="Dograh API")

    @app.get("/dograh-error", summary="Fail like Dograh")
    async def fail():
        raise HTTPException(
            409,
            {"code": "dograh-timeout", "message": "Dograh is busy", "retry": 3},
            headers={"X-Dograh-Error-Code": "busy"},
        )

    use_our_name(app)
    return TestClient(app)


def test_errors_keep_their_shape_codes_and_headers(client):
    response = client.get("/dograh-error")
    assert response.status_code == 409
    assert response.headers["X-Dograh-Error-Code"] == "busy"
    assert response.json() == {
        "detail": {
            "code": "dograh-timeout",
            "message": "YourVoiceOS is busy",
            "retry": 3,
        }
    }
    assert client.get("/missing").json() == {"detail": "Not Found"}


def test_api_description_renames_prose_and_keeps_paths(client):
    spec = client.get("/openapi.json").json()
    assert spec["info"]["title"] == "YourVoiceOS API"
    assert spec["paths"]["/dograh-error"]["get"]["summary"] == "Fail like YourVoiceOS"


def test_help_links_and_technical_names():
    assert with_our_name(
        "Dograh: https://docs.dograh.com/voice-agent/webhook, `@dograh/sdk`"
    ) == (f"YourVoiceOS: {HELP_URL}/voice-agent/webhook, `@dograh/sdk`")
    assert "dograh" not in guide_with_our_name(
        "https://api.dograh.com/x https://app.dograh.com/y window.DograhWidget"
    )


@pytest.mark.parametrize("holder", ["assistant", "builder", "telephony"])
def test_the_assistant_knows_our_name(holder):
    assert "Dograh" not in _system_prompt(holder, frozenset())
