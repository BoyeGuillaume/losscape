//! Saved views of a project's pages: saved by editors, read by every member.

use axum::body::Body;
use axum::http::{Request, StatusCode, header};
use serde_json::{Value, json};

mod common;
use common::TestServer;

async fn call(
    server: &TestServer,
    key: &str,
    method: &str,
    path: &str,
    body: Option<Value>,
) -> (StatusCode, Value) {
    let mut req = Request::builder()
        .method(method)
        .uri(path)
        .header(header::AUTHORIZATION, format!("Bearer {key}"));
    let body = match body {
        Some(b) => {
            req = req.header(header::CONTENT_TYPE, "application/json");
            Body::from(b.to_string())
        }
        None => Body::empty(),
    };
    let (status, bytes) = server.call(req.body(body).unwrap()).await;
    (status, serde_json::from_slice(&bytes).unwrap_or_default())
}

#[tokio::test]
async fn editors_save_views_every_member_reads_them() {
    let Some(server) = TestServer::start().await else {
        return;
    };
    let owner = server.api_key.clone();
    let (_, viewer) = common::user(&server.state, "vera").await;
    assert_eq!(server.create_project("sweeps").await, StatusCode::CREATED);
    // Vera reads the project (roles are set by owners signed in: here, directly).
    sqlx::query(
        "INSERT INTO project_members (project_id, user_id, role)
         SELECT p.id, u.id, 'viewer' FROM projects p, users u
         WHERE p.name = 'sweeps' AND u.username = 'vera'",
    )
    .execute(server.state.pg())
    .await
    .unwrap();

    // Saved, then saved again under the same name: replaced, not doubled.
    let save = |name: &str, query: &str| {
        let body = json!({"page": "runs", "name": name, "query": query});
        call(
            &server,
            &owner,
            "POST",
            "/api/v1/projects/sweeps/views",
            Some(body),
        )
    };
    let (status, first) = save("Baselines", "?q=tag%3Abaseline").await;
    assert_eq!(status, StatusCode::CREATED);
    assert_eq!(first["name"], "Baselines");
    assert_eq!(first["created_by"], "admin");
    assert_eq!(
        save("  Baselines ", "?q=tag%3Abaseline&group=optim.lr")
            .await
            .0,
        StatusCode::CREATED
    );
    assert_eq!(save("all", "").await.0, StatusCode::CREATED);
    // The Overview has views too: boards, in an address.
    let body = json!({"page": "overview", "name": "Baselines", "query": "?sort=created&limit=10"});
    let (status, _) = call(
        &server,
        &owner,
        "POST",
        "/api/v1/projects/sweeps/views",
        Some(body),
    )
    .await;
    assert_eq!(status, StatusCode::CREATED);

    // Every member reads them, by name.
    let (status, list) = call(
        &server,
        &viewer,
        "GET",
        "/api/v1/projects/sweeps/views",
        None,
    )
    .await;
    assert_eq!(status, StatusCode::OK);
    let views: Vec<(&str, &str)> = list
        .as_array()
        .unwrap()
        .iter()
        .map(|v| (v["name"].as_str().unwrap(), v["query"].as_str().unwrap()))
        .collect();
    assert_eq!(
        views,
        [
            ("Baselines", "?sort=created&limit=10"),
            ("all", ""),
            ("Baselines", "?q=tag%3Abaseline&group=optim.lr")
        ]
    );

    // Viewers don't save or delete them.
    let (status, _) = call(
        &server,
        &viewer,
        "POST",
        "/api/v1/projects/sweeps/views",
        Some(json!({"page": "runs", "name": "mine", "query": ""})),
    )
    .await;
    assert_eq!(status, StatusCode::FORBIDDEN);
    let id = list[2]["id"].as_i64().unwrap();
    let path = format!("/api/v1/projects/sweeps/views/{id}");
    assert_eq!(
        call(&server, &viewer, "DELETE", &path, None).await.0,
        StatusCode::FORBIDDEN
    );

    // What isn't a view.
    for (name, query, page) in [
        ("", "", "runs"),
        ("x", "q=no-question-mark", "runs"),
        ("x", "", "settings"),
        (&"n".repeat(101), "", "runs"),
        ("x", &format!("?q={}", "a".repeat(4_000)), "runs"),
    ] {
        let body = json!({"page": page, "name": name, "query": query});
        let (status, _) = call(
            &server,
            &owner,
            "POST",
            "/api/v1/projects/sweeps/views",
            Some(body),
        )
        .await;
        assert_eq!(
            status,
            StatusCode::BAD_REQUEST,
            "{name:.10} {query:.10} {page}"
        );
    }

    // Deleted by an editor; then it's gone.
    assert_eq!(
        call(&server, &owner, "DELETE", &path, None).await.0,
        StatusCode::NO_CONTENT
    );
    assert_eq!(
        call(&server, &owner, "DELETE", &path, None).await.0,
        StatusCode::NOT_FOUND
    );
    let (_, list) = call(
        &server,
        &owner,
        "GET",
        "/api/v1/projects/sweeps/views",
        None,
    )
    .await;
    assert_eq!(list.as_array().unwrap().len(), 2);

    // A project's views go with it.
    let count = || async {
        sqlx::query_scalar::<_, i64>("SELECT count(*) FROM saved_views")
            .fetch_one(server.state.pg())
            .await
            .unwrap()
    };
    assert_eq!(count().await, 2);
    sqlx::query("DELETE FROM projects WHERE name = 'sweeps'")
        .execute(server.state.pg())
        .await
        .unwrap();
    assert_eq!(count().await, 0);
    server.stop().await;
}
