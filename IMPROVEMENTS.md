# Quality Improvements

## Test Data Lifecycle Management

I'd like to see a supported way to seed and clean up test data in a dedicated test environment. The current contract has no delete or reset operation, so each full test run adds 132 records. Across three consecutive runs without resetting the stub, execution time increased from roughly 5 to 14 seconds as those records accumulated.

Being able to restore a known starting point would make repeated testing more efficient and help support parallel execution in isolated environments.

## API Contract Clarity

Providing a versioned GraphQL schema alongside the business rules would remove much of the ambiguity around input types, defaults, filtering, and pagination.

This would give developers and testers a shared reference and make it easier to identify unintended contract changes as part of CI.

## Observability

Expected business-rule rejections should be distinguishable from unexpected service failures in the server logs. For example, a user attempting an unauthorized transition is different from an internal execution error.

Structured logging with error classifications and request correlation IDs would make failures easier to investigate, particularly when running automated suites that intentionally generate a large number of rejected requests.
