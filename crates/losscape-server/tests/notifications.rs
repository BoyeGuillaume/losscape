//! Notifications of runs starting and ending, against real Postgres + ClickHouse.

use axum::body::Body;
use axum::http::{Request, StatusCode, header};
use losscape_core::ids::RunId;
use losscape_core::proto::v1::{RunExitState, RunFinish, RunInit};
use losscape_core::{PROTOCOL_HEADER, PROTOCOL_VERSION};
use losscape_server::notifications;
use prost::Message;
use serde_json::{Value, json};

mod common;
use common::{TestServer, error_of};

async fn proto(server: &TestServer, key: &str, path: &str, body: impl Message) -> StatusCode {
    let req = Request::post(path)
        .header(header::AUTHORIZATION, format!("Bearer {key}"))
        .header(header::CONTENT_TYPE, "application/x-protobuf")
        .header(PROTOCOL_HEADER, PROTOCOL_VERSION.to_string())
        .body(Body::from(body.encode_to_vec()))
        .unwrap();
    let (status, bytes) = server.call(req).await;
    assert!(status.is_success(), "{path}: {}", error_of(&bytes));
    status
}

async fn json_call(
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

async fn start(server: &TestServer, key: &str, client_time_ms: i64) -> RunId {
    let run = RunId::new();
    proto(
        server,
        key,
        "/api/v1/runs/init",
        RunInit {
            run_id: run.as_bytes().to_vec(),
            project: "lab".into(),
            name: "run".into(),
            client_time_ms,
            ..Default::default()
        },
    )
    .await;
    run
}

async fn finish(server: &TestServer, key: &str, run: RunId, state: RunExitState) {
    proto(
        server,
        key,
        "/api/v1/runs/finish",
        RunFinish {
            run_id: run.as_bytes().to_vec(),
            state: state as i32,
            ..Default::default()
        },
    )
    .await;
}

/// (kind, run id) of someone's notifications, oldest first.
async fn kinds(server: &TestServer, key: &str) -> Vec<(String, String)> {
    let (status, body) = json_call(
        server,
        key,
        "GET",
        "/api/v1/me/notifications?limit=100",
        None,
    )
    .await;
    assert_eq!(status, StatusCode::OK, "{body}");
    let mut out: Vec<_> = body["items"]
        .as_array()
        .unwrap()
        .iter()
        .map(|n| {
            (
                n["kind"].as_str().unwrap().to_owned(),
                n["run_id"].as_str().unwrap().replace('-', ""),
            )
        })
        .collect();
    out.reverse();
    out
}

fn id(run: RunId) -> String {
    uuid::Uuid::from_bytes(*run.as_bytes()).simple().to_string()
}

fn now_ms() -> i64 {
    std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .unwrap()
        .as_millis() as i64
}

#[tokio::test]
async fn runs_starting_and_ending_are_announced_to_who_wants_to_know() {
    let server = match TestServer::start().await {
        Some(server) => server,
        None => return,
    };
    let ada = server.api_key.clone();
    assert_eq!(server.create_project("lab").await, StatusCode::CREATED);
    let (bob_id, bob) = common::user(&server.state, "bob").await;
    let (_, mallory) = common::user(&server.state, "mallory").await;
    sqlx::query(
        "INSERT INTO project_members (project_id, user_id, role)
         SELECT id, $1, 'editor' FROM projects WHERE name = 'lab'",
    )
    .bind(bob_id)
    .execute(server.state.pg())
    .await
    .unwrap();

    // By default, about your own runs only.
    let a = start(&server, &ada, now_ms()).await;
    finish(&server, &ada, a, RunExitState::Finished).await;
    // A finish sent again (its answer was lost) isn't another end.
    finish(&server, &ada, a, RunExitState::Finished).await;
    assert_eq!(
        kinds(&server, &ada).await,
        [("started".into(), id(a)), ("finished".into(), id(a))]
    );
    assert!(kinds(&server, &bob).await.is_empty());

    // Bob wants to know about every run of the project.
    let (status, _) = json_call(
        &server,
        &bob,
        "PUT",
        "/api/v1/projects/lab/notifications",
        Some(json!({"level": "all"})),
    )
    .await;
    assert_eq!(status, StatusCode::NO_CONTENT);
    let (_, level) = json_call(
        &server,
        &bob,
        "GET",
        "/api/v1/projects/lab/notifications",
        None,
    )
    .await;
    assert_eq!(level["level"], "all");
    let b = start(&server, &ada, now_ms()).await;
    finish(&server, &ada, b, RunExitState::Failed).await;
    assert_eq!(
        kinds(&server, &bob).await,
        [("started".into(), id(b)), ("failed".into(), id(b))]
    );

    // Ada mutes a run; Bob wants nothing more from the project.
    let c = start(&server, &ada, now_ms()).await;
    let (status, _) = json_call(
        &server,
        &ada,
        "PUT",
        &format!("/api/v1/runs/{}/mute", id(c)),
        None,
    )
    .await;
    assert_eq!(status, StatusCode::NO_CONTENT);
    let (_, muted) = json_call(
        &server,
        &ada,
        "GET",
        &format!("/api/v1/runs/{}/mute", id(c)),
        None,
    )
    .await;
    assert_eq!(muted["muted"], true);
    json_call(
        &server,
        &bob,
        "PUT",
        "/api/v1/projects/lab/notifications",
        Some(json!({"level": "none"})),
    )
    .await;
    finish(&server, &ada, c, RunExitState::Killed).await;
    let ada_now = kinds(&server, &ada).await;
    assert_eq!(
        ada_now.last().unwrap(),
        &("started".to_owned(), id(c)),
        "the end of a muted run isn't"
    );
    // Bob still wanted everything when it started, nothing when it ended.
    assert_eq!(
        kinds(&server, &bob).await.last().unwrap(),
        &("started".to_owned(), id(c))
    );

    // A run gone silent: announced as crashed, once.
    let d = start(&server, &ada, now_ms()).await;
    let silence = |run: RunId| {
        sqlx::query("UPDATE runs SET heartbeat_at = now() - interval '3 minutes' WHERE id = $1")
            .bind(uuid::Uuid::from_bytes(*run.as_bytes()))
            .execute(server.state.pg())
    };
    silence(d).await.unwrap();
    assert_eq!(
        notifications::announce_crashes(&server.state)
            .await
            .unwrap(),
        1
    );
    assert_eq!(
        notifications::announce_crashes(&server.state)
            .await
            .unwrap(),
        0
    );
    assert_eq!(
        kinds(&server, &ada).await.last().unwrap(),
        &("crashed".to_owned(), id(d))
    );
    // Back (a heartbeat), then silent again: announced again.
    proto(
        &server,
        &ada,
        "/api/v1/runs/heartbeat",
        losscape_core::proto::v1::Heartbeat {
            run_id: d.as_bytes().to_vec(),
            ..Default::default()
        },
    )
    .await;
    silence(d).await.unwrap();
    assert_eq!(
        notifications::announce_crashes(&server.state)
            .await
            .unwrap(),
        1
    );

    // A run that ran long ago, synced only now, isn't announced as started.
    let before = kinds(&server, &ada).await.len();
    let old = start(&server, &ada, now_ms() - 86_400_000).await;
    assert_eq!(kinds(&server, &ada).await.len(), before);
    finish(&server, &ada, old, RunExitState::Finished).await;
    assert_eq!(kinds(&server, &ada).await.len(), before + 1);

    // Read: one, then all.
    let (_, list) = json_call(&server, &ada, "GET", "/api/v1/me/notifications", None).await;
    let unread = list["unread"].as_i64().unwrap();
    assert!(unread > 0);
    let first = list["items"][0]["id"].as_i64().unwrap();
    json_call(
        &server,
        &ada,
        "POST",
        "/api/v1/me/notifications/read",
        Some(json!({"ids": [first]})),
    )
    .await;
    let (_, list) = json_call(&server, &ada, "GET", "/api/v1/me/notifications", None).await;
    assert_eq!(list["unread"].as_i64().unwrap(), unread - 1);
    assert_eq!(list["items"][0]["read"], true);
    // Only newer than an id: what polling asks for.
    let (_, newer) = json_call(
        &server,
        &ada,
        "GET",
        &format!("/api/v1/me/notifications?after={first}"),
        None,
    )
    .await;
    assert_eq!(newer["items"], json!([]));
    json_call(
        &server,
        &ada,
        "POST",
        "/api/v1/me/notifications/read",
        Some(json!({"all": true})),
    )
    .await;
    let (_, list) = json_call(&server, &ada, "GET", "/api/v1/me/notifications", None).await;
    assert_eq!(list["unread"], 0);

    // Someone else: nothing to see, and no settings to change in a project they aren't in.
    assert!(kinds(&server, &mallory).await.is_empty());
    let (status, _) = json_call(
        &server,
        &mallory,
        "PUT",
        "/api/v1/projects/lab/notifications",
        Some(json!({"level": "all"})),
    )
    .await;
    assert_eq!(status, StatusCode::NOT_FOUND);
    let (status, _) = json_call(
        &server,
        &mallory,
        "PUT",
        &format!("/api/v1/runs/{}/mute", id(a)),
        None,
    )
    .await;
    assert_eq!(status, StatusCode::NOT_FOUND);
    let (status, _) = json_call(
        &server,
        &bob,
        "PUT",
        "/api/v1/projects/lab/notifications",
        Some(json!({"level": "loud"})),
    )
    .await;
    assert_eq!(status, StatusCode::BAD_REQUEST);

    // Removed from the project: its notifications are no longer shown.
    sqlx::query("UPDATE notification_settings SET level = 'all' WHERE user_id = $1")
        .bind(bob_id)
        .execute(server.state.pg())
        .await
        .unwrap();
    sqlx::query("DELETE FROM project_members WHERE user_id = $1")
        .bind(bob_id)
        .execute(server.state.pg())
        .await
        .unwrap();
    assert!(kinds(&server, &bob).await.is_empty());
    server.stop().await;
}

/// An SMTP server that accepts anything, keeping each message's text.
async fn fake_smtp() -> (u16, std::sync::Arc<std::sync::Mutex<Vec<String>>>) {
    use tokio::io::{AsyncBufReadExt, AsyncWriteExt, BufReader};
    let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
    let port = listener.local_addr().unwrap().port();
    let mail = std::sync::Arc::new(std::sync::Mutex::new(Vec::new()));
    let kept = mail.clone();
    tokio::spawn(async move {
        loop {
            let (stream, _) = listener.accept().await.unwrap();
            let kept = kept.clone();
            tokio::spawn(async move {
                let (read, mut write) = stream.into_split();
                let mut lines = BufReader::new(read).lines();
                write.write_all(b"220 fake ESMTP\r\n").await.unwrap();
                let mut data: Option<String> = None;
                while let Ok(Some(line)) = lines.next_line().await {
                    if let Some(text) = &mut data {
                        if line == "." {
                            kept.lock().unwrap().push(std::mem::take(text));
                            data = None;
                            write.write_all(b"250 queued\r\n").await.unwrap();
                        } else {
                            text.push_str(&line);
                            text.push('\n');
                        }
                        continue;
                    }
                    let verb = line.split(' ').next().unwrap_or_default().to_uppercase();
                    let answer: &[u8] = match verb.as_str() {
                        "EHLO" | "HELO" => b"250 fake\r\n",
                        "DATA" => {
                            data = Some(String::new());
                            b"354 go on\r\n"
                        }
                        "QUIT" => {
                            write.write_all(b"221 bye\r\n").await.ok();
                            return;
                        }
                        _ => b"250 ok\r\n",
                    };
                    write.write_all(answer).await.unwrap();
                }
            });
        }
    });
    (port, mail)
}

type Posted = std::sync::Arc<std::sync::Mutex<Vec<(String, Value)>>>;

/// A webhook receiver, keeping each post's signature and body.
async fn fake_webhook() -> (u16, Posted) {
    use axum::routing::post;
    let posted: Posted = Default::default();
    let kept = posted.clone();
    let app = axum::Router::new().route(
        "/hook",
        post(move |headers: axum::http::HeaderMap, body: String| {
            let kept = kept.clone();
            async move {
                let signature = headers
                    .get("x-losscape-signature")
                    .and_then(|v| v.to_str().ok())
                    .unwrap_or_default()
                    .to_owned();
                kept.lock().unwrap().push((
                    format!("{signature}\n{body}"),
                    serde_json::from_str(&body).unwrap(),
                ));
                StatusCode::OK
            }
        }),
    );
    let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
    let port = listener.local_addr().unwrap().port();
    tokio::spawn(async move { axum::serve(listener, app).await.unwrap() });
    (port, posted)
}

async fn session_cookie(server: &TestServer) -> String {
    let user: i64 = sqlx::query_scalar("SELECT id FROM users WHERE username = 'admin'")
        .fetch_one(server.state.pg())
        .await
        .unwrap();
    let cookie = losscape_server::auth::start_session(&server.state, user, &Default::default())
        .await
        .unwrap();
    format!("{}={}", cookie.name(), cookie.value())
}

async fn as_user(
    server: &TestServer,
    cookie: &str,
    method: &str,
    path: &str,
    body: Option<Value>,
) -> (StatusCode, Value) {
    let mut req = Request::builder()
        .method(method)
        .uri(path)
        .header(header::COOKIE, cookie);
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
async fn notifications_go_by_email_and_webhook() {
    let (smtp_port, mail) = fake_smtp().await;
    let (hook_port, posted) = fake_webhook().await;
    let notify = losscape_server::config::NotifyConfig {
        smtp_url: Some(format!("smtp://127.0.0.1:{smtp_port}")),
        email_from: Some("losscape <noreply@example.com>".into()),
        webhooks: true,
        // Only for this test: a receiver on this machine.
        webhook_allow: vec!["127.0.0.0/8".parse().unwrap()],
    };
    let auth = losscape_server::config::AuthConfig {
        public_url: Some("https://losscape.example.com".into()),
        ..Default::default()
    };
    let Some(server) = TestServer::start_notifying(auth, notify).await else {
        return;
    };
    let ada = server.api_key.clone();
    let cookie = session_cookie(&server).await;
    assert_eq!(server.create_project("lab").await, StatusCode::CREATED);
    let channels = "/api/v1/me/notification-channels";

    let (_, got) = as_user(&server, &cookie, "GET", channels, None).await;
    assert_eq!(got["email"]["available"], true);
    assert_eq!(got["webhook"]["available"], true);
    assert_eq!(got["webhook"]["on"], false);

    // Not with an API key: like the account's other settings.
    let (status, _) = json_call(
        &server,
        &ada,
        "PUT",
        channels,
        Some(json!({"webhook_on": true})),
    )
    .await;
    assert_eq!(status, StatusCode::FORBIDDEN);
    // Never the server's own network, unless allowed.
    for bad in [
        "http://169.254.169.254/latest/meta-data",
        "http://10.0.0.1/",
        "file:///etc/passwd",
    ] {
        let (status, body) = as_user(
            &server,
            &cookie,
            "PUT",
            channels,
            Some(json!({"webhook_url": bad})),
        )
        .await;
        assert_eq!(status, StatusCode::BAD_REQUEST, "{bad}: {body}");
    }
    let hook = format!("http://127.0.0.1:{hook_port}/hook");
    let (status, got) = as_user(
        &server,
        &cookie,
        "PUT",
        channels,
        Some(json!({"webhook_url": hook, "webhook_on": true})),
    )
    .await;
    assert_eq!(status, StatusCode::OK, "{got}");
    assert_eq!(got["webhook"]["on"], true);
    let secret = got["webhook"]["secret"].as_str().unwrap().to_owned();

    // Email: only once the address is confirmed, with the code sent to it.
    let (status, _) = as_user(
        &server,
        &cookie,
        "PUT",
        channels,
        Some(json!({"email_on": true})),
    )
    .await;
    assert_eq!(status, StatusCode::BAD_REQUEST);
    let (status, got) = as_user(
        &server,
        &cookie,
        "POST",
        &format!("{channels}/email"),
        Some(json!({"address": "ada@example.com"})),
    )
    .await;
    assert_eq!(status, StatusCode::OK, "{got}");
    assert_eq!(got["email"]["pending"], "ada@example.com");
    let sent = mail.lock().unwrap().pop().expect("a code was mailed");
    assert!(sent.contains("To: ada@example.com"), "{sent}");
    let code: String = sent
        .split("at this address: ")
        .nth(1)
        .unwrap()
        .chars()
        .take(6)
        .collect();
    let (status, _) = as_user(
        &server,
        &cookie,
        "POST",
        &format!("{channels}/email"),
        Some(json!({"address": "ada@example.com"})),
    )
    .await;
    assert_eq!(status, StatusCode::TOO_MANY_REQUESTS, "one code a minute");
    let wrong = if code == "000000" { "111111" } else { "000000" };
    let (status, _) = as_user(
        &server,
        &cookie,
        "POST",
        &format!("{channels}/email/confirm"),
        Some(json!({"code": wrong})),
    )
    .await;
    assert_eq!(status, StatusCode::BAD_REQUEST);
    let (status, got) = as_user(
        &server,
        &cookie,
        "POST",
        &format!("{channels}/email/confirm"),
        Some(json!({"code": code})),
    )
    .await;
    assert_eq!(status, StatusCode::OK, "{got}");
    assert_eq!(got["email"]["address"], "ada@example.com");
    assert_eq!(got["email"]["on"], true);

    // A run: its start and end reach both, in the background.
    let run = start(&server, &ada, now_ms()).await;
    finish(&server, &ada, run, RunExitState::Failed).await;
    assert_eq!(
        losscape_server::delivery::deliver_due(&server.state)
            .await
            .unwrap(),
        4
    );
    // Quoted-printable: long lines are wrapped with a trailing `=`.
    let mails: Vec<String> = std::mem::take(&mut *mail.lock().unwrap())
        .into_iter()
        .map(|m| m.replace("=\n", ""))
        .collect();
    assert_eq!(mails.len(), 2);
    assert!(
        mails[1].contains("Subject: [losscape] run failed"),
        "{}",
        mails[1]
    );
    assert!(
        mails[1].contains(&format!("https://losscape.example.com/p/lab/r/{}", id(run))),
        "{}",
        mails[1]
    );
    let posts = std::mem::take(&mut *posted.lock().unwrap());
    assert_eq!(posts.len(), 2);
    let (signed, failed) = &posts[1];
    assert_eq!(failed["event"], "run.failed");
    assert_eq!(failed["run"]["id"], id(run));
    // Signed with the secret: the receiver can tell it came from the server.
    let (signature, body) = signed.split_once('\n').unwrap();
    assert_eq!(
        signature,
        losscape_server::delivery::signature(&secret, body.as_bytes())
    );
    assert_eq!(
        losscape_server::delivery::deliver_due(&server.state)
            .await
            .unwrap(),
        0,
        "sent once"
    );

    // A test, on demand; a Slack format.
    as_user(
        &server,
        &cookie,
        "PUT",
        channels,
        Some(json!({"webhook_format": "slack"})),
    )
    .await;
    let (status, _) = as_user(
        &server,
        &cookie,
        "POST",
        &format!("{channels}/test"),
        Some(json!({"channel": "webhook"})),
    )
    .await;
    assert_eq!(status, StatusCode::NO_CONTENT);
    assert!(
        posted.lock().unwrap().pop().unwrap().1["text"]
            .as_str()
            .unwrap()
            .contains("test-notification")
    );

    // Email off: only the webhook. A receiver that's down: tried again later.
    as_user(
        &server,
        &cookie,
        "PUT",
        channels,
        Some(json!({"email_on": false, "webhook_url": "http://127.0.0.1:9/hook"})),
    )
    .await;
    let other = start(&server, &ada, now_ms()).await;
    assert_eq!(
        losscape_server::delivery::deliver_due(&server.state)
            .await
            .unwrap(),
        0
    );
    let (attempts, error): (i32, Option<String>) = sqlx::query_as(
        "SELECT attempts, last_error FROM notification_deliveries WHERE channel = 'webhook'",
    )
    .fetch_one(server.state.pg())
    .await
    .unwrap();
    assert_eq!(attempts, 1);
    assert!(error.is_some());
    assert!(mail.lock().unwrap().is_empty());
    let _ = other;
    server.stop().await;
}

#[tokio::test]
async fn without_the_settings_email_and_webhooks_are_unavailable() {
    let Some(server) = TestServer::start().await else {
        return;
    };
    let cookie = session_cookie(&server).await;
    let channels = "/api/v1/me/notification-channels";
    let (_, got) = as_user(&server, &cookie, "GET", channels, None).await;
    assert_eq!(got["email"]["available"], false);
    assert_eq!(got["webhook"]["available"], false);
    let (status, _) = as_user(
        &server,
        &cookie,
        "POST",
        &format!("{channels}/email"),
        Some(json!({"address": "a@example.com"})),
    )
    .await;
    assert_eq!(status, StatusCode::BAD_REQUEST);
    let (status, _) = as_user(
        &server,
        &cookie,
        "PUT",
        channels,
        Some(json!({"webhook_url": "https://example.com/h", "webhook_on": true})),
    )
    .await;
    assert_eq!(status, StatusCode::BAD_REQUEST);
    server.stop().await;
}
