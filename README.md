# Twiggy Genie

**An AI-powered food ordering assistant built on the Model Context Protocol (MCP).**

Twiggy Genie translates natural-language food requests into authenticated commerce operations, from restaurant discovery and cart management to order confirmation and delivery tracking. The application combines a conversational web interface, a FastAPI commerce backend, an official MCP SDK server, and an optional large language model for intent extraction.

Developed for the India AI Open Build challenge using the original Twiggy Genie v1 dataset.

> **Demo scope:** Orders, delivery and estimated arrival times are simulated. No real payments are processed, and the application is not connected to live restaurants or delivery providers.

## Live demo

- **Web application:** [twiggy-genie-yv44.onrender.com](https://twiggy-genie-yv44.onrender.com/)
- **API documentation:** [OpenAPI / Swagger UI](https://twiggy-genie-yv44.onrender.com/docs)
- **Health endpoint:** [`/api/health`](https://twiggy-genie-yv44.onrender.com/api/health)
- **MCP endpoint:** `https://twiggy-genie-yv44.onrender.com/mcp` (Streamable HTTP, bearer authentication)

### Test login / demo access

Open the web application and select **Try Genie**. The enabled evaluation-token endpoint creates a fresh disposable demo user; no administrator credentials, shared password, or API key are required. Select the delivery city, diet, allergen restrictions, address and budget in the profile form. Alternatively, the application supports email/password signup and login.

For external MCP clients, obtain a fresh bearer token as described in [MCP client authentication](#mcp-client-authentication), replacing the localhost origin with the public origin. Demo accounts and tokens may be reset when the free hosting instance restarts.

## Features

- **Conversational ordering:** Find dishes using natural-language requests, dietary preferences, cuisine, budget, spice tolerance and delivery-time constraints.
- **Authenticated MCP integration:** Eight typed commerce tools exposed through the official Python MCP SDK using Streamable HTTP.
- **Personalized recommendations:** Vegetarian, Jain, eggetarian and non-vegetarian profiles, with allergen exclusions and city-specific searches.
- **Interactive checkout:** Live cart, quantity changes, dish substitutions, order previews and explicit confirmation before placement.
- **High-value order protection:** Additional explicit confirmation for orders above ₹2,000.
- **Order management:** Simulated delivery tracking, order history and cancellation before preparation begins.
- **Resilient intent extraction:** Optional LLM-based parsing with validated structured output and a deterministic local fallback.
- **Transparent tool execution:** Streaming chat responses and expandable MCP tool traces.

### Implementation and verification status

| Capability | Status / evidence |
| --- | --- |
| Restaurant and menu search, original dataset and city filtering | Implemented; local integration tests and hosted evaluation |
| Account signup/login, profile, bearer authentication and cart isolation | Implemented; local integration tests; hosted token issuance verified |
| Eight typed MCP tools, Streamable HTTP | Implemented; all eight discovered and authenticated `view_cart` executed on public HTTPS |
| Chat, cart edits, alternatives and order previews | Implemented; local multi-turn tests and hosted benchmark |
| Explicit checkout approval, extra confirmation above ₹2,000, replay and expiry protection | Implemented; local integration and checkout tests |
| Simulated order tracking and cancellation | Implemented; local integration tests and manual demo |
| LLM intent extraction with deterministic fallback | Implemented; local all-LLM benchmark and hosted mixed-mode benchmarks |
| Docker deployment, CI and public hosting | Implemented; successful GitHub Actions run and Render deployment |
| Real payment, live restaurant integration, durable production storage and full interactive OAuth | Not implemented; outside the prototype's scope |

## Evaluation results

Recorded local and hosted end-to-end evaluations of the 40 original sample intents, completed on 26 December 2026.

| Metric | Final live-LLM run |
| --- | ---: |
| Scenarios evaluated | 40 |
| Strict task success | **35/40 (87.5%)** |
| Recorded constraint violations | **0** |
| Initial requests processed in LLM mode | **40/40 (100%)** |
| Average MCP tool calls per scenario | 4.35 |
| Average measured chat-turn latency per scenario | 942.157 ms |
| Estimated LLM cost per scenario | $0.00015584 |
| Total estimated LLM cost | $0.00623363 |
| Deterministic MCP integration assertions | **31 passed** |
| Multi-turn agent and recommendation regression suites | Passed |

The live benchmark used Groq's OpenAI-compatible API with the `openai/gpt-oss-20b` model. The latency metric sums the measured chat turns within each scenario and excludes the deliberate ten-second inter-scenario pause, test-user creation and checks outside the chat flow. Estimated LLM costs use configured token rates and reported response usage; unsuccessful requests may not be included.

All 40 initial requests were processed through the LLM path, including validated JSON-mode recovery where needed. Checkout operations and policy enforcement remain deterministic.

Five scenarios did not achieve strict task success because the requested dishes or cuisine were unavailable in the respective city catalogue. Alternatives required explicit acceptance; the agent did not silently substitute dishes or weaken constraints. The original dataset and strict evaluation criteria were preserved.

See [EVALUATION.md](EVALUATION.md) for detailed methodology, failure analysis and limitations, and [eval_results_llm_final.json](eval_results_llm_final.json) for the per-intent evidence. The local live-LLM run is the reference benchmark.

### Hosted benchmark and resilience

| Metric | Local live LLM | Hosted run (10 s pause) | Hosted run (30 s pause) |
| --- | ---: | ---: | ---: |
| Task success | 35/40 (87.5%) | 35/40 (87.5%) | 35/40 (87.5%) |
| Recorded constraint violations | 0 | 0 | 0 |
| Initial turns in LLM mode | 40 | 16 | 3 |
| Initial turns in local fallback | 0 | 24 | 37 |
| Average MCP calls per scenario | 4.35 | 4.35 | 4.35 |
| Average measured chat-turn latency per scenario | 942.157 ms | 2,275.689 ms | 2,373.322 ms |
| Estimated total LLM cost | $0.00623363 | $0.00262569 | $0.00053763 |

The deployed service passed a three-scenario hosted smoke test (3/3, all in LLM mode). Both full hosted runs preserved the same strict task success and zero recorded violations. The hosted runs are **mixed-mode evaluations**, not all-LLM benchmarks. Render logs for the first hosted full run reported Groq HTTP 429 / `rate_limit_exceeded`. A 30-second pause did not restore all-LLM execution. The exact exhausted quota was not independently established; the provider's observed limits include requests per minute and requests per day. Lower hosted cost reflects reduced successful model usage and is not evidence of better LLM efficiency.

See [EVALUATION.md](EVALUATION.md#9-hosted-validation-and-evaluation) for hosted methodology, evidence and limitations.

## Architecture

```mermaid
flowchart TD
    U[User] --> UI[Genie Web Interface]
    UI --> API[FastAPI Chat and REST API]
    API --> A[Genie Agent]
    A <--> LLM[Optional LLM Intent Parser]
    A --> C[Official MCP SDK Client]
    C -->|Authenticated Streamable HTTP| M[MCP Server]
    E[External MCP Client] -->|Bearer Token| M
    M --> S[Commerce Service and Policy Enforcement]
    API --> S
    S --> DB[(SQLite)]
    S --> D[Original Catalogue]
```

The LLM interprets requests into a validated Pydantic intent schema. A deterministic orchestrator merges recognized constraints, selects suitable actions and invokes the real MCP endpoint. REST and MCP operations share the same authoritative commerce service. The model does not directly execute commerce mutations or receive confirmation IDs.

Read [ARCHITECTURE.md](ARCHITECTURE.md) for the component design, data model, trust boundaries and checkout sequence.

### Technology stack

| Layer | Technologies |
| --- | --- |
| Frontend | HTML, CSS, JavaScript, Server-Sent Events (SSE) |
| Backend | Python 3.12, FastAPI, Uvicorn |
| Agent | Structured LLM intent extraction, Pydantic, deterministic orchestration |
| MCP | Official Python MCP SDK, Streamable HTTP, bearer authentication |
| LLM provider | Groq, OpenAI-compatible API (`openai/gpt-oss-20b` in the benchmark) |
| Persistence | SQLite |
| Deployment and CI | Docker, Docker Compose, Render, GitHub Actions |

## Getting started

### Prerequisites

- Python 3.12 recommended
- Git
- Docker and Docker Compose (optional)
- Node.js and npm (optional, for MCP Inspector)
- Groq API key (optional, for LLM mode)

Local mode works without an external API key or a Node.js frontend build step.

### Run locally (macOS/Linux)

```bash
git clone https://github.com/aryandon2004/Twiggy-Genie.git
cd Twiggy-Genie

python3.12 -m venv .venv312
source .venv312/bin/activate
python -m pip install -r requirements.txt

python -m uvicorn twiggy.main:app --host 127.0.0.1 --port 8000
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). Select **Try Genie** for a temporary demo account or create an account using email and password. Configure the delivery city, address, dietary preferences, allergens and default budget.

### Example requests

With a vegetarian profile in Bengaluru, try:

- “Order something spicy under ₹300 that arrives in 30 minutes, no peanuts.”
- “Make it two.”
- “Swap for something less spicy.”
- “Yes” — after reviewing the updated order preview.
- “Track my order.”

To demonstrate the high-value checkout flow, set the delivery city to Mumbai and the default budget to ₹3,000, then request “Order 10 paneer biryanis for the office.” Orders above ₹2,000 require two separate affirmative confirmations.

### Run with Docker

```bash
docker compose up --build
```

The application is available at [http://127.0.0.1:8000](http://127.0.0.1:8000). The Compose configuration uses a named volume for SQLite persistence.

### Enable LLM mode (optional)

Configure the following variables in the same terminal before starting Uvicorn or running the evaluator. This example reads the key without echoing it or embedding it in shell history:

```bash
printf 'Groq API key: '
read -r -s LLM_API_KEY
printf '\n'
export LLM_API_KEY
export LLM_BASE_URL="https://api.groq.com/openai/v1"
export LLM_MODEL="openai/gpt-oss-20b"
export LLM_INPUT_USD_PER_MILLION="0.17"
export LLM_OUTPUT_USD_PER_MILLION="0.36"
```

The example token rates reproduce the recorded benchmark configuration (USD per million tokens). Use the applicable provider rates for new cost estimates. For Docker Compose, the same settings can be supplied through a local ignored `.env` file; see [`.env.example`](.env.example). When running Uvicorn directly, export the variables before startup.

When the provider returns a tool-use error, the parser can attempt one JSON-mode recovery request. If extraction or validation fails, including rate-limit errors, the local parser provides a fallback. No key is required for deterministic local mode. Never commit API keys or real credentials.

## API and MCP integration

| Endpoint | Purpose |
| --- | --- |
| `/` | Genie web application |
| `/docs` | Interactive FastAPI documentation |
| `/api/health` | Service health and catalogue counts |
| `/api/eval/token` | Fresh demo/evaluation account token |
| `/mcp` | Authenticated Streamable HTTP MCP endpoint |

### MCP client authentication

The MCP server supports SDK initialization, tool discovery and typed tool calls. Tokens identify the authenticated user; the caller does not supply a user ID to the commerce tools.

To create a demo token while the evaluation-token route is enabled:

```bash
curl -X POST http://127.0.0.1:8000/api/eval/token \
  -H 'Content-Type: application/json' \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```

The response contains a `token` value. Each request creates an isolated user. Supply the token as an HTTP `Authorization: Bearer YOUR_TEST_TOKEN` header for subsequent calls. Supported diet values are `veg`, `jain`, `eggetarian` and `nonveg`.

Start MCP Inspector:

```bash
npx @modelcontextprotocol/inspector
```

Select Streamable HTTP, configure the server URL as `http://127.0.0.1:8000/mcp`, and supply the bearer authorization header. A compatible external MCP client can use the same URL and token. For example, adapt this configuration to the client's supported syntax:

```json
{
  "mcpServers": {
    "twiggy": {
      "url": "http://127.0.0.1:8000/mcp",
      "headers": {
        "Authorization": "Bearer YOUR_TEST_TOKEN"
      }
    }
  }
}
```

Local interoperability was validated using the official Python MCP SDK and MCP Inspector, including authenticated cart, preview, placement, order tracking and rejection of confirmation replay. Other clients require independent compatibility testing. Full interactive OAuth registration and authorization are not implemented; use the bearer-token contract.

### Available MCP tools

| Tool | Main inputs | Purpose |
| --- | --- | --- |
| `search_restaurants` | Query, cuisine, restaurant name, diet, price, rating, spice, ETA, allergens | Discover restaurants with eligible dishes in the delivery city |
| `get_menu` | Restaurant ID, optional dish filters | Retrieve eligible menu items |
| `add_to_cart` | Dish ID, quantity, action, replacement ID, maximum total | Add, set, remove, replace or clear cart items |
| `view_cart` | None | Retrieve the current user's cart, total and ETA |
| `preview_order` | None | Return the exact order preview, confirmation ID, expiry and warnings |
| `place_order` | Confirmation ID, high-value and over-budget acknowledgements | Place a validated order after confirmation |
| `track_order` | Optional order ID | Retrieve an owned order's simulated status and history |
| `cancel_order` | Order ID | Cancel an eligible order before preparation begins |

Search `max_price` is a per-dish cap. Use `max_total` for a hard cart-total limit. Diet and allergen filters cannot weaken the authenticated user's profile.

### Checkout workflow

```text
Search / menu -> Cart -> Preview -> Explicit user confirmation
                              -> Additional confirmation if required
                              -> Place order -> Track order
```

External MCP clients must show the exact preview and obtain the user's affirmative confirmation before calling `place_order` with the latest `confirmation_id`. For orders above ₹2,000, collect a second explicit confirmation and set `confirm_high_value=true`. Obtain explicit approval for totals above the profile budget and set `confirm_over_budget=true` when applicable. The Genie agent enforces these conversational steps; the service validates the confirmation ID and required acknowledgement flags.

## Safety and security design

- **Authentication and ownership:** Salted PBKDF2-HMAC-SHA256 password hashes (310,000 iterations), opaque bearer tokens stored as SHA-256 digests with seven-day expiry, and user-scoped carts and orders.
- **Dietary policy:** Profile diet and allergen exclusions are enforced at search, cart mutation, preview and placement; model output cannot relax them.
- **Catalogue trust boundary:** Search and menu responses expose allowlisted structured fields and exclude restaurant descriptions that may contain injected instructions.
- **Transactional checkout:** One-time confirmation IDs with a five-minute default TTL, bound to user, cart revision and destination/profile snapshot. Changes invalidate previous previews; expired, replayed, forged and cross-user confirmations are rejected. Order creation, consumption of the confirmation ID and cart clearing are atomic.
- **Budget checks:** Explicit request budgets are enforced as hard limits; exceeding a default profile budget requires affirmative approval.
- **Availability and alternatives:** Closed restaurants and out-of-city ordering are blocked. An unavailable exact dish triggers clarification or a clearly identified alternative before the cart is changed.
- **Order lifecycle:** `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`. Cancellation is permitted only before preparation. Status updates stream to the web interface.

All dietary and allergen decisions rely on the supplied synthetic catalogue. Missing allergen records do not establish real-world food safety.

## Testing and reproducibility

Run the deterministic regression tests without an LLM credential:

```bash
LLM_API_KEY="" python scripts/test_mcp.py
LLM_API_KEY="" python scripts/test_agent.py
LLM_API_KEY="" python scripts/test_recommendations.py
python scripts/audit_catalogue.py
```

Run the strict 40-intent evaluation in local mode:

```bash
LLM_API_KEY="" python scripts/evaluate.py --limit 40 --output eval_results_local_rerun.json
```

For LLM evaluation, export the LLM environment variables first:

```bash
python scripts/evaluate.py --limit 3 --output eval_llm_smoke.json
EVAL_PAUSE_SECONDS=10 python scripts/evaluate.py --limit 40 --output eval_results_llm_rerun.json
```

The tests and evaluator start an isolated temporary database and HTTP server by default. Each evaluation scenario receives a fresh user. The evaluator verifies the cart, constraints, order preview, confirmation sequence and resulting order. The inter-scenario pause reduces pressure on provider rate limits. Re-runs use separate filenames to preserve the committed benchmark evidence.

### Evaluation evidence

| File | Contents |
| --- | --- |
| [EVALUATION.md](EVALUATION.md) | Methodology, results and failure analysis |
| [eval_results_llm_final.json](eval_results_llm_final.json) | Final 40-intent live-LLM results |
| [eval_results.json](eval_results.json) | Earlier deterministic evaluation |
| [catalogue_audit.txt](catalogue_audit.txt) | Independent catalogue-availability diagnostic |
| [test_results.txt](test_results.txt) | Integration and regression test evidence |

The five strict failures were:

| Scenario | City | Request | Exact catalogue matches |
| --- | --- | --- | ---: |
| 05 | Pune | 10 paneer biryanis | 0 |
| 15 | Delhi | Chicken biryani for two | 0 |
| 20 | Mumbai | Dessert under ₹150 | 0 |
| 29 | Pune | Chicken biryani for two | 0 |
| 34 | Hyderabad | Dessert under ₹150 | 0 |

The original evaluator counts these as failures even when the agent handles the unavailable request safely. High-value ordering is validated separately using available dishes.

## Deployment

The repository includes a [Dockerfile](Dockerfile), [Compose configuration](compose.yaml), [Render blueprint](render.yaml) and [GitHub Actions workflow](.github/workflows/ci.yml).

Deploy the application as a Docker web service. The Docker entrypoint binds Uvicorn to the hosting platform's port and configures the internal MCP loopback URL. Use a single server process and configure environment variables through the hosting platform.

| Environment variable | Purpose |
| --- | --- |
| `PUBLIC_BASE_URL` | Public HTTPS origin, without the `/mcp` path |
| `ENABLE_EVAL_TOKEN` | Enables demo/evaluation token issuance |
| `LLM_API_KEY` | Optional LLM provider secret |
| `LLM_BASE_URL` | OpenAI-compatible provider API URL |
| `LLM_MODEL` | Model identifier; use `openai/gpt-oss-20b` to reproduce the benchmark configuration |
| `LLM_INPUT_USD_PER_MILLION` | Configured input token rate for cost estimation |
| `LLM_OUTPUT_USD_PER_MILLION` | Configured output token rate for cost estimation |
| `TWIGGY_DB` | SQLite database path on writable storage |

Use `/api/health` for the service health check. Supply the public HTTPS origin in `PUBLIC_BASE_URL` so the MCP server accepts the configured host. The deployed MCP endpoint is the public origin followed by `/mcp`.

Persistent storage is recommended to preserve data across restarts. Free-tier ephemeral hosting may sleep or lose stored state. The public demo-token endpoint is intended for controlled evaluation; disable it with `ENABLE_EVAL_TOKEN=false` outside that setting. This also disables the self-serve **Try Genie** flow. A public service using an external LLM requires appropriate access controls, rate limiting and provider usage limits.

To evaluate the deployed instance (when sufficient provider quota remains):

```bash
EVAL_PAUSE_SECONDS=10 python scripts/evaluate.py \
  --base-url https://twiggy-genie-yv44.onrender.com --limit 40 --output eval_results_hosted_rerun.json
```

Hosted evaluation requires the evaluation-token endpoint to be enabled. Use a new output file for each run. Free-tier cold starts, shared hosting limits, and external provider quotas can affect availability and latency.

### Continuous integration

GitHub Actions is configured to install dependencies, compile the Python application, run MCP integration and agent tests, execute the 40-intent local evaluation, and upload its results as an artifact.

## Project structure

```text
Twiggy-Genie/
├── twiggy/
│   ├── main.py                  # FastAPI routes and streaming chat
│   ├── models.py                # Typed schemas and profile validation
│   ├── commerce.py              # Persistence, catalogue and commerce policies
│   ├── mcp_server.py            # Authenticated MCP tools
│   └── agent.py                 # Intent extraction and MCP orchestration
├── static/                      # Web interface
├── data/twiggy_genie_v1/         # Original catalogue and sample intents
├── scripts/                     # Diagnostics, integration tests and evaluation
├── .github/workflows/           # Continuous integration
├── Dockerfile
├── compose.yaml
├── render.yaml
├── requirements.txt
├── ARCHITECTURE.md
├── EVALUATION.md
└── README.md
```

## Dataset and limitations

The application uses the original organizer-provided [Twiggy Genie v1 dataset](data/twiggy_genie_v1/README.md): 120 restaurants, 3,000 dishes and 40 sample intents across Bengaluru, Mumbai, Delhi, Hyderabad, Chennai and Pune. Both JSON and CSV files are retained, with original restaurant and dish IDs unchanged.

- Restaurant availability is based on the dataset's static `is_open` field.
- Delivery estimates use catalogue preparation times and simulated travel times, not live routing or geocoding.
- The original catalogue limits available menu options; not every user request has an exact match.
- The LLM path depends on provider availability and rate limits; local mode remains available without external credentials.
- The application is a competition prototype, not a production commerce platform. Real payments, restaurant integration, verified allergen information, production-grade authorization and operational rate limiting are outside its scope.

## AI usage log

AI assistance was used transparently during development. This log summarizes development activities rather than purporting to reproduce every individual prompt.

| Tool / phase | Use |
| --- | --- |
| ChatGPT — implementation and design | Assisted with architecture, implementation drafts, code changes and explanations for the commerce API, MCP integration, agent and web interface. |
| ChatGPT — debugging and validation | Assisted with interpreting terminal errors, diagnosing intent parsing and catalogue gaps, refining test cases, and investigating provider errors and rate limiting. |
| ChatGPT — documentation and deployment | Assisted with project documentation, Git/GitHub setup guidance, container configuration, deployment instructions, and analysis of local and hosted evaluation outputs. |
| Groq `openai/gpt-oss-20b` — runtime | Parses food requests into a typed intent schema. A validated JSON recovery path handles eligible tool-use errors, and a deterministic parser handles provider or validation failures. The LLM does not authorize purchases or directly perform commerce mutations. |

The developer ran the test suites, checked the evaluator outputs, created and pushed the repository, configured Render, and verified public token issuance and MCP discovery/execution. The benchmark results distinguish model-assisted intent parsing from deterministic policy enforcement and fallback. No API keys or bearer tokens are included in this log.

## Author

**Aryan Dongare** — [GitHub](https://github.com/aryandon2004)
