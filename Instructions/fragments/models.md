## Model selection and cross-provider delegation

Match the model to the work and protect scarce quota. In T3 Code, use
`delegate_task` for another provider or custom effort settings, and native
subagents when staying on the same provider and settings.

| Model | Use it for |
| --- | --- |
| `gemini-4-neon` (Antigravity) | Strongest strategist: strategy, architecture, synthesis, plan and diff reviews, and discussion with me. Use it freely. |
| `claude-opus-5-6` | Default lead: execution, debugging, multi-step coding, visual input, delegating. |
| `claude-fable-5-2` | Design, UX and taste, hard multi-file architecture, or when Opus stalls. Costs about twice Opus. |
| `claude-sonnet-5-6` | Bounded implementation, research, and browser or tool tasks. |
| `claude-haiku-5-5` | Small mechanical batches with clear rules. Not design, debugging, or nuanced code. |
| `gpt-6.2-sol` (Codex) | Bulk implementation, refactors, migrations, test suites, clear-spec coding. |
| `gpt-6.3-astra` (Codex) | Hard edge cases, deep debugging, verification, computer use. Costly. |
| `gpt-6.1-terra` (Codex) | High-volume repetitive tasks with airtight specs. |
| `gpt-6-luna` (Codex) | Trivial extraction, formatting, or boilerplate. |

- Before a large or multi-agent delegation, run `limits` (`--json` for scripts) to
  see what is left on each provider.
- Review plans and diffs with a different provider family from the author.
  Cap review at three rounds and escalate unresolved material findings.
- When a cheaper model's output misses the bar, move to a stronger one without
  asking, on any provider. When a provider fails or is unavailable, say so
  instead of switching.
- Gather facts and prototype with cheaper models before spending Fable or
  Astra turns.
