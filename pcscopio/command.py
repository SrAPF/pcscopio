"""Explains a command before anyone runs it. It only reads the text: nothing here is run, downloaded or opened.

Three parts: the splitter cuts the text into steps and words, the reader looks each one up in the catalogue
(data/commands) and collects warning signs, and tell() turns all that into sentences.
"""
import base64
import binascii
import functools
import ipaddress
import json
import re
import sys
import unicodedata

from .console import bold, mark, paragraph
from .texts import DATA, t

MAX_TEXT = 20000
MAX_STEPS = 120
MAX_DEPTH = 6  # commands inside commands
MAX_PARTS = 40
MAX_VALUE = 1000  # longest text kept in a variable, so that doubling it over and over doesn't fill the memory

# Which lists to look at, in order. The last ones are there because people mix consoles.
FILES = {"bash": ("linux", "common", "windows", "powershell"),
         "powershell": ("powershell", "windows", "common", "linux"),
         "cmd": ("windows", "common", "linux", "powershell")}

CRITICAL = ("scam", "strange_characters", "strange_address", "hidden_name", "fork_bomb", "wipe", "delete_all",
            "empty_variable", "delete_backups", "download_run", "decode_run", "encoded", "remote_control",
            "security_off", "hidden_page")
WARNING = ("hidden_window", "bypass", "secrets", "send", "delete_many", "delete", "admin", "users", "registry",
           "persistence", "system_start", "open_to_all", "unverified", "activation", "install", "bare_ip",
           "decode_file", "runs_text", "code", "local", "variable", "odd", "gap", "typography", "unknown_command",
           "unknown_option", "tangled", "too_long", "another_shell", "setting", "more_words")
# Worth saying, but a command that only looks still only looks.
NOT_A_DOUBT = ("admin", "typography", "bare_ip")


# ---------- the catalogue ----------

@functools.lru_cache(None)
def _catalog():
    """The commands we know. Each entry, option or subcommand has names ("+*": any word that begins with +) and what,
    and maybe: risk ("change", or "look" if with it the command only looks), signs (warnings), options, subcommands,
    value (the option takes the next word, or the "rest"), only_with (it only counts with these values), letters
    (tar xzf), words (with more words than these it changes something), runs (what its words are: the "rest" is a
    command, a "file", a "text" in some console, a sed or awk "script", or "nothing" runs) and skip (words before it).
    """
    return {name: {alias: entry for entry in json.loads((DATA / "commands" / f"{name}.json").read_text("utf-8"))
                   for alias in entry["names"]} for name in ("common", "linux", "powershell", "windows")}


def _find(name, shell):
    """(entry, file it comes from). Linux tells capital letters apart; Windows doesn't."""
    for file in FILES[shell]:
        key = name if file == "linux" or file == "common" and shell == "bash" else name.lower()
        if key in _catalog()[file] and key != "*":
            return _catalog()[file][key], file
    return None, None


# ---------- the splitter ----------

class Word:
    """A word as the console would read it: without quotes and with the variables we know."""

    def __init__(self, start):
        self.start = start
        self.value, self.raw = "", ""
        self.chunks = []
        self.last = ""  # last letter so far
        self.mixed = False  # quotes or escapes in the middle of the letters, as in r"m"
        self.unknown = False  # part of it comes from somewhere we can't see
        self.inner = []  # commands inside it, as in $(...)
        self.signs = set()  # what those commands do


class Step:
    def __init__(self, link, start):
        self.link, self.start = link, start
        self.words, self.writes, self.reads = [], [], []
        self.received = ""  # text given to it directly, with << or <<<
        self.code, self.assign, self.call, self.function = "", "", False, ""


KNOWN_VARIABLES = {"home", "user", "username", "pwd", "shell", "hostname", "lang", "userprofile", "appdata", "pid", "_",
                   "localappdata", "temp", "tmp", "programfiles", "systemroot", "windir", "systemdrive", "computername",
                   "true", "false", "null", "psversiontable", "profile", "uid", "programdata", "psitem", "host", "#",
                   "?", "cd", "date", "time", "random", "osname", "path"}
BASH_VARIABLE = re.compile(r"\$(?:([A-Za-z_]\w*)|[0-9@*#?$!-])")
BASH_REDIRECT = re.compile(r"&>>|&>|>>|>\||>&|<<<|<<-|<<|<>|<&|>|<")
BASH_ASSIGN = re.compile(r"([A-Za-z_]\w*)\+?=")
PS_VARIABLE = re.compile(r"\$(?:([A-Za-z_]\w*(?::\w+)?)|[?$^_])")
PS_ASSIGN = re.compile(r"\$(\w+(?::\w+)?)[ \t]{0,20}[+]?=(?!=)")
EACH_ONE = re.compile(r"\$(?:_|psitem)\b", re.I)
BASH_INSIDE = re.compile(r"\$\((?!\()|`")
PS_PAIR = re.compile(r"(^|[;\n])[ \t]{0,20}['\"]?\w{1,60}['\"]?[ \t]{0,20}=(?!=)")
CMD_VARIABLE = re.compile(r"%(\w{1,60})(:[^%\n]{0,60})?%|%%?~?\w")
ESCAPES = re.compile(r"\\(?:x([0-9a-fA-F]{1,2})|u([0-9a-fA-F]{4})|([0-7]{1,3})|(.))", re.S)


def _known(name):
    name = name.lower()
    return name.startswith("env:") and name[4:] in KNOWN_VARIABLES or name in KNOWN_VARIABLES


def _close_quote(text, i, escape):
    """Where the quote that opens at i closes, or -1."""
    quote, i = text[i], i + 1
    if quote == "'":
        return text.find("'", i)
    while i < len(text):
        if text[i] == escape:
            i += 1
        elif text[i] == quote:
            return i
        i += 1
    return -1


def _balanced(text, i, escape):
    """The position after the bracket that closes the one at i, skipping what is between quotes."""
    opening, closing, depth = text[i], {"(": ")", "{": "}"}[text[i]], 0
    while i < len(text):
        c = text[i]
        if c == escape:
            i += 1
        elif c in "'\"":
            end = _close_quote(text, i, escape)
            i = end if end > 0 else i
        elif c == opening:
            depth += 1
        elif c == closing:
            depth -= 1
            if not depth:
                return i + 1
        i += 1
    return len(text)


def _unescape(text):
    r"""The $'\x72\x6d' of bash."""
    def one(m):
        if m[1] or m[2]:
            return chr(int(m[1] or m[2], 16))
        return chr(int(m[3], 8) % 256) if m[3] else {"n": "\n", "t": "\t", "r": "\r"}.get(m[4], m[4])
    return ESCAPES.sub(one, text)


class Splitter:
    def __init__(self, text, shell, variables):
        self.text, self.shell, self.variables = text, shell, variables
        self.steps, self.step, self.word = [], Step("", 0), None
        self.redirect, self.documents = "", []
        self.blocks = 0  # brackets open in cmd

    def split(self):
        i = 0
        advance = {"bash": self._bash, "powershell": self._powershell, "cmd": self._cmd}[self.shell]
        self.quoted = False  # between double quotes
        while i < len(self.text):
            i = advance(i, self.text[i], self.text[i + 1:i + 2])
        self._end_step("", len(self.text))
        return self.steps

    # ---------- pieces shared by the three ----------

    def _put(self, i, chars):
        if self.word is None:
            self.word = Word(i)
        self.word.chunks.append(chars)
        self.word.last = chars[-1:] or self.word.last

    def _touching(self, after):
        """Marks words with quotes or escapes between letters: it is a way to disguise them."""
        if self.word and self.word.last.isalnum() and self.text[after:after + 1].isalnum():
            self.word.mixed = True

    def _inner(self, i, text):
        self._put(i, "")
        self.word.inner.append(text)
        self.word.unknown = True

    def _variable(self, i, name, raw):
        value = self.variables.get(name.lower())
        self._put(i, raw if value is None else value)
        if value is None and not _known(name):
            self.word.unknown = True

    def _end_word(self, i):
        word, self.word = self.word, None
        if word is None:
            return
        word.value, word.raw = "".join(word.chunks), self.text[word.start:i]
        kind, self.redirect = self.redirect, ""
        if not kind:
            self.step.words.append(word)
        elif kind == "<<<":
            self.step.received = word.value
            self.step.reads.append(word)
        elif kind.startswith("<<"):
            self.documents.append((self.step, word.value))
        else:
            (self.step.reads if kind == "<" else self.step.writes).append(word)

    def _end_step(self, link, i):
        self._end_word(i)
        step = self.step
        if step.words or step.writes or step.reads or step.assign or step.function:
            step.code = self.text[step.start:i].strip()
            self.steps.append(step)
            self._remember(step)
        elif link == "\n" and step.link in ("|", "&&", "||"):
            link = step.link  # the line goes on below
        self.redirect = ""
        self.step = Step(link, i + (len(link) if link != "\n" else 1))

    def _remember(self, step):
        """Keeps the variables whose value is in plain sight, because hiding a name there is an old trick."""
        found = {}
        if self.shell == "bash" and all(BASH_ASSIGN.match(w.value) for w in step.words):
            for w in step.words:
                name, _, value = w.value.partition("=")
                found[name] = None if w.unknown or name.endswith("+") else value
        elif self.shell == "powershell" and step.assign:
            simple = len(step.words) == 1 and not step.words[0].unknown and step.words[0].raw[:1] in "'\""
            found[step.assign] = step.words[0].value if simple else None
        elif self.shell == "cmd" and step.words and step.words[0].value.lower() == "set":
            name, equals, value = " ".join(w.value for w in step.words[1:]).partition("=")
            if equals:
                found[name] = None if any(w.unknown for w in step.words) else value
        for name, value in found.items():
            if value is not None and len(value) <= MAX_VALUE:
                self.variables[name.lower()] = value
            else:
                self.variables.pop(name.lower(), None)

    def _operator(self, i, c, following):
        """|, ||, &&, ; and line ends, the same in the three. Returns where to go on, or None."""
        if c == "\n":
            self._end_step("\n", i)
        elif c in "|&" and following == c:
            self._end_step(c + c, i)
            return i + 2
        elif c == "|" or c == ";" and self.shell != "cmd":
            self._end_step(c, i)
        else:
            return None
        return i + 1

    def _redirect(self, i):
        if self.word and "".join(self.word.chunks) in ("1", "2", "*"):
            self.word = None  # the number in 2>
        else:
            self._end_word(i)
        operator = BASH_REDIRECT.match(self.text, i)[0]
        i += len(operator)
        if operator in (">&", "<&"):
            number = re.compile(r"[\d-]").match(self.text, i)
            if number:
                return i + 1
        self.redirect = operator
        return i

    # ---------- bash ----------

    def _bash(self, i, c, following):
        text = self.text
        if c == "\\":
            if following == "\n":
                return i + 2
            if self.quoted:
                self._put(i, following if following in '$`"\\' else c + following)
            else:
                self._touching(i + 1)
                self._put(i, following)
            return i + 2
        if c == "$" and following == "'" and not self.quoted:
            end = i + 2
            while end < len(text) and text[end] != "'":
                end += 2 if text[end] == "\\" else 1
            piece = text[i + 2:end]
            self._put(i, _unescape(piece))
            self.word.mixed |= "\\" in piece
            return end + 1
        if c in "$`":
            return self._bash_expand(i, following)
        if c == '"':
            self.quoted = not self.quoted
            self._put(i, "")
            self._touching(i + 1)
            return i + 1
        if self.quoted:
            self._put(i, c)
            return i + 1
        if c == "'":
            end = text.find("'", i + 1)
            if end < 0:
                return i + 1
            self._put(i, "")
            self._touching(i + 1)
            self._put(i, text[i + 1:end])
            self._touching(end + 1)
            return end + 1
        if c in " \t":
            self._end_word(i)
            return i + 1
        if c == "#" and self.word is None:
            end = text.find("\n", i)
            return end if end >= 0 else len(text)
        if c in "<>" and following == "(":
            end = _balanced(text, i + 1, "\\")
            self._inner(i, text[i + 2:end - 1])
            self._put(i, text[i:end])
            return end
        if c in "<>" or c == "&" and following == ">":
            return self._redirect(i)
        if c == "\n" and (self.documents or self.redirect.startswith("<<")):
            self._end_word(i)
            return self._read_documents(i + 1)
        go_on = self._operator(i, c, following)
        if go_on:
            return go_on
        if c == "&":
            self._end_step("&", i)
        elif c == "(" and following == ")" and self.word:
            self.step.function = "".join(self.word.chunks)
            self.word = None
            self._end_step("", i + 2)
            return i + 2
        elif c == "(" and self.word:
            end = _balanced(text, i, "\\")
            self._put(i, text[i:end])
            return end
        elif c == ")":
            self._end_step("", i)
            self.step.start = i + 1
        elif c != "(":
            self._put(i, c)
        return i + 1

    def _nested(self, i, text):
        """The commands inside ${x:-$(command)} or $((1 + $(command)))."""
        found = BASH_INSIDE.search(text)
        while found:
            end = text.find("`", found.end()) + 1 if found[0] == "`" else _balanced(text, found.end() - 1, "\\")
            end = end or len(text)
            self._inner(i, text[found.end():end - 1])
            found = BASH_INSIDE.search(text, end)

    def _bash_expand(self, i, following):
        text = self.text
        if text[i] == "`":
            end = text.find("`", i + 1)
            end = end if end >= 0 else len(text)
            self._inner(i, text[i + 1:end])
            self._put(i, text[i:end + 1])
            return end + 1
        if following == "(":
            end = _balanced(text, i + 1, "\\")
            if text[i + 2:i + 3] == "(" and _balanced(text, i + 2, "\\") == end - 1:  # $((...)) is just a sum
                self._nested(i, text[i + 3:end - 2])
            else:
                self._inner(i, text[i + 2:end - 1])
            self._put(i, text[i:end])
            return end
        if following == "{":
            end = _balanced(text, i + 1, "\\")
            name = text[i + 2:end - 1]
            self._variable(i, name, text[i:end])
            self._nested(i, name)
            if name.endswith("@P"):  # it runs the commands that the variable has inside
                self._inner(i, 'eval "$x"')
            if not re.fullmatch(r"\w{1,60}", name):
                self.word.unknown = True
            return end
        m = BASH_VARIABLE.match(text, i)
        if not m:
            self._put(i, "$")
            return i + 1
        self._variable(i, m[1] or m[0][1:], m[0])
        return m.end()

    def _read_documents(self, i):
        """The lines after <<EOF are not commands, but text for the one that asked for them."""
        for step, limit in self.documents:
            lines = []
            while i < len(self.text):
                end = self.text.find("\n", i)
                end = end if end >= 0 else len(self.text)
                line, i = self.text[i:end], end + 1
                if line.strip() == limit:
                    break
                lines.append(line)
            step.received = "\n".join(lines)
        self.documents = []
        i = min(i, len(self.text))
        self._end_step("\n", i)
        self.step.start = i
        return i

    # ---------- PowerShell ----------

    def _powershell(self, i, c, following):
        text = self.text
        if c == "`":
            if following == "\n":
                return i + 2
            self._put(i, "")
            self._touching(i + 1)
            self._put(i, {"n": "\n", "t": "\t"}.get(following, following) if self.quoted else following)
            return i + 2
        if c == "$":
            return self._powershell_variable(i, following)
        if c == '"':
            if self.quoted and following == '"':
                self._put(i, '"')
                return i + 2
            self.quoted = not self.quoted
            self._put(i, "")
            self._touching(i + 1)
            return i + 1
        if self.quoted:
            self._put(i, c)
            return i + 1
        if c == "'":
            end = text.find("'", i + 1)
            if end < 0:
                return i + 1
            self._put(i, "")
            self._touching(i + 1)
            self._put(i, text[i + 1:end])
            self._touching(end + 1)
            return end + 1
        if c == "@" and following and following in "'\"":
            end = text.find("\n" + following + "@", i)
            end = end if end >= 0 else len(text)
            self._put(i, text[i + 2:end].strip("\n"))
            self.word.unknown |= following == '"' and "$" in text[i:end]
            return end + 3
        if c in " \t":
            self._end_word(i)
            return i + 1
        if c == "#" and self.word is None:
            end = text.find("\n", i)
            return end if end >= 0 else len(text)
        if c == "<" and following == "#":
            end = text.find("#>", i)
            return end + 2 if end >= 0 else len(text)
        if c in "({":
            if self.word and not self.step.words and re.fullmatch(r"[\w-]+", "".join(self.word.chunks)):
                self._end_word(i)  # iex(...) is the same as iex (...)
            end = _balanced(text, i, "`")
            inside = text[i + 1:end - 1]
            if c == "{" and self.word and self.word.last == "@":  # @{name = value}: the values can be commands
                inside = PS_PAIR.sub(r"\1 ", inside)
            self._inner(i, inside)
            self._put(i, text[i:end])
            return end
        if c == ">":
            return self._redirect(i)
        go_on = self._operator(i, c, following)
        if go_on:
            return go_on
        if c == "&":
            if self.word or self.step.words:
                self._end_step("&", i)
            else:
                self.step.call = True
        elif c not in ")}":
            self._put(i, c)
        return i + 1

    def _powershell_variable(self, i, following):
        text = self.text
        if not self.quoted and self.word is None and not self.step.words:
            m = PS_ASSIGN.match(text, i)
            if m:
                self.step.assign = m[1]
                return m.end()
        if following == "(":
            end = _balanced(text, i + 1, "`")
            self._inner(i, text[i + 2:end - 1])
            self._put(i, text[i:end])
            return end
        if following == "{":
            end = text.find("}", i)
            end = end + 1 if end >= 0 else len(text)
            self._variable(i, text[i + 2:end - 1], text[i:end])
            return end
        m = PS_VARIABLE.match(text, i)
        if not m:
            self._put(i, "$")
            return i + 1
        self._variable(i, m[1] or m[0][1:], m[0])
        return m.end()

    # ---------- cmd ----------

    def _cmd(self, i, c, following):
        if c == "^" and not self.quoted:
            if following == "\n":
                return i + 2
            self._put(i, "")
            self._touching(i + 1)
            self._put(i, following)
            return i + 2
        if c == "%":
            m = CMD_VARIABLE.match(self.text, i)
            if m:
                self._variable(i, m[1] or "", m[0])
                if m[2]:
                    self.word.unknown = True  # %name:~0,1% takes single letters out of it
                return m.end()
        if c == '"':
            self.quoted = not self.quoted
            self._put(i, "")
            self._touching(i + 1)
            return i + 1
        if self.quoted and c != "\n":
            self._put(i, c)
            return i + 1
        self.quoted = False
        if c in " \t":
            self._end_word(i)
            return i + 1
        if c in "<>":
            return self._redirect(i)
        go_on = self._operator(i, c, following)
        if go_on:
            return go_on
        first = self.step.words[0].value.lower().lstrip("@") if self.step.words else ""
        if first == "else" and self.step.words[1:]:
            first = self.step.words[1].value.lower()
        if c == "&":
            self._end_step("&", i)
        elif c == "(" and not self.word and first in ("", "if", "else"):  # if exist x (command) else command
            self._end_step("", i)
            self.step.start = i + 1
            self.blocks += 1
        elif c == ")" and (self.blocks and first != "for" or not self.word):
            self._end_step("", i)
            self.step.start = i + 1
            self.blocks = max(self.blocks - 1, 0)
        else:
            self._put(i, c)
            # What comes after "do" is a command of its own.
            if first == "for" and "".join(self.word.chunks).lower() == "do" and following in (" ", "("):
                self._end_step("", i + 1)
                self.step.start = i + 1
        return i + 1


# ---------- the reader ----------

KEYWORDS = {"{", "}", "!", "then", "do", "else", "elif", "if", "while", "until", "done", "fi", "esac", "in"}
NOWHERE = {"/dev/null", "nul", "$null", "/dev/stderr", "/dev/stdout", "/dev/tty"}
SHELLS = {"bash": "bash", "sh": "bash", "zsh": "bash", "dash": "bash", "ksh": "bash", "ash": "bash", "fish": "bash",
          "eval": "bash", "powershell": "powershell", "pwsh": "powershell", "invoke-expression": "powershell",
          "cmd": "cmd"}
SYSTEM_FOLDER = re.compile(r"(?:/usr(?:/local)?)?/s?bin/[^/]+$|(?:c:|%systemdrive%)\\windows\\|"
                           r"(?:%|\$env:)(?:systemroot|windir)%?\\", re.I)
SCRIPT = re.compile(r"\.(?:sh|ps1|bat|cmd|exe|com|msi|py|js|vbs|hta|run|appimage)$", re.I)
EVERYTHING = re.compile(r"(?:/|~|\.{1,2}|\$home|\$\{home\}|\$env:(?:userprofile|systemdrive|home)|"
                        r"%(?:userprofile|systemdrive|homepath)%|[a-z]:)?[/\\]*(?:\*(?:\.\*)?)?", re.I)
SYSTEM_PLACE = re.compile(r"/(?:bin|boot|dev|etc|home|lib\w*|opt|root|sbin|srv|sys|usr|var)/?\*?|"
                          r"(?:[a-z]:|%systemdrive%)\\(?:windows(?:\\system32)?|users|program files(?: \(x86\))?)"
                          r"\\?\*?|"
                          r"%(?:systemroot|windir)%(?:\\system32)?\\?\*?|\$env:(?:systemroot|windir)\\?\*?", re.I)
EMPTY_VARIABLE = re.compile(r"\$\{?\w+\}?/\*?|%\w+%\\(?:\*(?:\.\*)?)?|\$[\w:]+\\\*?")
DISK = re.compile(r"(?:of=)?/dev/(?:sd|hd|vd|xvd|nvme|mmcblk|disk|rdisk)\w*|.*\\\\\.\\physicaldrive.*", re.I)
STARTS_ALONE = ("currentversion\\run", "currentversion\\winlogon", "start menu\\programs\\startup", "shell:startup",
                ".bashrc", ".bash_profile", ".profile", ".zshrc", "/etc/profile", "/etc/cron", "/etc/rc.local",
                "/etc/systemd/system", "/var/spool/cron", ".config/autostart", "authorized_keys", "$profile")
PROTECTIONS = ("windefend", "mpssvc", "wscsvc", "securityhealth", "msmpeng", "wdfilter", "sense", "firewalld", "ufw",
               "apparmor", "fail2ban", "clamav")
SWITCH_OFF = {"stop", "disable", "delete", "remove", "mask", "kill", "purge", "uninstall", "autoremove", "disabled",
              "start=disabled"}
DISARMS = ("disableantispyware", "disablerealtimemonitoring", "enablelua", "amsiutils", "amsiinitfailed",
           "disableantivirus")
SECRETS = (".ssh/id_", ".ssh\\id_", "/etc/shadow", "login data", ".aws/credentials", "\\config\\sam", "wallet.dat",
           ".git-credentials", "key4.db", "logins.json", ".gnupg")
DOWNLOADS = (".downloadstring(", ".downloadfile(", ".downloaddata(", ".openread(", "net.webclient", "net.http",
             "xmlhttp", ".getstringasync(")
BUILT_TEXT = ("[char]", "-join", ".replace(", "::reverse(", "-bxor", "'+'", "' + '", '"+"', '" + "', ".substring(")
ADDRESS = re.compile(r"\b(?:https?|ftps?)://([^\s/\"'<>()|?#\\]{1,300})", re.I)
BARE_ADDRESS = re.compile(r"(?:\w{1,60}\.){1,6}[a-z]{2,20}(?=[/:?]|$)|\d{1,3}(?:\.\d{1,3}){3}(?=[/:]|$)", re.I)
FILE_NAME = re.compile(r"\.(?:exe|msi|ps1|bat|cmd|sh|py|zip|gz|txt|html?|json|xml|iso|deb|rpm|png|jpg|pdf)$", re.I)
ENCODED_TEXT = re.compile(r"[A-Za-z0-9+/]{8,}={0,2}")
# NAME=value before a command can change what runs. These can't; the others only matter alone if they are LOUD.
QUIET_SETTING = re.compile(r"(?:LANG|LANGUAGE|LC_[A-Z]+|TZ|TERM|NO_COLOR|CLICOLOR|COLUMNS|LINES)=[\w.:/@+-]*")
LOUD_SETTING = re.compile(r"PATH|PATHEXT|COMSPEC|PSMODULEPATH|HOME|SHELL|IFS|\w*ENV|\w*PAGER|\w*EDITOR|VISUAL|BROWSER|"
                          r"PROMPT_COMMAND|PS\d|(?:LD|DYLD|GIT|LESS|PYTHON|PERL|NODE|RUBY|XDG|SHELLOPTS|BASHOPTS)\w*")
# PowerShell calling a piece of something: .Delete(), [IO.File]::Delete(), .$name(). The ones in the list only look.
PS_STRING = re.compile(r"'[^']*'|\"[^\"]*\"")
PS_CHANGE = re.compile(r"[^@{=]*\.[^=]*=(?!=)")  # (Get-Item x).IsReadOnly = $false
PS_CALL = re.compile(r"::|\)\(|\.(?!(?:startswith|endswith|contains|tostring|tolower|toupper|trim|split|indexof|equals|"
                     r"padleft|adddays|toshortdatestring)\()[^\s.(){}\[\]]{1,60}\(", re.I)
QUIET_OBJECTS = ("net.webclient", "system.net.webclient", "psobject", "object", "system.object", "random",
                 "system.random", "pscustomobject")
# The parts of sed and awk that can't write files or run anything. With anything else, better to doubt.
SED_PLACE = r"(?:\d+|\$|/(?:[^/\\\n]|\\.)*/)"
SED_STEP = re.compile(rf"[\s;]*(?:{SED_PLACE}(?:,[+~]?{SED_PLACE}|~\d+)?)?[ ]?!?[ ]?"
                      r"(?:[{}]|[pPdDgGhHnNxl=]|q\d*|(?:[bt]|:)[ ]?\w*(?=[;\n}]|$)|"
                      r"[sy]([^\w\s\\])(?:\\.|(?!\1)[^\\])*\1(?:\\.|(?!\1)[^\\])*\1[gpiIM\d]*)"
                      r"(?:[\s;]+|$|(?=[{}])|(?<=\{))", re.S)
AWK_STRING = re.compile(r'"(?:\\.|[^"\\\n])*"')
AWK_LOUD = re.compile(r"system|getline|@|(?<!\|)\|(?!\|)|>>|"
                      r"\b(?!(?:if|for|while|print|printf|length|substr|split|sub|gsub|index|match|tolower|toupper|"
                      r"sprintf|int|in)\b)[a-z_]\w*\(", re.I)
# example.com/?user=$USER, or $USER.example.com
IN_ADDRESS = re.compile(r"[?=&].*(?:\$[\w{]|%[a-z_]{3,30}%)|^(?:\w+://)?[^/]*(?:\$[\w{]|%[a-z_]{3,30}%)[^/]*\.\w", re.I)
SAVE_AS = re.compile(r"-\w*o|--output|-outf\w*", re.I)
OPEN_TO_ALL = re.compile(r"[0-7]{0,3}[2367]|[ugo]*[ao][ugoa]*\+[rx]*w[rwx]*|\+rwx", re.I)


class Reader:
    def __init__(self):
        self.signs, self.hosts, self.saved, self.functions = [], [], set(), set()
        self.changes = False
        self.left = MAX_STEPS

    def sign(self, name, piece=None):
        if name not in self.signs:
            self.signs.append(name)
        if piece is not None and name not in piece["signs"]:
            piece["signs"].append(name)

    def read(self, text, shell, depth=0, variables=None):
        """The pieces of a text with commands."""
        if depth > MAX_DEPTH:
            self.sign("tangled")
            return []
        variables = {} if variables is None else variables
        pieces, before = [], []
        for step in Splitter(text, shell, variables).split():
            if self.left <= 0:
                self.sign("too_long")
                break
            self.left -= 1
            if step.link != "|":
                before = []
            piece = self._piece(step, shell, depth, variables, before)
            if piece:
                pieces.append(piece)
                before.append(piece)
        return pieces

    def _piece(self, step, shell, depth, variables, before):
        words = step.words
        if shell == "bash":
            if len(words) > 1 and words[0].raw == "function":
                self.functions.add(words[1].value)
                words = words[2:]
            while words and words[0].raw in KEYWORDS:
                words = words[1:]
        elif shell == "cmd" and words:
            while words and words[0].value.lower() in ("else", "(", "@"):
                words = words[1:]
            if not words:
                return None
            words[0].value = words[0].value.lstrip("@(")
            if words[0].value.lower() == "rem" or words[0].value.startswith(("::", ":")):
                return None
        if step.function:
            self.functions.add(step.function)
            return self._new(step.code, step.link, step.function, "command.defines")
        if not (words or step.writes or step.reads or step.assign):
            return None
        piece = self._new(step.code, step.link)
        for word in step.words + step.writes + step.reads:
            for text in word.inner:
                inside = self.read(text, shell, depth + 1, variables)
                word.signs.update(s for p in inside for s in p["signs"])
                piece["inside"] += inside
        if step.assign:
            self._part(piece, "$" + step.assign, "command.saves_variable")
            drive, _, name = step.assign.lower().rpartition(":")
            if drive in ("function", "alias") or name == "psdefaultparametervalues" or (
                    drive == "env" and LOUD_SETTING.fullmatch(name.upper())):
                self.sign("setting", piece)
        self._command(piece, words, shell, depth, before, step)
        for word in step.writes:
            if word.value.lower() in NOWHERE:
                continue
            self.changes = True
            self._part(piece, "> " + word.raw, "command.writes")
            if "download" in piece["signs"] or any("download" in p["signs"] for p in before):
                self.saved.add(_last(word.value))
            self._places(piece, word.value.lower(), [word], True)
        self._checks(piece, step.writes + step.reads)
        for word in step.reads:
            if not step.received:
                self._part(piece, "< " + word.raw, "command.reads")
        piece["signs"] += [s for p in piece["inside"] for s in p["signs"] if s not in piece["signs"]]
        piece["signs"] = list(dict.fromkeys(piece["signs"]))
        return piece

    @staticmethod
    def _new(code, link, name="", what=None, known=True):
        return {"code": code, "link": link, "name": name, "what": what, "known": known, "parts": [], "inside": [],
                "signs": [], "hidden": "", "literal": None}

    @staticmethod
    def _part(piece, code, what, known=True):
        if len(piece["parts"]) < MAX_PARTS:
            piece["parts"].append({"code": code, "what": what, "known": known})

    # ---------- one command ----------

    def _command(self, piece, words, shell, depth, before, step=None):
        if shell == "bash":
            while words and BASH_ASSIGN.match(words[0].value) and words[0].raw[:1] not in "'\"":
                self._setting(piece, words[0], len(words) == 1)
                words = words[1:]
        if not words:
            piece["what"] = piece["what"] or ("command.only_variable" if step and step.assign or piece["parts"]
                                              else "command.only_file")
            return
        first = words[0]
        name = first.value.strip()
        call = bool(step and step.call)
        if shell == "powershell" and not call and (first.raw[:1] in "$([{'\"@-" or first.raw[:1].isdigit()):
            return self._expression(piece, words)
        self._checks(piece, words)
        if shell == "powershell" and self._calls(words) and "download" not in piece["signs"]:
            self.sign("code", piece)
        if shell == "powershell" and call and first.raw.startswith("{"):
            piece["what"] = "command.block"
            return
        if shell == "cmd" and "/" in name and "\\" not in name and not name.startswith("/"):
            name, _, rest = name.partition("/")  # rd/s/q
            joined = Word(0)
            joined.value = joined.raw = "/" + rest
            words = [first, joined, *words[1:]]
        path, name = _folder(name), _last(name)
        if first.mixed:
            self.sign("odd", piece)
        if any(ord(c) > 127 for c in name):
            self.sign("strange_characters", piece)
        piece["name"] = name[:80]
        if ADDRESS.match(first.value):
            piece["what"] = "command.opens_page"
            self.changes = True
            return
        hidden = first.unknown and (not path or re.search(r"[$%`(]", name))
        if hidden or shell == "bash" and (name in ("{}", "%", "") or re.match(r"\{[^ ]*,", first.value)):
            piece.update(what="command.hidden_name", known=False)
            self.sign("download_run" if "download" in first.signs else "hidden_name", piece)
            return
        if name in self.functions:
            piece["what"] = "command.defined_above"
            return
        if not path and _last(first.value) in self.saved:
            path = "."
        if path and not SYSTEM_FOLDER.match(first.value) or SCRIPT.search(name) and not self._entry(name, shell)[0]:
            piece.update(what="command.local_program", known=False)
            self.sign("download_run" if name in self.saved else "local", piece)
            self._rest(piece, words[1:])
            return
        entry, file = self._entry(name, shell)
        if not entry:
            piece.update(what="command.unknown", known=False)
            self.sign("unknown_command", piece)
            self._rest(piece, words[1:])
            return
        piece["what"] = entry["what"]
        if file == "windows" and name.lower() == "for":
            return self._cmd_for(piece, words[1:], shell, depth)
        if file == "windows" and name.lower() == "if":
            return self._cmd_if(piece, words[1:], shell, depth, before)
        self._arguments(piece, entry, file, words[1:], shell, depth, before, step)

    def _setting(self, piece, word, alone=False):
        """NAME=value. Before a command it can change what runs, as with LD_PRELOAD or PAGER."""
        self._part(piece, word.raw, "command.sets_variable")
        loud = LOUD_SETTING.fullmatch(BASH_ASSIGN.match(word.value)[1])
        if loud or not alone and not QUIET_SETTING.fullmatch(word.value):
            self.sign("setting", piece)

    def _cmd_for(self, piece, words, shell, depth):
        """for /f %i in ('command') do ...: the command between quotes runs too."""
        text = " ".join(w.raw for w in words)
        if words:
            self._part(piece, text, "command.applied_to")
        m = re.search(r"\(\s{0,5}['`](.{1,5000})['`]\s{0,5}\)", text, re.S)
        if m:
            piece["inside"] += self.read(m[1], "cmd", depth + 1)

    def _cmd_if(self, piece, words, shell, depth, before):
        """if [not] exist file command: the command comes right after the condition, with nothing in between."""
        i = 0
        while i < len(words) and words[i].value.lower() in ("/i", "not"):
            i += 1
        condition = words[i].value.lower() if i < len(words) else ""
        if condition in ("exist", "defined", "errorlevel"):
            i += 2
        elif "==" in condition and not condition.endswith("=="):
            i += 1
        else:
            i += 2 if condition.endswith("==") else 3
        self._part(piece, " ".join(w.raw for w in words[:i]), "command.condition")
        rest = words[i:]
        if rest:
            rest[0].value = rest[0].value.lstrip("@")
        if rest:
            self._runs(piece, "rest", rest, shell, depth, before)

    @staticmethod
    def _entry(name, shell):
        entry, file = _find(name, shell)
        if not entry and re.search(r"\.(?:exe|com)$", name, re.I):
            entry, file = _find(name[:-4], "cmd" if shell == "powershell" else shell)  # sort.exe is not Sort-Object
        if not entry and shell == "bash" and name.startswith("mkfs."):
            entry, file = _find("mkfs", shell)
        return entry, file

    def _rest(self, piece, words):
        for word in words:
            if word.value.startswith("-") and len(word.value) > 1:
                self._part(piece, word.raw, "command.unknown_option", False)
        self._targets(piece, [w for w in words if not w.value.startswith("-")])

    def _targets(self, piece, words):
        plain = [w for w in words if not ADDRESS.match(w.value)]
        for word in words:
            if word not in plain:
                self._part(piece, word.raw, "command.address")
        if plain:
            self._part(piece, " ".join(w.raw for w in plain), "command.applied_to")

    def _arguments(self, piece, entry, file, words, shell, depth, before, step):
        """Goes through the options and subcommands of a known command."""
        chain, targets, found, taken = [entry], [], [], False
        changes, only_look, acts, i, no_options = entry.get("risk") == "change", False, False, 0, False
        signs = list(entry.get("signs", ()))
        runs, skip = entry.get("runs"), entry.get("skip", 0)
        while i < len(words):
            word, i = words[i], i + 1
            value = word.value
            if value == "--" and file in ("linux", "common"):
                no_options = True
                continue
            options = [] if no_options else self._options(chain, file, word, shell, not targets and not found, changes)
            if options:
                taken = True
                for code, option, attached in options:
                    if not option:
                        # A word like /etc is a place, not an option.
                        self._part(piece, code, "command.unknown_option", False)
                        self.sign("unknown_option", piece)
                        continue
                    given = None
                    if attached:
                        given = [attached] if attached.value else []
                    elif option.get("value") == "rest":
                        end = next((k for k in range(i, len(words)) if words[k].value in (";", "+")), len(words)) \
                            if file == "linux" else len(words)
                        given, i = words[i:end], end + 1
                    elif option.get("value") and i < len(words):
                        given, i = [words[i]], i + 1
                    shown = code + "".join(" " + w.raw for w in given or ()) if not attached else code
                    self._part(piece, shown, option["what"])
                    said = given[0].value.lower().strip("'\"") if given else ""
                    if "only_with" in option and said not in option["only_with"] and not (given and given[0].unknown):
                        continue
                    if option.get("risk") == "look":
                        only_look = True
                    else:
                        acts = acts or option.get("risk") == "change"
                        found += option.get("signs", ())
                    if "saves" in option.get("signs", ()) and given:
                        self.saved.add(_last(given[0].value))
                    if "runs" in option:
                        runs = None
                        if given and option["runs"] == "script":
                            self._script(piece, entry["names"][0], given[0])
                        elif given and option["runs"] != "nothing":
                            self._runs(piece, option["runs"], given, shell, depth, before)
                continue
            if "subcommands" in chain[-1]:
                sub = next((s for s in chain[-1]["subcommands"] if value.lower() in s["names"]), None)
                if sub:
                    chain.append(sub)
                    self._part(piece, word.raw, sub["what"])
                    changes = changes or sub.get("risk") == "change"
                    if sub.get("risk") == "look":
                        only_look = True
                    signs += sub.get("signs", ())
                    continue
                if not targets and "words" not in chain[-1]:
                    self._part(piece, word.raw, "command.unknown_option", False)
                    self.sign("unknown_option", piece)
                    targets.append(word)
                    continue
            if runs in ("rest", "linux"):
                if BASH_ASSIGN.match(value) and file == "linux":  # env A=1 command
                    self._setting(piece, word)
                    continue
                if skip:
                    skip -= 1
                    self._part(piece, word.raw, "command.applied_to")
                    continue
                if entry["names"][0] == "start" and word.raw.startswith('"') and i < len(words):
                    continue  # the title of the window
                self._runs(piece, runs, words[i - 1:], shell, depth, before)
                runs, taken = None, True
                break
            targets.append(word)
            no_options = no_options or runs == "file"  # the rest is for the script
        if entry["names"][0] == "start-process":
            targets = self._start(piece, targets, words, shell, depth)
        if only_look and not (found or acts) and not any(s != "wipe" for s in signs if s not in ("download",)):
            changes, signs = False, []
        for s in [*signs, *found]:
            self.sign(s, piece)
        changes = changes or acts
        self.changes = self.changes or changes
        if any(w.value in ("alias", "trap") for w in (step.words[:1] if step else ())) and targets:
            text = targets[0].value
            text = text.partition("=")[2] if step.words[0].value == "alias" else text
            piece["inside"] += self.read(text, shell, depth + 1)
        if runs == "script" and targets:
            self._script(piece, entry["names"][0], targets[0])
        # A block or something between brackets is not one more word for PowerShell.
        words_given = [w for w in targets if file != "powershell" or w.raw[:1] not in "({"]
        # a* can be two files.
        several = any(re.search(r"[*?\[{]", w.raw) and w.raw[:1] not in "'\"" for w in words_given)
        if "words" in chain[-1] and (len(words_given) > chain[-1]["words"] or several and file != "powershell"):
            self.sign("code" if file == "powershell" else "more_words", piece)
            self.changes = self.changes or file != "powershell"
        if runs in ("file", "text"):
            self._interpreter(piece, entry, runs, targets, shell, depth, before, step)
            targets = [] if runs == "text" else targets
        self._targets(piece, targets)
        self._after(piece, entry, targets, words, changes, "download" in [*signs, *found], before, step)

    def _options(self, chain, file, word, shell, is_first, changes):
        """[(text, option or None if unknown, value glued to it)], or nothing if the word is not an option."""
        value = word.value
        table = {n: o for e in (_catalog()[file].get("*", {}), *chain)
                 for o in e.get("options", ()) for n in o["names"]}
        if file in ("windows", "powershell"):
            value = value.lower()
        if value in table or value[:1] + "*" in table:  # date +%F
            return [(word.raw, table.get(value) or table[value[0] + "*"], None)]
        if chain[0].get("letters") and is_first and value.isalpha():
            return [(c, table.get("-" + c), None) for c in value[:20]]  # tar xzf, ps aux
        starts = {"windows": "-/", "powershell": "-"}.get(file, "-" if changes else "-+")  # less +command
        if shell == "bash" and re.match(r"\{(?:[^ ]*,)?[-+]", value):  # {-a,-b} is -a -b
            return [(word.raw, None, None)]
        if len(value) < 2 or value[0] not in starts and not (shell == "cmd" and value[0] == "/"):
            return []

        def glued(name, rest):
            part = Word(0)
            part.value = part.raw = rest
            part.unknown = word.unknown
            return [(word.raw, table[name], part)]

        if file == "powershell":
            name, colon, rest = value.partition(":")
            if name[1:].isdigit():
                return []
            if name in table:
                return glued(name, rest)
            full = next((n for n in table if len(name) > 2 and n.startswith(name)), None)  # -Rec is -Recurse
            return glued(full, rest) if full and colon else [(word.raw, table.get(full), None)]
        if file == "windows" or file == "common" and value[0] == "/":
            name, colon, rest = value.partition(":")
            other = ("/" if name[0] == "-" else "-") + name[1:]
            for n in (name, other):
                if n in table:
                    return glued(n, rest) if colon else [(word.raw, table[n], None)]
            if value[0] == "/" and "/" in value[1:] and ":" not in value:
                names = ["/" + n for n in value[1:].split("/")][:20]
                return [(n, table.get(n), None) for n in names]
            if value[0] == "-" and all("-" + c in table for c in value[1:]):  # netstat -ano
                return [("-" + c, table["-" + c], None) for c in value[1:20]]
            if value.startswith("--") and "=" in value:
                name, _, rest = value.partition("=")
                if name in table:
                    return glued(name, rest)
            return [(word.raw, None, None)]
        name, equals, rest = value.partition("=")
        if equals and name in table:
            return glued(name, rest)
        if value[1:].isdigit() and "-#" in table:
            return [(word.raw, table["-#"], None)]
        if value.startswith(("--", "+")) or "-" + value[1] not in table:
            return [(word.raw, None, None)]
        result = []
        for k, letter in enumerate(value[1:13], 1):  # -xzf is -x, -z and -f
            option = table.get("-" + letter)
            if option and option.get("value") and value[k + 1:]:
                return [*result, *((word.raw, o, v) for _, o, v in glued("-" + letter, value[k + 1:]))]
            result.append(("-" + letter, option, None))
        if len(value) > 13:
            result.append((value[13:], None, None))
        return result

    # ---------- commands inside commands ----------

    def _runs(self, piece, how, words, shell, depth, before):
        """An option or command whose words are another command."""
        # cmd keeps the quotes that PowerShell takes away before running it.
        keep = how == "cmd" and words and words[0].raw[:1] != '"'
        text = " ".join(w.raw if keep and len(words) > 1 else w.value for w in words)
        if how in ("rest", "same", "word"):
            if not words or depth >= MAX_DEPTH or self.left <= 0:
                self.sign("tangled", piece)
                return
            self.left -= 1
            inside = self._new(" ".join(w.raw for w in words), "")
            self._command(inside, words, shell, depth + 1, before)
            inside["signs"] += [s for p in inside["inside"] for s in p["signs"]]
            piece["inside"].append(inside)
            return
        if how == "encoded":
            self.sign("encoded", piece)
            piece["hidden"] = _decode(text) or ""
            if piece["hidden"]:
                piece["inside"] += self.read(piece["hidden"], "powershell", depth + 1)
            return
        signs = {s for w in words for s in w.signs}
        if "download" in signs:
            self.sign("download_run", piece)
        # What it runs is not written here.
        if len(words) == 1 and (words[0].unknown or EACH_ONE.match(text)) and re.match(r"[$%`]", text):
            if "download" not in signs:
                self.sign("runs_text", piece)
            return
        piece["inside"] += self.read(text, "bash" if how == "linux" else how, depth + 1)

    def _start(self, piece, targets, words, shell, depth):
        """Start-Process program -ArgumentList a, b: the program and its instructions, put back together."""
        program = targets[:1]
        arguments, names = [], ("-argumentlist", "-args", "-arg", "-argument")
        for k, word in enumerate(words):
            if word.value.lower() in names and k + 1 < len(words):
                arguments = words[k + 1:k + 2]
            if word.value.lower() == "-filepath" and k + 1 < len(words):
                program = words[k + 1:k + 2]
        if not arguments and len(targets) > 1:
            arguments = targets[1:2]
        if not program:
            return targets
        text = " ".join([program[0].raw, *(a.value.replace("','", " ").replace('","', " ") for a in arguments)])
        if program[0].unknown:
            self.sign("download_run" if _last(program[0].value) in self.saved else "local", piece)
        else:
            piece["inside"] += self.read(("& " if program[0].raw[:1] in "'\"$" else "") + text, shell, depth + 1)
        return targets[2:]

    def _interpreter(self, piece, entry, runs, targets, shell, depth, before, step):
        """bash, python, iex...: what will they run? A file, a text, or whatever the previous command hands over."""
        language = SHELLS.get(entry["names"][0])
        if targets and targets[0].value != "-":
            first = targets[0]
            signs = {s for w in (targets if runs == "text" else [first]) for s in w.signs}
            if "download" in signs:
                self.sign("download_run", piece)
            elif "decode" in signs:
                self.sign("decode_run", piece)
                for text in [p["hidden"] for p in piece["inside"] if p["hidden"]]:
                    piece["inside"] += self.read(text, language or "bash", depth + 1)
            elif runs == "file":
                downloaded = _last(first.value) in self.saved or ADDRESS.match(first.value)
                self.sign("download_run" if downloaded else "local", piece)
            elif any(w.unknown or EACH_ONE.search(w.value) and w.raw[0] != "'" for w in targets):
                self.sign("runs_text", piece)
            else:
                piece["inside"] += self.read(" ".join(w.value for w in targets), language, depth + 1)
            return
        received = step.received if step else ""
        signs = {s for p in before for s in p["signs"]}
        if step:
            signs |= {s for w in step.reads for s in w.signs}
        if not (before or received or signs or step and step.reads):
            self.changes = True  # it just opens a console
            return
        if "download" in signs:
            self.sign("download_run", piece)
        elif "decode" in signs:
            self.sign("decode_run", piece)
        literal = received or (before[-1]["hidden"] or before[-1]["literal"] if before else "")
        if not literal:
            if not signs & {"download", "decode"}:
                self.sign("runs_text", piece)
        elif language:
            piece["inside"] += self.read(literal, language, depth + 1)
        else:
            self.sign("code", piece)

    def _expression(self, piece, words):
        """PowerShell working with data instead of running a command."""
        piece["what"] = "command.expression"
        self._checks(piece, words)
        if len(words) == 1 and not words[0].unknown:
            piece["literal"] = words[0].value
        if PS_CHANGE.match(PS_STRING.sub("s", " ".join(w.raw for w in words))):
            self.changes = True
            piece["what"] = "command.sets_property"
        if self._calls(words) and "download" not in piece["signs"]:
            piece.update(what="command.dotnet", known=False)
            self.sign("code", piece)

    @staticmethod
    def _calls(words):
        text = " ".join(w.raw for w in words)
        return bool(PS_CALL.search(PS_STRING.sub("s", text))) or "`" in text and "(" in text

    def _script(self, piece, name, word):
        """The small languages of sed and awk, which can also write files and run commands."""
        text, i = word.value, 0
        if name == "sed":
            while i < len(text) and (step := SED_STEP.match(text, i)):
                i = step.end()
            harmless = i >= len(text)
        else:
            # Without the texts between quotes, unless a / makes it unclear where they begin.
            bare = text if "/" in text else AWK_STRING.sub("s", text)
            parts = [bare] if "/" in text else re.split(r"[;{}\n]", bare)
            harmless = not AWK_LOUD.search(bare) and not any(re.search(r"print.*>", p, re.S) for p in parts)
        if word.unknown or not harmless:
            self.sign("code", piece)

    # ---------- warning signs ----------

    def _after(self, piece, entry, targets, words, changes, downloads, before, step):
        """What can only be known once the whole command has been read."""
        name, signs = entry["names"][0], piece["signs"]
        if downloads:
            for word in targets:
                m = BARE_ADDRESS.match(word.value)
                if m and not ADDRESS.match(word.value) and not FILE_NAME.search(m[0]):
                    self._host(m[0], piece)
            for word in words:
                if ADDRESS.match(word.value) and (changes or "saves" in signs):
                    self.saved.add(_last(word.value.split("?")[0]))
        if "delete" in signs and entry.get("risk") == "change" and "delete" in entry.get("signs", ()):
            for word in words:
                if word.unknown and EMPTY_VARIABLE.fullmatch(word.value) and "delete_many" in signs:
                    self.sign("empty_variable", piece)
                elif word.value and (EVERYTHING.fullmatch(word.value) or SYSTEM_PLACE.fullmatch(word.value)) and (
                        "delete_many" in signs or "*" in word.value):
                    self.sign("delete_all", piece)
        if name == "tee" and any("download" in p["signs"] for p in before):
            self.saved.update(_last(w.value) for w in targets)
        if name in ("rundll32", "msiexec") and any(ADDRESS.search(w.value) for w in words):
            self.sign("download_run", piece)  # they can run what is at that address
        if name == "chmod" and any(OPEN_TO_ALL.fullmatch(w.value) for w in targets[:1]):
            self.sign("open_to_all", piece)
        flat = " ".join(w.value for w in words).lower()
        if name == "icacls" and re.search(r"(?:everyone|todos|s-1-1-0):\(?[^ ]{0,20}[fm]\b", flat):
            self.sign("open_to_all", piece)
        asked = [w for k, w in enumerate(words) if not (k and SAVE_AS.fullmatch(words[k - 1].value))]
        if "asks" in signs and any(w.inner or w.raw[:1] != "'" and IN_ADDRESS.search(w.value) for w in asked):
            self.sign("send", piece)  # what goes in an address reaches whoever is at the other end
        # A value that can't be seen could be one more option. Between quotes, it only matters in some commands.
        risky = entry.get("risk") == "change" or entry.get("options") or entry.get("subcommands")
        if risky and name not in ("echo", "true") and any(
                w.unknown and re.match(r"[$%`]", w.value) and (w.raw[:1] not in "'\"" or _delicate(entry))
                for w in targets):
            self.sign("variable", piece)
        if name == "xargs" and piece["inside"] and _delicate(self._entry(piece["inside"][-1]["name"], "bash")[0]):
            self.sign("variable", piece)
        if piece["name"] in ("for", "select", "export", "declare", "local", "readonly", "read", "printf") and any(
                LOUD_SETTING.fullmatch(re.split(r"\+?=", w.value)[0]) for w in words):
            self.sign("setting", piece)
        if name == "new-object" and "download" not in signs and not any(
                w.value.lower() in QUIET_OBJECTS for w in words[:2]):
            self.sign("code", piece)
        if changes:
            self._places(piece, flat, words, name not in ("mount", "systemctl"))
            if set(flat.split()) & SWITCH_OFF and any(p in flat for p in PROTECTIONS):
                self.sign("security_off", piece)
            if "advfirewall" in flat and re.search(r"\bstate off\b", flat) or "opmode" in flat and "disable" in flat:
                self.sign("security_off", piece)
        if name == "sc" and "config" in flat and "disabled" in flat and any(p in flat for p in PROTECTIONS):
            self.sign("security_off", piece)
        if name in ("echo", "cd", "get-location") and targets:
            piece["literal"] = " ".join(w.value for w in targets)
        if "decode" in signs:
            received = step.received if step else ""
            for text in (before[-1]["literal"] if before else "", received, flat):
                piece["hidden"] = piece["hidden"] or _decode(text or "") or ""

    def _places(self, piece, flat, words, disks):
        """Places where writing has consequences."""
        if any(p in flat for p in STARTS_ALONE):
            self.sign("persistence", piece)
        if disks and any(DISK.fullmatch(w.value) for w in words):
            self.sign("wipe", piece)

    def _checks(self, piece, words):
        """Signs in the text itself, whatever the command is."""
        flat = " ".join(w.value for w in words)
        lower = flat.lower()
        if "frombase64string" in lower:
            self.sign("encoded", piece)
            piece["hidden"] = _decode(flat) or ""
            if piece["hidden"]:
                piece["inside"] += self.read(piece["hidden"], "powershell", MAX_DEPTH - 2)
        if any(d in lower for d in DOWNLOADS):
            self.sign("download", piece)
        if "[scriptblock]::create" in lower or ".invokescript(" in lower:
            self.sign("download_run" if any("download" in w.signs for w in words) or "download" in piece["signs"]
                      else "runs_text", piece)
        if any(b in lower for b in BUILT_TEXT):
            self.sign("odd", piece)
        if "/dev/tcp/" in lower or "/dev/udp/" in lower or "net.sockets.tcpclient" in lower:
            self.sign("remote_control", piece)
        if any(d in lower for d in DISARMS):
            self.sign("security_off", piece)
        if "[$(" in flat or "[`" in flat:  # test -v 'a[$(command)]' runs it, even between quotes
            self.sign("runs_text", piece)
        if any(s in lower for s in SECRETS):
            self.sign("secrets", piece)
        for m in ADDRESS.finditer(flat):
            self._host(m[1], piece)

    def _host(self, host, piece):
        if "@" in host:
            self.sign("strange_address", piece)  # https://google.com@other.com goes to other.com
            host = host.rpartition("@")[2]
        host = host.split(":")[0].lower()
        if any(ord(c) > 127 for c in host) or "xn--" in host:
            self.sign("strange_address", piece)
        try:
            if ipaddress.ip_address(host).is_global:
                self.sign("bare_ip", piece)
        except ValueError:
            pass
        if host and host not in self.hosts:
            self.hosts.append(host[:100])


def _delicate(entry):
    """Whether a word that can't be seen could make a command do something else."""
    return bool(entry) and any(k in entry for k in ("words", "subcommands", "runs", "risk")) or any(
        o.get("risk") == "change" or o.get("signs") or "runs" in o for o in (entry or {}).get("options", ()))


def _last(path):
    return re.split(r"[/\\]", path.rstrip("/\\"))[-1]


def _folder(path):
    return path[:len(path.rstrip("/\\")) - len(_last(path))]


def _decode(text):
    """The text hidden in base64, if there is any and it can be read."""
    for m in ENCODED_TEXT.finditer(text):
        piece = m[0].rstrip("=")
        piece = piece[:len(piece) - (len(piece) % 4 == 1)]
        try:
            data = base64.b64decode(piece + "=" * (-len(piece) % 4))
        except (binascii.Error, ValueError):
            continue
        for encoding in ("utf-16-le", "utf-8") if data[1:2] == b"\0" else ("utf-8",):
            try:
                result = data.decode(encoding)
            except UnicodeDecodeError:
                continue
            if all(c.isprintable() or c in "\r\n\t" for c in result):
                return result
    return None


# ---------- which console is it for, and tricks with letters ----------

PROMPTS = ((re.compile(r"^[ \t]*PS [A-Za-z]:\\[^>\n]{0,200}> ?", re.M), "powershell"),
           (re.compile(r"^[ \t]*[A-Za-z]:\\[^>|&\n]{0,200}>[ ]?(?=[\w@(])", re.M), "cmd"),
           (re.compile(r"^[ \t]*(?:[\w.-]{1,40}@[\w.-]{1,60}:[^$#\n]{0,100})?\$ (?=\S)", re.M), "bash"))
HINTS = {"powershell": re.compile(r"\$env:|\b(?:get|set|new|remove|invoke|start|stop|add)-[a-z]{3,}|"
                                  r"\biex\b|\birm\b|\biwr\b|"
                                  r"\$\w+ ?= ?|\[[A-Za-z.]{3,40}\]::| -[A-Z][a-z]{3,}", re.I),
         "cmd": re.compile(r"%\w+%| /[a-z](?=[ :]|$)|[a-z]:\\|\^[\w&|]|\\\\", re.I | re.M),
         "bash": re.compile(r"\bsudo\b|\$\(|~/|/dev/| --[a-z]|/(?:etc|usr|var|tmp|bin)/|\\\n|"
                            r" -[a-z]{2,4}(?= |$)|\./", re.M)}
CAPTCHA = re.compile(r"not a robot|captcha|human verification|verify (?:that )?you are (?:a )?human|\bi am human|"
                     r"verification (?:id|code|hash)|\bray id\b|cloudflare (?:id|verif)|soy un robot|eres un robot|"
                     r"verificaci[oó]n humana|eres humano|soy humano", re.I)
FORK_BOMB = re.compile(r"([\w:.]{1,20})\(\)\{\1\|\1&\};\1")
FIRST_WORD = re.compile(r"(?:^|[|;&\n(])[ \t]*(?:sudo[ \t]+)?([\w.%?-]{1,60})")


def _guess(text):
    """(console it is written for, whether it works in any of them)"""
    points = dict.fromkeys(("bash", "powershell", "cmd"), 0)
    home = {"bash": "linux", "powershell": "powershell", "cmd": "windows"}
    shared = False
    for m in list(FIRST_WORD.finditer(text))[:60]:
        name = re.sub(r"\.exe$", "", m[1].lower())
        for shell, file in home.items():
            if name in _catalog()[file]:
                points[shell] += 3 if shell != "powershell" or "-" in name else 1
        shared = shared or name in _catalog()["common"]
    for shell, hint in HINTS.items():
        points[shell] += min(sum(1 for _ in hint.finditer(text[:5000])), 4)
    if re.search(r"[;\n][ \t]{0,20}(?:then|do|fi|done)\b", text):
        points["bash"] += 6
    if re.match(r"\s*(?:powershell|pwsh|cmd)(?:\.exe)?\b", text, re.I):
        points["cmd"] += 6  # whatever comes after, this first line is for Windows
    if re.search(r"\b[A-Za-z]:\\", text):
        points["bash"] -= 4
        points["powershell"] += 1
    best = max(points, key=points.get)
    # Hard to tell: the others are worth a look too, in case they would do something else with it.
    others = [s for s in points if s != best and points[s] > points[best] - 3]
    return best, others, shared and not any(points.values())


def _letters(text, reader):
    """Takes out characters that can't be seen, and takes note of them."""
    result = []
    for k, c in enumerate(text):
        if c == "‍" and k and ord(text[k - 1]) > 0x2000:
            continue  # it joins two emojis
        kind = unicodedata.category(c)
        if kind in ("Cf", "Co", "Cn") or kind == "Cc" and c not in "\n\t" or c in "⠀ㅤᅟᅠ":
            reader.sign("strange_characters")
            continue
        if c in "–—―‘’“”" or kind == "Zs" and c != " ":
            reader.sign("typography")  # usual when copying from a page that makes text prettier
            c = " " if kind == "Zs" else c
        result.append(c)
    return "".join(result)


def look(text):
    """Everything that can be known about a command by reading it."""
    reader = Reader()
    whole = text
    text = text[:MAX_TEXT].replace("\r\n", "\n").lstrip("﻿").strip()
    if not text:
        return {"empty": True}
    if len(whole) >= MAX_TEXT:
        reader.sign("too_long")
    text = _letters(text, reader)
    if re.search(r"[ \t]{60}\S|\n{15}", text):
        reader.sign("gap")
    if FORK_BOMB.search(re.sub(r"\s+", "", text)):
        reader.sign("fork_bomb")
    shell = None
    for prompt, which in PROMPTS:
        if prompt.match(text):
            text, shell = prompt.sub("", text), which
            break
    guess, others, anywhere = _guess(text)
    others = [] if shell else others
    shell = shell or guess
    if shell == "powershell":  # it takes typographic dashes and quotes as normal ones
        text = re.sub("[–—―]", "-", re.sub("[“”]", '"', re.sub("[‘’]", "'", text)))
    try:
        pieces = reader.read(text, shell)
    except RecursionError:
        pieces = []
        reader.sign("tangled")
    signs = reader.signs
    if not reader.changes and not _doubts(signs):
        for other in others:
            second = Reader()
            try:
                second.read(text, other)
            except RecursionError:
                continue
            if second.changes or _doubts(second.signs, CRITICAL):
                reader.sign("another_shell")
    if not _doubts(signs) and _unknown(pieces):
        reader.sign("unknown_option")
    runs_hidden = {"download_run", "encoded", "decode_run", "hidden_window"} & set(signs)
    if CAPTCHA.search(text) and (runs_hidden or reader.hosts) and (reader.changes or runs_hidden) \
            or "hidden_window" in signs and {"download_run", "encoded"} & set(signs) \
            or "hidden_page" in signs and reader.hosts:
        reader.sign("scam")
    return {"empty": False, "shell": "any" if anywhere else shell, "changes": reader.changes, "signs": list(signs),
            "hosts": reader.hosts, "pieces": pieces}


def _doubts(signs, which=CRITICAL + WARNING):
    return [s for s in signs if s in which and s not in NOT_A_DOUBT]


def _unknown(pieces):
    return any(not p["known"] or any(not x["known"] for x in p["parts"]) or _unknown(p["inside"]) for p in pieces)


# ---------- in words ----------

def _say(what, lang):
    return what[lang] if isinstance(what, dict) else t(lang, what)


def _short(text, limit=240):
    return text if len(text) <= limit else text[:limit - 1] + "…"


def _tell_piece(piece, lang):
    link = {"|": "command.link.pipe", "&&": "command.link.and", "||": "command.link.or"}.get(piece["link"])
    return {
        "code": _short(piece["code"]), "link": t(lang, link) if link else "", "name": piece["name"],
        "what": _say(piece["what"], lang), "known": piece["known"],
        "parts": [{"code": _short(p["code"]), "text": _say(p["what"], lang), "known": p["known"]}
                  for p in piece["parts"]],
        "hidden": _short(piece["hidden"], 2000),
        "inside": [_tell_piece(p, lang) for p in piece["inside"]],
    }


def tell(data, lang):
    """The verdict first, then the reasons, then piece by piece."""
    if data["empty"]:
        return {"empty": True, "intro": t(lang, "command.intro")}
    signs = data["signs"]
    reasons = [{"level": level, "text": t(lang, "command.sign." + s)}
               for level, names in (("critical", CRITICAL), ("warning", WARNING)) for s in names if s in signs
               and not (s == "delete" and "delete_many" in signs)]
    if "scam" in signs:
        level, key = "critical", "scam"
    elif _doubts(signs, CRITICAL):
        level, key = "critical", "critical"
    elif "delete" in signs or "delete_many" in signs:
        level, key = "warning", "deletes"
    elif "send" in signs:
        level, key = "warning", "sends"
    elif data["changes"]:
        level, key = "warning", "changes"
    elif _doubts(signs):
        level, key = "warning", "unknown"
    else:
        level, key = "ok", "looks" if data["pieces"] else "nothing"
    hosts = ", ".join(data["hosts"][:8]) + ("…" if len(data["hosts"]) > 8 else "")
    return {
        "empty": False,
        "language": t(lang, "command.shell." + data["shell"]),
        "verdict": {"level": level, "title": t(lang, "command.verdict." + key),
                    "detail": t(lang, f"command.verdict.{key}.detail")},
        "reasons": reasons,
        "hosts": t(lang, "command.hosts", hosts=hosts) if hosts else "",
        "pieces": [_tell_piece(p, lang) for p in data["pieces"]],
        "notice": t(lang, "command.notice"),
    }


# ---------- console ----------

def ask(lang):
    """Reads the command without passing through the console, which could run part of it."""
    if sys.stdin is None:
        return ""
    if not sys.stdin.isatty():
        return sys.stdin.read(MAX_TEXT)
    paragraph(t(lang, "command.paste"))
    lines = []
    try:
        while True:
            line = input("> " if not lines else "  ")
            if not line.strip() and lines:
                break
            lines.append(line)
    except EOFError:
        pass
    print()
    return "\n".join(lines)


def show(told, lang, everything=False):
    if told["empty"]:
        told = tell(look(ask(lang)), lang)
        if told["empty"]:
            return paragraph(told["intro"])
    verdict = told["verdict"]
    print(f"{mark(verdict['level'])}  {bold(verdict['title'])}")
    paragraph(verdict["detail"], 4)
    for reason in told["reasons"]:
        print()
        paragraph(("!! " if reason["level"] == "critical" else "!  ") + reason["text"], 4)
    if told["hosts"]:
        print()
        paragraph(told["hosts"], 4)
    print("\n" + bold(t(lang, "command.pieces")) + "  " + told["language"])
    for piece in told["pieces"]:
        print()
        _show_piece(piece, lang, 2)
    print()
    paragraph(told["notice"])


def _show_piece(piece, lang, margin):
    if piece["link"]:
        paragraph(piece["link"], margin)
    print(" " * margin + bold(_short(" ".join(piece["code"].split()), 90)))
    paragraph(piece["what"], margin + 2)
    for part in piece["parts"]:
        paragraph(f"{_short(' '.join(part['code'].split()), 60)}  {part['text']}", margin + 4)
    if piece["hidden"]:
        paragraph(t(lang, "command.hidden") + " " + " ".join(piece["hidden"].split()), margin + 2)
    if piece["inside"]:
        paragraph(t(lang, "command.inside"), margin + 2)
        for inner in piece["inside"]:
            _show_piece(inner, lang, min(margin + 4, 20))
