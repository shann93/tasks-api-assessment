"""Initialize and serve the authenticated Flask endpoint for the GraphQL stub."""

from http import HTTPStatus
from pathlib import Path

from ariadne import EnumType, graphql_sync, make_executable_schema
from flask import Flask, Response, jsonify, request
from werkzeug.exceptions import BadRequest

from .auth import authenticate
from .errors import ErrorCode, format_graphql_error, graphql_error
from .models import Category, Priority, RequestContext, TaskEvent, TaskState, TaskStore
from .seed_data import build_seed_store


def create_app() -> Flask:
    """Build an application with its own datastore and executable schema.

    Task data persists across requests for this application's lifetime and is
    independent of data owned by other application instances. Schema loading is
    relative to this module rather than the process's working directory.

    Returns:
        The configured application, ready to handle GraphQL requests.

    Raises:
        OSError: The schema file cannot be read.
        GraphQLError: The schema contains invalid GraphQL syntax.
        TypeError: The constructed schema fails schema validation.
        ValueError: An enum binding does not match the schema.
    """
    app = Flask(__name__)
    store: TaskStore = build_seed_store()
    type_defs = Path(__file__).with_name("schema.graphql").read_text(encoding="utf-8")
    schema = make_executable_schema(
        type_defs,
        [
            EnumType(enum.__name__, {member.value: member for member in enum})
            for enum in (Category, Priority, TaskState, TaskEvent)
        ],
    )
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
            data = request.get_json(force=True)
        except BadRequest:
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


if __name__ == "__main__":
    create_app().run(
        host="127.0.0.1",
        port=8000,
        debug=False,
        use_reloader=False,
        threaded=False,
    )
