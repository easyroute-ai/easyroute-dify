# EasyRoute for Dify (preview 0.1.0)

<img src="_assets/icon.png" alt="EasyRoute" width="64">

[Русский](readme/README_ru_RU.md) · [Source repository](https://github.com/easyroute-ai/easyroute-dify)

EasyRoute is an AI API gateway with a balance and API key for multiple model providers.
This preview exposes three predefined models for **text chat only**: DeepSeek V4.1 Flash,
Claude Sonnet 5.6 and GPT-6.3 Astra. No partnership with the original model labs is implied.

## Setup and usage

1. Obtain an EasyRoute API key and fund your own balance if required using the
   [official quickstart](https://easyroute.space/en/docs); do not share the key.
2. Install this local .difypkg using Dify's Integrations → Install Integration → Local Package File.
   An unsigned preview may require the administrator's permitted local plugin installation flow. Dify Cloud supports local package installation on Professional and Team; use an existing eligible workspace or Community Edition, not a new paid plan.
3. In Integrations → Model Provider, select EasyRoute and click Add API Key.
   Credential validation fetches the model list (not a generation request); it does not
   guarantee an individual model is enabled or that sufficient credit is available.
4. Choose EasyRoute and a supported model in a Chatflow or LLM node. Provide a short text
   instruction and set max tokens. Run a short test and verify logs before production use.
   Chat completion requests are metered; the plugin is not a free model subscription.

## Connections, scope and billing

Network: HTTPS to api.easyroute.space, fixed /v1/models and /v1/chat/completions only.
Key and prompt text are transmitted to the gateway. No configurable URL, no redirect,
no plugin-side retries, no user IDs, no file uploads, no tools or images in this preview.
Streaming requests include actual upstream usage; unfinished streams are reported as errors.
A 90-second gateway timeout is set so only the requested model may answer as described
in [routing docs](https://easyroute.space/en/docs/models); restrict model access in your
API key settings for defense in depth. An unexpected response model is an error, and may
still incur charges. Review actual request records in EasyRoute.
The model schemas contain reference USD standard/no-plan rates from 2026-12-27; Dify's
computed estimate is not authoritative and may differ from gateway cost, including cache
discounts, provider updates and billing rules. Token pre-estimation is deliberately
conservative (UTF-8 bytes plus message overhead); response usage is taken from the gateway.
Refer to [public price catalog](https://easyroute.space/en/pricing) and
[model IDs](https://easyroute.space/en/models) for current terms. No live paid model inference
has been tested by the authors of this preview.
See [privacy](PRIVACY.md) and [rules and data](https://easyroute.space/en/docs/rules).

## Source status

This is a source preview, not a Marketplace publication. Official CLI packaging, 16 mock
unit tests, four mock exchanges over the real SDK stdio protocol, and the official local
serverless startup smoke test passed. Dify Community Edition/Cloud end-to-end integration
and real paid inference have not been tested.

Build with `dify plugin package ./easyroute-dify` from the parent of a clone.
For development, use Python 3.12 and install requirements and pytest/PyYAML in a virtualenv.
Run `PYTHONPATH=. python -m pytest -q tests/test_plugin.py`.
See the [official source repository](https://github.com/easyroute-ai/easyroute-dify) or contact support@easyroute.space.

## License

Original plugin code and associated documentation: [MIT](LICENSE). EasyRoute brand assets are excluded; see [brand assets and third-party dependencies](BRAND-ASSETS.md).
