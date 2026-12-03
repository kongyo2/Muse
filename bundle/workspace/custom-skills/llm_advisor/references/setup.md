# Set up an LLM advisor

- An advisor is one profile in `~/workspace/llm-advisor/advisors.json`. The profile names an API protocol, a base URL, a model ID and the registered connection `custom.<slug>` that holds the provider's API key. Several advisors can share one connection, such as two models from the same provider.

- Take every detail from the provider's own API reference and authentication guide, not from memory. Find them with `browser.search` and read them with `browser.open`.

## Collect the provider details

- Find out which provider the user wants and which model, when they have not said.

- Choose the protocol. Use `openai` when the provider documents an OpenAI-compatible Chat Completions endpoint that ends in `/chat/completions`. Use `anthropic` when it documents an Anthropic-compatible Messages endpoint that ends in `/v1/messages`. When the provider offers both, use the one its docs recommend for the model.

- Find the base URL. For `openai`, it is the endpoint URL without `/chat/completions`, such as `https://openrouter.ai/api/v1`. For `anthropic`, it is the endpoint URL without `/v1/messages`, such as `https://api.anthropic.com`. The helper accepts only `https` on the default port, with no query string.

- Find the header that carries the API key. A key sent as `Authorization: Bearer <key>` uses the placement `bearer_header`. A key sent in another header uses `custom_header:<Header-Name>`, such as `custom_header:x-api-key`.

- Tell the user the helper cannot use the API when the provider reads the key from the URL or a query parameter, signs requests, needs more than one secret, or has no public HTTPS host name. Stop the setup there.

## Register the key

- Choose a provider slug of lowercase letters, digits, `-` or `_`, such as `openrouter` or `deepseek`. The connector folder, the connector `id` and the connection then all read `custom.<slug>`.

- Reuse a connection that already exists. Search with `muse.connector_search` for the provider, and when its connector doc lists the same host and placement under Connect, skip to the profile with that connection.

- Call `credentials.request_api_access` with the details from the docs. Register only the host of the base URL.

```json
{
  "provider": "<slug>",
  "auth_scheme": "api_key",
  "placement": "<bearer_header or custom_header:Header-Name>",
  "api_hosts": ["<host of the base URL>"]
}
```

- Follow the `guidance` the tool returns, then end the reply. The conversation resumes when the user finishes the connect page.

## Write the connector doc

- Write `~/workspace/custom-connectors/custom.<slug>/connector.yaml` and `CONNECTOR.md` from [the connector template](connector-template.md). Record the exact details you registered under Connect, because the placement cannot be read back later.

## Add the advisor profile

- Create the advisor folder when it is missing.

```text
mkdir -p ~/workspace/llm-advisor/briefs
```

- Copy [the example](advisors.example.json) to `~/workspace/llm-advisor/advisors.json` when that file is missing, and replace its profiles with yours. Otherwise read the file with `muse.read` and add the new profile under `advisors` with `muse.edit`.

- Name the advisor after its provider or model, such as `deepseek` or `gpt-review`. Names use letters, digits, `.`, `_` or `-`.

- Set `protocol`, `base_url` and `connection` from the steps above. Set `model` to the exact model ID from the provider's docs or from the `models` command below.

- Leave `max_tokens` at 8000 for most models. Raise it to 16000 or more for a reasoning model, because hidden reasoning counts against the cap on many providers.

- Leave `max_tokens_param` out at first. It applies only to `openai` profiles. When a provider rejects `max_tokens`, the helper resends once with `max_completion_tokens` and prints a note that tells you to set it.

- Leave `anthropic_version` out unless the provider's docs require a version other than `2023-06-01`. It applies only to `anthropic` profiles.

- Set `timeout_seconds` from 10 to 3600 when the default of 300 does not fit the model.

- Set `stream` to `true` when the provider supports streaming and long answers time out. The helper then reads the reply as server-sent events.

- Put request fields that only this provider or model takes in `extra_body`, with names and values copied from its docs, such as `{"reasoning_effort": "high"}`. The helper refuses fields it sets itself and fields that look like credentials.

- Put optional headers the provider documents, such as an app name header, in `extra_headers`. Never put a key there. The helper refuses header names that look like credentials.

- Write in `note` what Muse should know later, such as the price tier or the date the advisor was verified.

- Set `default` to the advisor that `ask` uses when no `--advisor` is given. A file with one advisor needs no default.

## Verify the advisor

- Check the file and the profiles.

```text
python3 ~/workspace/custom-skills/llm_advisor/scripts/advisor.py list
```

- List the provider's models with a harmless read, and confirm that the configured model is marked `(configured)`. Some providers have no model list or show only part of it, so go on to `ping` when only this step fails.

```text
python3 ~/workspace/custom-skills/llm_advisor/scripts/advisor.py models --advisor <name>
```

- Send one short billed request with the full profile.

```text
python3 ~/workspace/custom-skills/llm_advisor/scripts/advisor.py ping --advisor <name>
```

- Apply any `note:` line that `ping` prints, then run `ping` again.

- Follow the Credentials section of the connector doc on exit code 6. Compare the base URL and the model ID with the provider's docs on exit code 3.

- Record the verified model, the date and the settings that mattered under Verified models in the connector doc. Tell the user which advisor is ready and what `ping` showed.

## Change or remove an advisor

- Change the model by editing `model`, then run `ping` for that advisor.

- Remove an advisor by deleting its profile from `advisors.json`, and move `default` to a remaining advisor.

- Delete `~/workspace/custom-connectors/custom.<slug>/` only when no remaining advisor uses that connection. Tell the user that the API key stays valid until they revoke it in the provider's console.

## Tune the advisor prompt

- Print the system prompt the advisor receives.

```text
python3 ~/workspace/custom-skills/llm_advisor/scripts/advisor.py prompt
```

- Change it when the user asks. Save the new prompt in `~/workspace/llm-advisor/`, such as `advisor-prompt.md`, and set `system_prompt_file` in `advisors.json` to that file name.

- Keep the instruction that the reply starts with a `Verdict:` line, because the helper reads the verdict from it.

- Set `max_calls_per_session` from 1 to 50 and `max_brief_chars` from 1000 to 1000000 when the user asks for other limits.
