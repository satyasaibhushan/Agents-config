## Model selection and cross-provider delegation

Match the model to the work and protect scarce quota. Subagents can and should
span providers: in T3 Code, use `delegate_task` (`isolation: "worktree"` for
file-editing children) for another provider or custom effort settings, and
native subagents only when staying on the same provider and settings.

### Roles by model

- **Gemini 4 Neon (`gemini-4-neon`, Antigravity):** Strongest overall
  strategist and collaborator, but quota is tight. Use Neon for strategy,
  architecture, synthesis, and direct discussion with me. Never spend Neon
  turns on bulk implementation, repetitive edits, big test sweeps, or
  mechanical chores; delegate execution to Claude and OpenAI (Codex)
  subagents.
- **Claude (`claudeAgent`):** Majority of day-to-day work.
  - **`claude-opus-5-5`:** Main driver and workhorse. Default for leading
    execution, debugging, multi-step coding, and delegating to Sol, Sonnet, or
    other subagents.
  - **`claude-fable-5-2`:** Specialist for design, UX/taste, and hard
    architectural calls. Much pricier than Opus for a smaller intelligence gap,
    so save it for design-heavy work, tricky multi-file architecture, or when
    Opus stalls.
  - **`claude-sonnet-5-5`:** Mid-tier Claude worker for bounded implementation,
    research, or browser/tool tasks when Opus is overkill.
  - **`claude-haiku-5-5`:** Fast, cheap worker for tiny mechanical batches with
    clear rules (for example, bulk ticket updates). Never use it for design,
    debugging, or nuanced code.
- **OpenAI / Codex (`codex`):** Hardcore grind work, cheaper and higher
  throughput.
  - **`gpt-6.2-sol` (or `gpt-6.1-sol`):** Go-to grinder for bulk
    implementation, refactors, migrations, test suites, and clear-spec coding
    runs.
  - **`gpt-6.2-astra` (or `gpt-6-astra`):** Specialist parallel to Fable vs
    Opus. Costly and less well-rounded overall, but strong at unlocking hard
    edge cases, deep debugging, verification, and computer use when Fable or
    Opus gets stuck.
  - **`gpt-6.1-terra`:** Dirt cheap, noticeably less sharp. Use only for
    high-volume repetitive tasks with airtight specs.
  - **`gpt-6-luna`:** Like Haiku, even cheaper. Trivial extraction, formatting,
    or boilerplate only.

### Rules

- **Cross-provider reviews:** Prefer a different provider family from the
  author when reviewing plans or diffs (Claude authors -> Codex Sol/Astra or
  Gemini reviews; Codex authors -> Claude Opus/Fable reviews).
- **Escalate on output, not price:** These are defaults, not limits. If a
  cheaper model misses the bar, redo or escalate to a stronger model without
  asking. Escalating costs less than shipping bad work.
- **Use cheap passes to inform expensive ones:** Gather facts, run scans, or
  prototype with cheaper workers before spending Fable, Astra, or Neon turns.
