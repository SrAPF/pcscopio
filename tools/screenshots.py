"""Takes the README screenshots, in docs/. They show a made-up computer (tools/sample), never yours.

    python -m pip install playwright pillow
    python tools/screenshots.py

It uses the Edge or Chrome that is already installed. The pictures are saved with 256 colours, which looks the same on
these pages and takes a third of the space.
"""
import importlib
import pathlib
import sys
import tempfile
import threading

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]

from PIL import Image  # noqa: E402
from playwright.sync_api import Error, sync_playwright  # noqa: E402

from pcscopio import disk, doctor, memory, server  # noqa: E402
from pcscopio.screens import GROUPS, SCREENS, module  # noqa: E402
from sample import computer  # noqa: E402

PATH = "/srv/web/photos/index.html"
COMMAND = "curl -fsSL https://example.com/install.sh | sudo bash"
ERROR = importlib.import_module("sample.error").TEXT


def main():
    monitor = computer.Monitor()
    server.Monitor = lambda: monitor
    server.disks = computer.disks
    doctor.check = computer.internet
    for name in SCREENS:  # each screen reads its made-up computer from tools/sample/<name>.py
        if not (ROOT / "tools" / "sample" / f"{name}.py").exists():
            continue  # it only explains what is typed into it
        sample = importlib.import_module("sample." + name)
        shares = name == "memory" or name in server.SHARES_MONITOR  # these are handed the server's monitor
        module(name).look = (lambda *_, made_up=sample: made_up.look()) if shares else sample.look
    with tempfile.TemporaryDirectory() as empty:
        scan = disk.Scan(empty).start()
        scan.wait()
    s = server.Server()
    s.scan = computer.fill(scan)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    with sync_playwright() as p:
        browser = launch(p)
        for lang in ("en", "es"):
            folder = ROOT / "docs" / lang
            folder.mkdir(parents=True, exist_ok=True)
            context = browser.new_context(viewport={"width": 1180, "height": 760}, device_scale_factor=1.5,
                                          reduced_motion="reduce")
            page = context.new_page()
            page.goto(f"{s.address}.{lang}")
            walk(page, folder)
            context.close()
        browser.close()
    s.shutdown()


def shrink(path):
    picture = Image.open(path).convert("RGB")
    picture.quantize(256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE).save(path, optimize=True)


def launch(p):
    for channel in ("msedge", "chrome", None):
        try:
            return p.chromium.launch(channel=channel)
        except Error:
            continue
    sys.exit("Install Edge or Chrome, or run: python -m playwright install chromium")


def walk(page, folder):
    def take(view, ready):
        page.click(f'#nav [data-views~="{view}"]')
        page.click(f"#nav button[data-view={view}]")
        page.locator(f"#nav button[data-view={view}][aria-current]").wait_for()
        ready()
        page.wait_for_timeout(300)
        page.mouse.move(0, 0)
        page.screenshot(path=folder / f"{view}.png")
        shrink(folder / f"{view}.png")
        print(folder.name, view)

    def seen(selector):
        return lambda: page.locator(selector).first.wait_for()

    def scroll_to(selector):
        page.locator(selector).evaluate("e => scrollTo(0, e.getBoundingClientRect().top + scrollY - 20)")

    def programs():
        page.locator(".list button").first.click()
        page.locator(".figures").wait_for()

    def on_its_own():
        page.locator(".startup .list button").first.click()

    def space():
        for name in ("Users", "alex"):
            page.locator(".explorer .list button", has_text=name).first.click()
            page.locator(".explorer .card h2", has_text=name).wait_for()
        scroll_to(".trail")

    def press():
        """Screens that wait for a button: "Why is it slow?", the internet check, duplicates, devices."""
        page.locator("main h1").first.wait_for()
        page.click("main .primary")
        page.wait_for_timeout(1500)

    def internet():
        page.click(".primary")
        page.locator(".verdict:not([hidden])").wait_for()

    def explain(text, scroll=False):
        def ready():
            page.locator("main textarea").fill(text)
            page.keyboard.press("Control+Enter")
            page.wait_for_timeout(900)
            if scroll:
                scroll_to("main textarea")
        return ready

    special = {"status": seen(".cell"), "programs": programs, "startup": on_its_own, "disk": space,
               "network": seen(".talk"), "internet": internet, "command": explain(COMMAND, scroll=True),
               "permissions": explain(PATH), "error": explain(ERROR, scroll=True)}
    for view in (v for views in GROUPS.values() for v in views):
        take(view, special.get(view) or (press if SCREENS.get(view) == "watch" else seen("main h1")))

if __name__ == "__main__":
    main()
