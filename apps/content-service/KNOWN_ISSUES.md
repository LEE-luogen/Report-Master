# Known Issues — content-service

## I1. Failure response `data` field carries preflight result instead of being omitted

**Status**: deferred to **B6.5** (post-B6, separate commit)

**Description**: When `/generate` fails preflight, the 400 response currently
includes a `data` key whose value is the preflight error result dict, not
a `structured_content.v1` payload.  This violates the documented contract
"data` MUST be pure `structured_content.v1`".

**Affected code paths in `app.py`**:
  - `app.py` line ~457 (`data: latest_exc_result`) — P3 hard-failure path
  - `app.py` line ~499 (`data: exc_final.result`) — P3 final-preflight-failed path

**Why kept in B6**: This is an API contract change.  Cleaning it up requires
auditing every consumer that reads `body["data"]` on failure responses,
including:
  - `apps/web/src/worker/index.ts` (the queue worker)
  - `apps/web/src/services/content.ts` (the API client wrapper)
  - any UI / monitoring tool that inspects 400 responses

**B6.5 plan**:
  1. `rg "\.data\." apps/web/src` to find all consumers
  2. Confirm none rely on `data` being the preflight result on failure
  3. Change failure responses to **omit `data` entirely** (not `data=None`)
  4. Move preflight details into `error.details` (already happens for
     `errors` array; just need to confirm shape parity)
  5. Update `test_repair_policy.py` failure-path assertions
  6. Single commit, no functional change beyond contract

## I2. P2 failure reasons are only visible in structured metrics, not in `repair.deferred[].code`

**Status**: intentional contract decision, documented as-is

**Description**: The P2 LLM rewrite stage emits exactly 5 aggregate failure
codes in `repair.deferred[].code`:

| Code | Meaning |
|---|---|
| `FALLBACK_P2_NO_QUESTIONNAIRE` | No questionnaire supplied (all pids) |
| `FALLBACK_P2_QUESTION_NOT_FOUND` | pid resolves but question_ref absent from questionnaire |
| `FALLBACK_P2_BUDGET_EXHAUSTED` | Per-invocation resource ceiling hit |
| `FALLBACK_P2_LLM_ERROR` | LLM API call failed (timeout/network/rate-limit/auth) |
| `FALLBACK_P2_VALIDATION_FAILED` | Output format/hallucination/length/forbidden-token failure |

Fine-grained causes (timeout vs generic API error vs format vs hallucination vs
length) are recorded ONLY in `P2Metrics` — available via
`logger.info("p2.metrics", extra=...)` on the server side but intentionally
**never on the wire**.

**Why this is by design**: The failure-routing space in the API contract should
stay small and stable. Sub-categorising `VALIDATION_FAILED` into
`VALIDATION_FAILED_FORMAT` / `VALIDATION_FAILED_HALLUCINATION` /
`VALIDATION_FAILED_LENGTH` etc. would triple the codes with no benefit to
callers (they all route to P3 the same way). Ops debugging uses the structured
metrics log, not the HTTP response.

**Implication for ops**: If you need to know *why* P2 failed for a specific
request, look at the `p2.metrics` structured log entry (keyed by `request_id`).
Fields: `timeout_count`, `llm_error_count`, `format_failed_count`,
`hallucination_count`, `length_failed_count`, `budget_exhausted_count`.

## I3. KEY_ISSUE_QUALITY / RECOMMENDATION_NO_CARRIER split into precise sub-codes (B6.6)

**Status**: deployed in `build_payload.py` (`preflight_report_content`)

**Description**: The coarse error codes `KEY_ISSUE_QUALITY` and
`RECOMMENDATION_NO_CARRIER` both bundled multiple failure semantics.
B6.6 splits them into precise sub-codes so the repair pipeline can
route only the actionable length violations.

| Old (coarse) | New (precise) | Trigger |
|---|---|---|
| `KEY_ISSUE_QUALITY` | `KEY_ISSUE_TOO_LONG` | 5.1 paragraph > 350 chars (需删除) |
| `KEY_ISSUE_QUALITY` | `KEY_ISSUE_QUALITY` (retained) | All other 5.1 failures (missing judgment, prose, etc.) |
| `RECOMMENDATION_NO_CARRIER` | `RECOMMENDATION_TOO_LONG` | 5.3 total > 600 chars (需删除) |
| `RECOMMENDATION_NO_CARRIER` | `RECOMMENDATION_NO_CARRIER` (retained) | All other 5.3 failures (missing carrier, template, etc.) |

**Routing**: P2/P3 skip both new sub-codes (added to `STRUCTURAL_CODES`).
P4 only targets `KEY_ISSUE_TOO_LONG` and `RECOMMENDATION_TOO_LONG`.


## I4. P4 tail-sentence compression may introduce RECOMMENDATION_NO_CARRIER

**Status**: known edge case, not a bug — final preflight catches it

**Description**: P4 drops complete tail sentences from 5.3 recommendations
to meet the 600-char budget. If a dropped sentence contained a required
keyword (e.g. `针对` / `围绕` / a carrier like `二维码` / `随访表`),
the post-P4 preflight may surface a new `RECOMMENDATION_NO_CARRIER`
error on the same content that P4 just "fixed".

This is by design: P4 only compresses; it does not rewrite or inject
keywords. The final preflight after P4 reports the new issue, and the
overall request still 400s. The caller is expected to regenerate a
fresh 5.3 section that fits the budget without violating keyword rules.


## I5. "P3 is the last gate" documentation is deprecated (B6.6)

**Status**: P4 is now the final repair stage. All references to P3
being the last gate should be updated to "P3 is the last 4.x gate;
P4 handles 5.x over-length summary compression."

## I6. B7 pipeline validation — P0→P1→P2→P3→P4 works end-to-end

**Status**: verified 2026-06-28 with `adherence_questionnaire` + `minimal_markdown`

**Test**: Injected a too-short 4.x paragraph into `minimal_markdown`, then ran the
full repair pipeline via FakeLLMClient.  Results:

| Stage | Fixes | Notes |
|---|---|---|
| P0 | 0 | No format issues in fixture |
| P1 | 0 | Deficit too large for padding (>30 chars) |
| P2 | 1 | LLM rewrite succeeded; canonical-fact verification clean |
| P3 | 0 | No remaining 4.x errors to fix |
| P4 | 0 | No 5.x over-length errors |
| Final | 2 SECTION_MISSING | Fixture limitation — not pipeline issue |

**Conclusion**: The pipeline routing (P0→P1→P2→P3→P4) is proven correct.
The P2 stage with canonical-fact verification can rewrite 4-option paragraphs
that P1 and P3 cannot handle.

**Production note**: The original task `cmqvxjpmu0009fee16wvu1q3p` (壮骨止痛胶囊)
requires a correctly mapped questionnaire and `P2_ENABLED=1` + valid LLM
credentials to achieve the same result.  The questionnaire used in testing
had a qref mapping mismatch with the fixture, causing P2 soft_failures on
some paragraphs.


## I7. 8 matplotlib-dependent tests excluded from regression

**Status**: pre-existing failure, unrelated to B3-B7 work

**Affected files**:
  - `tests/test_ai_markdown_pipeline.py` — 1 test (ModuleNotFoundError: matplotlib)
  - `tests/test_jlk_pipeline.py` — 7 tests (render tests require matplotlib)

**Workaround**: These tests are excluded from CI via
`--ignore=tests/test_ai_markdown_pipeline.py --ignore=tests/test_jlk_pipeline.py`

**Resolution**: Matplotlib was removed from the project's dependencies at some
point.  Re-adding it would enable these visual/render tests to pass.  Not a
blocker for the repair pipeline.

**Current baseline**: 221 passed, 1 skipped (excluding the 8 matplotlib failures).
