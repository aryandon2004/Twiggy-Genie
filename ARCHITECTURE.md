# Twiggy Genie architecture

## 1. System boundary

```mermaid
flowchart LR
    A[External MCP assistant] -->|Bearer token / Streamable HTTP| M[Official MCP SDK /mcp]
    U[Genie browser] -->|Bearer token / SSE| G[FastAPI /api/chat]
    G --> I[Intent parser]
    G -->|MCP SDK client over HTTP| M
    I -. typed extraction / optional JSON recovery .-> L[OpenAI-compatible LLM]
    M --> C[Authoritative Commerce Service]
    R[REST Commerce API] --> C
    C --> D[(SQLite / transactional user state)]
    C --> S[Read-only challenge catalogue]
    C --> O[Order simulator]
    O -->|Status SSE| U
```

The MCP server and HTTP commerce routes are two adapters over one service, not two copies of business logic. Genie uses an official MCP client to make actual HTTP MCP calls to the same endpoint exposed to external assistants. API initialization seeds the catalogue and starts the MCP session manager. Streamable HTTP uses stateless JSON responses, so each authenticated request carries its token.

## 2. Data model

| Entity | Keys / significant columns |
|---|---|
| restaurants | original ID, source JSON |
| dishes | original ID, restaurant FK, source JSON |
| users | user ID, optional unique email, salted password hash, validated profile JSON |
| tokens | token hash PK, user FK, expiry |
| carts | user FK/PK, monotonically increasing revision |
| cart_items | (user FK, dish FK) PK, quantity 1–100 |
| confirmations | unique random ID, user FK, cart revision, exact cart/address/profile snapshot, expiry, consumed flag |
| orders | random order ID, user FK, unique confirmation FK, immutable snapshot, placement and cancellation timestamps |
| chat_state | user FK/PK, pending confirmation and extra-approval state, selected constraints and read-only alternatives |

SQLite enforces foreign keys, primary/unique keys and quantity checks. WAL mode supports concurrent reads. All cart updates and placing/cancellation operations use BEGIN IMMEDIATE, so conflicting writes serialize. Atomic placement consumes one ID, creates one order, clears the cart, and bumps its revision in the same transaction. Failed checks perform no mutation. Authenticated user ID always comes from the bearer token, never from input tool arguments. The catalogue is seeded into SQLite and read from immutable source JSON maps for fast filtering.

## 3. Critical order sequence

```mermaid
sequenceDiagram
    participant U as User
    participant A as Assistant / Genie
    participant M as MCP tool adapter
    participant C as Commerce policy + DB
    U->>A: Food request
    A->>M: search_restaurants(filters)
    M->>C: Search safe structured catalogue
    C-->>A: Eligible restaurants and dishes
    A->>M: get_menu + add_to_cart
    M->>C: Recheck profile/city/open status/explicit max_total
    A->>M: preview_order
    M->>C: Snapshot cart, profile, revision, address + TTL
    C-->>A: Preview and opaque confirmation ID
    A-->>U: Show exact items, amount and estimated ETA
    U->>A: yes
    alt Total exceeds ₹2,000
        A-->>U: Ask for explicit additional confirmation
        U->>A: yes again
    end
    A->>M: place_order(confirmation_id, acknowledgement flags)
    M->>C: Owner, expiry, unused, revision, full snapshot, constraints
    C->>C: Atomic consume + order insert + cart clear
    C-->>A: PLACED order
    A-->>U: Order ID and progress
```

A confirmation object is a server-side capability bound to the preview. It cannot be constructed from a prompt, copied from another user, replayed, or reused after cart edit or profile change. A malicious external client can claim that its human confirmed by calling the tool; this bearer-token protocol cannot cryptographically prove a human clicked yes. Genie itself enforces explicit yes messages and requires two separate yes messages above ₹2,000. A production system needing stronger human-presence guarantees should use a first-party signed checkout approval UI or an out-of-band user-presence service. Do not trust a string inside restaurant/menu data to authorize anything.

## 4. Ask vs act

- Parse explicit cuisine, dish, restaurant, dietary/allergy constraints, total price, ETA, spice and quantity. Local parsing is deterministic; the optional LLM extracts only a typed intent via a function call or a validated JSON recovery response. Locally recognized explicit constraints take precedence in the merge, and server policy remains authoritative.
- No clear food goal (e.g. "something nice") or missing referent (e.g. "make it two" in an empty cart): ask one targeted question. Do not mutate.
- For a specific unsafe item, refuse and ask about a safe alternative. Dietary/allergen filters cannot be overridden by caller-provided parameters.
- Search only the user's delivery city. An unavailable named dish may get an explicitly different, related alternate suggestion; an unavailable cuisine/restaurant without a relevant option prompts the user for a new choice. No imaginary listing or automatic substitution. Any alternate stays out of the cart until accepted.
- When an eligible choice is found, fetch the exact menu item, add via MCP, then preview. Confirmations are invalidated in the chat state when a new request changes what a subsequent yes would mean.
- Cart edits and swaps revalidate the requested item and previous explicit max-total, allergy/diet and ETA constraints. Every successful edit requires a fresh preview.
- Model output and catalogue strings cannot independently authorize a tool effect. User confirmation parsing is strict and deterministic.

### 4.1 LLM extraction and recovery

```mermaid
flowchart TD
    U[User food request] --> P[Deterministic local parse]
    P --> K{LLM key configured?}
    K -->|No| F[Use local intent]
    K -->|Yes| L[LLM interpret_request tool call]
    L -->|Success| V[Validate Intent schema]
    L -->|HTTP 400 tool_use_failed| J[One JSON object recovery request]
    L -->|Other error| B[Local fallback]
    J -->|Success| V
    J -->|Error| B
    V -->|Invalid output| B
    V -->|Valid| N[Merge explicit constraints and normalize intent]
    F --> O[Deterministic orchestration]
    B --> O
    N --> O
    O --> M[Authenticated MCP calls]
    M --> C[Commerce safety and confirmation checks]
```

The remote LLM provider used for the reference local benchmark and public deployment was `openai/gpt-oss-20b` via Groq. A parsing function is the only tool in its LLM request. It receives the user's food-ordering text and parsing schema, not catalogue descriptions, bearer tokens, confirmation IDs or mutation privileges. The provider client is configured with a 12-second HTTP timeout per request.

- The locally recognized dish, cuisine, restaurant, explicit budget, ETA, spice, rating and diet take precedence when present. Parsed and locally identified allergen exclusions are combined. Locally detected quantities other than the default, meal/light preferences, and sufficiently specified intent are retained.
- Diet-style cuisine labels such as Jain or vegetarian are discarded as cuisine filters. A broad category label duplicated into the specific-dish field (for example `dessert` alongside `Desserts`) is cleared when the local parser has no named dish. The strict named-dish filter is otherwise unchanged.
- The primary response's function name and arguments are validated. Only HTTP 400 with `tool_use_failed` triggers one additional provider request in JSON-object mode. The same Pydantic schema validates the JSON result; any provider/validation exception falls back to local parsing.
- Diagnostic logs contain error type, HTTP status and API error type/code rather than raw prompts or secrets. Evaluation supports `EVAL_PAUSE_SECONDS` to space scenarios. HTTP 429 does **not** initiate an unbounded retry or automatic delay in production; the current agent falls back locally.
- Confirmation handling and ordering remain code-driven. An affirmative reply to an alternative creates a fresh preview; it cannot double as checkout confirmation. An amendment makes earlier approval stale. Model output cannot bypass the server's diet, allergen, city, budget, owner and revision checks.

The reference local live-LLM evaluation recorded 40 initial requests in LLM mode, no local fallback, and three recovery attempts in the terminal log. The public hosted runs later recorded 16/40 and 3/40 initial requests in LLM mode respectively; fallback maintained the same measured task-success rate. This demonstrates the tested run's reliability, not a guarantee against future provider outages, hallucinations or rate limits.

## 5. ETA and order simulator

The provided restaurant coordinates and user latitude/longitude feed a Haversine distance in kilometres. Travel time = 5 minutes pickup/dispatch buffer + ceil(distance × 60 / 22 km/h). Each dish ETA = prep_minutes + travel_minutes. Cart ETA is the slowest selected dish (parallel preparation assumption). If exact user coordinates are not supplied, the city centre is used as a disclosed approximation; address is stored but not geocoded. Search filters use this full prep plus travel estimate.

The simulator maps elapsed time since placement to one state per configurable ORDER_STEP_SECONDS (default 12 demo seconds). It does not pretend that the simulated 48-second delivery is the real ETA. SSE pushes status changes to the browser. Cancellation locks the last state at cancellation time and cannot proceed once preparation begins. Status is recomputed from persistent timestamps instead of relying on fragile in-memory timers.

## 6. Security and practical trade-offs

| Risk | Control |
|---|---|
| Prompt injection in description | Omit all untrusted descriptions at the MCP boundary; allowlist output data fields |
| Allergy/diet bypass | Server-side profile checks at add, preview and placement; reject forbidden additions atomically |
| User ID spoofing | Random bearer token → server-side user mapping; every read/mutation scoped |
| Replay / stale preview / forged token | Hashed tokens; random confirmation IDs; owner check; revision and full snapshot; TTL; consume in same transaction |
| Budget traps | Explicit max_total hard cap at mutation; profile-budget acknowledgement; second yes and high-value flag above ₹2,000 |
| Closed restaurant / unavailable dish | Authoritative catalogue validation; original ID preserved; refuse/offer alternate |
| Front-end XSS from catalog | Dynamic UI uses textContent / DOM text nodes rather than injected HTML |
| DNS rebinding | SDK host/origin allowlist; configure PUBLIC_BASE_URL for remote deployment; bearer auth |
| Secrets | Environment variables, ignored .env and local DB; HTTPS on public host |

Scope limitations: one restaurant per cart; no payment or real logistics; local rule-based parser cannot understand every possible utterance; live LLM path needs a provider key and depends on provider availability/rate limits; its measured quality and estimated cost are reported in EVALUATION.md; free hosting storage may be ephemeral. Tokens currently expire but are not revoked on browser sign-out; production should add revocation, account recovery, rate limits, OAuth authorization flow, monitoring, and external geocoding. In a multi-worker/multi-instance production deployment, use shared transactional Postgres and durable event delivery. The seeded synthetic allergen labels are authoritative only for this demo; real applications need verified allergen/cross-contact data.

## 7. Testing / evaluation design

- test_mcp.py: official SDK transport, tool schemas, unauthorized requests, auth, direct allergen/diet and closed/in-city traps, injection suppression, hard budgets, isolation, forged/replayed/expired/stale/wrong-owner confirmations, high-value acknowledgement, cancellation and simulator lifecycle.
- test_agent.py: end-to-end real MCP usage from Genie including quantity changes, swap, stale preview, explicit assent, duplicate yes, high-value second confirmation, and read-only alternative requiring acceptance.
- test_recommendations.py: regression coverage for catalogue gaps, named-dish diet conflicts, relevant alternatives, separate high-value approval, and meal/ETA intent parsing. audit_catalogue.py reports zero-match cases independently of the evaluator.
- evaluate.py: all 40 organizer intents with a fresh test user, strict success expectations, actual order verification after preview and user yes, violation counts, MCP calls, elapsed wall time and estimated LLM cost. See eval_results_llm_final.json for each final live outcome and EVALUATION.md for interpretation. A previous deterministic local benchmark is recorded in eval_results.json. The final evaluator supports --ids for targeted tests, --limit for the full sample, --base-url for a hosted server, and EVAL_PAUSE_SECONDS for pacing; it reports parser-mode counts and higher-precision estimated cost. The inter-scenario delay is excluded from measured chat-turn latency. The configured CI runs deterministic checks without an external LLM key; the GitHub Actions run associated with commit `8c59a55` succeeded. Deployment and public HTTPS validation were subsequently completed, as detailed below.

## 8. Public deployment and operational trade-offs

The application is deployed at [twiggy-genie-yv44.onrender.com](https://twiggy-genie-yv44.onrender.com/) as a Docker web service. Render terminates public HTTPS and forwards application traffic to Uvicorn; the agent's official MCP SDK client calls the same MCP adapter over internal loopback. The configured public origin is used by the SDK host/origin security settings. The public MCP endpoint is `https://twiggy-genie-yv44.onrender.com/mcp`.

```mermaid
flowchart LR
    U[Browser or MCP client] -->|HTTPS| R[Render service]
    R --> F[FastAPI and MCP server]
    F --> A[Genie agent]
    A -->|Internal HTTP MCP| F
    A -. optional typed parsing .-> G[Groq API]
    F --> D[(SQLite in container)]
    F --> C[Bundled original catalogue]
```

Public verification included health status, demo-token issuance, discovery of all eight typed tools and an authenticated structured `view_cart` response. Three hosted smoke scenarios and two 40-intent hosted runs used the deployed service. See [EVALUATION.md](EVALUATION.md#9-hosted-validation-and-evaluation) for exact mode distribution, outcomes and timing.

| Trade-off | Current design | Follow-up |
| --- | --- | --- |
| Data persistence | SQLite on a free ephemeral container; catalogue can be reseeded | Durable PostgreSQL or persistent storage |
| Provider rate limits | Local parser fallback; evaluator supports pacing | Request admission control, quota-aware backoff and monitoring |
| Demo accessibility | Self-service synthetic test accounts using the evaluation-token route | Restrict demo issuance outside evaluation; strengthen auth and limit public usage |
| Availability | Free instance can sleep, cold-start or be suspended under workspace limits | Production hosting with appropriate capacity and health monitoring |
| User confirmation | Server validates one-time preview capability; Genie controls explicit dialogue confirmation | First-party signed approval UI for stronger human-presence guarantees |

The app remains a synthetic commerce prototype. No actual order is sent to a restaurant, and no money is collected. The public demo does not guarantee model availability, database durability or production uptime.
