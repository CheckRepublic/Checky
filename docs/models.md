## Models and cost

Thinkers reach paid models only through `ctx.models`. `CHECKY_LLM_MODE` or `checky run --llm` sets the mode: `off` skips model thinkers, `fake` returns the answer each thinker builds itself (tests, runs without a key), `live` calls Claude and Jev. Default: `live` when a key is set, else `off`.

| Variable | Meaning | Default |
|---|---|---|
| `ANTHROPIC_API_KEY`, `ANTHROPIC_BASE_URL` | key and endpoint for Claude | `https://api.anthropic.com` |
| `CHECKY_CLAUDE_MODEL`, `CHECKY_CLAUDE_EFFORT` | model and effort when a thinker names none | `claude-haiku-5-5`, the model's own effort |
| `TYPESAFE_API_KEY`, `TYPESAFE_BASE_URL` | key and endpoint for Jev | `https://api.typesafe.ai` |
| `CHECKY_JEV_MODEL`, `CHECKY_JEV_PATH` | Jev model and request path | `jev-latest`, `/v1/systemone` |
| `CHECKY_BUDGET_ANTHROPIC_USD`, `CHECKY_BUDGET_TYPESAFE_USD` | budget per provider in USD | 50, 10 |
| `CHECKY_USAGE_LOG`, `CHECKY_PRICES` | usage log, price set in `config/models.yaml` | `<data dir>/llm-usage.jsonl`, `direct` |

Every call writes one JSON line to the usage log: time, provider, model, purpose (the thinker id), tokens, cost in USD, status. No prompt text and no key is logged. Prices per model are in `config/models.yaml`. A model without a price is not called.

Before each call the gateway adds up the log. It stops with `BudgetExceeded` at 90% of the budget, and it refuses a request whose worst case (prompt size plus `max_tokens`) would cross that line. Calls in flight count with their worst case (`<log>.open`). `uv run checky usage` shows the totals per provider, model and purpose and what is left.

Proxy: change only the environment. For the CHECK24 proxy set `ANTHROPIC_BASE_URL=https://llm.hackatum.check24.de/api/v1/proxy/anthropic/auto`, `CHECKY_ANTHROPIC_AUTH=bearer`, `TYPESAFE_BASE_URL=https://llm.hackatum.check24.de`, `CHECKY_JEV_PATH=/api/v1/proxy/typesafe/auto/decisions`, `CHECKY_JEV_MODEL=jev-1.14`, `CHECKY_PRICES=check24`, and put the proxy key in both key variables. An endpoint that rejects `output_config` gets the JSON schema in the prompt instead. Not tested against the proxy yet.

Model identity: the mode and the models are part of the input of every model thinker. The identity is `fake` in fake mode and `live:<Claude model>:<effort>:<Jev model>` in live mode, for example `live:claude-haiku-5-5:low:jev-latest` (`default` stands for an effort that is not sent). After a switch the model thinkers run again and keep no note of the other models. A switch back selects the earlier runs again and asks nothing. Every run of a model thinker records this identity on the board. `relate.adr` writes relations only, so it reads from there which earlier answers the same models gave, and states only those again.

Refused calls: a refusal, a stop at `max_tokens`, an answer that is no valid JSON after one retry, and a Jev answer that lacks an answer were paid for. They are in the usage log and in the token and cost sums of the run. An error answer (HTTP 400, 413, 422) is not billed and counts nothing.

Typed questions for Jev (`ctx.models.jev`): each question is `{"type", "instructions", "criteria"}`. The gateway sends `criteria` as it is.

| Type | `criteria` | Answer |
|---|---|---|
| `noul` | `{"true": description, "false": description}` | `{"noul": probability}` |
| `choice` | `{option: description}` | `{"choice": option, "confidence"}` |
| `score` | `[description of level 0, description of level 1, ...]`, low to high | `{"score", "confidence"}`, levels count from 0 |
