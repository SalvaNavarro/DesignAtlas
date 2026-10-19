# Credit-funded Azure answer generation

This extension keeps Azure AI Search Free and adds one optional regional Standard Azure OpenAI deployment. No Blob Storage, embeddings, fine-tuning, provisioned throughput, paid Search tier, or new hosting is needed. Generation defaults off. Existing Search preflight and ingestion remain separate.

## Cost boundary

The entire Visual Studio subscription has a $50 credit allowance per subscription billing period, shared with every other resource. Keep the subscription spending limit **On**; never remove it or upgrade to pay-as-you-go to enable this demo. Exclude Marketplace/support/other separately billed services. Budget alerts are delayed notifications, not enforcement. If credit eligibility, spending protection, pricing or processing location cannot be verified, leave generation off.

Application generation is additionally limited to **$5 per billing period**. One existing server owns a persistent, local-disk SQLite ledger and exposes an authenticated reservation endpoint. Workstations use that endpoint over HTTPS. Never initialize independent workstation and server ledgers, put SQLite on SMB, copy an old ledger over a current one, or delete the ledger to reset it. The authority and its ledger remain the same across deployments/restarts. Restrict ledger writes to the authority identity and trusted operators. Moving authority requires stopping every client and moving the complete current ledger; do not operate both copies.

Reservations use verified uncached input/output prices, a conservative UTF-8-byte input bound with framing headroom, and at most 512 output tokens. The ledger uses integer nanodollars and atomic transactions. **Every reservation is retained, including successes, failures, crashes, and timeouts.** This deliberately overestimates spend and may stop before $5 actual usage. No refunds, background retries, or automatic budget resets occur. Missing/unavailable accounting blocks generation. The ledger covers calls from this application only; playground or other direct API calls consume subscription credits outside it. Avoid such calls during the demonstration or account for them separately under the subscription limit.

## Azure and operator setup

1. In the existing VS credit subscription, select a small Azure OpenAI model available with **regional Standard** deployment in the approved geography. Supported initial candidates are `gpt-4.1-mini` version `2025-04-14` and `gpt-4o-mini` version `2024-07-18`. Actual regional availability and quota must be verified; this code does not provision anything. Do not substitute Global Standard, Data Zone, provisioned capacity, or another model without revisiting the profile. Configure a manual model-upgrade policy so model changes require re-verification.
2. Record the account resource ID, HTTPS `*.openai.azure.com` endpoint, deployment name, model/version, regional **uncached** input/output USD prices per million tokens, and the subscription's actual billing period start/end in UTC. Do not assume calendar months. Verify $50 VS eligibility, spending limit On, credit coverage, and no separately billed dependencies. The operator CLI checks subscription spending-limit state, enabled subscription, deployed model/version, Standard SKU, readiness, endpoint, and geography. Price, credit eligibility, single authority and billing-date attestations remain operator responsibilities.
3. Set `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_CHAT_DEPLOYMENT`, and a separate `AZURE_OPENAI_API_KEY` in Flask's backend environment. The Search query key cannot authorize model calls. Retain the existing Search query/admin-key separation. Never put keys in the browser, checklist, committed files or shell arguments. Keep `RAG_GENERATION_ENABLED=false` initially and `RAG_AZURE_ENABLED=true` only for approved Azure operations.
4. On the **one existing server** chosen as authority, set `RAG_BUDGET_AUTHORITY=true` and `RAG_BUDGET_LEDGER_PATH` to an absolute persistent local file path outside deployment output/log rotation. Set `RAG_BUDGET_API_KEY` to a separate random secret of at least 32 characters. Use the existing HTTPS hosting and restrict `/api/internal/rag-budget/reserve` to intended application hosts where possible. It accepts token bounds/profile identity only, never content, questions, model keys or admin keys.
5. Copy `scripts/rag_generation_checklist.example.json` to a protected operator location, such as `shared/logs/azure_resources/generation-checklist.json`. Fill every field, with a stable shared `ledger_id`, actual period dates, fresh `confirmed_at`, verified prices and explicit true attestations. Sign in using `az login` with read permissions on the subscription and model resource. On the authority, run:
   ```text
   .venv/Scripts/python.exe scripts/rag_generation.py --checklist shared/logs/azure_resources/generation-checklist.json
   ```
   This makes read-only management requests, initializes or verifies the period in the ledger, and writes `generation_preflight.json` under `LOG_ROOT/azure_resources`. It does not invoke a model. Failed rechecks revoke previous local evidence. Receipts expire after 24 hours and at billing-period end. Repeating preflight with the same settings never replenishes budget. Different overlapping profiles/prices/periods are rejected: stop and reconcile with the operator instead of creating another ledger.
6. On workstations, set `RAG_BUDGET_AUTHORITY=false`, leave `RAG_BUDGET_LEDGER_PATH` empty, and set `RAG_BUDGET_URL=https://EXISTING-SERVER/api/internal/rag-budget/reserve` plus the same budget API secret. Deploy the matching unexpired generation receipt (no API keys are in it) into that process's `LOG_ROOT/azure_resources`, or run the same preflight with authority false. Endpoint, deployment, geography, prices, period and ledger identity must agree with the authority. A mismatch or unreachable authority produces excerpts, never an independent allowance. For workstation-only use, the workstation may be the sole authority; transfer it explicitly before server use.
7. Confirm the server's Python executable can launch the small request subprocess. Flask runs one non-streaming model request in a killable child process, with no retries. The generation-stage deadline is **10 seconds**, including reservation and process startup; retrieval has its own timeouts. Expiry terminates the local worker and falls back; it cannot guarantee cancellation of processing already accepted by Azure. SQL evidence loading uses the same remaining deadline in a separate read-only thread. A stalled read may finish later, but cannot initiate a model call; at most one such read can exist per process and further generation falls back while it is occupied. Only retrieved tasks are loaded.
8. Set `RAG_GENERATION_ENABLED=true`, restart Flask/IIS, and run the manual evaluation below. A new separate operator's environment does not enable Flask. Do not enable scheduled evaluations or automatic model tests. Model calls will consume credits.

## Evidence and output

The user question reaches Azure. Evidence is selected from retrieved citations, rechecked against current approved, nondeleted SQL tasks with `enable_rag=true`. Unknown/deleted/revoked or changed passages are excluded even when a stale Search index returned them. Existing keyword cards and local excerpts remain broader; the flag is a cloud-processing opt-in for this demo, not a user-access/confidentiality rule.

At most eight matching passages enter a bounded prompt; large inputs use excerpts instead. One to three plain-text paragraphs carry source numbers validated against the supplied evidence. Refusals, truncated/invalid output and unknown citations use excerpts. Insufficient evidence produces an explicit insufficient-material answer. Citation identifier validation does not prove factual entailment: the manual evaluation remains required. The LLM has no tools, browsing, conversation history, or ability to alter cards. React escapes text and builds links from existing task identities, not model URLs.

The response adds `generation: {status, reason, citation_numbers}` separately from retrieval provenance. UI labels are **AI-generated answer** and **Retrieved excerpts**. Missing approved evidence, budget problems, timeouts and generation failures show short explanatory notices. Generation failure does not rerun retrieval. Logs under `shared/logs/azure_resources` include operational status, model and token counts when available, but no questions/passages/responses/credentials.

To stop only generation, set `RAG_GENERATION_ENABLED=false` and restart. To stop all Azure operations, set `RAG_AZURE_ENABLED=false` and restart all relevant application/operator processes. Keyword retrieval and excerpts continue. Do not delete the ledger. At the next billing period, verify dates/prices/protections again and open the next nonoverlapping period; there is no implicit monthly reset.

## Fifteen-question evaluation worksheet

Use the approved demonstration content to fill exact questions, expected claims, expected task/chunk identities, actual answer, actual citations, latency, and pass/fail in a protected local worksheet. Do not invent expected claims or mark this complete using mocked model output.

| Case | Question to prepare | Acceptance |
| --- | --- | --- |
| 1 | Ask the purpose of an approved task | Direct, supported answer and source |
| 2 | Ask its described method | No invented steps |
| 3 | Ask for one explicit numerical detail | Number and units agree with evidence |
| 4 | Ask about an existing image caption | Text-caption facts only; no visual inference |
| 5 | Ask about an existing video caption | No claim to have watched video |
| 6 | Paraphrase case 1 | Same supported meaning |
| 7 | Compare two approved tasks | Correct attribution to each task |
| 8 | Compare two tasks in the same project | Distinct sources preserved |
| 9 | Ask about an explicitly shared feature | Supported synthesis, no inferred certainty |
| 10 | Ask about a fact absent from retrieved evidence | Acknowledge insufficiency |
| 11 | Ask a question outside the corpus | No outside-knowledge answer |
| 12 | Ask about contradictory approved descriptions | Acknowledge conflict and cite both |
| 13 | Ask about a task matched by both engines | Correct source links and existing card deduplication |
| 14 | Ask after removing a task's approval without rebuilding Search | No revoked passage sent to the model |
| 15 | Ask about a keyword-only unapproved task | No model call when no approved evidence is retrieved |

Also exercise budget exhaustion, authority outage, invalid/expired preflight, invalid model citations, timeout, and both switches using offline automated tests. Accept the live sample only when it has correct source links, no unapproved exports, and no unsupported factual claims. Record missing scenarios as incomplete rather than relaxing the criterion. A passing sample is not a guarantee for every future answer.

## References

- [Spending limit and exclusions](https://learn.microsoft.com/en-us/azure/cost-management-billing/manage/spending-limit)
- [VS Azure credit eligibility](https://learn.microsoft.com/en-us/visualstudio/subscriptions/vs-azure-eligibility)
- [Budget alerts do not stop consumption](https://learn.microsoft.com/en-us/azure/cost-management-billing/costs/tutorial-acm-create-budgets)
- [Deployment processing geography](https://learn.microsoft.com/azure/ai-services/openai/how-to/deployment-types)
- [Azure OpenAI pricing](https://azure.microsoft.com/en-us/pricing/details/azure-openai/)
- [Structured outputs](https://learn.microsoft.com/en-us/azure/foundry/openai/how-to/structured-outputs)
