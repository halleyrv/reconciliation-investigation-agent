# ADR-0025: The investigation agent uses Claude Opus 5.5 through the Anthropic SDK with structured outputs

- **Status:** Proposed
- **Date:** 2026-12-07
- **Related:** ADR-0005, docs/roadmap/phase-4-langgraph-investigation-agent.md (amendment 2026-11-09), odd/tasks/p4-langgraph-investigation-agent.md (S10, D2)

## Context

ADR-0005 puts the LLM behind the `HypothesisGenerator` port, proposes Anthropic Claude and leaves the exact model ID to Phase 4. The phase amendment of 2026-11-09 asks for the provider and the model ID, verified against current documentation.

The LLM plans which read-only tools to call and explains findings that cite evidence IDs. It never calculates or matches (principle 3). Its output must be rejected when it does not match a schema (S3), so the provider must constrain or validate structured output.

Documentation checked on 2026-12-07:

- Models overview, `https://platform.claude.com/docs/en/about-claude/models/overview.md`: the current models are Claude Fable 5.2 (`claude-fable-5-2`, $8 / $40 per million input / output tokens), Claude Opus 5.5 (`claude-opus-5-5`, $4 / $20), Claude Sonnet 5.5 (`claude-sonnet-5-5`, $2 / $10) and Claude Haiku 5.5 (`claude-haiku-5-5`, from $0.10 / $0.50). The page recommends Opus 5.5 as the starting point for most workloads. Opus 5.5: 1M-token context, 128K output, adaptive thinking always on, default effort `medium`, retirement not sooner than 2027-09-22. Dateless IDs are pinned snapshots.
- Structured outputs, `https://platform.claude.com/docs/en/build-with-claude/structured-outputs.md`: generally available on all four models. The Python SDK's `client.messages.parse(..., output_format=<Pydantic model>)` sends the schema as `output_config.format`, validates the answer and returns it in `parsed_output`. Unsupported: recursive schemas, `oneOf`, `not`; `minimum`/`maximum`/length limits are moved to descriptions and checked locally by Pydantic.

## Decision

The real `HypothesisGenerator` adapter calls `claude-opus-5-5` through the official `anthropic` Python SDK, in `investigation/adapters/outbound/llm/` only. It asks for structured output with `messages.parse` and the Pydantic schema in `llm/schema.py` (`PlanOutput`, `AnalysisOutput`), then maps the answer to domain objects through the same functions the scripted fake uses. Any output the schema or a domain invariant rejects becomes `GeneratorOutputRejected`, and nothing from it is used or persisted.

Details for the adapter (T9):

- Effort is set explicitly, because Opus 5.5 defaults to `medium`; the value is part of the recorded prompt version.
- A `refusal` stop reason is treated as rejected output.
- The model ID and prompt version are recorded on every agent run (ADR-0005, S9).

## Alternatives considered

| Alternative | Why not |
|-------------|---------|
| Claude Sonnet 5.5 (`claude-sonnet-5-5`) | Half the price, but the documentation recommends Opus 5.5 as the starting point and nothing measured yet says Sonnet is good enough. The Phase 6 evaluation can compare them; the port makes the swap a configuration change |
| Claude Fable 5.2 (`claude-fable-5-2`) | Twice the price of Opus 5.5, meant for long-horizon reasoning the agent does not do: the graph bounds the loop and the tools do the work |
| `langchain_anthropic` chat model inside LangGraph | Adds a dependency layer between the SDK and the port. LangGraph nodes call the port, not a LangChain chat model, so the agent does not need it |
| Tool use with forced `tool_choice` to get JSON | Rejected with a 400 on Opus 5.5; structured outputs is the documented way to constrain the answer |
| Another provider | ADR-0005 already proposed Anthropic, and the port keeps that choice replaceable |

## Consequences

- **Positive:** One SDK and one schema; the fake and the real adapter reject the same output, so the graph tests cover the rejection path without a provider.
- **Negative:** Real runs cost money and need credentials; the gate never calls the provider (A5). Thinking cannot be turned off on Opus 5.5, so latency and output tokens include it.
- **Follow-ups:** T9 adds the `anthropic` dependency and narrows the import contract "Backend has no LangGraph or LLM SDK dependency" so the SDK is allowed in `investigation/adapters/outbound/llm/` only. The Phase 6 evaluation measures whether a cheaper model holds quality.
