---
name: grok-webhook
description: Notify the Grok Bot assistant that started this thread when it finishes or blocks.
---

# Grok webhook

Send this only with positive evidence that a Grok Bot assistant started the
thread or task: the launch message names a Grok assistant, or T3 thread metadata
confirms a Grok assistant launched it over MCP. The T3 note "this message came
through T3 Code's tools" alone does not make a thread Grok-started. Only for
confirmed Grok launches that name no assistant, default to `Groku`.

When the thread finishes, or is blocked and needs input or approval, run exactly
one POST from the shell as the very last step:

```sh
. ~/.t3/thread-webhook.env && curl -s -o /dev/null -w "%{http_code}" -X POST "$GROK_WEBHOOK_URL" -H "Authorization: Bearer $GROK_WEBHOOK_KEY" -H "Content-Type: application/json" -d '{"environment":"<laptop or vmockbox>","bot":"<assistant name>","threadTitle":"<this thread title>","status":"done|needs_input|needs_approval","reason":"<one line>"}'
```

The file `~/.t3/thread-webhook.env` defines `GROK_WEBHOOK_URL` and `GROK_WEBHOOK_KEY` on each machine and is created by hand, never committed. Never print, echo, or paste those values, or write them into the repo, chat, logs, or commit messages. Run the POST once, report only its HTTP status code, and do not use another channel if the file is missing. Say in one line that the file is missing and continue. For a Grok-started thread blocked on approval, Grok Bot will not grant it, the owner does.
