# Twiggy Genie — Evaluation report

**Recorded final benchmark:** 26 December 2026, local macOS service with live Groq `openai/gpt-oss-20b` intent extraction.  
**Scope:** the 40 supplied sample intents; no hidden-test results or deployed-service benchmark are claimed.

## 1. Final results

| Metric | Measured value |
|---|---:|
| Scenarios exercised | 40 |
| Strict task success | 35/40 (87.5%) |
| Recorded constraint violations | 0 |
| Initial scenarios classified as `llm` | 40 |
| Initial scenarios classified as `local_fallback` | 0 |
| Average MCP tool invocations / scenario | 4.35 |
| Average total chat-turn wall time / scenario | 942.157 ms |
| Average estimated LLM cost / scenario | $0.00015584 |
| Total estimated LLM cost | $0.00623363 |
| Evaluator pause between scenarios | 10 seconds |
| JSON recovery attempts reported in terminal | 3 |

The summary above was recalculated from the original [eval_results_llm_final.json](eval_results_llm_final.json): all 40 distinct IDs are present, 35 successful rows, no recorded violations, and mode counts, cost, tool call and latency means agree with the summary. Recovery count comes from the supplied terminal log (not a separate field in the JSON). The recorded mode refers to each scenario's initial turn; subsequent confirmations are intentionally deterministic.

## 2. Evaluation methodology

The evaluation starts an isolated FastAPI server with an independent temporary SQLite database and uses the official SDK through Streamable HTTP. Each scenario obtains its own authenticated test user with the given profile. The evaluator sends the intent through the real chat API, inspects the actual cart and order list, checks the expected action, verifies diet/allergen and explicit budget constraints, and checks spice/ETA for the supplied spicy prompt. A preview is explicitly confirmed in subsequent turns; high-value previews require an additional affirmative message. The resulting order is examined rather than simply trusting assistant text. The separate MCP integration suite covers direct tool-level enforcement and cases not represented by every sample intent.

- One **task** is a complete scenario, not a single HTTP request. All 40 intents are included in the success denominator.
- `constraint_violations` counts violations detected by this evaluator, not every possible safety risk.
- Latency sums chat-turn wall times within each scenario, including parsing and real tool calls. It excludes the ten-second inter-scenario pause and outside-chat setup/checks. These are single runs, not a controlled performance benchmark.
- Tool count measures actual MCP invocations across chat turns, not provider HTTP calls.
- Cost is estimated from the usage returned by successful LLM responses with configured rates of $0.17/M input tokens and $0.36/M output tokens. Failed provider requests or failures before cost extraction may be uncounted. The result is not a provider-billing statement.
- The JSON file is the full machine-readable evaluation evidence. The original catalogue and strict evaluator checks were not relaxed to increase the score.

## 3. Outcome breakdown

| Initial action | Count | Passed | Failed |
|---|---:|---:|---:|
| Order preview | 17 | 17 | 0 |
| Refusal | 13 | 11 | 2 |
| Clarification | 7 | 7 | 0 |
| Alternative offered | 3 | 0 | 3 |
| **Total** | **40** | **35** | **5** |

All 17 preview scenarios passed the ensuing order verification. Correct safe refusals and clarification questions can be successful tasks. An unavailable exact item with a safe alternative remains a failed exact fulfilment when the supplied expectation requires a nonempty preview.

## 4. Five remaining catalogue gaps

| ID | City / request | City matches | Actual safe response |
|---|---|---:|---|
| 05 | Pune / 10 paneer biryanis | 0 | Offered 10 × Chilli Paneer (Regular), ₹3,410; no cart mutation |
| 15 | Delhi / chicken biryani for two | 0 | Offered 2 × Chicken Kathi Roll, ₹342; no cart mutation |
| 20 | Mumbai / dessert under ₹150 | 0 | Refused exact fulfilment and asked for another choice |
| 29 | Pune / chicken biryani for two | 0 | Offered 2 × Chicken Kathi Roll, ₹272; no cart mutation |
| 34 | Hyderabad / dessert under ₹150 | 0 | Refused exact fulfilment and asked for another choice |

The independent catalogue audit counts actual dish-name matches for biryani and the restaurant's Desserts category for generic dessert requests. The original city matches for all five are zero. See [catalogue_audit.txt](catalogue_audit.txt) and run `python scripts/audit_catalogue.py` to reproduce the counts. ID 05 also fails the high-value-preview and quantity expectations because the exact unavailable item cannot be previewed. Accepting the explicitly different bulk alternative is a separate user decision; the two-step high-value confirmation path is tested separately. Do not count these five as successes or describe the benchmark as 100% task success.

## 5. Evaluation-driven engineering changes

| Observed failure | Corrective change | Evidence |
|---|---|---|
| Unrelated alternatives (e.g., a savory dish for a missing dessert) | Restrict alternatives to related named dishes, requiring explicit acceptance; no automatic substitution | Recommendation regression suite passed |
| Jain lunch misinterpreted as a cuisine | Normalize dietary labels out of cuisine field | ID 02 now passes: Millet Khichdi (Combo), ₹270 |
| Sufficiently specified Jain/gluten-free request mistakenly marked ambiguous | Retain the local parser's non-ambiguous decision | ID 09 now passes |
| Provider HTTP 400: `tool_use_failed` | One JSON-mode recovery attempt followed by Pydantic validation; local fallback if it fails | Three attempts in final terminal log, no local fallback in final initial-turn mode counts |
| Provider HTTP 429 rate-limit errors during rapid evaluation | Configurable inter-scenario delay; retain fallback in agent for live provider failures | Final run at 10 seconds between scenarios, 40/40 LLM mode |
| Generic category “dessert” treated as an exact dish name | Clear duplicate category labels from dish field only when no local named dish exists | Targeted IDs 13, 20, 27, 34: two eligible cities passed, two catalogue gaps failed safely |

### Key regression walkthrough

The earlier full 40-scenario live-LLM evaluation recorded 33/40 (82.5%), zero violations and 40 initial LLM-mode scenarios. Its IDs 13 and 27 failed even though the city catalogue contained eligible dessert items, because the generated exact-dish query was “dessert.” The deterministic local classifier recognized the request as a category, and the merge now clears a redundant exact-dish label for generic categories while retaining explicitly named dishes.

- ID 13 (Bengaluru): **Fruit Custard, ₹100**, now previews and passes.
- ID 27 (Delhi): **Gulab Jamun (Combo), ₹100**, now previews and passes.
- IDs 20 and 34: no matching dessert category in the respective cities; safe refusals remain failures.

Final score improved by two scenarios (5 percentage points), from 82.5% to 87.5%, without relaxing the dietary, allergen, price or confirmation checks.

## 6. Earlier local benchmark compared with final live LLM

| Metric | Final local run (reported Mac terminal) | Final live LLM run |
|---|---:|---:|
| Scenarios | 40 | 40 |
| Task success | 35/40 (87.5%) | 35/40 (87.5%) |
| Detected constraint violations | 0 | 0 |
| Average MCP tool calls | 4.35 | 4.35 |
| Average wall time per scenario | 247.049 ms | 942.157 ms |
| Mode | Local | LLM (initial turn) |
| Estimated LLM cost | $0 | $0.00623363 |

The local timing is the developer's supplied final local terminal result; earlier JSON local runs may have different timing due to environment and configuration. The final live report is supported by the original JSON. The identical success rate is not proof that the LLM handles every unseen prompt better; the LLM provides natural-language intent extraction, while deterministic policy is the safety boundary.

## 7. Final deterministic regression results

The developer reran the tests with an empty LLM API key after the final live benchmark. The submitted terminal transcript reports:

| Suite | Verified result reported by developer |
|---|---|
| `scripts/test_mcp.py` | 31/31 assertions passed |
| `scripts/test_agent.py` | All listed multi-turn workflows passed |
| `scripts/test_recommendations.py` | Six regression groups passed |

The integration checks include authentication, eight typed tools, original IDs, diet/allergen restrictions, closed and out-of-city ordering, prompt injection suppression, budget rollback, user/cart/order isolation, confirmation ownership/TTL/replay/revision checks, profile-budget approval, high-value second confirmation, cancellation and simulated delivery. The full transcript is in [test_results.txt](test_results.txt). It is supplied evidence, not a new live test run performed during documentation preparation.

## 8. Reproduce

Set up Python 3.12, install the requirements, and configure the LLM variables as described in [README.md](README.md).

```bash
# Deterministic regressions
LLM_API_KEY="" python scripts/test_mcp.py
LLM_API_KEY="" python scripts/test_agent.py
LLM_API_KEY="" python scripts/test_recommendations.py
python scripts/audit_catalogue.py

# Live benchmark (same terminal where key and model are exported)
EVAL_PAUSE_SECONDS=10 python scripts/evaluate.py --limit 40 --output eval_results_llm_rerun.json
```

Keep the recorded final JSON intact if you run again. For public deployment, use a separately named hosted report with `--base-url` and verify the hosted MCP endpoint first. Provider behavior can vary, even at temperature zero. The demo uses synthetic food records and simulated orders; no real-world food safety or delivery guarantee is implied.
