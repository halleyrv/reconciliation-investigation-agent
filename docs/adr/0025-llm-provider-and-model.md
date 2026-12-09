# ADR-0025: The investigation agent uses the Gemini API free tier, with structured outputs

- **Status:** Accepted (owner, 2026-12-09: "si")
- **Date:** 2026-12-09
- **Related:** ADR-0005, docs/roadmap/phase-4-langgraph-investigation-agent.md (amendment 2026-11-09), odd/tasks/p4-langgraph-investigation-agent.md (S10, D2, L10)
- **Kind:** Agent (LLM provider)

## Context

ADR-0005 puts the LLM behind the `HypothesisGenerator` port and leaves the provider and the exact model ID to Phase 4. It names Anthropic Claude as a proposed default, not a decision.

The LLM plans which read-only tools to call and explains findings that cite evidence IDs. It never calculates or matches (principle 3). Output that does not match the schema in `investigation/adapters/outbound/llm/schema.py` is rejected (S3), so the provider must return structured output that the schema can validate.

The owner's constraint is cost: the project is a portfolio project, and the owner asked for a free model. The quality gate never calls a real LLM (A5). Real calls happen only in the T9 manual run and the Phase 6 evaluation.

Documentation checked:

- Gemini API pricing, `https://aistudio.google.com/docs/pricing` (2026-12-09): a free tier exists ("Free input & output tokens", "Limited access to certain models"). On the free tier, content is "used to improve our products". Several Flash and Flash-Lite models are free; Gemini 4 Carbon, Neon and Argon are not. The page gives no request rate limits for the free tier.
- Amazon Bedrock, `https://docs.aws.amazon.com/bedrock/latest/userguide/what-is-bedrock.html` (2026-12-09): providers are Amazon, Anthropic, DeepSeek, Moonshot AI, MiniMax, OpenAI and xAI. Gemini is not hosted on Bedrock.
- OpenAI pricing, `https://developers.openai.com/api/docs/pricing` (2026-12-09): the smallest current models cost from $0.05 to $0.20 per million input tokens. The page does not say which models support JSON-schema structured output.
- Anthropic models overview and structured outputs (2026-12-07): `claude-opus-5-5` at $4 / $20 per million input / output tokens, `claude-haiku-5-5` from $0.10 / $0.50; structured outputs are generally available.

## Decision

The real `HypothesisGenerator` adapter calls a free-tier model of the Gemini API, in `investigation/adapters/outbound/llm/` only. It asks for structured output with the JSON schema of `PlanOutput` and `AnalysisOutput`, then maps the answer through the same parse functions as the scripted fake. Output the schema or a domain invariant rejects becomes `GeneratorOutputRejected`, and nothing from it is used or persisted.

The exact model ID is chosen in T9, before the adapter is written. It is the free-tier model that accepts the schema as structured output, checked against the Gemini API documentation of that day. T9 records the ID, the documentation checked and the observed rate limits in a new ADR.

The data-use clause of the free tier is acceptable because every record is synthetic (principle 11). This decision must be revisited before any real data is processed.

## Alternatives considered

| Alternative | Why not |
|-------------|---------|
| OpenAI with the owner's existing key | It costs money, though little. It stays the first fallback: if the free tier's rate limits or terms block T9 or the Phase 6 evaluation, a second adapter replaces the Gemini one behind the port |
| Anthropic Claude (`claude-opus-5-5`, ADR-0005's proposal) | It needs a new paid account, and the owner asked for a free model |
| Amazon Bedrock | It does not host Gemini, it is not free, and it needs an AWS account. Changing models is already a change of one adapter behind the port |
| Strands Agents, alone or inside LangGraph nodes | The phase requires LangGraph, and Strands brings a second orchestrator with its own loop, which would let the model pick tools outside the bounded graph that `verify_findings` checks |
| A local model (Ollama) | Free and offline, but weaker, and it runs only on the developer's machine, so a deployed demo could not use it |

## Consequences

- **Positive:** No cost for development and evaluation. The provider stays one adapter behind the port; the schema, the fake and the graph tests do not change when it does.
- **Negative:** The free tier's rate limits are not published on the pricing page and may cap the Phase 6 evaluation. Its terms can change. Data sent on the free tier is used by Google.
- **Follow-ups:** T9 picks and records the model ID and its rate limits, adds the Gemini SDK, and narrows the import contract "Backend has no LangGraph or LLM SDK dependency" so the SDK is allowed in `investigation/adapters/outbound/llm/` only. If the free tier blocks the work, T9 writes the OpenAI adapter instead, in a new ADR.
