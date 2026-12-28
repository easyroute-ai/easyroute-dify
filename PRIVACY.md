# EasyRoute Dify plugin privacy disclosure

This plugin does not independently collect, persist, log or store user data. Dify
manages the provided API key using its provider credential mechanism. On validation
the plugin transmits the API key as a bearer credential to the fixed EasyRoute model
list HTTPS endpoint. On inference the plugin sends the same credential, selected model,
system/user/assistant text, requested output limit, optional stop sequences, and
streaming/timeout options to https://api.easyroute.space/v1/chat/completions. It
does not forward Dify user identifiers, read local files, fetch arbitrary URLs,
or provide additional telemetry. It refuses image/file inputs and tool calling.
API key and prompt contents are not copied to plugin logs or errors. Dify's SDK returns validated credentials internally to the Dify daemon for credential management, not in model output. Upstream raw
error bodies are not returned. The model response and usage are returned to Dify.

EasyRoute and its third-party model providers process the transmitted requests;
their practices and terms are governed by the applicable service policies, not this
local plugin. See https://easyroute.space/en/docs/rules and
https://easyroute.space/en/docs/billing. This plugin cannot promise how the gateway
or downstream providers retain data. Do not submit credentials, sensitive data or
customer personal information without an appropriate lawful basis and contractual
protections. Deletion and access requests concerning gateway records should go
to support@easyroute.space; Dify storage is governed by your Dify deployment.
