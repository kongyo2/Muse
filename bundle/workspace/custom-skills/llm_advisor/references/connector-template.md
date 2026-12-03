# Advisor connector template

- Write one connector for each registered connection, in `~/workspace/custom-connectors/custom.<slug>/`. Copy the two files below, replace every `<...>` placeholder with what you registered and verified, and delete the lines that do not apply.

- Keep the Credentials bullets and the closing bullet of Related skills exactly as written.

- Write only what you ran and saw. Label anything you have not run as untested.

## connector.yaml

- Keep `include_in_prompt` false. Muse reaches the connector through the LLM Advisor skill and `muse.connector_search`.

~~~yaml
id: "custom.<slug>"
title: "<Provider Name>"
description: "Consult <Provider Name> models as LLM advisors through its <OpenAI-compatible or Anthropic-compatible> API."
include_in_prompt: false
require_auth: true
~~~

## CONNECTOR.md

~~~~markdown
# <Provider Name>

- `custom.<slug>` connects Muse to <Provider Name> through its <OpenAI-compatible Chat Completions API or Anthropic-compatible Messages API>. It authenticates with the registered `api_key` credential and calls only `<host>`.

- The helper `~/workspace/custom-skills/llm_advisor/scripts/advisor.py` makes every request. It uses the advisor profiles in `~/workspace/llm-advisor/advisors.json` that name `custom.<slug>`, and its `list` command shows their current models.

- The [LLM Advisor](~/workspace/custom-skills/llm_advisor/SKILL.md) skill says when to consult and how to write the brief.

## Connect

- The connection was registered with `credentials.request_api_access` and these details. Reuse them to reconnect.

```json
{
  "provider": "<slug>",
  "auth_scheme": "api_key",
  "placement": "<placement>",
  "api_hosts": ["<host>"]
}
```

- Use the protocol `<openai or anthropic>` with the base URL `<base URL>`.

- Check access without a billed request by listing the models.

```text
python3 ~/workspace/custom-skills/llm_advisor/scripts/advisor.py models --advisor <advisor>
```

## Credentials

- The registered connection holds the credential. Helpers import `/opt/muse/skills/custom-connector-setup/bin/dynamic_credentials.py`, which returns an `hsurr:` surrogate and places it where the provider reads the key. Muse swaps in the real credential only on an approved request to a registered host.

- Never put a key, token, password or cookie in this doc, a helper, a command argument, an environment variable or a log. Never ask the user to paste one in chat.

- Keep redirects disabled on authenticated requests.

- On a 401 or 403, check the request first. Confirm that the helper attached the credential, that the host is registered and that the placement and scopes match.

- Only when a request that carried the credential is still rejected, call `credentials.request_api_access` with the details above and `"reconnect": true`.

## List models

- List the model IDs the provider offers. This reads only.

```text
python3 ~/workspace/custom-skills/llm_advisor/scripts/advisor.py models --advisor <advisor> --filter <text>
```

- Drop `--filter` to see every ID. The configured model is marked `(configured)`, and a `note:` line says when the provider has more models than one page shows.

## Check an advisor

- Send one short billed request with the advisor's full profile. The output names the model that answered and the token use.

```text
python3 ~/workspace/custom-skills/llm_advisor/scripts/advisor.py ping --advisor <advisor>
```

## Consult an advisor

- Follow the LLM Advisor skill for when to consult and how to write the brief. This command sends the brief and prints the advice between two `ADVICE` marker lines.

```text
python3 ~/workspace/custom-skills/llm_advisor/scripts/advisor.py ask --advisor <advisor> --session <session> --brief-file ~/workspace/llm-advisor/briefs/<session>.md
```

## Verified models

- Use `<model ID>` as advisor `<advisor>`. It answered `ping` on <YYYY-MM-DD> with <the settings that mattered, such as max_tokens_param, stream or extra_body>.

## Recover from errors

- Exit code 6 with HTTP 401 or 403 means the provider refused the credential or its permissions. Follow the Credentials section.

- Exit code 3 with HTTP 404 means a wrong base URL or model ID. Compare both with Connect and with the model list.

- Exit code 3 with HTTP 400 means the provider rejected a parameter. Read its message and fix the profile, such as `max_tokens_param` or a field in `extra_body`.

- Exit code 5 means a rate limit, an overload or a billing limit. The message ends with the provider's retry-after value when it sends one. Stop consulting this advisor for the task.

- Exit code 4 means a network failure, a timeout, a server error or a cut-off stream. Retry once.

- <The provider's documented error codes and rate limits.>

- A consult changes no data at the provider, so a retry is safe. Each retry is billed again.

## Limits

- The helper sends text only. The advisor gets no tools, images or files.

- <The documented context window, output cap and rate limits of the verified models.>

- <Untested features, such as streaming on this provider.>

## Related skills

- [LLM Advisor](~/workspace/custom-skills/llm_advisor/SKILL.md)

- Use `muse.skill_search` to find other skills and `muse.connector_search` to find other connectors.
~~~~
