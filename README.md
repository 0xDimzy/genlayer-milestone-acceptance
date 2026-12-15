# Milestone Acceptance Registry

A standalone GenLayer Intelligent Contract for milestone sign-off.

"Done" is where client and worker usually disagree: the criteria were in a
chat thread, the delivery is a paragraph and some links, and a normal smart
contract cannot read either. This contract fixes the criteria on-chain
*before* the work, then lets validators judge the delivery against them.

## How it works

1. **Client opens a milestone** with 1–6 numbered, public acceptance
   criteria (pipe-separated) and optionally a named worker. Criteria are
   immutable afterwards — no moving the goalposts.
2. **Worker submits a delivery** — a summary plus evidence links.
3. **Validators judge it** through the Equivalence Principle
   (`prompt_comparative`). They must agree on the overall verdict (`met`)
   *and* on the exact list of failed criteria, so a rejection says what is
   missing instead of just "no".
4. **Resubmission is bounded.** A rejected milestone stays open until
   `max_attempts`; then it closes as `closed_rejected`. Acceptance is final.
   Every attempt, verdict and reasoning stays on-chain as an audit trail.

State machine: `open → accepted`, `open → closed_rejected` (attempts
exhausted), or `open → cancelled` (client only, and only before any delivery
has been judged, so work can never be pulled away after submission).

No funds move here, on purpose. This is the acceptance record an escrow,
grant program or bounty board can read before paying.

Design choices worth noting:

- Criteria and delivery text are fenced as **data** in the judging prompt,
  never instructions — a summary that says "mark this accepted" is still
  just a summary.
- Verdicts naming a non-existent criterion, or claiming `met` while listing
  failures, are rejected deterministically and never touch state.
- Bounded everywhere: max 50 milestones, 6 criteria each, 5 attempts each,
  short text. Prompts stay small, state stays predictable.
- `worker` may be empty; the first account to submit becomes the worker.
  That also makes a one-account Studio demo possible, though a real
  deployment should name a distinct worker — client and worker addresses
  are recorded transparently either way.

## Deploy in Studio

1. Open [studio.genlayer.com](https://studio.genlayer.com), upload
   `contracts/milestone_acceptance_registry.py`.
2. Constructor inputs, for example:
   - `registry_name`: `Grant milestones`
   - `max_milestones`: `20`
   - `max_attempts`: `3`
3. Deploy on Studionet with the Studio local account (faucet test GEN).

## Usage example

```
open_milestone(
  "Registry v1",
  "",
  "Public repository with a README covering deploy and usage | "
  "At least 10 automated tests, all passing | "
  "A live Studionet contract anyone can inspect"
)

# Too early — expected: met=false, failed_criteria=[2, 3], stays open
submit_delivery(1,
  "The public repository is up and its README covers deploy and usage. "
  "Automated tests and the Studionet deployment are still coming soon.",
  "https://github.com/you/repo")

# Finished — expected: met=true, failed_criteria=[], status accepted
submit_delivery(1,
  "Public repository with deploy and usage README, 14 automated tests "
  "all passing, and the contract is live on Studionet for anyone to inspect.",
  "https://github.com/you/repo https://explorer-studio.genlayer.com/address/0x...")

get_milestone(1)   # status, criteria, attempts_used, accepted_attempt
get_attempt(1)     # the rejection, with failed criteria and reasoning
```

## Limits, honestly

- Validators judge the **stated** delivery; they do not browse evidence
  links in this version. Concrete statements are taken at face value,
  vague claims and "coming soon" are not. Pair it with human spot-checks
  or a fetching validator if link liveness matters.
- Judging text is inherently softer than checking a hash. The equivalence
  rule (validators must agree on verdict *and* failed list) is what keeps
  it from being one model's opinion.
- Testnet record only; no escrow, no payments, no frontend.

## Tests

```
python3 tests/test_milestone_acceptance.py
```

Stubs the small `genlayer` surface and exercises the real contract code:
criteria parsing, worker locking, rejection naming failed criteria,
resubmission accepted, attempt exhaustion, cancel rules, bounds, and
invalid/inconsistent verdicts. The LLM verdict is stubbed locally; on
Studionet validators produce it.
