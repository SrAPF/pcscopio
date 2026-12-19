"""The "pcscopio" command: opens the page, or answers in the console."""
import argparse
import os
import sys
import textwrap
import webbrowser

from . import __version__
from .screens import GROUPS, SCREENS, module as screen_module
from .console import bold, mark, paragraph, print_json
from .texts import LANGUAGES, t, texts

# Every screen of the menu has a command of its own, named like it.
COMMANDS = tuple(name for names in GROUPS.values() for name in names)


def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")  # old consoles can't print every character
    lang = _requested_language() or LANGUAGES[0]
    try:
        import psutil  # noqa: F401
    except ImportError:
        sys.exit(t(lang, "cli.missing_psutil") + f"\n\n    {sys.executable} -m pip install psutil\n")

    p = argparse.ArgumentParser("pcscopio", description=t(lang, "cli.description"), epilog=_commands(lang),
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", nargs="?", choices=COMMANDS, metavar="command", help=t(lang, "cli.command"))
    p.add_argument("what", nargs="*", help=t(lang, "cli.what"))
    p.add_argument("--all", action="store_true", help=t(lang, "cli.all"))
    p.add_argument("--json", action="store_true", help=t(lang, "cli.json"))
    p.add_argument("--lang", choices=LANGUAGES, help=t(lang, "cli.language"))
    p.add_argument("--no-browser", action="store_true", help=t(lang, "cli.no_browser"))
    p.add_argument("--version", action="version", version=f"PCscopio {__version__}")
    options = p.parse_intermixed_args()  # so that options can also go in the middle
    if options.what and options.command != "disk" and SCREENS.get(options.command) != "ask":
        p.error("unrecognized arguments: " + " ".join(options.what))
    try:
        if options.command:
            (globals().get("_" + options.command) or _simple(options.command))(options, lang)
        else:
            _page(options, lang)
    except KeyboardInterrupt:
        print()


def _requested_language():
    """Read before everything else, so that even the help comes out in that language."""
    early = argparse.ArgumentParser(add_help=False)
    early.add_argument("--lang")
    lang = early.parse_known_args()[0].lang
    return lang if lang in LANGUAGES else None


def _page(options, lang):
    from .server import Server
    server = Server(options.lang)
    if not options.no_browser:
        print(t(lang, "cli.opened"))
        print(t(lang, "cli.address"))
    print(f"\n    {server.address}\n")
    print(t(lang, "cli.close"), flush=True)
    if not options.no_browser:
        webbrowser.open(server.address)
    try:
        server.serve_forever()
    finally:
        server.server_close()


# ---------- console ----------

def _commands(lang):
    """The commands for the help, grouped as in the menu of the page."""
    width = max(len(t(lang, "ui.group." + g)) for g in GROUPS) + 2
    lines = [t(lang, "cli.commands")]
    for group, names in GROUPS.items():
        lines += textwrap.wrap(", ".join(names), 100, initial_indent="  " + t(lang, "ui.group." + group).ljust(width),
                               subsequent_indent=" " * (width + 2))
    return "\n".join(lines)


def _simple(name):
    """The screens in a module of their own: look(), tell() in words, and show() in the console."""
    def run(options, lang):
        module = screen_module(name)
        if name + ".cli.wait" in texts(lang):  # it takes a while: say so before
            print(t(lang, name + ".cli.wait"), file=sys.stderr, flush=True)
        told = module.tell(module.look(" ".join(options.what)) if SCREENS[name] == "ask" else module.look(), lang)
        if options.json:
            print_json(told)
        else:
            module.show(told, lang, options.all)
    return run


def _status(options, lang):
    from . import explain, monitor
    data = explain.status(monitor.Monitor().status(), lang)
    if options.json:
        return print_json(data)
    print(bold(data["headline"]) + "\n")
    for s in data["sentences"]:
        print(f"{mark(s['level'])}  {s['title']}")
        paragraph(s["detail"] + (" " + s["tip"] if "tip" in s else ""), 4)


def _programs(options, lang):
    from . import explain, monitor
    data = explain.programs(monitor.Monitor().programs(), lang)
    if options.json:
        return print_json(data)
    shown = data if options.all else data[:15]
    for p in shown:
        print(f"{p['memory_text']:>8}  {p['cpu_text']:>7}  {bold(p['name'])}  ({p['processes_text']})")
        for warning in p["warnings"]:
            paragraph("!! " + warning, 19)
        paragraph(p["what"], 19)
    if len(data) > len(shown):
        print("\n" + t(lang, "cli.and_more", n=len(data) - len(shown)))


def _network(options, lang):
    from . import explain, monitor
    data = explain.connections(monitor.Monitor().connections(), lang)
    if options.json:
        return print_json(data)
    print(bold(data["headline"]))
    for p in data["programs"]:
        print("\n" + bold(p["name"]))
        if p["explanation"]:
            paragraph(p["explanation"], 2)
        for d in p["destinations"]:
            where = f" ({d['where']})" if d["where"] else ""
            print(f"  {d['count']:>3}  {d['who']}{where}: {', '.join(d['purpose'])}")
    if data["notice"]:
        print("\n" + data["notice"])


def _internet(options, lang):
    from . import doctor, explain
    steps = (explain.internet_step(s, lang) for s in doctor.check())
    if options.json:
        return print_json(list(steps))
    for s in steps:
        if "verdict" in s:
            print("\n" + bold(s["title"]))
            paragraph(s["detail"], 0)
        else:
            level = "ok" if s["ok"] else "critical" if s["ok"] is False else "warning"
            print(f"{mark(level)}  {s['name']}: {s['text']}", flush=True)


def _disk(options, lang):
    from . import disk, explain, monitor
    names = [d["name"] for d in monitor.disks()]
    system = os.environ.get("SystemDrive", "C:") if monitor.WINDOWS else "/"
    name = options.what[0].rstrip("\\") or "/" if options.what else system if system in names else names[0]
    name = next((n for n in names if n.lower() == name.lower()), None)
    if not name:
        sys.exit(t(lang, "disk.not_found", disks=", ".join(names)))
    print(t(lang, "cli.looking", disk=name), file=sys.stderr, flush=True)
    scan = disk.Scan(disk.root_of(name)).start()
    try:
        while not scan.wait(0.5):
            pass
    except KeyboardInterrupt:
        scan.stop()
    data = explain.disk(scan, [], lang)
    if options.json:
        return print_json(data)
    if data["state"] == "stopped":
        print(t(lang, "ui.disk.stopped"))
    print("\n" + bold(t(lang, "cli.folders")))
    for c in data["children"][:12]:
        print(f"{c['size_text']:>8}  {c['name']}" + (f" ({c['label']})" if c["label"] not in ("", c["name"]) else ""))
    print("\n" + bold(data["cleanable"]["title"]))
    for c in data["cleanable"]["list"]:
        print(f"{c['size_text']:>8}  {c['name']}")
        paragraph(c["how"], 10)
    print("\n" + bold(t(lang, "ui.disk.biggest")))
    for f in data["biggest"]:
        print(f"{f['size_text']:>8}  {os.path.join(f['folder'], f['name'])}")
        if f["what"]:
            paragraph(f["what"], 10)
    if data["notice"]:
        print("\n" + data["notice"])


if __name__ == "__main__":
    main()
