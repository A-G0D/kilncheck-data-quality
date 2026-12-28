"""Optional end-to-end test using installed Chromium and Playwright."""

from http.server import HTTPServer
import json
from pathlib import Path
import shutil
import threading

from playwright.sync_api import sync_playwright, expect

from kilncheck.web import Editor


def verify(page):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    get = page.locator
    page.on("dialog", lambda dialog: dialog.accept())

    def download(button):
        with page.expect_download() as pending:
            get(button).click()
        return pending.value.path().read_bytes()

    expect(get("article")).to_have_count(6)
    assert json.loads(download("#save")) == json.loads(Path("evidence/before.json").read_text())
    get("#filter").select_option("duplicate")
    expect(get("article")).to_have_count(1)
    expect(get("article")).to_contain_text("row 2")
    get("#data").fill(Path("examples/reviewed.csv").read_text())
    expect(get("#save")).to_be_disabled()
    get("#run").click()
    expect(get("#status")).to_contain_text("Passed")
    assert json.loads(download("#save")) == json.loads(Path("evidence/after.json").read_text())
    assert download("#saveData") == Path("examples/reviewed.csv").read_bytes()
    get("#contract").fill("{")
    get("#run").click()
    expect(get("#status")).to_contain_text("Expecting")
    expect(get("#save")).to_be_disabled()
    raw = b'{"count":1,"name":"<b>untrusted</b>"}\r\n{"count":2,"name":"test"}\r\n'
    get("#file").set_input_files(dict(name="new.jsonl", mimeType="text/plain", buffer=raw))
    expect(get("#format")).to_have_value("jsonl")
    get("#infer").click()
    expect(get("#status")).to_contain_text("Draft ready")
    draft = json.loads(download("#saveRules"))
    assert draft["fields"]["count"]["type"] == "integer"
    draft["fields"]["name"]["enum"] = ["test"]
    get("#contract").fill(json.dumps(draft))
    get("#run").click()
    expect(get("article")).to_have_count(1)
    expect(get("article code")).to_have_text('"<b>untrusted</b>"')
    assert download("#saveData") == raw
    get("#file").set_input_files("examples/winequality-red.csv")
    expect(get("#format")).to_have_value("csv")
    get("#rules").set_input_files("examples/wine.json")
    expect(get("#contract")).to_have_value(Path("examples/wine.json").read_text())
    get("#delimiter").select_option(";")
    get("#run").click()
    expect(get("#note")).to_contain_text("240")
    expect(get("article")).to_have_count(100)
    get("#file").set_input_files(dict(name="bad.csv", mimeType="text/csv", buffer=b"\xff"))
    expect(get("#status")).to_contain_text("Import failed")
    expect(get("#save")).to_be_disabled()
    page.set_viewport_size({"width": 375, "height": 780})
    get("#demo").click()
    expect(get("article")).to_have_count(6)
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    assert not errors, errors


if __name__ == "__main__":
    with HTTPServer(("127.0.0.1", 0), Editor) as server, sync_playwright() as api:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            browser = api.chromium.launch(executable_path=shutil.which("chromium"))
            page = browser.new_page(viewport={"width": 1360, "height": 1000})
            page.goto(f"http://127.0.0.1:{server.server_port}/")
            verify(page)
            print("PASS Chromium", browser.version, "desktop workflow and mobile width")
            browser.close()
        finally:
            server.shutdown()
