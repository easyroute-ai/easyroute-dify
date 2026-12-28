import json
from pathlib import Path
from unittest.mock import patch, Mock
import pytest
import yaml
from dify_plugin.entities.model import AIModelEntity
from dify_plugin.entities.model.message import UserPromptMessage, SystemPromptMessage, PromptMessageTool
from dify_plugin.errors.model import (
    CredentialsValidateFailedError, InvokeBadRequestError, InvokeConnectionError,
    InvokeRateLimitError, InvokeServerUnavailableError,
)
from models.llm.llm import EasyRouteLargeLanguageModel
from models.transport import validate_api_key, CHAT_URL, MODELS_URL
from provider.easyroute import EasyRouteProvider

MODEL = "deepseek-v4.1-flash"
KEY = {"api_key": "dummy-test-key"}
MESSAGES = [SystemPromptMessage(content="Reply briefly"), UserPromptMessage(content="Hello")]


@pytest.fixture
def model():
    paths = Path("models/llm").glob("*.yaml")
    schemas = [AIModelEntity.model_validate(yaml.safe_load(p.read_text()))
               for p in paths if p.name != "_position.yaml"]
    return EasyRouteLargeLanguageModel(schemas)


def response(body=None, status=200, lines=None):
    r = Mock()
    r.status_code = status
    r.json.return_value = body
    r.iter_lines.return_value = iter(lines or [])
    r.__enter__ = lambda self: self
    r.__exit__ = lambda self,*args: None
    return r


def chunk(delta=None, finish=None, usage=None, model=MODEL):
    data = {"model": model, "choices": [] if delta is None else
            [{"index":0,"delta":delta,"finish_reason":finish}]}
    if usage is not None:
        data["usage"] = usage
    return "data: " + json.dumps(data)


def test_provider_credentials():
    with patch("models.transport.requests.get", return_value=response({"data":[{"id":MODEL}]})) as get:
        provider = EasyRouteProvider(None, None)
        provider.validate_provider_credentials(KEY)
        assert get.call_args.args == (MODELS_URL,)
        assert not get.call_args.kwargs["allow_redirects"]
        assert get.call_args.kwargs["headers"]["Authorization"] == "Bearer dummy-test-key"


@pytest.mark.parametrize("status", [401, 403, 302, 429, 500])
def test_bad_key_or_list(status):
    with patch("models.transport.requests.get", return_value=response(status=status)):
        with pytest.raises(CredentialsValidateFailedError):
            validate_api_key(KEY)


def test_nonstream(model):
    data = {"model":MODEL,"choices":[{"message":{"content":"Hello!"}}],
            "usage":{"prompt_tokens":4,"completion_tokens":2}}
    with patch("models.transport.requests.post", return_value=response(data)) as post:
        results = list(model.invoke(MODEL,KEY,MESSAGES,{"max_tokens":16},stream=False,user="not-forwarded"))
        assert results[0].delta.message.content == "Hello!"
        assert results[0].delta.usage.total_tokens == 6
        kwargs = post.call_args.kwargs
        assert post.call_args.args == (CHAT_URL,)
        assert kwargs["json"]["max_completion_tokens"] == 16
        assert kwargs["json"]["easyroute"] == {"timeout_ms":90000}
        assert "user" not in kwargs["json"]
        assert kwargs["allow_redirects"] is False


def test_stream(model):
    lines = [": comment", chunk({"role":"assistant","reasoning_content":"hidden"}),
             chunk({"content":"Hello"}), chunk({"content":" 🌍"}),
             chunk({},finish="stop"), chunk(usage={"prompt_tokens":4,"completion_tokens":3}),
             "data: [DONE]"]
    with patch("models.transport.requests.post", return_value=response(lines=lines)) as post:
        chunks = list(model.invoke(MODEL,KEY,MESSAGES,{"max_tokens":16},stream=True))
        assert "".join(c.delta.message.content or "" for c in chunks)=="Hello 🌍"
        assert chunks[-1].delta.usage.total_tokens==7
        assert chunks[-1].delta.finish_reason=="stop"
        assert post.call_args.kwargs["json"]["stream_options"]=={"include_usage":True}


@pytest.mark.parametrize("stream,body,lines,err", [
    (False,{"model":"different","choices":[]},[],InvokeServerUnavailableError),
    (False,{"model":MODEL,"choices":[{"message":{"content":"ok"}}]},[],InvokeServerUnavailableError),
    (True,None,[chunk({"content":"partial"})],InvokeConnectionError),
    (True,None,[chunk({"content":"wrong"},model="different"),"data: [DONE]"],InvokeServerUnavailableError),
    (True,None,['data: {"error":{"message":"private raw error"}}'],InvokeServerUnavailableError),
])
def test_invalid_responses(model,stream,body,lines,err):
    with patch("models.transport.requests.post",return_value=response(body,lines=lines)):
        with pytest.raises(err) as raised:
            list(model.invoke(MODEL,KEY,MESSAGES,{"max_tokens":16},stream=stream))
        assert "private raw error" not in str(raised.value)


def test_rate_limit(model):
    with patch("models.transport.requests.post", return_value=response(status=429)):
        with pytest.raises(InvokeRateLimitError):
            list(model.invoke(MODEL,KEY,MESSAGES,{"max_tokens":16}))


def test_reject_tools_without_request(model):
    with patch("models.transport.requests.post") as post:
        with pytest.raises(InvokeBadRequestError):
            list(model.invoke(MODEL,KEY,MESSAGES,{"max_tokens":16},
                tools=[PromptMessageTool(name="x",description="y",parameters={})]))
        post.assert_not_called()


def test_no_prompt_or_key_in_upstream_error(model):
    raw={"error":{"message":"dummy-test-key"}}
    with patch("models.transport.requests.post", return_value=response(raw,status=500)):
        with pytest.raises(InvokeServerUnavailableError) as raised:
            list(model.invoke(MODEL,KEY,MESSAGES,{"max_tokens":16}))
        assert "dummy-test-key" not in str(raised.value)
