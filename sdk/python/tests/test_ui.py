"""The web interface, in a browser, against a running server: start one (make dev-db &&
make dev-server, with the web app built), then

    export LOSSCAPE_TEST_SERVER=http://localhost:8080
    export LOSSCAPE_API_KEY=df_...             # an API key of that account
    export LOSSCAPE_TEST_PASSWORD=...          # LOSSCAPE_TEST_USERNAME too, if not admin
    make ui-test

Makes a project of its own (pytest-ui-<random>), logs a small learning-rate sweep to it with
the SDK, checks the pages through Playwright (Chromium), and deletes the project.
"""

import datetime
import math
import os
import secrets
import urllib.error
import urllib.request

import pytest

import lsc

SERVER = os.environ.get("LOSSCAPE_TEST_SERVER")
PASSWORD = os.environ.get("LOSSCAPE_TEST_PASSWORD")
pytestmark = pytest.mark.skipif(
    not (SERVER and PASSWORD), reason="set LOSSCAPE_TEST_SERVER and LOSSCAPE_TEST_PASSWORD to run"
)
playwright = pytest.importorskip("playwright.sync_api")
expect = playwright.expect

PROJECT = f"pytest-ui-{secrets.token_hex(3)}"
#: The sweep: a learning rate, two seeds each; the loss is lowest in the middle.
RATES = [1e-4, 3e-4, 1e-3, 3e-3]
FINAL = {1e-4: 3.2, 3e-4: 3.05, 1e-3: 3.0, 3e-3: 3.3}


def api(method: str, path: str, body: bytes | None = None) -> None:
    req = urllib.request.Request(
        f"{SERVER}/api/v1/{path}",
        data=body,
        method=method,
        headers={
            "Authorization": f"Bearer {os.environ['LOSSCAPE_API_KEY']}",
            "Content-Type": "application/json",
        },
    )
    urllib.request.urlopen(req, timeout=10)


@pytest.fixture(scope="module")
def runs(tmp_path_factory):
    """The sweep's runs, by name: {name: id without dashes}."""
    api("POST", "projects", f'{{"name": "{PROJECT}"}}'.encode())
    made = {}
    for lr in RATES:
        for seed in (0, 1):
            run = lsc.init(
                project=PROJECT,
                name=f"lr{lr:g}-s{seed}",
                config={"optim": {"lr": lr}, "seed": seed},
                tags=["sweep"],
                mode="online",
                server=SERVER,
                dir=tmp_path_factory.mktemp("runs"),
                system_metrics=False,
            )
            for step in range(50):
                run.log({"train/loss": FINAL[lr] + 2 * math.exp(-step / 10)}, step=step)
            run.log({"val/loss": FINAL[lr] + 0.01 * seed}, step=50)
            assert run.finish() == "uploaded"
            made[f"lr{lr:g}-s{seed}"] = run.id.replace("-", "")
    return made


@pytest.fixture(scope="module")
def browser():
    with playwright.sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


@pytest.fixture(scope="module")
def page(browser, runs):
    """Signed in; deletes the project when done (a session's right, not a key's)."""
    context = browser.new_context(viewport={"width": 1440, "height": 900})
    page = context.new_page()
    page.goto(SERVER)
    page.fill("input#username", os.environ.get("LOSSCAPE_TEST_USERNAME", "admin"))
    page.fill("input[type=password]", PASSWORD)
    page.keyboard.press("Enter")
    page.get_by_role("link", name=PROJECT).first.wait_for()
    yield page
    page.request.delete(f"{SERVER}/api/v1/projects/{PROJECT}", headers={"Origin": SERVER})
    context.close()


@pytest.fixture(autouse=True, scope="module")
def _collect_errors(page):
    page._errors = []
    page.on("pageerror", lambda e: page._errors.append(str(e)))


def go(page, path: str) -> None:
    page.goto(f"{SERVER}/p/{PROJECT}{path}")
    page.wait_for_load_state("networkidle")


def test_a_project_opens_on_its_overview_with_its_navigation(page, runs):
    page.goto(SERVER)
    page.get_by_role("link", name=PROJECT).first.click()
    page.wait_for_url(f"**/p/{PROJECT}/overview")
    sidebar = page.locator("[data-sidebar=sidebar]")
    for part in ("Overview", "Runs", "Compare", "Metrics", "Tags", "Settings"):
        expect(sidebar.get_by_role("link", name=part, exact=True)).to_be_visible()
    # Its latest runs, and its parts with what's in them.
    expect(sidebar.get_by_role("link", name="lr0.003-s1")).to_be_visible()
    parts = page.get_by_role("navigation", name="Parts of the project")
    expect(parts.get_by_role("link").first).to_contain_text("8")


def test_a_calendar_day_filters_the_board_and_again_shows_all(page, runs):
    go(page, "/overview")
    today = datetime.date.today().isoformat()
    filter_box = page.locator("[aria-describedby=filter-help]").first
    page.get_by_role("button", name="show only those").last.click()
    expect(filter_box).to_have_value(f"created:{today}")
    page.get_by_role("button", name="stop filtering").first.click()
    expect(filter_box).to_have_value("")


def test_effects_find_the_learning_rate_and_where_it_is_best(page, runs):
    ids = ",".join(runs.values())
    go(page, f"/compare?runs={ids}&view=effects&metric=val%2Floss")
    row = page.get_by_role("list", name="Settings by how closely val/loss follows them")
    first = row.get_by_role("listitem").first
    # No direction set for val/loss here: where it's lowest, not "best".
    for part in ("optim.lr", "lowest at 0.001, highest at 0.003", "strong"):
        expect(first).to_contain_text(part)
    # The parallel coordinates: a range dragged on the metric's axis keeps the runs in it.
    chart = page.get_by_role("img", name="settings and")
    chart.scroll_into_view_if_needed()
    box = chart.bounding_box()
    x, top = box["x"] + box["width"] - 56, box["y"] + 40
    page.mouse.move(x, top + 150)
    page.mouse.down()
    page.mouse.move(x, top + 240, steps=5)
    page.mouse.up()
    expect(page.locator("figcaption").last).to_contain_text("of 8 runs in the ranges dragged")


def test_a_saved_view_is_listed_applied_and_deleted(page, runs):
    go(page, "/runs?q=tag%3Asweep")
    name = f"sweep {secrets.token_hex(2)}"
    page.get_by_role("button", name="Views").click()
    page.get_by_role("menuitem", name="Save as view").click()
    page.get_by_role("textbox", name="Name of the view").fill(name)
    page.get_by_role("button", name="Save", exact=True).click()
    page.get_by_role("button", name=name).wait_for()  # the menu's button says it's the one shown

    go(page, "/runs")
    page.get_by_role("button", name="Views").click()
    page.get_by_role("menuitem", name=name).click()
    page.wait_for_url("**/runs?q=tag%3Asweep")
    expect(page.locator("[aria-describedby=filter-help]").first).to_have_value("tag:sweep")

    page.get_by_role("button", name=name).click()
    page.get_by_role("menuitem", name="Delete a view").hover()
    page.get_by_role("menuitem", name=name).last.click()
    expect(page.get_by_role("button", name="Views")).to_be_visible()


def test_an_overview_view_is_a_board_of_its_own(page, runs):
    go(page, "/overview")
    filter_box = page.locator("[aria-describedby=filter-help]").first

    def set_board(text):
        """Types the shared board's filter, and waits for it to be saved."""
        with page.expect_response(lambda r: r.url.endswith("/board") and r.request.method == "PUT"):
            filter_box.fill(text)

    set_board("optim.lr < 1e-3")
    name = f"low lr {secrets.token_hex(2)}"
    page.get_by_role("button", name="Views").click()
    page.get_by_role("menuitem", name="Save as view").click()
    page.get_by_role("textbox", name="Name of the view").fill(name)
    page.get_by_role("button", name="Save", exact=True).click()
    expect(page.get_by_role("dialog")).to_have_count(0)  # the page is inert until it's gone
    set_board("")  # the shared board: every run again

    # Opened, the view is its own board: the shared one is left as it is.
    page.get_by_role("button", name="Views").click()
    page.get_by_role("menuitem", name=name).click()
    page.wait_for_url("**/overview?*sort=*")
    expect(page.get_by_role("status")).to_contain_text(f"Viewing {name}")
    expect(filter_box).to_have_value("optim.lr < 1e-3")
    page.get_by_role("button", name="Back to the board").click()
    page.wait_for_url(f"**/p/{PROJECT}/overview")
    expect(filter_box).to_have_value("")

    # Made the board, for everyone.
    page.get_by_role("button", name="Views").click()
    page.get_by_role("menuitem", name=name).click()
    page.get_by_role("button", name="Make it the board").click()
    page.wait_for_url(f"**/p/{PROJECT}/overview")
    expect(filter_box).to_have_value("optim.lr < 1e-3")


def test_a_run_shows_its_facts_beside_its_tabs(page, runs):
    go(page, f"/r/{runs['lr0.001-s0']}")
    about = page.get_by_role("complementary", name="About this run")
    expect(about).to_contain_text("Steps")
    expect(about).to_contain_text("sweep")
    # The tab once called Overview opens as Environment.
    go(page, f"/r/{runs['lr0.001-s0']}?tab=overview")
    expect(page.get_by_role("tab", name="Environment")).to_have_attribute("aria-selected", "true")


def test_the_docs_are_in_the_account_menu(page, runs):
    go(page, "/overview")
    page.locator("[data-sidebar=footer]").get_by_role("button").last.click()
    page.get_by_role("menuitem", name="Documentation").click()
    page.wait_for_url("**/docs**")
    expect(page.get_by_role("heading", level=1).first).to_be_visible()


def test_no_page_had_an_error(page):
    """Checked last: the listener has seen every page above."""
    assert page._errors == []
