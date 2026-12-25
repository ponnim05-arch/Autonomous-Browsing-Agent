# Notes for agents working on this project

## Where things are
- `backend/server.py`: API, websocket and both run loops: `execute_agent_run`
  (plan_then_execute) and `_execute_agentic_run` (the four agentic strategies).
- `backend/src/agent_framework/llm_client.py`: every model call.
- `.../modules/browser_executor.py`: Playwright actions, element lookup, extraction.
- `.../modules/unified_planner.py`, `search_intelligence.py`: the plan and its fallback.
- `.../modules/answerer.py`: reads the final page and answers the user's question.
- `.../system_automation/`: tasks on the computer itself. `understanding.py` (the model
  splits every task into parts and picks browser or computer), `computer_agent.py` (the
  loop), `computer.py` (the tools and the permission questions), `windows.py`.
- `frontend/src/App.tsx`: websocket events to UI state.
- `frontend/src/index.css`: every colour, for both themes. Use the names (`bg-surface`,
  `text-muted`), not fixed colours. `lib/text.ts`: wording for statuses and strategies.

For callers and impact of a change, build a code graph (package `graphifyy`):
`graphify update .`, then `graphify affected <name>` or `graphify query "<question>"`.

## Checking a change
- Backend, from `backend/`: `xvfb-run -a python -m pytest -q`. All should pass;
  `test_on_windows.py` is skipped there. It and the packaged program run on GitHub's
  Windows machine for every pull request (`windows-tests.yml`).
- Frontend, from `frontend/`: `npx vitest run` and `npm run build`.
- Unit tests do not show whether the agent works. Also run a real task and compare
  with the page: on books.toscrape.com, category Travel, the first book is
  "It's Only the Himalayas", £45.17.

## Pitfalls already hit
- Never decide what a task means with keyword rules. "Open spotify and play ..." became
  "open spotify", and "save that file documents" became a file search.
- A run on the computer is a success only when `unfinished()` finds proof for every part.
  Never take the model's word, and never record "nothing found" as success.
- Every action on the computer goes through `Computer.run`. A new tool that deletes,
  replaces, sends, runs code or turns something off needs a question in `_question`, with
  a test. The agent must never be able to click in its own window.
- Test prompts with the real model. It wrote arguments in forms no scripted test had.
- NVIDIA answers 429 to some requests even at a slow pace; `llm_client` waits and goes on.
- Always state whether the model should reason; leaving it out means "on" at the
  server, several times slower, and it can spend all of `max_tokens`.
- Keep one retry layer. SDK clients use `max_retries=0`.
- With reasoning off the default model often drops the opening quote of a sentence
  inside JSON. Ask for plain text when you want a sentence.
- `_resolve_element` shares one waiting budget across all guesses; a new guess must
  use `wait_ms(...)`, not its own timeout. A timeout of 0 means no limit.
- Decomposer `verify` sub-tasks are not executed: a browser can only wait for them.
- Screenshots are JPEG and are sent to the app after every step.
- The live server has 512 MB and 0.15 CPU. YouTube alone needs 380 to 650 MB, and no
  Chromium flag changes that. `_guard_memory` in `server.py` stops such a run. Avoid
  heavy imports (pandas took 40 MB, and seconds to load on that CPU).
