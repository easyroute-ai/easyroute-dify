"""Fixed HTTPS-only EasyRoute transport; no redirects, retries or raw error logging."""
import requests
from dify_plugin.errors.model import (
    CredentialsValidateFailedError, InvokeAuthorizationError, InvokeBadRequestError,
    InvokeConnectionError, InvokeRateLimitError, InvokeServerUnavailableError,
)

MODELS_URL = "https://api.easyroute.space/v1/models"
CHAT_URL = "https://api.easyroute.space/v1/chat/completions"


def headers(credentials):
    key = credentials.get("api_key")
    if not isinstance(key, str) or not key.strip() or any(c in key for c in "\r\n"):
        raise InvokeAuthorizationError("Enter a valid EasyRoute API key.")
    return {"Authorization": "Bearer " + key.strip(), "Content-Type": "application/json"}


def check_status(response):
    status = response.status_code
    if status == 200:
        return
    if status in (401, 403):
        raise InvokeAuthorizationError("EasyRoute rejected the API key or model permission.")
    if status == 402:
        raise InvokeBadRequestError("EasyRoute rejected the request for insufficient balance.")
    if status == 429:
        raise InvokeRateLimitError("EasyRoute rate limit reached.")
    if status >= 500:
        raise InvokeServerUnavailableError("EasyRoute or its model provider is unavailable.")
    raise InvokeBadRequestError("EasyRoute rejected the request (HTTP %d)." % status)


def validate_api_key(credentials):
    # Model listing only: validates access to the list, not every model or balance.
    try:
        with requests.get(MODELS_URL, headers=headers(credentials),
                          timeout=(5, 15), allow_redirects=False) as response:
            check_status(response)
            body = response.json()
            if not isinstance(body, dict) or not isinstance(body.get("data"), list):
                raise ValueError("Invalid model list")
    except (requests.RequestException, ValueError, InvokeAuthorizationError,
            InvokeBadRequestError, InvokeRateLimitError, InvokeServerUnavailableError):
        raise CredentialsValidateFailedError(
            "Unable to validate EasyRoute API key via the model list. Check key access and network."
        ) from None


def post_chat(credentials, payload):
    try:
        return requests.post(CHAT_URL, headers=headers(credentials), json=payload,
                             stream=payload["stream"], timeout=(10, 105),
                             allow_redirects=False)
    except requests.RequestException:
        raise InvokeConnectionError("Could not connect to EasyRoute.") from None
