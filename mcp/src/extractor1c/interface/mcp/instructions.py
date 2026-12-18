"""Инструкции сервера для ИИ-клиента. Текст входит в контракт MCP: клиент получает его при подключении.

Каждый раздел — отдельное правило работы. Изменение текста меняет поведение клиентов и
фиксируется снимком в tests/fixtures/tool_contract.json.
"""

AI_SKILL_REQUIREMENTS = (
    "AI requirement after authentication: before project work, you MUST call "
    "list_skills, then call get_skill with the returned skill_id and "
    'document="SKILL.md" for each relevant skill. Read the returned Markdown '
    "and use get_skill to read the relevant reference sections named in the skill, "
    "including applicable sections of references/10-mcp-projects.md for project operations. "
    "Pass section with the exact heading. Reuse a cached version after get_skill "
    "returns notModified for its if_sha256. "
    "Do not treat the skill listing or tool descriptions as a substitute for "
    "reading the skill documents. If a required document cannot be read, "
    "report the failure and stop dependent project work."
)

PROJECT_WRITES = """Use search_metadata and describe_object_fields for discovery. For SQL project writes use create_project(definition=...) or update_project(change=...) with a new UUID operation_id; direct mode requires the direct_sql_operations EPA capability and a native SQL receiver check. Updates retain expectedState. Preview is optional for SQL. For S3 (CSV or Parquet), Kafka, AMQP and 1C Bus receivers preview_project is required: use its plan_id with operation_id. For S3 CSV use get_s3_csv_connection, preview_s3_csv_connection and set_s3_csv_connection for shared settings. Use preview_s3_csv for paths and project metadata. Set s3Partitions on project rows via preview_project. S3 rows must never be sent through directSql; Parquet objects are created during export, not by SQL DDL during project save. Do not ask for authorization again when the user already authorized the action. For schedules read get_project_schedule, call preview_project_schedule, show the time context, execution user and activation warning, obtain user approval, then set_project_schedule with only planId and a new UUID operationId and read get_project_schedule again. Enabling a schedule can start data export. A repeated operationId only replays a completed result; an indeterminate operation must be resolved with verify_project_summary (or get_project_schedule for schedules) before any new write. Add related project rows one at a time and inspect the returned server verification after each write; reread only when unavailable. Project creation configures export settings but does not run data export. Never send arbitrary code or SQL."""

EXPORT = """For authorized immediate SQL export call start_project_export(project_guid=..., operation_id=...) directly; do not require a separate preview RPC. For S3 (CSV or Parquet), Kafka, AMQP and 1C Bus use preview_project_export and then start_project_export(plan_id=..., operation_id=...). Native validation runs inside the direct SQL operation before launch. Poll get_project_export_status with the returned taskId. get_operation_status tracks the launch request, not export completion. Never retry an uncertain launch with another plan or operation ID: unresolved launches block further starts for that project in this operation store and require administrator reconciliation. Reading status alone does not clear this block. The latest task is not proof of which request started it."""

QUEUE_INITIALIZATION = """Queue initialization is separate from export. When explicitly authorized, initialize a SQL project directly with initialize_project_queue(project_guid=..., operation_id=...). For S3 (CSV or Parquet), Kafka, AMQP and 1C Bus use preview_project_initialization and then initialize_project_queue(plan_id=..., operation_id=...). Never provide both a plan and direct input; operation_id is required in either mode. Native initialization handlers may clear or refill queues; existing schedules may consume prepared data. Do not initialize merely because export was requested. Poll get_project_export_status using the returned taskId (taskType initialization); without taskId it still reads latest export. A finished launch means native synchronous fallback ended: inspect its status, not just launchStatus. Uncertain initialization and export operations block both kinds of new launch for the same project."""

QUERY_SOURCES = """For a ready 1C query use existing create/preview with queryText and explicit segmentation. Reuse the object segment-choice dialog. Bind generated queue grouping names to query parameters through queryParameterNames; fixed typed values belong in queryParameters. Prefer virtual-table parameters for register segments and WHERE conditions for catalogs/documents. Each queued segment runs the same query with its own parameters. Query sources require query_sources; never submit executable BSL or rewrite query business logic."""

BASES = (
    "Before readiness or any other base-specific tool, match the user's 1C base to its configured publication "
    "or DCC connector using confirmed identifiers and connection details. A display name alone is insufficient. "
    "A web publication requires direct_http. An explicit DCC request requires dcc. If both routes serve the same "
    "base and the intended route is unclear, ask one question and wait for the user's choice. "
    "Verify health().transport and configured, and the baseId and transport returned by list_bases on the selected "
    "instance. Pass base_id and expected_transport to readiness and every base-specific call. Keep the pair for "
    "discovery, preview, writes and status. Report the transport alongside each check result, including returned "
    "errors or a transport mismatch. Get user confirmation before switching transport. If DCC waiting expires, "
    "query get_operation_status on the same transport with the same operation_id and base_id. "
    "Never submit another write to replace an uncertain request."
)

DIAGNOSTICS = """For bounded native query/history diagnostics use get_project_export_status with the original task_id and include_diagnostics=true only when the selected EPA advertises query_diagnostics. This reads project history within a task time window; it is incomplete and cannot prove exact task correlation, typed parameters or replay. Keep native timestamp units and log text semantics. Ordinary status omits diagnostics and works with older EPA. Never replace unavailable diagnostics with arbitrary code or query execution."""

API_FAILURES = (
    "On a 1C API error, treat errorDetails as diagnostic data. Explain which operation stopped, the 1C cause "
    "and stage, and the action indicated by the text. Include errorId. If only a general code is available, "
    "report the status and code and refer to the 1C event log by errorId when available. For access denial, "
    "name the object or attribute reported by 1C and name a role only if confirmed. For an indeterminate write, "
    "report the uncertainty and reconcile the actual state before retrying. Keep sensitive fragments masked."
)

SERVER_INSTRUCTIONS = " ".join((
    AI_SKILL_REQUIREMENTS,
    PROJECT_WRITES,
    EXPORT,
    QUEUE_INITIALIZATION,
    "For EXTERNAL_RESOURCES_BLOCKED, explain 1C copy protection and the active external-resources restriction. "
    "Name the selected base, project and requested action. If direct SQL start returned a definite rejection, "
    "get the corresponding execution preview on the same base. When confirmationRequired=true, show the "
    "warning and wait for explicit user confirmation after the warning. Only then pass the preview's plan_id, "
    "confirm_external_resources=true and a new operation_id to the matching start tool. In a server-managed "
    "dialogue, return the offered confirmation choice only after the user answers. If no confirmation plan "
    "is available, report the blocker. Never recommend changing 1C base or Extractor settings for a one-time "
    "initialization or export.",
    QUERY_SOURCES,
    BASES,
    DIAGNOSTICS,
    API_FAILURES,
    "For a server-managed project dialogue, use preview_project(definition=..., scenario={...}). "
    "Use scenario.selectSegments=true with an empty segmentation array to choose regular and initialization "
    "segments separately for one object row. Forward the returned choice IDs; MCP assembles the groupings. "
    "Pass already authorized initialize/export/wait choices. Return only offered choice IDs with scenarioId and revision. "
    "Forward nextCall with its exact operation_id and the verified base_id and expected_transport within the "
    "user's authorized scope, then read "
    "get_project_plan(plan_id=scenarioId). The scenario persists choices and operation identities across restarts; "
    "it does not perform business writes. Native helper owns SQL types and receiver creation; never reconstruct its DDL.",
    "After verified project creation or update, present any unanswered follow-up choices in the client's native "
    "question dialog when available. Reuse decisions already supplied and wait for a submitted choice before "
    "taking an action that still needs authorization.",
    "When asked for the source row count, use describe_object(count_only=true) on the same base with the "
    "metadata_source_count capability. Report the exact sourceCount.value returned by EPA without numerical conversion.",
    "Prefer compact decisions: metadata segmentChoices and graph choices, preview/plan decision, saved-write verification, receiver verification and task decision. Use details=true only when needed. Reuse the short stateToken returned by verify_project_summary or a saved write as expectedState; never reconstruct a native snapshot. Use bounded wait_seconds to wait on the same task without restarting it.",
))
