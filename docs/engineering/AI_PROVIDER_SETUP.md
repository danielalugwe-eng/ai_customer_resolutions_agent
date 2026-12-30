# AI provider setup guide

Status: December 22, 2026. **Live OpenAI calls are not possible yet, even with a key.** This guide explains the settings, what is still missing, and how to store a key safely when that day comes. Do not supply a key now.

## What a model is allowed to do

The model reads one customer question and returns one label out of ten, such as `order` or `policy:returns`. Our own code does everything else: it checks who is signed in, reads the records, writes the reply and decides when a person must review. The model has no tools. It cannot refund, cancel or change anything.

## The three modes

| `SUPPORT_MODEL_MODE` | What happens | Cost |
|---|---|---|
| `deterministic` (default) | Fixed rules choose the label. No model is used | None |
| `ollama` | A model on this computer chooses the label | No API cost |
| `openai` | Locked. Every question goes to human review | None, because nothing is sent |

There is no automatic switch from one mode to another.

## Paid comparison test (not the live chat)

Since 2026-12-24 one separate program, `evaluation/openai_trial.py`, can ask OpenAI's `gpt-6-luna` the invented practice questions. The live chat cannot use it: the `openai` mode above stays locked and the app still accepts only a spending limit of 0.

```text
backend/.venv/Scripts/python.exe -m evaluation.openai_trial           (rehearsal: free, no key, no internet)
backend/.venv/Scripts/python.exe -m evaluation.openai_trial --live    (paid)
```

- It reads only `OPENAI_API_KEY`, and only from the private settings file. A Windows variable of the same name is ignored.
- Limits: 1 dollar a month and 0.50 dollars a run. Each call reserves its highest possible price first, and is not sent if a limit could be passed.
- The spending record is `evaluation/openai_spend.sqlite3` on this computer. Deleting it forgets what was spent, so also set a limit in the OpenAI account.
- Prices were read from OpenAI's price page on 2026-12-24. If OpenAI changes them, change the two price lines in the program before the next paid run.
- `openai_http_401` means the key was refused, `openai_http_404` that the account cannot use the model, `openai_http_429` too many calls or no credit, `openai_month_limit` or `openai_run_limit` that our own limit stopped it.

## Settings template

Words between `<` and `>` are placeholders: replace them, or delete the line. Leave the key line empty. These lines belong in the private settings file, never in Git, a chat or a screenshot.

```text
SUPPORT_MODEL_MODE=deterministic

# Limits used by both providers
MODEL_MAX_INPUT_CHARS=4096
MODEL_MAX_OUTPUT_TOKENS=128
MODEL_TIMEOUT_SECONDS=60
MODEL_MAX_CONCURRENCY=1
MODEL_QUEUE_SIZE=2

# Ollama (optional)
OLLAMA_MODEL=<exact-name:tag>
OLLAMA_MODEL_ALLOWLIST=["<exact-name:tag>"]
OLLAMA_CONTEXT_TOKENS=2048
OLLAMA_RETRIES=0
OLLAMA_KEEP_ALIVE_SECONDS=300

# OpenAI (locked)
OPENAI_MODEL=<exact-dated-model-name>
OPENAI_MODEL_ALLOWLIST=["<exact-dated-model-name>"]
OPENAI_API_KEY=
OPENAI_SPEND_LIMIT_USD=0
```

`OLLAMA_KEEP_ALIVE_SECONDS=0` removes the model from memory after each question, so every question waits while it loads again. Measured on one Windows computer on 2026-12-22 with qwen3.5:4b and the present instructions: with the model already in memory, half of the answers took longer than 16 to 18 seconds. With 0 and 10 seconds, none of 6 questions was answered. With 0 and 30 seconds, none of 3 was answered through the website. A question that is cut off goes to human review. The owner approved 300 and 60 seconds as the defaults on 2026-12-22. Keep the model files on a fast internal drive. There the first question took 17 to 19 seconds and the next ones about 13. From a USB hard disk the first took 49 to more than 60 seconds and could be cut off.

The model answers one question at a time. `MODEL_QUEUE_SIZE=2` lets two more shoppers wait in line. The time in line counts towards `MODEL_TIMEOUT_SECONDS`. The next shopper, or one whose time runs out, goes to human review. With `OLLAMA_RETRIES=1` the wait can double, so keep it at 0.

`OPENAI_SPEND_LIMIT_USD` accepts only `0` today. The app refuses to start with any other value. The allowlist must hold the exact name that the provider reports back.

## What a failure is called

Each saved run keeps a short error code, without the provider's text.

| Code | Meaning |
|---|---|
| `paid_inference_not_authorized` | The OpenAI mode is chosen, but live calls are locked |
| `model_key_missing` | The key is empty |
| `model_http_error_key_rejected` | The provider refused the key |
| `model_http_error_rate_limited` | Too many calls, or no credit left |
| `model_http_error` | Another error at the provider |
| `model_unavailable` | No connection, or no answer in time |
| `model_not_allowlisted` | The model name is not in the allowlist |
| `model_identity_mismatch` | The provider answered with another model than the one asked for |
| `local_model_required` | The Ollama model name is not an exact local `name:tag`, or it names a cloud model |
| `external_transport_disabled` | The request was not for Ollama on this computer, so it was refused |
| `model_input_limit` | The question is too long |
| `model_token_limit` | The answer used more tokens than allowed |
| `model_response_limit` | The answer was too large |
| `model_concurrency_limit` | The waiting line was full, or the time ran out while waiting in it |
| `model_content_type`, `model_invalid_json`, `model_response_shape` | The answer was not in the agreed form |
| `model_refused_or_incomplete` | The model refused, or stopped half way |
| `model_tool_request_denied` | The model asked for a tool. It has none |
| `model_schema_invalid` | The answer was not one of the ten labels |
| `model_unexpected_error` | An error nobody planned for. The server log has its type |

If the customer is still signed in when the attempt ends, the message is saved, the reply says the question could not be interpreted, and the case is marked for human review.

## Before the first live call

Each step needs the owner's approval.

1. **Cost guard.** A table that reserves the highest possible cost before each call and refuses over the limit. It needs a database migration.
2. **Settings** for "live calls allowed", total and daily dollar limits, the price and its date, and the approval reference.
3. **The live connection**, connected only when all of those settings and a key are present. It must count each paid call when it is sent.
4. **A supervised check from the command line**, with invented questions and no customer records.
5. **Free the database during the call.** Done in the code: the question is interpreted before the customer's records are locked. It has not been checked with a live model and PostgreSQL together.

## Storing the key safely, after approval

1. Create a separate OpenAI project with its own key. Set a low spending limit there as well.
2. Type the key yourself into the private settings file as `OPENAI_API_KEY`.
3. Check that Windows does not already hold another `OPENAI_API_KEY`. A Windows variable replaces the one in the file.
4. If the key is ever shown anywhere, cancel it in the OpenAI account and create a new one.

## Decisions for the owner

- Allow live calls, and for which test.
- The total and daily dollar limits.
- The exact model.
- Whether customer questions may leave this computer. E-mail addresses, long numbers and order references are removed first. **Names and street addresses are not.**
- Whether OpenAI's data-retention terms are acceptable.
- Whether to approve the migration for the cost guard.
