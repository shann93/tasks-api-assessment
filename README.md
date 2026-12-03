# Tasks GraphQL API - Technical Assessment

- **Candidate:** Shannon Goodwin
- **Language and test framework:** Python and pytest
- **Stub tool:** Flask and Ariadne
- **Completion date:** December 3, 2026
- **Total time spent:** 4h 45m

## Approach

I organized the tests around the API operations and business rules, with shared helpers for requests, test data creation, and response validation. The stub and tests are completely separate and communicate over HTTP. Expected results are based on the contract and seed data, and each test creates its own data where needed to avoid dependencies on execution order. I used type hints for clarity and IDE support, and grouped related assertions to provide more useful failure diagnostics. Where the contract was unclear, I documented my assumptions and marked the tests that depend on them.

## Prerequisites

- Python 3.11 or later with pip.
- A service with the supplied bearer-token identities and seed data, and a compatible GraphQL schema. The local stub provides these.

Python 3.12 is recommended. The suite ran successfully on WSL2 x86-64 with Python 3.12.16 and on native Windows with Python 3.12.10. You can substitute another compatible Python version in the installation commands. Python 3.11 syntax compatibility was checked, and execution on Python 3.11 remains unverified.

## How to Run

### Install

From the repository root, create and activate a virtual environment and install the dependencies.

**Unix or WSL**

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

**Windows PowerShell**

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

If PowerShell blocks virtual environment activation because of its execution policy, run `Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope Process` and retry activation. This applies only to the current PowerShell session.

### Start the stub

From the repository root, activate the virtual environment and run the stub.

```sh
python -m stub.app
```

The default base URL is `http://127.0.0.1:8000`, and the GraphQL endpoint is `POST http://127.0.0.1:8000/graphql`. Set `STUB_HOST` and `STUB_PORT` before startup to change the bind address or port.

### Run the tests

In a second terminal, activate the same virtual environment and run this command from the repository root.

```sh
python -m pytest
```

pytest writes the JUnit XML report to `reports/results.xml` automatically and exits nonzero on failure. Each run at this path replaces the previous report.

The stub logs expected GraphQL errors during negative tests, including tracebacks. This is a known logging limitation described in [FINDINGS.md](FINDINGS.md).

To exclude tests marked `assumption` while keeping a separate report, run `python -m pytest -m "not assumption" --junitxml=reports/unmarked-results.xml`. This selection still relies on the chosen GraphQL schema, the supplied seeds and identities, and the workflow setup semantics.

### Point the tests at another service

Use a dedicated test environment when running against another service. The suite creates and transitions tasks, and the contract does not provide a way to remove them afterward.

Set `BASE_URL` to the service's base URL. The client appends `/graphql`. `REQUEST_TIMEOUT` sets the per-request timeout in seconds and defaults to `10`.

**Unix or WSL**

```sh
BASE_URL=http://127.0.0.1:8080 python -m pytest
```

**Windows PowerShell**

```powershell
$env:BASE_URL = 'http://127.0.0.1:8080'
python -m pytest
```

The HTTP client deliberately disables inheritance of environment proxy settings, netrc credentials, and CA-bundle overrides.

## Results

The [retained JUnit report](reports/results.xml) is from Normal 3. Three consecutive runs and one shuffled run used the same running stub without resetting its data. All four exited `0`. The shuffled run used seed `15015` and executed the same 231 cases in a different order.

No flaky tests were observed in 924 individual test executions across the four full runs. The tests use fresh records with unique names and references, compare collection baselines with controlled additions, and bound pagination. There are no fixed sleeps. Both timestamp-refresh tests passed in each full run without needing to skip due to clock resolution.

| Run      | Passed | Failed | Skipped | Errors | JUnit duration |
| -------- | -----: | -----: | ------: | -----: | -------------: |
| Normal 1 |    231 |      0 |       0 |      0 |        5.440 s |
| Normal 2 |    231 |      0 |       0 |      0 |        9.466 s |
| Normal 3 |    231 |      0 |       0 |      0 |       13.876 s |
| Shuffled |    231 |      0 |       0 |      0 |       17.891 s |

Running only the tests without the `assumption` marker resulted in 115 passes, with 116 tests deselected, in 10.137 seconds.

I also verified failure reporting by pointing the suite at an unavailable endpoint and by introducing an intentional assertion failure. Both checks exited with code 1 and produced a JUnit report containing the corresponding error or failure.

All eight seed records stayed unchanged. Each full run added 132 test-owned records, and collection walks took longer as those records accumulated. Restarting the in-memory stub clears test-created records. Parallel execution and long-term use against a growing dataset remain untested.

### Clean-environment verification

- **WSL2 clean clone** — Commit `1356724b9f33a6a869e9ea7497bc6eaf7bea4808`. The README instructions worked without deviation. All 231 tests passed with zero failures, skips, or errors. JUnit duration was 4.439 seconds, and pytest exited `0`.
- **Native Windows** — A clean export of the committed files ran in a fresh virtual environment. PowerShell activation required the session-scoped execution policy adjustment above. All 231 tests passed with zero failures, skips, or errors. pytest reported 11.82 seconds and exited `0`.

Both runs generated JUnit reports.

## Coverage

| Area                                                                               | Covered | Notes                                                                                                                                                                                           |
| ---------------------------------------------------------------------------------- | ------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `task` / `tasks` / `createTask` / `transitionTask`                                 | Yes     | All four operations tested over HTTP, including response shape and persistence after writes. Filter fields and semantics are assumption-marked.                                                 |
| Error codes (`BAD_REQUEST`, `NOT_FOUND`, `FORBIDDEN`, `CONFLICT`) + HTTP 400 / 401 | Yes     | Checks error codes, malformed JSON, and missing or unknown credentials. Schema-specific coercion cases are assumption-marked.                                                                   |
| Workflow and authorization                                                         | Yes     | All 20 state/event combinations, including six allowed and 14 rejected pairs. Covers creator, assignee, pool member, outsider, and admin permissions, plus validation precedence.               |
| Tenant isolation                                                                   | Yes     | Tenant-scoped reads and lists, pool validation and reference uniqueness on creation, and cross-tenant transition attempts in both directions.                                                   |
| Pagination                                                                         | Yes     | Verifies seed records independently and checks the final inventory against the baseline plus controlled additions. Also checks counts, unique IDs, creation order, and `endCursor` continuation. Exact nonfinal page density, UTC parsing, and invalid-cursor behavior are assumption-marked. |
| Boundaries                                                                         | Yes     | Trimmed name lengths at and around 1 and 100, page sizes at and around 1 and 50, and both terminal states rejecting every event.                                                                |

See [Findings](FINDINGS.md) for contract questions and assumptions, and [Quality Improvements](IMPROVEMENTS.md) for proposed service improvements.

## Time Log

| Activity                          |              Time |
| --------------------------------- | ----------------: |
| Reading the contract and planning |                1h |
| Stub                              |                1h |
| Tests                             |            1h 30m |
| Runner and report                 |               45m |
| Findings and write-up             |               30m |
| Total                             |            4h 45m |

These are approximate active working times, including AI-assisted development, review, and validation.

## Use of AI Tools

I used ChatGPT to assist with contract analysis, test design, planning, and code review, and Codex to implement the code and execute tests. I worked iteratively with both tools, breaking the project into smaller work units, discussing design decisions, and reviewing the generated code and validation results before committing changes.

One issue I caught during review was that the generated stub defined the default pagination size in both the GraphQL schema and the Python resolver. This introduced two sources of truth for the same behavior. I had the redundant Python default removed so that the schema remained authoritative.

I also questioned an error-handling implementation that relied on GraphQL library internals and used AI to help investigate alternatives. After considering the tradeoffs, I accepted the implementation for the scope of this assessment, pinned the affected dependency, and included regression tests to verify the behavior.

## What I Would Do Next

- Run the suite against the real service once available, validate my assumptions against its schema, and investigate any differences in behavior.
- Test how the service handles multiple users interacting with the same data at the same time, such as two users trying to claim the same task.
- Integrate the suite into a CI pipeline and build on the existing test reports to visualize pass rates, execution times, and recurring failures across runs.
- Revisit the stub's GraphQL error classification to reduce its dependency on library internals.
