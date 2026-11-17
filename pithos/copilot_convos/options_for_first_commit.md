[All text is output from copilot - except this]

Options for the first code commit:

1. Package skeleton (build-plan step 0): add the Python package and a run command that prints “loaded.” Easiest to review, but it doesn’t yet demonstrate the harness.
2. Foundation (steps 0–2): add the skeleton, show loading/validation, events, and JSONL logging. Establishes the data model, but still doesn’t show the key failure-resilience behavior.
3. No-LLM runnable slice (steps 0–3) — my recommendation: add a demo show, deterministic runner, simulated inputs/outputs, deadlines/default cues, logging, and a test proving the show completes without an LLM. This makes the “show must go on” guarantee real, while deferring API credentials and hardware dependencies. It follows the build order in build-plan.md.
4. Add the game master immediately (through step 4): provides a more agent-like demo, but adds model/API and timeout behavior before the fallback path is proven.

I’d choose option 3 as the first meaningful harness iteration. It gives the team something runnable and testable, and leaves the Claude integration, real audio, actor page, and stage-manager controls for follow-up commits. I haven’t changed or committed anything.