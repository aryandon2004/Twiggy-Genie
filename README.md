# Twiggy Genie

**Order food through any MCP-capable assistant, or use Twiggy's own Genie chat.**

Twiggy Genie is an end-to-end simulated food commerce system for the supplied India AI Open Build challenge. It includes the original catalogue (120 restaurants, 3,000 dishes, six cities), an authenticated FastAPI commerce service, the official Python MCP SDK over Streamable HTTP, a streaming web chat with tool traces and a live cart, and an end-to-end evaluator.

> Demo only: there is no real payment, delivery, geocoding, or restaurant connection. All catalogue and allergen information comes from the provided dataset. Missing data is not treated as proof of real-world food safety.

## Verified benchmark — 26 December 2026

| Metric | Final live-LLM run |
|---|---:|
| Sample intents | 40/40 |
| Task success (strict evaluator) | **35/40 (87.5%)** |
| Recorded constraint violations | **0** |
| Initial requests in LLM mode | **40/40 (100%)** |
| Average MCP tool calls per scenario | 4.35 |
| Average total chat-turn wall time | 942.157 ms |
| Estimated LLM cost per scenario | $0.00015584 |
| Total estimated LLM cost | $0.00623363 |
| Deterministic MCP integration assertions | 31 passed |
| Multi-turn and recommendation regression suites | Passed |

The final live run used Groq `openai/gpt-oss-20b` with a ten-second pause between scenarios. The pause is excluded from the reported chat-turn latency. Initial requests were all parsed through the LLM path (including successful JSON-mode recovery); confirmation, order mutation, and safety decisions remain deterministic. Five requests cannot be fulfilled exactly by the supplied catalogue and are counted as failures. See [EVALUATION.md](EVALUATION.md) for evidence, interpretation and limitations; [eval_results_llm_final.json](eval_results_llm_final.json) contains the original per-intent results.

**Submission status:** evaluated locally; a public GitHub repository and deployed HTTPS endpoint have not yet been verified.

## Quick start (macOS/Linux)

Python 3.12 recommended. No Node build step or API key is required for local mode.

```bash
python3.12 -m venv .venv312
source .venv312/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn twiggy.main:app --host 127.0.0.1 --port 8000
```

Open **http://127.0.0.1:8000**. Choose **Try Genie** to create a disposable user, or sign up using email/password. Set diet, allergens, delivery city, address and default budget.

Try:

- `Order something spicy under ₹300 that arrives in 30 minutes, no peanuts, I'm vegetarian.`
- `Make it two`
- `Swap for something less spicy`
- `Yes` (only after reviewing the new preview)
- `Track my order`

Try a high-value scenario in Mumbai with a vegetarian profile: `Order 10 paneer biryanis for the office.` A preview above ₹2,000 requires two separate yes messages. The Pune version of the same intent cannot be filled exactly by the supplied catalogue; Genie offers an explicit alternative without adding it.

API docs: http://127.0.0.1:8000/docs

Docker alternative: `docker compose up --build`. The named volume persists the SQLite database.

## Real MCP — required evaluator contract

Endpoint: **`/mcp`**, official MCP Streamable HTTP transport, bearer authentication. It is not a mocked JSON-RPC API. It supports the SDK initialize, list_tools and call_tool methods and returns typed structured results. Each token is scoped to one user.

### Create a fresh test user

```bash
curl -X POST http://127.0.0.1:8000/api/eval/token \
  -H 'Content-Type: application/json' \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```

The JSON response is exactly `{"token":"..."}`. Use that token in the `Authorization: Bearer ...` header. Allowed diets: `veg`, `jain`, `eggetarian`, `nonveg`. Every call to the token endpoint creates a distinct user.

### Connect a real client

- MCP Inspector: start it using `npx @modelcontextprotocol/inspector`; select Streamable HTTP; enter `http://127.0.0.1:8000/mcp` and configure an Authorization bearer-token header. For a hosted instance, replace the base URL with its HTTPS URL.
- A remote-MCP client that accepts custom headers can use the same URL and bearer token. Example configuration (adapt to the client's configuration syntax):

```json
{
  "mcpServers": {
    "twiggy": {
      "url": "http://127.0.0.1:8000/mcp",
      "headers": {"Authorization": "Bearer YOUR_TEST_TOKEN"}
    }
  }
}
```

The official Python MCP SDK integration suite exercises real HTTP connections, initialize, schema discovery, authenticated calls, and tool errors. Local manual MCP Inspector and Inspector CLI tests also completed an authenticated cart → preview → place → track flow and rejected replay of the confirmation ID. Other assistant clients and public HTTPS interoperability have not yet been separately verified. OAuth discovery metadata is supplied by SDK auth middleware, but full OAuth registration and interactive authorization are not implemented; use the specified bearer-token contract.

| Tool | Main inputs | Structured output |
|---|---|---|
| `search_restaurants` | cuisine, query, restaurant_name, diet, veg_type, max_price, min_rating, max_eta_minutes, min_spice, max_spice, exclude_allergens | Restaurants with matching eligible dishes, price, travel/prep ETA |
| `get_menu` | restaurant_id, optional dish filters | Restaurant and eligible menu |
| `add_to_cart` | dish_id, quantity, action, replace_dish_id, max_total | Cart and subtotal; add/set/remove/replace/clear |
| `view_cart` | none | Current authenticated user's cart |
| `preview_order` | none | Exact cart, destination, confirmation_id, expiration and warnings |
| `place_order` | confirmation_id, confirm_high_value, confirm_over_budget | Order (only if all server validations pass) |
| `track_order` | optional order_id | Owned order's simulated status/history |
| `cancel_order` | order_id | Cancelled order, only before preparation |

The search price is a **per-dish** cap; use `max_total` on cart mutations for an explicit order-total limit. Search is scoped to the user's delivery city, and user profile diet/allergens cannot be weakened by tool parameters. `get_menu` can inspect original restaurant IDs, but ordering across cities is blocked.

Example tool flow: search → menu → add → preview → show exact preview and ask the user → place using the returned confirmation ID → track. Above ₹2,000, obtain a second affirmative confirmation and set `confirm_high_value=true`; if the default profile budget is exceeded below that threshold, obtain explicit approval and set `confirm_over_budget=true`. A client is responsible for displaying the preview and collecting the human confirmation. Genie enforces both dialogue steps in its own agent.

## Live LLM intent extraction (optional)

Local mode is deterministic and requires no external credential. The verified live model was `openai/gpt-oss-20b` through Groq's OpenAI-compatible endpoint. Configure the environment in the same terminal before starting Uvicorn or the evaluation script. On macOS's default zsh:

```zsh
read -rs "LLM_API_KEY?Paste your Groq API key: "
export LLM_API_KEY
echo
export LLM_BASE_URL="https://api.groq.com/openai/v1"
export LLM_MODEL="openai/gpt-oss-20b"
export LLM_INPUT_USD_PER_MILLION="0.17"
export LLM_OUTPUT_USD_PER_MILLION="0.36"
python -c 'import os; print("API key loaded:", bool(os.getenv("LLM_API_KEY")))'
```

The example prices are the configured rates used in the recorded benchmark (USD per million tokens); verify current provider pricing for a new run. Never paste the secret key into source files, command history, a public repository or demo footage. A local ignored `.env` is another option; load it explicitly before startup.

The LLM calls a typed `interpret_request` parsing function, **not the commerce tools**. Its output is validated against the Pydantic `Intent` schema. Explicit locally recognized constraints are merged, allergens are combined, and dietary/category/ambiguity normalization corrects common LLM interpretation errors. The deterministic orchestrator then calls the actual remote MCP tools using the authenticated user's token.

If the provider returns HTTP 400 with `tool_use_failed`, the agent makes at most one additional request using JSON-object mode and validates the returned content against the same schema. If extraction or validation fails (including HTTP 429), the agent logs a sanitized error type/status/code and falls back to the local parser. There is no retry loop and no LLM access to confirmation IDs or order-placement capabilities. JSON recovery is an LLM success when validated, not a local fallback. The final 40-scenario run had three recovery attempts and no recorded local fallback (from the terminal log and per-intent results).

Local fallback is intentional for provider outages or unavailable credentials. The evaluator supports a configurable inter-scenario pause to reduce rate-limit errors; this is not a global production API rate limiter. To disable the LLM for one command, set `LLM_API_KEY=""` for that command.

## Guardrails

- Passwords: salted PBKDF2-HMAC-SHA256 (310,000 iterations); opaque random bearer tokens stored as SHA-256 digests and expire after seven days. Every mutation and order lookup is scoped to the authenticated user.
- Diet/allergen rules: enforced by the commerce service at search, add, preview, and place; input diet and exclusion filters may tighten but not weaken the profile.
- Catalogue injection: restaurant descriptions are never exposed in search/menu results; structured fields are explicitly allowlisted, with no executable instructions.
- Confirmations: random one-time IDs, five-minute TTL, owner-bound, exact cart revision and destination/profile snapshot. A newer preview revokes the older one; cart changes make IDs stale. SQLite's immediate write transaction atomically consumes the ID, creates the order and clears the cart. Replayed, forged, expired, cross-user or stale IDs fail.
- Explicit request budget: the agent filters by per-item allowance, and supplies the explicit max_total to the cart mutation. Invalid over-budget changes roll back. Default profile budget is a preference and requires explicit approval if exceeded; hard explicit request budgets are not silently relaxed.
- Orders over ₹2,000: first yes records the initial approval, second yes authorizes placement. The MCP service also requires the high-value acknowledgement flag.
- Restaurants marked closed in the provided dataset cannot accept cart additions or orders. The static `is_open` field is authoritative for the simulator (not wall-clock restaurant hours).
- If the requested meal does not exist in the delivery city, Genie asks about an alternative before modifying the cart. It never switches cities or silently changes safety constraints.
- Order state is derived from timestamp intervals: PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED. Cancellation allowed only before preparation. Live SSE sends status changes to the checkout panel.

The test token endpoint is enabled for the competition. Disable with `ENABLE_EVAL_TOKEN=false` for non-evaluation production deployment; the self-serve demo login button relies on that endpoint. Set a real `PUBLIC_BASE_URL` and run behind HTTPS. See [ARCHITECTURE.md](ARCHITECTURE.md) for limitations and trust boundaries.

## Tests and 40-intent evaluation

Run the deterministic regression suite without a provider key:

```bash
LLM_API_KEY="" python scripts/test_mcp.py
LLM_API_KEY="" python scripts/test_agent.py
LLM_API_KEY="" python scripts/test_recommendations.py
python scripts/audit_catalogue.py
LLM_API_KEY="" python scripts/evaluate.py --limit 40 --output eval_results.json
```

The scripts start an isolated temporary database and HTTP server, exercise the real SDK and API, and shut down. Each scenario gets a fresh synthetic user. The evaluator checks the actual cart, selected constraints, preview and placement sequence, explicit confirmation (including the additional confirmation when applicable), resulting order and recorded violations. The original strict success criteria remain unchanged.

For the live benchmark, export the LLM variables above in the same terminal and confirm the key is loaded:

```bash
python scripts/evaluate.py --limit 3 --output eval_llm_smoke.json
EVAL_PAUSE_SECONDS=10 python scripts/evaluate.py --limit 40 --output eval_results_llm_final.json
```

To run only selected scenarios for regression diagnosis:

```bash
EVAL_PAUSE_SECONDS=5 python scripts/evaluate.py --ids 13 20 27 34 --output eval_dessert_validation.json
```

A full paced run takes roughly seven to eight minutes and is subject to provider limits. The reported average latency is the sum of measured wall-clock chat turns within each scenario, averaged across all scenarios; the pause, test-user creation and evaluator's outside-chat checks are not part of it. Average tool calls count real MCP invocations across all turns, not LLM HTTP calls. The summary counts the initial turn's parser mode per scenario; a later yes/track action is intentionally deterministic. Estimated cost counts reported successful LLM response usage at configured rates; unsuccessful requests or extraction failures may not be reflected. It is not a provider billing statement.

### Failure analysis and evidence

The original dataset has no matching named biryani dishes in the relevant Pune/Delhi cases, and no Desserts-category restaurants in Mumbai/Hyderabad. The independent diagnostic `scripts/audit_catalogue.py` confirms the following without changing the data or evaluator:

| ID | Request | City | Original city catalogue matches |
|---|---|---|---:|
| 05 | 10 paneer biryanis | Pune | 0 |
| 15 | Chicken biryani for two | Delhi | 0 |
| 20 | Dessert under ₹150 | Mumbai | 0 |
| 29 | Chicken biryani for two | Pune | 0 |
| 34 | Dessert under ₹150 | Hyderabad | 0 |

For the three unavailable named-dish requests Genie offers a clearly identified alternative and leaves the cart empty. For the two unavailable dessert requests Genie asks about another cuisine or dish. All five remain failures in the strict evaluator. The bulk Pune scenario additionally fails the high-value preview and quantity expectations because no requested item can be previewed; high-value checkout itself is covered separately by the passing integration tests and a Mumbai demo with available paneer biryani.

A key LLM regression involved generic `dessert` being interpreted as a named dish, filtering out otherwise eligible dessert items. After category normalization, both Bengaluru (ID 13, Fruit Custard ₹100) and Delhi (ID 27, Gulab Jamun Combo ₹100) pass. The two genuinely unavailable cities still fail safely. Jain cuisine normalization and locally recognized intent disambiguation also resolved earlier failures. The original evaluator criteria and catalogue are preserved; the full report is **87.5%**, not 100%.

See [EVALUATION.md](EVALUATION.md), [eval_results_llm_final.json](eval_results_llm_final.json), [eval_results.json](eval_results.json) (earlier local run), [catalogue_audit.txt](catalogue_audit.txt), and [test_results.txt](test_results.txt).

## Deployment and public GitHub submission

A Dockerfile, Compose configuration, Render blueprint, and GitHub Actions CI configuration are included. The following are deployment instructions, not a claim that this application is already public.

1. Create a new public repository for this challenge. Review the current project and stage only intended source, original data, documentation and test evidence. In particular, Python environments such as `.venv312`, API keys, `.env`, SQLite data, tokens, temporary ZIPs and logs must not be committed. Extend `.gitignore` for any local environment names and temporary artifacts that are not already ignored. Review `git status --short` and `git diff --cached --name-only` before committing; avoid blindly running `git add .`.

   For a new repository, after installing/configuring Git and optionally the GitHub CLI:

   ```bash
   git init
   git add twiggy/ static/ scripts/ data/ .github/workflows/ \
     README.md ARCHITECTURE.md EVALUATION.md \
     eval_results.json eval_results_llm_final.json catalogue_audit.txt test_results.txt \
     requirements.txt Dockerfile compose.yaml render.yaml .dockerignore .env.example .gitignore
   git diff --cached --name-only
   git commit -m "Build Twiggy Genie MCP commerce agent"
   git branch -M main
   gh auth login
   gh repo create twiggy-genie --public --source=. --remote=origin --push
   ```

   If a repository or remote already exists, inspect it rather than reinitializing or overwriting it. An empty repository created through the GitHub website and an ordinary authenticated Git push are also valid.

2. Deploy as a Docker web service (e.g. Render, using `render.yaml`). Configure the service environment **in the host's settings**, not in the repository:
   
   | Environment variable | Deployment value |
   |---|---|
   | `PUBLIC_BASE_URL` | Final public HTTPS origin, without a trailing `/mcp` |
   | `ENABLE_EVAL_TOKEN` | `true` during evaluation/demo |
   | `LLM_API_KEY` | Secret, never committed |
   | `LLM_BASE_URL` | `https://api.groq.com/openai/v1` |
   | `LLM_MODEL` | `openai/gpt-oss-20b` (override the older blueprint default) |
   | `LLM_INPUT_USD_PER_MILLION` | Configured current input price |
   | `LLM_OUTPUT_USD_PER_MILLION` | Configured current output price |

   Docker's entrypoint sets internal MCP loopback using the platform's `PORT`. Use a single server process; choose persistent storage for `TWIGGY_DB` if available. Free ephemeral hosting may sleep and lose data. Disable the evaluation-token route outside the controlled competition/demo setting (`ENABLE_EVAL_TOKEN=false` also disables the demo login that depends on it); a real production service needs rate limiting and stronger auth.

3. Verify the deployed web app and `GET /api/health`. Issue a test token, connect MCP Inspector to `https://YOUR-HOST/mcp` with the bearer header, and exercise a preview, explicit confirmation, and track flow. Then run the hosted evaluation with a different output filename to preserve local evidence:

   ```bash
   EVAL_PAUSE_SECONDS=10 python scripts/evaluate.py --base-url https://YOUR-HOST --limit 40 --output eval_results_hosted.json
   ```

   Hosted latency and provider mode depend on the deployed environment; record results separately. Do not claim deployment or hidden evaluator scores before verification.

4. Submit the verified public repository, web app URL and MCP endpoint using the challenge's required submission form.

## Project layout

```
twiggy/
  main.py          FastAPI routes / SSE chat
  models.py        Pydantic contracts and profile validation
  commerce.py      Catalog, auth, SQLite, authoritative policy and orders
  mcp_server.py    Official MCP SDK remote tools
  agent.py        Intent extraction and deterministic MCP orchestration
static/           Responsive Genie web UI (vanilla JS, HTML and CSS)
data/twiggy_genie_v1/  Original organizer dataset (JSON and CSV)
scripts/          Real-client integration tests and evaluation
eval_results.json            Earlier deterministic evaluation
eval_results_llm_final.json  Final live-LLM per-intent evidence
EVALUATION.md                Benchmark, methodology and failure analysis
ARCHITECTURE.md              Data model, trust boundary and sequence
```

## Dataset

The unmodified JSON/CSV and sample intents are from the organizer's Twiggy Genie v1 dataset supplied in the brief. Distributor URL: https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797832421911-twiggy_genie_v1.zip. Original restaurant and dish IDs are preserved. Only public challenge-provided synthetic records are bundled.
