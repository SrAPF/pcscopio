"""Made-up data for the screenshots: a web page in a folder that other people share."""
from pcscopio.permissions import look as explain

PATH = "/srv/web/photos/index.html"


def _step(path, mode, owner, group, uid, row, kind="folder"):
    return {"mode": mode, "type": kind, "name": path, "path": path, "owner": owner, "group": group, "uid": uid,
            "gid": uid, "target": "", "acl": False, "foreign": False, "row": row, "passes": True}


def look(text=PATH):
    """The sample path has an invented answer; anything else (the board, the examples) is explained for real."""
    if text.strip() != PATH:
        return explain(text)
    return {"kind": "path", "path": PATH, "problem": "", "me": "alex", "root": False,
            "steps": [_step("/", 0o755, "root", "root", 0, "others"), _step("/srv", 0o755, "root", "root", 0, "others"),
                      _step("/srv/web", 0o755, "maria", "web", 1001, "group"),
                      _step("/srv/web/photos", 0o777, "maria", "web", 1001, "group"),
                      _step(PATH, 0o644, "maria", "web", 1001, "group", "file")],
            "can": {"read": True, "change": False, "run": False, "delete": True},
            "why": {"change": "group", "run": "not_program"}}
