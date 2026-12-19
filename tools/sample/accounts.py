"""Made-up accounts for the screenshots, with the shape of pcscopio.accounts.look() on Windows."""
import time

from pcscopio.accounts import _account

DAY = 86400


def look():
    now = time.time()
    builtin = dict(admin=False, enabled=False, login=False, used_here=False, password_days=0, never_expires=True)
    return {"system": "windows", "me": "alex", "me_kind": "microsoft", "system_count": 0, "accounts": [
        _account(name="Administrator", builtin="administrator", **{**builtin, "admin": True}),
        _account(name="alex", full_name="Alex Morgan", admin=True, enabled=True, login=True, me=True, microsoft=True,
                 last=now - 600, used_here=True, password_days=412, never_expires=True),
        _account(name="DefaultAccount", builtin="default", password_optional=True, **builtin),
        _account(name="Guest", builtin="guest", password_optional=True, **builtin),
        _account(name="kids", full_name="Kids", admin=False, enabled=True, login=True, microsoft=False,
                 last=now - 3 * DAY, used_here=True, password_days=230, never_expires=True),
        _account(name="support", admin=True, enabled=True, login=True, microsoft=False, last=now - 214 * DAY,
                 used_here=True, password_days=640, never_expires=True),
        _account(name="WDAGUtilityAccount", builtin="wdag", **builtin)]}
