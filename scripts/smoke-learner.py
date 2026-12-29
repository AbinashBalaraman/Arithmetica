"""Optional UI check. Build with npm run build, install Python playwright with Chromium,
then run: python scripts/smoke-learner.py (or pass a local preview URL).
Set CHROMIUM_EXECUTABLE to use an existing Chromium binary.
"""
import math
import os
import re
import sys
from contextlib import contextmanager
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from playwright.sync_api import expect, sync_playwright

@contextmanager
def preview():
    if len(sys.argv) > 1:
        yield sys.argv[1]
        return
    dist = Path(__file__).resolve().parents[1] / "dist"
    if not (dist / "index.html").exists():
        raise SystemExit("Run npm run build first.")
    handler = partial(SimpleHTTPRequestHandler, directory=str(dist))
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join()


with preview() as url, sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_EXECUTABLE") or None)
    for width in (390, 1280):
        page = browser.new_page(viewport={"width": width, "height": 844})
        page.set_default_timeout(15000)
        errors = []
        page.on("pageerror", lambda err: errors.append(str(err)))
        page.route("**/*", lambda route: route.continue_() if route.request.url.startswith(url.rstrip("/") + "/") else route.abort())
        page.goto(url, wait_until="domcontentloaded")
        if width < 1024:
            page.get_by_label("Learning view").select_option("quiz")
        else:
            page.locator("#view-mode-quiz-btn").click()
        expect(page.get_by_role("heading", name="Untimed practice")).to_be_visible()
        page.clock.install()
        page.get_by_role("button", name="Start 60-second challenge").click()
        expect(page.get_by_role("timer")).to_be_visible()
        target = int(page.get_by_text("Select all multiplication pairs below", exact=False).locator("strong").inner_text())
        options = page.get_by_role("button", name=re.compile(r"^\d+ × \d+$"))
        seen = set()
        for option in options.all():
            a, b = map(int, option.inner_text().strip().split(" × "))
            if a * b == target:
                seen.add((a, b))
                option.click()
        assert seen == {(a, target // a) for a in range(1, math.isqrt(target) + 1) if target % a == 0}
        page.get_by_role("button", name=re.compile("Check Answer")).click()
        expect(page.get_by_text("Correct Factor Pairs!")).to_be_visible()
        page.get_by_role("button", name="Next Question").click()
        second_target = int(page.get_by_text("Select all multiplication pairs below", exact=False).locator("strong").inner_text())
        # A single correct pair does not satisfy the "all pairs" challenge.
        page.get_by_role("button", name=f"1 × {second_target}", exact=True).click()
        page.get_by_role("button", name=re.compile("Check Answer")).click()
        expect(page.get_by_text("Not quite right!")).to_be_visible()
        page.clock.fast_forward(61000)
        expect(page.get_by_role("heading", name="Round complete")).to_be_visible()
        expect(page.get_by_text("You got 1 of 2 answers right. Final score: 10.")).to_be_visible()
        expect(page.get_by_role("button", name=re.compile("Check Answer"))).to_have_count(0)
        page.get_by_role("button", name="Play again").click()
        expect(page.get_by_role("timer")).to_be_visible()
        page.get_by_role("button", name="Return to untimed practice").click()
        expect(page.get_by_role("timer")).to_have_count(0)
        if width < 1024:
            page.get_by_label("Learning view").select_option("grid")
        else:
            page.locator("#view-mode-grid-btn").click()
        page.get_by_role("button", name="Custom", exact=True).click()
        page.locator('input[max="100000"]').nth(1).fill("5")
        page.locator('input[max="100000"]').nth(0).fill("3")
        page.get_by_role("button", name="Powers of...", exact=True).click()
        expect(page.get_by_text("Showing powers of base 2 (2² to 2⁴)")).to_be_visible()
        assert not errors, errors
        page.close()
        print(f"PASS: {width}px quiz, complete factor pairs, expiry, replay, untimed reset and custom power caption")
    browser.close()
