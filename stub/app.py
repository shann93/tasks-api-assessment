"""Initialize and serve the authenticated Flask endpoint for the GraphQL stub."""

from http import HTTPStatus
from pathlib import Path
from typing import NoReturn

from ariadne import EnumType, graphql_sync, make_executable_schema
from flask import Flask, Response, jsonify, request
from werkzeug.exceptions import BadRequest

from .auth import authenticate
from .config import load_server_config
from .errors import ErrorCode, format_graphql_error, graphql_error
from .models import Category, Priority, RequestContext, TaskEvent, TaskState, TaskStore
from .mutations import mutation
from .queries import query
from .seed_data import build_seed_store


def _reject_json_constant(constant: str) -> NoReturn:
    """Reject unquoted numeric constants outside the JSON grammar.

    Args:
        constant: The nonstandard token supplied by the JSON decoder.

    Raises:
        ValueError: Always, to signal a malformed request body.
    """
    raise ValueError(f"Invalid JSON constant: {constant}")


def create_app() -> Flask:
    """Build an application with its own datastore and executable schema.

    Task data persists across requests for this application's lifetime and is
    independent of data owned by other application instances. Schema loading is
    relative to this module rather than the process's working directory.

    Returns:
        The configured application, ready to handle GraphQL requests.

    Raises:
        RuntimeError: Schema reading, decoding, parsing, or construction failed.
            The schema path is included and the original exception is chained.
    """
    app = Flask(__name__)
    store: TaskStore = build_seed_store()
    schema_path = Path(__file__).with_name("schema.graphql")
    try:
        type_defs = schema_path.read_text(encoding="utf-8")
        schema = make_executable_schema(
            type_defs,
            [
                EnumType(enum.__name__, {member.value: member for member in enum})
                for enum in (Category, Priority, TaskState, TaskEvent)
            ],
            query,
            mutation,
        )
    except Exception as exc:
        # Add initialization context only around schema setup; chaining retains
        # the original library or filesystem diagnostics without fallback.
        raise RuntimeError(
            f"Application initialization failed: could not initialize GraphQL schema from {schema_path}"
        ) from exc
    # Expose these objects for internal development validation and diagnostics.
    # They are not public API: the submitted API suite must use HTTP and must
    # not access either object directly.
    app.extensions["task_store"] = store
    app.extensions["graphql_schema"] = schema

    @app.post("/graphql")
    def graphql_endpoint() -> tuple[Response, HTTPStatus]:
        """Authenticate, parse, and execute a request against this application.

        Authentication precedes JSON parsing so invalid credentials take
        precedence over malformed bodies. GraphQL errors are normalized to the
        contract's response shape; unexpected failures are logged and masked.

        Returns:
            A JSON response and its HTTP status: unauthorized, malformed JSON,
            or OK for any GraphQL result.
        """
        user = authenticate(request.headers.get("Authorization"))
        if user is None:
            response = jsonify({"error": "Unauthorized"})
            response.headers["WWW-Authenticate"] = "Bearer"
            return response, HTTPStatus.UNAUTHORIZED

        try:
            # Parse regardless of Content-Type so Flask cannot substitute a 415
            # for the contract's malformed-JSON response.
            data = app.json.loads(request.get_data(), parse_constant=_reject_json_constant)
        except (BadRequest, ValueError):
            return jsonify({"error": "Malformed JSON"}), HTTPStatus.BAD_REQUEST

        context: RequestContext = {"user": user, "store": store}
        try:
            # Ariadne's success flag does not select HTTP status here: the
            # contract requires HTTP 200 for every GraphQL success or failure.
            _, result = graphql_sync(
                schema,
                data,
                context_value=context,
                error_formatter=format_graphql_error,
                logger=app.logger,
                debug=False,
            )
            if result.get("errors"):
                # Include null data even for pre-execution failures and discard
                # partial results to match the contract's failure envelope.
                result["data"] = None
        except Exception:
            app.logger.exception("Unexpected GraphQL execution failure")
            result = {
                "data": None,
                "errors": [
                    format_graphql_error(
                        graphql_error("Internal server error", ErrorCode.INTERNAL_SERVER_ERROR)
                    )
                ],
            }
        return jsonify(result), HTTPStatus.OK

    return app


def main() -> None:
    """Validate configuration, initialize the application, and serve requests.

    Configuration is read at startup, before application initialization. Failures
    propagate so command-line startup exits non-zero with diagnostic details.

    Raises:
        ValueError: Server environment settings are invalid.
        RuntimeError: Application schema initialization failed.
        OSError: Server address resolution or socket setup fails.
        SystemExit: The development server exits after a startup failure.
    """
    config = load_server_config()
    create_app().run(
        host=config.host,
        port=config.port,
        debug=False,
        use_reloader=False,
        threaded=False,
    )


if __name__ == "__main__":
    main()
