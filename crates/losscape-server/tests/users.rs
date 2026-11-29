//! The administrator's list of accounts, and deleting one.

use axum::body::Body;
use axum::http::{Request, StatusCode, header};
use losscape_core::ids::RunId;
use losscape_core::proto::v1::RunInit;
use losscape_core::{PROTOCOL_HEADER, PROTOCOL_VERSION};
use prost::Message;
use serde_json::{Value, json};

mod common;
use common::TestServer;

async fn call(
    server: &TestServer,
    auth: (&str, &str),
    method: &str,
    path: &str,
    body: Option<Value>,
) -> (StatusCode, Value) {
    let mut req = Request::builder()
        .method(method)
        .uri(path)
        .header(auth.0, auth.1);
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

async fn cookie(server: &TestServer, username: &str) -> String {
    let id: i64 = sqlx::query_scalar("SELECT id FROM users WHERE username = $1")
        .bind(username)
        .fetch_one(server.state.pg())
        .await
        .unwrap();
    let c = losscape_server::auth::start_session(&server.state, id, &Default::default())
        .await
        .unwrap();
    format!("{}={}", c.name(), c.value())
}

#[tokio::test]
async fn the_administrator_lists_and_deletes_accounts() {
    let Some(server) = TestServer::start().await else {
        return;
    };
    let (_, bob_key) = common::user(&server.state, "bob").await;
    common::user(&server.state, "carol").await;
    let bob = format!("Bearer {bob_key}");
    let admin = cookie(&server, "admin").await;
    let carol = cookie(&server, "carol").await;

    // Bob owns a project, and started a run in it.
    let (status, _) = call(
        &server,
        ("authorization", &bob),
        "POST",
        "/api/v1/projects",
        Some(json!({"name": "bobs"})),
    )
    .await;
    assert_eq!(status, StatusCode::CREATED);
    let run = RunId::new();
    let req = Request::post("/api/v1/runs/init")
        .header(header::AUTHORIZATION, &bob)
        .header(header::CONTENT_TYPE, "application/x-protobuf")
        .header(PROTOCOL_HEADER, PROTOCOL_VERSION.to_string())
        .body(Body::from(
            RunInit {
                run_id: run.as_bytes().to_vec(),
                project: "bobs".into(),
                name: "r".into(),
                ..Default::default()
            }
            .encode_to_vec(),
        ))
        .unwrap();
    assert_eq!(server.call(req).await.0, StatusCode::OK);

    let (status, list) = call(
        &server,
        ("cookie", &admin),
        "GET",
        "/api/v1/admin/users",
        None,
    )
    .await;
    assert_eq!(status, StatusCode::OK);
    let names: Vec<&str> = list
        .as_array()
        .unwrap()
        .iter()
        .map(|u| u["username"].as_str().unwrap())
        .collect();
    assert_eq!(names, ["carol", "bob", "admin"]);
    assert_eq!(list[1]["owns"], json!(["bobs"]));
    assert_eq!(list[1]["runs"], 1);
    assert_eq!(list[2]["is_admin"], true);

    // The administrator only, signed in.
    let key = format!("Bearer {}", server.api_key);
    assert_eq!(
        call(
            &server,
            ("authorization", &key),
            "GET",
            "/api/v1/admin/users",
            None
        )
        .await
        .0,
        StatusCode::FORBIDDEN
    );
    assert_eq!(
        call(
            &server,
            ("cookie", &carol),
            "GET",
            "/api/v1/admin/users",
            None
        )
        .await
        .0,
        StatusCode::FORBIDDEN
    );
    assert_eq!(
        call(
            &server,
            ("cookie", &carol),
            "DELETE",
            "/api/v1/admin/users/bob",
            None
        )
        .await
        .0,
        StatusCode::FORBIDDEN
    );
    // Not yourself; not someone unknown.
    assert_eq!(
        call(
            &server,
            ("cookie", &admin),
            "DELETE",
            "/api/v1/admin/users/admin",
            None
        )
        .await
        .0,
        StatusCode::BAD_REQUEST
    );
    assert_eq!(
        call(
            &server,
            ("cookie", &admin),
            "DELETE",
            "/api/v1/admin/users/nobody",
            None
        )
        .await
        .0,
        StatusCode::NOT_FOUND
    );

    // Bob's projects need someone: saying the administrator takes them.
    let (status, body) = call(
        &server,
        ("cookie", &admin),
        "DELETE",
        "/api/v1/admin/users/bob",
        None,
    )
    .await;
    assert_eq!(status, StatusCode::CONFLICT, "{body}");
    assert_eq!(body["code"], "owns_projects");
    // His key works (and is cached) until then...
    assert_eq!(
        call(
            &server,
            ("authorization", &bob),
            "GET",
            "/api/v1/projects",
            None
        )
        .await
        .0,
        StatusCode::OK
    );
    let (status, _) = call(
        &server,
        ("cookie", &admin),
        "DELETE",
        "/api/v1/admin/users/BOB",
        Some(json!({"take_projects": true})),
    )
    .await;
    assert_eq!(status, StatusCode::NO_CONTENT);
    // ...and not a moment after.
    assert_eq!(
        call(
            &server,
            ("authorization", &bob),
            "GET",
            "/api/v1/projects",
            None
        )
        .await
        .0,
        StatusCode::UNAUTHORIZED
    );

    let (_, list) = call(
        &server,
        ("cookie", &admin),
        "GET",
        "/api/v1/admin/users",
        None,
    )
    .await;
    assert_eq!(list.as_array().unwrap().len(), 2);
    assert_eq!(
        list[1]["owns"],
        json!(["bobs"]),
        "the administrator owns it now"
    );
    // His run stays, with no known creator.
    let created_by: Option<i64> = sqlx::query_scalar("SELECT created_by FROM runs WHERE id = $1")
        .bind(uuid::Uuid::from_bytes(*run.as_bytes()))
        .fetch_one(server.state.pg())
        .await
        .unwrap();
    assert_eq!(created_by, None);
    server.stop().await;
}
