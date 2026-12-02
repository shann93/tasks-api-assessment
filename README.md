# Tasks GraphQL API - Technical Assessment

- **Candidate:**
- **Language and test framework:**
- **Stub tool:**
- **Completion date:**
- **Total time spent:**

## Approach

I organized the tests around the API operations and business rules, with shared helpers for requests, test data creation, and response validation. The stub and tests are completely separate and communicate over HTTP. Expected results are based on the contract and seed data, and each test creates its own data where needed to avoid dependencies on execution order. I used type hints for clarity and IDE support, and grouped related assertions to provide more useful failure diagnostics. Where the contract was unclear, I documented my assumptions and marked the tests that depend on them.

## Prerequisites

## How to Run

### Install

### Start the stub

### Run the tests

### Point the tests at another service

## Results

- **Tests:**
- **Execution time:**
- **Report:**
- **Repeat runs:**
- **Flaky tests:**

## Coverage

| Area                                                                       | Covered | Notes |
| -------------------------------------------------------------------------- | ------- | ----- |
| task / tasks / createTask / transitionTask                                 |         |       |
| Error codes (BAD_REQUEST, NOT_FOUND, FORBIDDEN, CONFLICT) + HTTP 400 / 401 |         |       |
| Workflow and authorization                                                 |         |       |
| Tenant isolation                                                           |         |       |
| Pagination                                                                 |         |       |
| Boundaries                                                                 |         |       |

## Time Log

| Activity                          | Time |
| --------------------------------- | ---- |
| Reading the contract and planning |      |
| Stub                              |      |
| Tests                             |      |
| Runner and report                 |      |
| Findings and write-up             |      |
| Total                             |      |

## Use of AI Tools

I used ChatGPT to assist with contract analysis, test design, planning, and code review, and Codex to implement the code and execute tests. I worked iteratively with both tools, breaking the project into smaller work units, discussing design decisions, and reviewing the generated code and validation results before committing changes.

One issue I caught during review was that the generated stub defined the default pagination size in both the GraphQL schema and the Python resolver. This introduced two sources of truth for the same behavior. I had the redundant Python default removed so that the schema remained authoritative.

I also questioned an error-handling implementation that relied on GraphQL library internals and used AI to help investigate alternatives. After considering the tradeoffs, I accepted the implementation for the scope of this assessment, pinned the affected dependency, and included regression tests to verify the behavior.

## What I Would Do Next

- Run the suite against the real service once available, validate my assumptions against its schema, and investigate any differences in behavior.
- Test how the service handles multiple users interacting with the same data at the same time, such as two users trying to claim the same task.
- Integrate the suite into a CI pipeline and build on the existing test reports to visualize pass rates, execution times, and recurring failures across runs.
- Revisit the stub's GraphQL error classification to reduce its dependency on library internals.
