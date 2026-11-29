//! `GET /api/v1/search?q=`: projects and runs matching what's typed, for the command palette.
//! Only what the caller can see: projects they're a member of (all of them, for the
//! administrator), and their runs.

use axum::Json;
use axum::extract::{Query, State};
use serde::{Deserialize, Serialize};
use uuid::Uuid;

use crate::auth::AuthUser;
use crate::error::ApiError;
use crate::read::UiError;
use crate::state::AppState;

const MAX_QUERY: usize = 100;
const MAX_PROJECTS: i64 = 8;
const MAX_RUNS: i64 = 20;
/// Hex digits of a run id that make it worth looking up as one.
const MIN_ID_PREFIX: usize = 4;

#[derive(Deserialize)]
pub struct Params {
    q: String,
}

#[derive(Serialize, sqlx::FromRow)]
pub struct ProjectHit {
    name: String,
    runs: i64,
}

#[derive(Serialize, sqlx::FromRow)]
pub struct RunHit {
    id: Uuid,
    name: String,
    project: String,
    state: String,
    aliases: Vec<String>,
    tags: Vec<String>,
    archived: bool,
    created_at_ms: i64,
}

#[derive(Serialize)]
pub struct Results {
    projects: Vec<ProjectHit>,
    runs: Vec<RunHit>,
}

/// For `LIKE`: `%`, `_` and `\` stand for themselves.
fn like_escaped(text: &str) -> String {
    let mut out = String::with_capacity(text.len());
    for c in text.chars() {
        if matches!(c, '%' | '_' | '\\') {
            out.push('\\');
        }
        out.push(c);
    }
    out
}

/// The ids starting with these hex digits (dashes ignored), as a range of the primary key.
fn id_range(query: &str) -> Option<(Uuid, Uuid)> {
    let hex: String = query.chars().filter(|c| *c != '-').collect();
    if hex.len() < MIN_ID_PREFIX || hex.len() > 32 || !hex.chars().all(|c| c.is_ascii_hexdigit()) {
        return None;
    }
    let low = format!("{hex:0<32}");
    let high = format!("{hex:f<32}");
    Some((low.parse().ok()?, high.parse().ok()?))
}

pub async fn search(
    State(state): State<AppState>,
    user: AuthUser,
    Query(params): Query<Params>,
) -> Result<Json<Results>, UiError> {
    let q = params.q.trim().to_lowercase();
    if q.len() > MAX_QUERY {
        return Err(ApiError::invalid(format!("q: at most {MAX_QUERY} bytes")).into());
    }
    if q.is_empty() {
        return Ok(Json(Results {
            projects: Vec::new(),
            runs: Vec::new(),
        }));
    }
    let escaped = like_escaped(&q);
    let contains = format!("%{escaped}%");
    let prefix = format!("{escaped}%");

    let projects: Vec<ProjectHit> = sqlx::query_as(
        "SELECT p.name, (SELECT count(*) FROM runs r WHERE r.project_id = p.id
                         AND r.archived_at IS NULL) AS runs
         FROM projects p
         LEFT JOIN project_members m ON m.project_id = p.id AND m.user_id = $1
         WHERE (m.user_id IS NOT NULL OR $2) AND lower(p.name) LIKE $3
         ORDER BY lower(p.name) LIKE $4 DESC, p.name
         LIMIT $5",
    )
    .bind(user.id)
    .bind(user.is_admin)
    .bind(&contains)
    .bind(&prefix)
    .bind(MAX_PROJECTS)
    .fetch_all(state.pg())
    .await?;

    // Candidates first, each by an index, ranked: the exact name, then names, aliases and ids
    // that start with it, then names containing it, then exact tags.
    let (low, high) = id_range(&q).unwrap_or((Uuid::max(), Uuid::nil()));
    let runs: Vec<RunHit> = sqlx::query_as(
        "WITH hits AS (
             SELECT id, 0 AS rank FROM runs WHERE lower(name) = $3
             UNION ALL SELECT id, 1 FROM runs WHERE lower(name) LIKE $4
             UNION ALL SELECT run_id, 1 FROM run_aliases WHERE lower(alias) LIKE $4
             UNION ALL SELECT id, 1 FROM runs WHERE id BETWEEN $6 AND $7
             UNION ALL SELECT id, 2 FROM runs WHERE lower(name) LIKE $5
             UNION ALL SELECT id, 3 FROM runs WHERE tags @> ARRAY[$8]
         ), best AS (SELECT id, min(rank) AS rank FROM hits GROUP BY id)
         SELECT r.id, r.name, p.name AS project, r.state,
                COALESCE((SELECT array_agg(a.alias ORDER BY a.alias) FROM run_aliases a
                          WHERE a.run_id = r.id), '{}') AS aliases,
                r.tags, r.archived_at IS NOT NULL AS archived,
                (extract(epoch from r.created_at) * 1000)::bigint AS created_at_ms
         FROM best
         JOIN runs r ON r.id = best.id
         JOIN projects p ON p.id = r.project_id
         LEFT JOIN project_members m ON m.project_id = p.id AND m.user_id = $1
         WHERE m.user_id IS NOT NULL OR $2
         ORDER BY best.rank, r.archived_at IS NOT NULL, r.created_at DESC
         LIMIT $9",
    )
    .bind(user.id)
    .bind(user.is_admin)
    .bind(&q)
    .bind(&prefix)
    .bind(&contains)
    .bind(low)
    .bind(high)
    .bind(params.q.trim())
    .bind(MAX_RUNS)
    .fetch_all(state.pg())
    .await?;

    Ok(Json(Results { projects, runs }))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn like_wildcards_are_escaped() {
        assert_eq!(like_escaped("lr_0.1%"), "lr\\_0.1\\%");
        assert_eq!(like_escaped("a\\b"), "a\\\\b");
    }

    #[test]
    fn id_prefixes_are_ranges() {
        let (low, high) = id_range("0190ab").unwrap();
        assert_eq!(low.simple().to_string(), format!("{:0<32}", "0190ab"));
        assert_eq!(high.simple().to_string(), format!("{:f<32}", "0190ab"));
        assert!(id_range("019").is_none(), "too short");
        assert!(id_range("brave-falcon").is_none(), "not hex");
        assert_eq!(id_range("0190ab12-34"), id_range("0190ab1234"));
    }
}
