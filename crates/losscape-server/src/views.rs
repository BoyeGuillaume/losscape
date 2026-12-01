//! Saved views of a project's pages, shared by its members: a name and the page's address query
//! (`?q=tag:baseline&group=...`). A page keeps all its state in its address, so that's a view;
//! the UI reads it as it reads any address, the server checks shape and size.

use axum::Json;
use axum::extract::{Path, State};
use axum::http::StatusCode;
use serde::{Deserialize, Serialize};

use crate::auth::{self, AuthUser, Role, members};
use crate::error::ApiError;
use crate::read::{UiError, unknown_project};
use crate::state::AppState;

const MAX_NAME: usize = 100;
const MAX_QUERY: usize = 4_000;
/// Views of a project, all pages together.
const MAX_VIEWS: i64 = 100;
/// The pages that have views.
const PAGES: &[&str] = &["runs", "overview"];

#[derive(Serialize, sqlx::FromRow)]
pub struct View {
    id: i64,
    page: String,
    name: String,
    query: String,
    /// Who saved it (null once they're gone).
    created_by: Option<String>,
    created_at_ms: i64,
}

const COLUMNS: &str = "v.id, v.page, v.name, v.query, u.username AS created_by,
     (extract(epoch from v.created_at) * 1000)::bigint AS created_at_ms";

/// `GET /api/v1/projects/{project}/views` (members): by page, then name.
pub async fn list(
    State(state): State<AppState>,
    user: AuthUser,
    Path(project): Path<String>,
) -> Result<Json<Vec<View>>, UiError> {
    let id = members::project_id(&state, &project).await?;
    auth::require_role(&state, &user, id, Role::Guest, unknown_project).await?;
    let views = sqlx::query_as(&format!(
        "SELECT {COLUMNS} FROM saved_views v LEFT JOIN users u ON u.id = v.created_by
         WHERE v.project_id = $1 ORDER BY v.page, lower(v.name)"
    ))
    .bind(id)
    .fetch_all(state.pg())
    .await?;
    Ok(Json(views))
}

#[derive(Deserialize)]
pub struct NewView {
    page: String,
    name: String,
    query: String,
}

/// `POST /api/v1/projects/{project}/views` `{"page", "name", "query"}` (editors): saved, or
/// replacing the page's view of that name.
pub async fn save(
    State(state): State<AppState>,
    user: AuthUser,
    Path(project): Path<String>,
    Json(new): Json<NewView>,
) -> Result<(StatusCode, Json<View>), UiError> {
    let id = members::project_id(&state, &project).await?;
    auth::require_role(&state, &user, id, Role::Editor, unknown_project).await?;
    let name = new.name.trim();
    if name.is_empty() || name.chars().count() > MAX_NAME || name.chars().any(char::is_control) {
        return Err(ApiError::invalid(format!("name: 1-{MAX_NAME} characters")).into());
    }
    if !PAGES.contains(&new.page.as_str()) {
        return Err(ApiError::invalid(format!("page: one of {}", PAGES.join(", "))).into());
    }
    if new.query.len() > MAX_QUERY
        || !(new.query.is_empty() || new.query.starts_with('?'))
        || new.query.chars().any(char::is_control)
    {
        return Err(ApiError::invalid(format!(
            "query: an address query (`?…`) of at most {MAX_QUERY} bytes"
        ))
        .into());
    }
    let mut tx = state.pg().begin().await?;
    // Holds the project's row: two saves at once can't both pass the count.
    sqlx::query("SELECT 1 FROM projects WHERE id = $1 FOR UPDATE")
        .bind(id)
        .execute(&mut *tx)
        .await?;
    let count: i64 = sqlx::query_scalar(
        "SELECT count(*) FROM saved_views
         WHERE project_id = $1 AND NOT (page = $2 AND name = $3)",
    )
    .bind(id)
    .bind(&new.page)
    .bind(name)
    .fetch_one(&mut *tx)
    .await?;
    if count >= MAX_VIEWS {
        return Err(ApiError::new(
            StatusCode::CONFLICT,
            "too_many_views",
            format!("a project keeps at most {MAX_VIEWS} views: delete some first"),
        )
        .into());
    }
    let view_id: i64 = sqlx::query_scalar(
        "INSERT INTO saved_views (project_id, page, name, query, created_by)
         VALUES ($1, $2, $3, $4, $5)
         ON CONFLICT (project_id, page, name)
         DO UPDATE SET query = EXCLUDED.query, created_by = EXCLUDED.created_by, created_at = now()
         RETURNING id",
    )
    .bind(id)
    .bind(&new.page)
    .bind(name)
    .bind(&new.query)
    .bind(user.id)
    .fetch_one(&mut *tx)
    .await?;
    tx.commit().await?;
    let view = sqlx::query_as(&format!(
        "SELECT {COLUMNS} FROM saved_views v LEFT JOIN users u ON u.id = v.created_by
         WHERE v.id = $1"
    ))
    .bind(view_id)
    .fetch_one(state.pg())
    .await?;
    Ok((StatusCode::CREATED, Json(view)))
}

/// `DELETE /api/v1/projects/{project}/views/{id}` (editors).
pub async fn delete(
    State(state): State<AppState>,
    user: AuthUser,
    Path((project, view)): Path<(String, i64)>,
) -> Result<StatusCode, UiError> {
    let id = members::project_id(&state, &project).await?;
    auth::require_role(&state, &user, id, Role::Editor, unknown_project).await?;
    let deleted = sqlx::query("DELETE FROM saved_views WHERE id = $1 AND project_id = $2")
        .bind(view)
        .bind(id)
        .execute(state.pg())
        .await?
        .rows_affected();
    if deleted == 0 {
        return Err(ApiError::new(StatusCode::NOT_FOUND, "unknown_view", "no such view").into());
    }
    Ok(StatusCode::NO_CONTENT)
}
