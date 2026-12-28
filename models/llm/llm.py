"""Text-only chat implementation against EasyRoute's documented OpenAI-compatible API."""
import json
from collections.abc import Generator
from dify_plugin.interfaces.model.large_language_model import LargeLanguageModel
from dify_plugin.entities.model.llm import LLMResult, LLMResultChunk, LLMResultChunkDelta
from dify_plugin.entities.model.message import AssistantPromptMessage, TextPromptMessageContent
from dify_plugin.errors.model import (
    InvokeError, InvokeBadRequestError, InvokeConnectionError, InvokeServerUnavailableError,
)
import requests
from models.transport import validate_api_key, post_chat, check_status

MODELS = {"deepseek-v4.1-flash", "claude-sonnet-5-6", "gpt-6.3-astra"}


def text_messages(messages):
    converted = []
    for msg in messages:
        if msg.role.value not in {"system", "user", "assistant"} or getattr(msg, "tool_calls", None):
            raise InvokeBadRequestError("This version supports system, user and assistant text only.")
        if isinstance(msg.content, list) and any(
            not isinstance(part, TextPromptMessageContent) for part in msg.content
        ):
            raise InvokeBadRequestError("This version does not support image, audio, or file inputs.")
        converted.append({"role": msg.role.value, "content": msg.get_text_content()})
    return converted


def verify_model(body, expected):
    if not isinstance(body, dict):
        raise InvokeServerUnavailableError("Invalid response from EasyRoute.")
    if body.get("error"):
        raise InvokeServerUnavailableError("EasyRoute returned an upstream error.")
    if body.get("model") != expected:
        raise InvokeServerUnavailableError("EasyRoute returned an unexpected model. Check request logs.")


def counts(usage):
    if not isinstance(usage, dict):
        raise InvokeServerUnavailableError("EasyRoute returned no usage data; inspect gateway billing.")
    a, b = usage.get("prompt_tokens"), usage.get("completion_tokens")
    if type(a) is not int or type(b) is not int or a < 0 or b < 0:
        raise InvokeServerUnavailableError("Invalid token usage from EasyRoute.")
    return a, b


class EasyRouteLargeLanguageModel(LargeLanguageModel):
    def validate_credentials(self, model: str, credentials: dict) -> None:
        validate_api_key(credentials)

    @property
    def _invoke_error_mapping(self):
        return {InvokeConnectionError: [requests.RequestException]}

    def get_num_tokens(self, model, credentials, prompt_messages, tools=None):
        # Conservative UTF-8 byte-based estimate; actual usage comes from the API.
        return sum(len(m["content"].encode("utf-8")) + 8 for m in text_messages(prompt_messages)) + 4

    def _usage(self, model, credentials, usage):
        prompt, completion = counts(usage)
        return self._calc_response_usage(model, credentials, prompt, completion)

    def _invoke(self, model, credentials, prompt_messages, model_parameters,
                tools=None, stop=None, stream=True, user=None):
        if model not in MODELS:
            raise InvokeBadRequestError("Select one of the three supported EasyRoute models.")
        if tools:
            raise InvokeBadRequestError("Tool calling is not supported in this version.")
        # No user ID or arbitrary model parameters/headers are sent.
        maximum = model_parameters.get("max_tokens", 1024)
        if type(maximum) is not int or not 1 <= maximum <= 8192:
            raise InvokeBadRequestError("max_tokens must be between 1 and 8192.")
        body = {
            "model": model,
            "messages": text_messages(prompt_messages),
            "max_completion_tokens": maximum,
            "stream": bool(stream),
            "easyroute": {"timeout_ms": 90000},
        }
        if stop:
            if len(stop) > 4 or any(not isinstance(item, str) for item in stop):
                raise InvokeBadRequestError("Up to four text stop sequences are supported.")
            body["stop"] = stop
        if stream:
            body["stream_options"] = {"include_usage": True}
            return self._stream(model, credentials, body)
        try:
            with post_chat(credentials, body) as response:
                check_status(response)
                data = response.json()
                verify_model(data, model)
                message = data["choices"][0]["message"]
                if not isinstance(message, dict) or message.get("tool_calls"):
                    raise InvokeServerUnavailableError("Unexpected non-text response from EasyRoute.")
                content = message["content"]
                if not isinstance(content, str):
                    raise InvokeServerUnavailableError("EasyRoute returned a non-text response.")
                usage = self._usage(model, credentials, data.get("usage"))
                return LLMResult(model=model, message=AssistantPromptMessage(content=content), usage=usage)
        except InvokeError:
            raise
        except (ValueError, KeyError, IndexError, TypeError, requests.RequestException):
            raise InvokeServerUnavailableError("Invalid or incomplete EasyRoute response.") from None

    def _stream(self, model, credentials, body) -> Generator[LLMResultChunk, None, None]:
        usage, finish, done, index = None, None, False, 0
        try:
            with post_chat(credentials, body) as response:
                check_status(response)
                response.encoding = "utf-8"
                for line in response.iter_lines(decode_unicode=True):
                    if not line or not line.startswith("data:"):
                        continue
                    payload = line[5:].strip()
                    if payload == "[DONE]":
                        done = True
                        break
                    data = json.loads(payload)
                    verify_model(data, model)
                    if data.get("usage") is not None:
                        usage = data["usage"]
                    for choice in data.get("choices", []):
                        if not isinstance(choice, dict):
                            raise InvokeServerUnavailableError("Invalid streaming response from EasyRoute.")
                        delta = choice.get("delta", {})
                        if not isinstance(delta, dict) or delta.get("tool_calls"):
                            raise InvokeServerUnavailableError("Unexpected tool call in text response.")
                        content = delta.get("content")
                        if content:
                            if not isinstance(content, str):
                                raise InvokeServerUnavailableError("Unexpected non-text response.")
                            yield LLMResultChunk(model=model, delta=LLMResultChunkDelta(
                                index=index, message=AssistantPromptMessage(content=content)
                            ))
                            index += 1
                        finish = choice.get("finish_reason") or finish
                if not done or finish is None:
                    raise InvokeConnectionError("EasyRoute stream ended before completion.")
                yield LLMResultChunk(model=model, delta=LLMResultChunkDelta(
                    index=index, message=AssistantPromptMessage(content=""),
                    finish_reason=finish, usage=self._usage(model, credentials, usage)
                ))
        except InvokeError:
            raise
        except (ValueError, KeyError, TypeError, requests.RequestException):
            raise InvokeConnectionError("EasyRoute stream is invalid or interrupted.") from None
