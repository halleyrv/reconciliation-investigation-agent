# ADR-0024: Mutation testing runs once at each phase closure, outside the quality gate

- **Status:** Accepted (owner, 2026-12-07: "si")
- **Date:** 2026-12-07
- **Related:** docs/roadmap/phase-4-langgraph-investigation-agent.md (amendment 2026-11-30), odd/tasks/p4-langgraph-investigation-agent.md (S11, L5-L7), docs/process/phase-review.md
- **Kind:** Process (test quality)

## Context

The Phase 4 amendment of 2026-11-30 ran a mutation-testing pilot and left open whether to keep it. The pilot ran `mutmut` 3.10.0 on the reconciliation engine's domain and on citation verification with unit tests only. 75 of 794 mutants survived. 45 of them were real gaps at boundaries and skipped branches that the example-based tests did not reach; none was a bug. The other 30 changed only an exception's message, were equivalent, or could not be reached through the rule catalog. One run takes about 45 s on 8 workers.

A surviving mutant is either a missing test or a change that does not alter behavior. No tool tells the two apart: each survivor needs a person to read the code and decide.

## Options

1. **Add it to `scripts/check.sh`.** Rejected. A gate must pass or fail with no judgment, and survivors need judgment. Requiring zero survivors fails forever on equivalent mutants. An exclusion list breaks whenever the code moves, because mutant numbers change. A score threshold can be met with tests that prove nothing, and it lets real gaps through. It would also add minutes to every commit, because the pre-commit hook runs the gate.
2. **A CI job that only reports.** Rejected. A report nobody has to read is soon ignored, and it adds CI infrastructure nothing else needs.
3. **Stop after the pilot.** Rejected. The pilot's first run found 45 untested cases in code that was considered well tested.
4. **Run it once at each phase closure (chosen).** The phase review already has an independent reviewer reading the phase's code, which is what survivors need.

## Decision

At each phase closure, `mutmut` runs once on the domain and application code the phase added or changed, with the unit tests of that code only. Every surviving mutant gets a test or a written reason in the phase's ODD document. A survivor that is a missing test is fixed before the phase is `done`. The recipe lives in `docs/process/phase-review.md`. It runs in a scratch copy, so the repository, its lockfile and `scripts/check.sh` are unchanged.

## Consequences

- Each phase closure carries one more step: one run and a manual review of its survivors. New code should leave few survivors.
- `mutmut` is not a project dependency: `uv run --with mutmut==3.10.0` installs it only for the run. A new `mutmut` version is checked against this recipe before it is used.
- Mutation testing measures unit tests only. Behavior that only integration tests prove does not count here.
