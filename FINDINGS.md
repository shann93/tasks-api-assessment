# Findings

## Defects and Contract Problems

### Invalid JSON accepted by the stub

**Status:** Fixed during local stub development.

**Steps to reproduce:**

On revision `beffad9`, send the raw body below to `POST /graphql` with `Authorization: Bearer token-a-admin` and `Content-Type: application/json`. Repeat with unquoted `Infinity` and `-Infinity`.

```text
{"query":"{__typename}","variables":{"ignored":NaN}}
```

**Expected result:**

HTTP 400. The contract requires this status for malformed JSON. JSON excludes all three unquoted constants.

**Actual result:**

HTTP 200 for all three constants in development checks. The recorded `NaN` response was `{"data":{"__typename":"Query"}}`.

**Severity:** Low. Malformed input bypassed transport validation.

The decoder now rejects these constants. The [transport tests](tests/test_transport.py) require HTTP 400 for all three.

### Incorrect error code for invalid GraphQL arguments

**Status:** Fixed in the local stub.

**Steps to reproduce:**

On revision `fc52b68`, send this body to `POST /graphql` with `Authorization: Bearer token-a-admin` and `Content-Type: application/json`.

```json
{"query":"query($first: Int) { tasks(first: $first) { totalCount } }","variables":{"first":null}}
```

**Expected result:**

HTTP 200 with `data: null` and `BAD_REQUEST`. The stub assumes explicit `null` for `first` is invalid. Omission uses the contract's default of 10. The contract requires `BAD_REQUEST` for invalid input.

**Actual result:**

HTTP 200 with `data: null` and `INTERNAL_SERVER_ERROR`. GraphQL-core accepted the nullable variable and then rejected its value during argument coercion, before invoking the resolver. The formatter classified any uncoded error with a field path as internal. This also affected defaulted `createTask` input fields.

**Severity:** Medium. Clients received an internal failure code for input they could correct.

The formatter now recognizes argument coercion errors using variable nodes and GraphQL-core traceback frames. GraphQL-core is pinned to `3.3.2` because the check depends on its execution stack. Revalidate it on upgrade. The assumption-marked [pagination](tests/test_pagination.py) and [creation](tests/test_creation.py) tests cover explicit null for `first`, `priority`, `assigneePool`, and `externalRefs`.

### Excessive logging of expected application errors

**Status:** Confirmed local-stub observability concern. Deferred because the API response meets the contract and the impact is limited to server diagnostics.

**Steps to reproduce:**

With the default seed data, send this body to `POST /graphql` with `Authorization: Bearer token-a-user3` and `Content-Type: application/json`. Inspect the server log. The caller is outside the pool for the Open task `task-01`.

```json
{"query":"mutation { transitionTask(input: { taskId: \"task-01\", event: CLAIM }) { id } }"}
```

**Expected result:**

Log routine rejections concisely and reserve error-level tracebacks for unexpected faults. This is an operational recommendation. The contract leaves logging policy open.

**Actual result:**

Development checks found roughly 42–48 lines of error-level logs with tracebacks for several expected business-rule rejections. Unexpected execution failures received similar treatment. The example above returned the expected HTTP 200 with `data: null` and `FORBIDDEN`.

**Severity:** Low. Routine rejections can obscure genuine server faults in the logs.

## Questions for the Product Owner

Tests marked `assumption` exercise interpretations of unspecified behavior. The unmarked subset still relies on the chosen schema, seed data, and workflow setup.

### GraphQL schema and input validation

Can you provide the authoritative GraphQL schema, including scalar types, nullability, and writable creation fields (A-004, A-021)? I allow `name`, `category`, `priority`, `assigneePool`, and `externalRefs` on creation. Tests check that fields such as ID, tenant, and creator are server-managed and that invalid documents, envelopes, and variables return HTTP 200 with `BAD_REQUEST`.

Should same-tenant reads depend on who created the task, who is assigned, or who is in the pool (A-012)? Reads are currently tenant-wide. One scenario reads a task as a same-tenant user with none of those relationships.

### Task creation and defaults

What fields and defaults should a minimal request produce? When should explicit `null` behave like omission (A-003, A-005, A-006)? A new task starts Open within the caller's tenant, sets the caller as `createdBy`, and receives a generated ID and timestamps. Readback tests check these values, a null assignee, empty lists for omitted pools and references, and rejection of explicit null for those lists or priority. Omitted priority defaults to `MEDIUM` as specified.

Should names be stored trimmed, how should Unicode length and whitespace be measured, and should duplicate pool members be preserved (A-011, A-016)? I store trimmed names, preserve internal whitespace, and reject trimmed lengths outside 1–100. Tests check those behaviors and preservation of repeated pool IDs. Unicode-specific rules have no dedicated cases.

Which validation error should take precedence when a creation request violates multiple rules? This remains unresolved and is outside the submitted coverage.

### Filtering

Which fields can clients filter on? How should filters combine, and what should `totalCount` represent (A-008)?

I use exact matches on `state`, `category`, `priority`, `assignee`, and `createdBy`, plus membership for `assigneePoolContains`. Active filters combine with AND. Null or omitted filters are ignored, and `totalCount` counts tenant-local matches before pagination. Tests use known matching and nonmatching records, including combinations and inactive filters.

### Pagination

Must nonfinal pages be full? What should empty pages return, and how should invalid cursors and explicit nulls be handled (A-001, A-007, A-009, A-015)? Tests cover the stub's behavior. Pages are filled when enough records remain, empty pages have a null `endCursor`, and using the final cursor returns an empty page. An omitted or null `after` starts at the first page. Invalid, foreign-tenant, and out-of-filter cursors return `BAD_REQUEST`. Omitted `first` uses the specified default of 10, while explicit null is rejected.

Do equal `createdAt` values need a stable order? Must `endCursor` equal the final edge cursor, and are the tokens interchangeable (A-017, A-025)? The stub breaks ties by ID and uses the same token for both cursor fields. Tests allow equal creation times and follow `pageInfo.endCursor`. The ID tiebreaker, token equality, and interchangeability are outside those assertions.

What should happen to pagination when tasks are added or changed between page requests? This remains unresolved and is outside the submitted coverage.

### Workflow and timestamps

Should cancellation clear the assignee? What timestamp format, precision, and relationships are guaranteed (A-002, A-018, A-024)? Assignment is retained after review submission, completion, and cancellation. Tests check retention separately from cancellation permission. They parse ISO 8601 UTC timestamps without requiring the stub's exact microsecond format and check that `createdAt` equals `updatedAt` at creation, `closedAt` equals the terminal update time, and rejected changes preserve timestamps.

Do creation and transition timestamps share a consistent clock and resolution (A-026)? The stub uses a shared UTC clock. The timestamp-refresh tests sample timestamps from independently created tasks before each transition. A later sample requires `updatedAt` to advance. If sampling is inconclusive and the transition timestamp stays equal, the test reports an inconclusive skip. A backward timestamp fails the test.

The stub supplies fixed historical timestamps and empty reference lists for unspecified seed fields (A-019). Tests validate the supplied seed values, timestamp shape, and order. Exact fixture dates and empty references are outside those assertions.

### External references

Can another task in the same tenant reuse a reference pair after closure? How should blank values, case, whitespace, and duplicates within one request be handled (A-010, A-013)? The stub reserves pairs after Done or Canceled, rejects blank components, and returns `CONFLICT` for duplicates in one request. Tests cover those cases. Values are compared exactly, and case and whitespace normalization have no dedicated tests.

### Error handling and atomicity

What should remain unchanged after a failed mutation? Does that guarantee extend to a single GraphQL request containing multiple mutations (A-014)? The stub validates each mutation before writing. Tests compare the affected record or collection after representative failures and check that a failed create leaves an unused reference available. Rollback across a request containing multiple mutations remains unspecified and untested.

Which error takes precedence when authentication fails and JSON is malformed? Can clients rely on specific transport error bodies, authentication headers, or an internal error code (A-020, A-022, A-023)? The stub authenticates first. Tests check the HTTP statuses, including when both checks would fail. The stub uses simple JSON for 400 and 401, sends `WWW-Authenticate: Bearer` on 401, and masks unexpected execution failures as HTTP 200 with `INTERNAL_SERVER_ERROR`. Those body, header, and internal error conventions have no dedicated tests.
