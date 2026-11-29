//! Read API for the web UI (JSON, plus Arrow for metric series).

use axum::Json;
use axum::extract::{Path, Query, State};
use axum::http::{StatusCode, header};
use axum::response::{IntoResponse, Response};
use serde::{Deserialize, Serialize};
use serde_json::Value;
use sqlx::types::Json as SqlJson;
use uuid::Uuid;

use losscape_core::proto::v1::{ConsoleLine, ConsoleStream};

use crate::auth::{self, AuthUser, Role, members};
use crate::error::ApiError;
use crate::state::AppState;

/// Buckets per tile (see docs/design/REQUIREMENTS.md, Design 1).
pub const TILE_BUCKETS: u64 = 1024;
const MAX_RANGES: usize = 512;
/// A tile is at most 64 KB of response. The UI splits its requests to stay under this.
const MAX_TILES_PER_REQUEST: u64 = 2048;
const MAX_TILES_PER_RANGE: u64 = 64;
const MAX_LEVEL: u32 = 63;

/// `ApiError` rendered as JSON for the browser.
#[derive(Debug)]
pub struct UiError(ApiError);

impl IntoResponse for UiError {
    fn into_response(self) -> Response {
        let body = Json(serde_json::json!({"code": self.0.code, "message": self.0.message}));
        (self.0.status, body).into_response()
    }
}

impl<E: Into<ApiError>> From<E> for UiError {
    fn from(err: E) -> Self {
        Self(err.into())
    }
}

pub fn parse_run_id(id: &str) -> Result<Uuid, ApiError> {
    id.parse::<Uuid>()
        .ok()
        .filter(|u| u.get_version_num() == 7)
        .ok_or_else(|| ApiError::new(StatusCode::NOT_FOUND, "unknown_run", "not a run id"))
}

/// Run state as shown to users: a running run without a heartbeat for 2 minutes (the SDK
/// sends one every 5 s) is "crashed".
const STATE_SQL: &str =
    "CASE WHEN r.state = 'running' AND r.heartbeat_at < now() - interval '2 minutes'
                         THEN 'crashed' ELSE r.state END";

/// Milliseconds since the epoch, for JSON.
fn ms(column: &str) -> String {
    format!("(extract(epoch from {column}) * 1000)::bigint")
}

#[derive(Serialize, sqlx::FromRow)]
pub struct ProjectSummary {
    name: String,
    /// The caller's role.
    role: String,
    runs: i64,
    last_activity_ms: Option<i64>,
    /// Running now (crashed ones aside).
    running: i64,
    /// Runs started each day, over the days asked for: `[days ago, runs, failed or crashed]`,
    /// days without runs left out (in the caller's time zone).
    activity: SqlJson<Value>,
}

/// Most days of activity asked for: a year.
const MAX_ACTIVITY_DAYS: i32 = 366;

#[derive(Deserialize)]
pub struct ProjectsParams {
    /// Days of activity per project (none by default: the sidebar doesn't draw it).
    #[serde(default)]
    days: i32,
    /// The caller's offset from UTC, in minutes (UTC+2: 120), for where days start.
    #[serde(default)]
    tz: i32,
}

/// Projects the caller is a member of (admins see all).
pub async fn projects(
    State(state): State<AppState>,
    user: AuthUser,
    Query(params): Query<ProjectsParams>,
) -> Result<Json<Vec<ProjectSummary>>, UiError> {
    let days = params.days.clamp(0, MAX_ACTIVITY_DAYS);
    let tz = params.tz.clamp(-14 * 60, 14 * 60);
    let sql = format!(
        "SELECT p.name, COALESCE(m.role, 'owner') AS role,
                (SELECT count(*) FROM runs r
                 WHERE r.project_id = p.id AND r.archived_at IS NULL) AS runs,
                (SELECT {last} FROM runs r
                 WHERE r.project_id = p.id AND r.archived_at IS NULL) AS last_activity_ms,
                (SELECT count(*) FROM runs r
                 WHERE r.project_id = p.id AND r.archived_at IS NULL AND r.state = 'running'
                   AND r.heartbeat_at >= now() - interval '2 minutes') AS running,
                COALESCE((SELECT jsonb_agg(jsonb_build_array(d.ago, d.runs, d.failed)) FROM (
                    SELECT (now() + make_interval(mins => $4))::date
                               - (r.created_at + make_interval(mins => $4))::date AS ago,
                           count(*) AS runs,
                           count(*) FILTER (WHERE {STATE_SQL} IN ('failed', 'crashed')) AS failed
                    FROM runs r
                    WHERE r.project_id = p.id AND $3 > 0
                      AND r.created_at > now() - make_interval(days => $3 + 1)
                    GROUP BY 1) d WHERE d.ago < $3), '[]') AS activity
         FROM projects p
         LEFT JOIN project_members m ON m.project_id = p.id AND m.user_id = $1
         WHERE m.user_id IS NOT NULL OR $2
         ORDER BY last_activity_ms DESC NULLS LAST, p.name",
        last = ms("max(r.heartbeat_at)")
    );
    Ok(Json(
        sqlx::query_as(&sql)
            .bind(user.id)
            .bind(user.is_admin)
            .bind(days)
            .bind(tz)
            .fetch_all(state.pg())
            .await?,
    ))
}

#[derive(Serialize, sqlx::FromRow)]
pub struct RunSummary {
    id: Uuid,
    name: String,
    state: String,
    group_name: Option<String>,
    tags: Vec<String>,
    aliases: Vec<String>,
    created_at_ms: i64,
    /// Start on the client's clock (the clock of metric timestamps), for relative time.
    start_ms: i64,
    /// Archived runs are deleted after the project's `archive_days`.
    archived_at_ms: Option<i64>,
    /// Someone asked this run to stop (the UI's Abort).
    abort_requested_at_ms: Option<i64>,
    /// Highest step logged (system metrics aside); null before the first point.
    last_step: Option<i64>,
    /// Lowest and highest value of each metric (system metrics aside).
    metric_min: SqlJson<Value>,
    metric_max: SqlJson<Value>,
    /// Metrics renamed in this run: logged name -> shown name.
    renames: SqlJson<Value>,
    /// Factors of renamed metrics, when not 1: logged name -> factor.
    rename_scales: SqlJson<Value>,
    /// Checkpoints uploaded, and their size in bytes (as saved, before compression).
    checkpoints: i64,
    checkpoint_bytes: i64,
    heartbeat_at_ms: i64,
    finished_at_ms: Option<i64>,
    summary: SqlJson<Value>,
    config: SqlJson<Value>,
    /// Creation time in microseconds: the run list's page cursor.
    #[serde(skip)]
    created_us: i64,
}

/// Columns shared by run listings: aliases, checkpoints, and timestamps as epoch ms.
fn run_columns() -> String {
    format!(
        "COALESCE((SELECT array_agg(a.alias ORDER BY a.alias) FROM run_aliases a WHERE a.run_id = r.id), '{{}}') AS aliases,
         {} AS created_at_ms, {} AS start_ms, {} AS heartbeat_at_ms, {} AS finished_at_ms,
         {} AS archived_at_ms, {} AS abort_requested_at_ms, r.last_step, r.metric_min, r.metric_max,
         (extract(epoch from r.created_at) * 1000000)::bigint AS created_us,
         COALESCE((SELECT jsonb_object_agg(n.from_key, n.to_key) FROM run_metric_renames n
                   WHERE n.run_id = r.id), '{{}}') AS renames,
         COALESCE((SELECT jsonb_object_agg(n.from_key, n.scale) FROM run_metric_renames n
                   WHERE n.run_id = r.id AND n.scale <> 1), '{{}}') AS rename_scales,
         (SELECT count(*) FROM checkpoints c WHERE c.run_id = r.id AND c.state = 'committed')
           AS checkpoints,
         (SELECT COALESCE(sum(c.size), 0)::bigint FROM checkpoints c
           WHERE c.run_id = r.id AND c.state = 'committed') AS checkpoint_bytes",
        ms("r.created_at"),
        ms("COALESCE(r.client_created_at, r.created_at)"),
        ms("r.heartbeat_at"),
        ms("r.finished_at"),
        ms("r.archived_at"),
        ms("r.abort_requested_at"),
    )
}

/// Most recent runs listed per project (the UI filters and sorts them itself).
const MAX_LISTED_RUNS: i64 = 100_000;
/// Runs changed shortly before `since_ms` are listed again: a change committed after the
/// previous listing can carry an earlier time.
const SINCE_OVERLAP_MS: i64 = 10_000;

#[derive(Deserialize)]
pub struct RunsParams {
    /// true: only archived runs (the others are listed by default).
    #[serde(default)]
    archived: bool,
    /// Runs per page, newest first (default: all of them).
    limit: Option<i64>,
    /// The page after this one: `next` of the previous page.
    after: Option<String>,
    /// Only runs changed since this time (`as_of_ms` of an earlier listing), archived or
    /// not: the UI merges them into the list it has.
    since_ms: Option<i64>,
}

#[derive(Serialize)]
pub struct RunsPage {
    runs: Vec<RunSummary>,
    /// Cursor of the next page, if there may be one.
    next: Option<String>,
    /// Server time of this listing, for a later `since_ms`.
    as_of_ms: i64,
}

/// A page cursor: `<created_at in µs>.<run id>` of the last run listed.
fn parse_cursor(cursor: &str) -> Result<(i64, Uuid), ApiError> {
    let invalid = || ApiError::invalid("after: a cursor from a previous page");
    let (us, id) = cursor.split_once('.').ok_or_else(invalid)?;
    Ok((
        us.parse().map_err(|_| invalid())?,
        id.parse().map_err(|_| invalid())?,
    ))
}

/// `GET /api/v1/projects/{project}/runs`: runs, newest first; paged with `limit` and
/// `after`, or only those changed since `since_ms`.
pub async fn project_runs(
    State(state): State<AppState>,
    user: AuthUser,
    Path(project): Path<String>,
    Query(params): Query<RunsParams>,
) -> Result<Json<RunsPage>, UiError> {
    let project_id = members::project_id(&state, &project).await?;
    auth::require_role(&state, &user, project_id, Role::Guest, unknown_project).await?;
    // Taken before listing, so the next `since_ms` can't skip a change made meanwhile.
    let as_of_ms: i64 = sqlx::query_scalar(&format!("SELECT {}", ms("now()")))
        .fetch_one(state.pg())
        .await?;
    let columns = format!(
        "SELECT r.id, r.name, {STATE_SQL} AS state, r.group_name, r.tags, {}, r.summary, r.config
         FROM runs r",
        run_columns()
    );
    let runs: Vec<RunSummary> = if let Some(since) = params.since_ms {
        sqlx::query_as(&format!(
            "{columns} WHERE r.project_id = $1
               AND r.updated_at > timestamptz 'epoch' + $2 * interval '1 millisecond'
             ORDER BY r.created_at DESC LIMIT $3"
        ))
        .bind(project_id)
        .bind(since - SINCE_OVERLAP_MS)
        .bind(MAX_LISTED_RUNS)
        .fetch_all(state.pg())
        .await?
    } else {
        let limit = params
            .limit
            .unwrap_or(MAX_LISTED_RUNS)
            .clamp(1, MAX_LISTED_RUNS);
        let after = params.after.as_deref().map(parse_cursor).transpose()?;
        sqlx::query_as(&format!(
            "{columns} WHERE r.project_id = $1 AND (r.archived_at IS NOT NULL) = $3
               AND ($4::bigint IS NULL
                    OR (r.created_at, r.id) < (timestamptz 'epoch' + $4 * interval '1 microsecond', $5))
             ORDER BY r.created_at DESC, r.id DESC LIMIT $2"
        ))
        .bind(project_id)
        .bind(limit)
        .bind(params.archived)
        .bind(after.map(|(us, _)| us))
        .bind(after.map(|(_, id)| id))
        .fetch_all(state.pg())
        .await?
    };
    let next = match runs.last() {
        Some(last) if params.since_ms.is_none() && params.limit == Some(runs.len() as i64) => {
            Some(format!("{}.{}", last.created_us, last.id))
        }
        _ => None,
    };
    Ok(Json(RunsPage {
        runs,
        next,
        as_of_ms,
    }))
}

pub(crate) fn unknown_project() -> ApiError {
    ApiError::new(StatusCode::NOT_FOUND, "unknown_project", "no such project")
}

#[derive(Serialize, sqlx::FromRow)]
pub struct RunDetail {
    id: Uuid,
    project: String,
    name: String,
    state: String,
    group_name: Option<String>,
    tags: Vec<String>,
    aliases: Vec<String>,
    notes: String,
    exit_code: Option<i32>,
    created_at_ms: i64,
    start_ms: i64,
    archived_at_ms: Option<i64>,
    abort_requested_at_ms: Option<i64>,
    last_step: Option<i64>,
    metric_min: SqlJson<Value>,
    metric_max: SqlJson<Value>,
    renames: SqlJson<Value>,
    rename_scales: SqlJson<Value>,
    checkpoints: i64,
    checkpoint_bytes: i64,
    heartbeat_at_ms: i64,
    finished_at_ms: Option<i64>,
    summary: SqlJson<Value>,
    config: SqlJson<Value>,
    environment: SqlJson<Value>,
    #[sqlx(skip)]
    metrics: Vec<MetricInfo>,
}

#[derive(Serialize, Deserialize, clickhouse::Row)]
pub struct MetricInfo {
    key: String,
    points: u64,
    min_step: u64,
    max_step: u64,
}

pub async fn run_detail(
    State(state): State<AppState>,
    user: AuthUser,
    Path(run): Path<String>,
) -> Result<Json<RunDetail>, UiError> {
    let run_id = parse_run_id(&run)?;
    auth::require_run(&state, &user, run_id, Role::Guest).await?;
    let sql = format!(
        "SELECT r.id, p.name AS project, r.name, {STATE_SQL} AS state, r.group_name, r.tags, r.notes,
                r.exit_code, {}, r.summary, r.config, r.environment
         FROM runs r JOIN projects p ON p.id = r.project_id WHERE r.id = $1",
        run_columns()
    );
    let mut detail: RunDetail = sqlx::query_as(&sql)
        .bind(run_id)
        .fetch_optional(state.pg())
        .await?
        .ok_or_else(ApiError::unknown_run)?;
    let project_id = state.project_of(run_id).await?;
    detail.metrics = state
        .ch_read()
        .query(
            "SELECT key, count() AS points, min(step) AS min_step, max(step) AS max_step
             FROM metrics WHERE project_id = ? AND run_id = toUUID(?)
             GROUP BY key ORDER BY key",
        )
        .bind(project_id as u64)
        .bind(run_id.to_string())
        .fetch_all()
        .await
        .map_err(ApiError::from)?;
    Ok(Json(detail))
}

/// Most runs per metrics or live request (the UI shows a few dozen at a time).
pub const MAX_RUNS_PER_REQUEST: usize = 500;

#[derive(Deserialize)]
pub struct RunsRequest {
    runs: Vec<String>,
}

/// Run ids of a request, deduplicated; at most `MAX_RUNS_PER_REQUEST`.
pub fn parse_run_ids(runs: &[String]) -> Result<Vec<Uuid>, ApiError> {
    if runs.len() > MAX_RUNS_PER_REQUEST {
        return Err(ApiError::invalid(format!(
            "at most {MAX_RUNS_PER_REQUEST} runs per request"
        )));
    }
    let mut ids = runs
        .iter()
        .map(|r| parse_run_id(r))
        .collect::<Result<Vec<_>, _>>()?;
    ids.sort_unstable();
    ids.dedup();
    Ok(ids)
}

#[derive(Serialize, Deserialize, clickhouse::Row)]
pub struct RunMetricInfo {
    run: String,
    key: String,
    points: u64,
    min_step: u64,
    max_step: u64,
}

/// `POST /api/v1/projects/{project}/metrics` `{"runs": [...]}`: the metrics each run
/// logged, with step ranges. Runs of other projects are left out.
pub async fn project_metrics(
    State(state): State<AppState>,
    user: AuthUser,
    Path(project): Path<String>,
    Json(req): Json<RunsRequest>,
) -> Result<Json<Vec<RunMetricInfo>>, UiError> {
    let project_id = members::project_id(&state, &project).await?;
    auth::require_role(&state, &user, project_id, Role::Guest, unknown_project).await?;
    let runs = parse_run_ids(&req.runs)?;
    if runs.is_empty() {
        return Ok(Json(Vec::new()));
    }
    let placeholders = vec!["toUUID(?)"; runs.len()].join(", ");
    let sql = format!(
        "SELECT toString(run_id) AS run, key, count() AS points, min(step) AS min_step,
                max(step) AS max_step
         FROM metrics WHERE project_id = ? AND run_id IN ({placeholders})
         GROUP BY run_id, key ORDER BY run_id, key"
    );
    let mut query = state.ch_read().query(&sql).bind(project_id as u64);
    for run in runs {
        query = query.bind(run.to_string());
    }
    Ok(Json(query.fetch_all().await.map_err(ApiError::from)?))
}

#[derive(Deserialize)]
pub struct SeriesRequest {
    ranges: Vec<TileRange>,
}

/// Tiles `from_tile..to_tile` of one metric at one level: buckets of `2^level` steps,
/// `TILE_BUCKETS` buckets per tile.
#[derive(Deserialize)]
pub struct TileRange {
    run: String,
    key: String,
    level: u32,
    from_tile: u64,
    to_tile: u64,
}

/// `POST /api/v1/series`: one row per non-empty bucket (Arrow by default, see `format`):
/// `req` (index into `ranges`), `bucket` (bucket index, Float64), `n` (finite points),
/// `v_min`, `v_max`, `v_sum`, `v_first`, `v_last`, `t_mean` (mean timestamp in epoch ms,
/// client clock, for time x-axes). Built by ClickHouse directly.
#[derive(Deserialize)]
pub struct SeriesParams {
    /// `arrow` (default), `rowbinary` (fixed 64-byte little-endian rows, what the web UI
    /// reads), or `json` (one JSON object per line; debugging, tests).
    format: Option<String>,
}

pub async fn series(
    State(state): State<AppState>,
    user: AuthUser,
    Query(params): Query<SeriesParams>,
    Json(req): Json<SeriesRequest>,
) -> Result<Response, UiError> {
    if req.ranges.is_empty() || req.ranges.len() > MAX_RANGES {
        return Err(ApiError::invalid(format!("1-{MAX_RANGES} ranges per request")).into());
    }
    let tiles = req.ranges.iter().fold(0u64, |n, r| {
        n.saturating_add(r.to_tile.saturating_sub(r.from_tile))
    });
    if tiles > MAX_TILES_PER_REQUEST {
        return Err(ApiError::invalid(format!(
            "at most {MAX_TILES_PER_REQUEST} tiles per request"
        ))
        .into());
    }
    let mut parts = Vec::with_capacity(req.ranges.len());
    let mut binds: Vec<(u64, String, String, u64, u64)> = Vec::with_capacity(req.ranges.len());
    for (i, range) in req.ranges.iter().enumerate() {
        if range.level > MAX_LEVEL
            || range.to_tile <= range.from_tile
            || range.to_tile - range.from_tile > MAX_TILES_PER_RANGE
        {
            return Err(ApiError::invalid(format!(
                "range {i}: level 0-{MAX_LEVEL}, 1-{MAX_TILES_PER_RANGE} tiles"
            ))
            .into());
        }
        let run_id = parse_run_id(&range.run)?;
        let project_id = auth::require_run(&state, &user, run_id, Role::Guest).await?;
        let steps_per_tile = (TILE_BUCKETS as u128) << range.level;
        let lo = (range.from_tile as u128 * steps_per_tile).min(u64::MAX as u128) as u64;
        let hi = (range.to_tile as u128 * steps_per_tile).min(u64::MAX as u128) as u64;
        // The level is a validated integer, so it can be inlined.
        parts.push(format!(
            "SELECT toUInt32({i}) AS req, toFloat64(bitShiftRight(step, {level})) AS bucket,
                    toUInt32(countIf(isFinite(value))) AS n,
                    minIf(value, isFinite(value)) AS v_min, maxIf(value, isFinite(value)) AS v_max,
                    sumIf(value, isFinite(value)) AS v_sum,
                    argMinIf(value, step, isFinite(value)) AS v_first,
                    argMaxIf(value, step, isFinite(value)) AS v_last,
                    avg(toFloat64(toUnixTimestamp64Milli(ts))) AS t_mean
             FROM metrics
             WHERE project_id = ? AND run_id = toUUID(?) AND key = ? AND step >= ? AND step < ?
             GROUP BY bucket",
            level = range.level
        ));
        binds.push((
            project_id as u64,
            run_id.to_string(),
            range.key.clone(),
            lo,
            hi,
        ));
    }
    let sql = format!(
        "SELECT * FROM ({}) ORDER BY req, bucket",
        parts.join(" UNION ALL ")
    );
    let mut query = state.ch_read().query(&sql);
    for (project_id, run_id, key, lo, hi) in binds {
        query = query
            .bind(project_id)
            .bind(run_id)
            .bind(key)
            .bind(lo)
            .bind(hi);
    }
    let (format, content_type) = match params.format.as_deref() {
        Some("json") => ("JSONEachRow", "application/x-ndjson"),
        Some("rowbinary") => ("RowBinary", "application/octet-stream"),
        Some("arrow") | None => ("ArrowStream", "application/vnd.apache.arrow.stream"),
        Some(other) => {
            return Err(ApiError::invalid(format!(
                "format {other:?}: use arrow, rowbinary or json"
            ))
            .into());
        }
    };
    let body = stream_query(query, format, "series").await?;
    Ok(([(header::CONTENT_TYPE, content_type)], body).into_response())
}

/// A ClickHouse query's output in `format`, passed on as it comes rather than held here.
/// Waits for the start of it, so that a query that fails right away still gets a proper
/// answer.
pub(crate) async fn stream_query(
    query: clickhouse::query::Query,
    format: &str,
    what: &'static str,
) -> Result<axum::body::Body, ApiError> {
    let mut cursor = query.fetch_bytes(format).map_err(ApiError::from)?;
    let first = cursor.next().await.map_err(ApiError::from)?;
    let (tx, rx) = tokio::sync::mpsc::channel::<Result<bytes::Bytes, std::io::Error>>(4);
    tokio::spawn(async move {
        let mut next = first;
        while let Some(chunk) = next {
            if tx.send(Ok(chunk)).await.is_err() {
                return; // nobody's listening any more
            }
            next = match cursor.next().await {
                Ok(next) => next,
                Err(err) => {
                    tracing::warn!(%err, "{what} query stopped");
                    let _ = tx.send(Err(std::io::Error::other("query failed"))).await;
                    return;
                }
            };
        }
    });
    Ok(axum::body::Body::from_stream(
        tokio_stream::wrappers::ReceiverStream::new(rx),
    ))
}

/// A console line as the UI gets it (logs endpoint and live `console` events).
#[derive(Serialize)]
pub struct LogLine<'a> {
    line: u64,
    stream: &'static str,
    ts_ms: i64,
    text: std::borrow::Cow<'a, str>,
}

impl<'a> From<&'a ConsoleLine> for LogLine<'a> {
    fn from(l: &'a ConsoleLine) -> Self {
        Self {
            line: l.line,
            stream: stream_name(l.stream as i8),
            ts_ms: l.time_ms,
            text: l.text.as_str().into(),
        }
    }
}

fn stream_name(stream: i8) -> &'static str {
    if stream == ConsoleStream::Stderr as i8 {
        "stderr"
    } else {
        "stdout"
    }
}

#[derive(Deserialize, clickhouse::Row)]
struct ConsoleRow {
    line: u64,
    ts: i64,
    stream: i8,
    text: String,
}

#[derive(Serialize)]
pub struct Logs {
    /// Number of lines (the last line number + 1).
    count: u64,
    lines: Vec<LogLine<'static>>,
}

#[derive(Deserialize)]
pub struct LogsParams {
    /// Lines `from..to`.
    from: Option<u64>,
    to: Option<u64>,
    /// The last `tail` lines.
    tail: Option<u64>,
    /// Lines containing this text (case-insensitive, colors ignored), at most `limit`.
    q: Option<String>,
    limit: Option<u64>,
}

/// Most lines per logs request.
const MAX_LOG_LINES: u64 = 2_000;
/// ANSI escape sequences, removed before searching.
const ANSI_PATTERN: &str = "\x1b\\[[0-9;?]*[A-Za-z]";

/// `GET /api/v1/runs/{run}/logs?from=&to=` | `?tail=` | `?q=&limit=`: console output.
pub async fn run_logs(
    State(state): State<AppState>,
    user: AuthUser,
    Path(run): Path<String>,
    Query(params): Query<LogsParams>,
) -> Result<Json<Logs>, UiError> {
    let run_id = parse_run_id(&run)?;
    let project_id = auth::require_run(&state, &user, run_id, Role::Guest).await?;
    let count: u64 = state
        .ch_read()
        .query(
            "SELECT if(count() = 0, 0, max(line) + 1) FROM console_lines
             WHERE project_id = ? AND run_id = toUUID(?)",
        )
        .bind(project_id as u64)
        .bind(run_id.to_string())
        .fetch_one()
        .await
        .map_err(ApiError::from)?;
    let base = "SELECT line, toUnixTimestamp64Milli(ts) AS ts, toInt8(stream) AS stream, text
                FROM console_lines FINAL WHERE project_id = ? AND run_id = toUUID(?)";
    let query = if let Some(q) = params.q.filter(|q| !q.is_empty()) {
        let limit = params.limit.unwrap_or(500).min(MAX_LOG_LINES);
        state
            .ch_read()
            .query(&format!(
                "{base} AND positionCaseInsensitiveUTF8(replaceRegexpAll(text, ?, ''), ?) > 0
                 ORDER BY line LIMIT {limit}"
            ))
            .bind(project_id as u64)
            .bind(run_id.to_string())
            .bind(ANSI_PATTERN)
            .bind(q)
    } else {
        let (from, to) = match (params.tail, params.from, params.to) {
            (Some(tail), _, _) => (count.saturating_sub(tail.min(MAX_LOG_LINES)), count),
            (None, from, to) => {
                let from = from.unwrap_or(0);
                (
                    from,
                    to.unwrap_or(from + MAX_LOG_LINES).min(from + MAX_LOG_LINES),
                )
            }
        };
        state
            .ch_read()
            .query(&format!("{base} AND line >= ? AND line < ? ORDER BY line"))
            .bind(project_id as u64)
            .bind(run_id.to_string())
            .bind(from)
            .bind(to)
    };
    let rows: Vec<ConsoleRow> = query.fetch_all().await.map_err(ApiError::from)?;
    Ok(Json(Logs {
        count,
        lines: rows
            .into_iter()
            .map(|r| LogLine {
                line: r.line,
                stream: stream_name(r.stream),
                ts_ms: r.ts,
                text: r.text.into(),
            })
            .collect(),
    }))
}

/// Lines per query while downloading a whole log.
const DOWNLOAD_PAGE: u64 = 20_000;

#[derive(Deserialize)]
pub struct DownloadParams {
    /// Keep the ANSI color codes (default: plain text).
    #[serde(default)]
    ansi: bool,
}

/// `GET /api/v1/runs/{run}/models`: what the run recorded about its models, by name. Apart
/// from the run's details since a description can be large and few pages need it.
pub async fn run_models(
    State(state): State<AppState>,
    user: AuthUser,
    Path(run): Path<String>,
) -> Result<Json<serde_json::Value>, UiError> {
    let run_id = parse_run_id(&run)?;
    auth::require_run(&state, &user, run_id, Role::Guest).await?;
    let models: sqlx::types::Json<serde_json::Value> =
        sqlx::query_scalar("SELECT models FROM runs WHERE id = $1")
            .bind(run_id)
            .fetch_one(state.pg())
            .await?;
    Ok(Json(models.0))
}

/// `GET /api/v1/runs/{run}/logs.txt` (`?ansi=true`): the whole console output as a text
/// file, streamed page by page.
pub async fn run_logs_file(
    State(state): State<AppState>,
    user: AuthUser,
    Path(run): Path<String>,
    Query(params): Query<DownloadParams>,
) -> Result<Response, UiError> {
    let run_id = parse_run_id(&run)?;
    let project_id = auth::require_run(&state, &user, run_id, Role::Guest).await?;
    let name: String = sqlx::query_scalar("SELECT name FROM runs WHERE id = $1")
        .bind(run_id)
        .fetch_one(state.pg())
        .await?;
    // A file name from the run's name, without anything a header or a path could misread.
    let mut file: String = name
        .chars()
        .map(|c| {
            if c.is_ascii_alphanumeric() || "-_.".contains(c) {
                c
            } else {
                '_'
            }
        })
        .collect();
    file.truncate(100);
    if file.trim_matches(['.', '_']).is_empty() {
        file = "run".into();
    }

    let (tx, rx) = tokio::sync::mpsc::channel::<Result<bytes::Bytes, std::io::Error>>(4);
    tokio::spawn(async move {
        let text = if params.ansi {
            "text"
        } else {
            "replaceRegexpAll(text, ?, '')"
        };
        // From one line to the next that exists: numbers can have gaps, of any size.
        let mut from = 0u64;
        loop {
            let mut query = state.ch_read().query(&format!(
                "SELECT line, toUnixTimestamp64Milli(ts) AS ts, toInt8(stream) AS stream, {text} AS text
                 FROM console_lines FINAL
                 WHERE project_id = ? AND run_id = toUUID(?) AND line >= ?
                 ORDER BY line LIMIT {DOWNLOAD_PAGE}"
            ));
            if !params.ansi {
                query = query.bind(ANSI_PATTERN);
            }
            let rows: Vec<ConsoleRow> = match query
                .bind(project_id as u64)
                .bind(run_id.to_string())
                .bind(from)
                .fetch_all()
                .await
            {
                Ok(rows) => rows,
                Err(err) => {
                    tracing::warn!(%err, "console download stopped");
                    let _ = tx
                        .send(Err(std::io::Error::other("reading the log failed")))
                        .await;
                    return;
                }
            };
            let Some(last) = rows.last().map(|row| row.line) else {
                return;
            };
            let mut chunk = String::new();
            for row in rows {
                chunk.push_str(&row.text);
                chunk.push('\n');
            }
            if tx.send(Ok(chunk.into())).await.is_err() {
                return; // the download was cancelled
            }
            let Some(next) = last.checked_add(1) else {
                return;
            };
            from = next;
        }
    });
    Ok((
        [
            (header::CONTENT_TYPE, "text/plain; charset=utf-8".to_owned()),
            (
                header::CONTENT_DISPOSITION,
                format!("attachment; filename=\"{file}.log\""),
            ),
        ],
        axum::body::Body::from_stream(tokio_stream::wrappers::ReceiverStream::new(rx)),
    )
        .into_response())
}

/// `GET /api/v1/runs/{run}/files/{name}`: a text file captured with the run (`git.diff`).
pub async fn run_file(
    State(state): State<AppState>,
    user: AuthUser,
    Path((run, name)): Path<(String, String)>,
) -> Result<Response, UiError> {
    let run_id = parse_run_id(&run)?;
    auth::require_run(&state, &user, run_id, Role::Guest).await?;
    let content: Vec<u8> =
        sqlx::query_scalar("SELECT content FROM run_files WHERE run_id = $1 AND name = $2")
            .bind(run_id)
            .bind(&name)
            .fetch_optional(state.pg())
            .await?
            .ok_or_else(|| ApiError::new(StatusCode::NOT_FOUND, "unknown_file", "no such file"))?;
    Ok((
        [(header::CONTENT_TYPE, "text/plain; charset=utf-8")],
        content,
    )
        .into_response())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn run_ids_must_be_v7() {
        assert!(parse_run_id("01a18923ac7d70fc8a16cd20a8298365").is_ok());
        assert!(parse_run_id("00000000000000000000000000000000").is_err());
        assert!(parse_run_id("nope").is_err());
    }
}
