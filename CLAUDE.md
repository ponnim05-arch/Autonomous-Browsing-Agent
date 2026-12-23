# Notes for agents working on this project

## Where things are
- `backend/server.py`: API, websocket and both run loops: `execute_agent_run`
  (plan_then_execute) and `_execute_agentic_run` (the four agentic strategies).
- `backend/src/agent_framework/llm_client.py`: every model call.
- `.../modules/browser_executor.py`: Playwright actions, element lookup, extraction.
- `.../modules/unified_planner.py`, `search_intelligence.py`: the plan and its fallback.
- `.../modules/answerer.py`: reads the final page and answers the user's question.
- `frontend/src/App.tsx`: websocket events to UI state.
- `frontend/src/index.css`: every colour, for both themes. Use the names (`bg-surface`,
  `text-muted`), not fixed colours. `lib/text.ts`: wording for statuses and strategies.

For callers and impact of a change, build a code graph (package `graphifyy`):
`graphify update .`, then `graphify affected <name>` or `graphify query "<question>"`.

## Checking a change
- Backend, from `backend/`: `xvfb-run -a python -m pytest -q`. On Linux containers
  two tests in `test_app_routing.py` and one in `test_system_automation.py` fail
  (desktop features), with or without your change.
- Frontend, from `frontend/`: `npx vitest run` and `npm run build`.
- Unit tests do not show whether the agent works. Also run a real task and compare
  with the page: on books.toscrape.com, category Travel, the first book is
  "It's Only the Himalayas", £45.17.

## Pitfalls already hit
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
