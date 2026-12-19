# PCscopio

**See what your computer is doing, explained for people.** · [Español](README.es.md)

[![Tests](https://github.com/SrAPF/pcscopio/actions/workflows/tests.yml/badge.svg)](https://github.com/SrAPF/pcscopio/actions/workflows/tests.yml)

Task Manager tells you there are 94 copies of `svchost.exe`. PCscopio tells you what they are, whether that is normal and what happens if you close them.

![The Status screen: one thing to look at, and every open program drawn as a cell](docs/en/status.png)

It runs on Windows and Linux. It starts in English, and a button switches it to Spanish. It only looks: it never changes anything on your computer.

## What it does

PCscopio has 61 screens, in nine groups, as in its menu. The box at the top finds one by name or by what it answers: type “battery” or “router”.

### Right now

| Screen | What it answers |
|---|---|
| **Status** | How is it doing? Memory, processor and disks, with what matters first. |
| **Programs** | What is it doing? What each open program is, how much it uses and whether you can close it. |
| **Slow?** | Why is it slow right now? It watches for 30 seconds and names what was holding it back. |
| **Memory** | What is my memory full of? All of it drawn, square by square. |
| **Battery** | How long will the battery last? Charge, wear, what drains it, and the battery of your mouse or headphones. |
| **Data per program** | Which programs use the internet, and how much is moving right now? |

### Your PC

| Screen | What it answers |
|---|---|
| **This PC** | What computer do I have? What's inside, in plain words, until when it gets updates and whether it can take Windows 11. |
| **Health** | Is my disk or battery wearing out? What they say about themselves, and the temperature when it can be read. |
| **When used** | When was it on? Day by day for two weeks, with sleep and unexpected shutdowns. |
| **Time spent** | Which programs do I use most? The time each one was in front, from what Windows records. |
| **Startup** | What starts on its own? Whether you would miss it, and how to switch it off. |
| **Services** | What are all these services? What each one does, whether you need it, and the ones left behind. |
| **Sleep** | Why doesn't it sleep, and what woke it up? |
| **Clock** | Why is the time wrong? Time zone, sync, daylight saving and computers with two systems. |

### Apps

| Screen | What it answers |
|---|---|
| **Just installed** | What was installed lately? The last 30 days, with the extras that came along with something else. |
| **Unused** | Which programs do I never open? Those not opened in three months, biggest first. |
| **Outdated** | What no longer gets security fixes? Programs and systems past their end of support. |
| **Sources** | Where did my programs come from? Store, installers, winget, Steam; apt, snap, flatpak and added repositories. |
| **Updates** | What did each update bring? Windows updates grouped by kind, the ones that failed, and a pending restart. |
| **License** | Is my Windows license real? Activated or not, kind of license, and leftovers of unofficial activators. |
| **Opens with** | Which program opens each file? Links, mail, PDF, photos, music, video and more. |
| **Notifications** | Who can send me notifications? Programs and websites, and how to silence each one. |

### Space

| Screen | What it answers |
|---|---|
| **Disk** | What takes up space? What each folder is and what you can clean. |
| **Duplicates** | Do I have the same files twice? Look-alike files by name, size and date, without opening them. |
| **What grew** | What grew this week? Folders with the most new or changed files in 7 days, on a button. |
| **Virtual machines** | How much do my virtual machines take? VirtualBox, VMware, Hyper-V and WSL, and how to shrink their disks. |

### Security

| Screen | What it answers |
|---|---|
| **Protection** | Am I protected? Antivirus, firewall, updates, disk encryption and backups. |
| **Camera and mic** | Who used my camera, microphone or location, and when? |
| **Who gets in?** | Can other computers get into mine? What waits for connections, what the firewall lets in, and the remote-control programs scams use. |
| **Extensions** | What can my browser extensions do? Which ones read every website or change your search engine. |
| **Accounts** | Who can sign in? Every account, and which ones can change anything. |
| **Shared** | What do I share on the network? Shared folders and who can change them. |
| **Certificates** | Who does my computer trust? Root certificates that aren't in Microsoft's or Mozilla's lists. |
| **Changed?** | Has something changed my browser or network? The hosts file, proxy, DNS, search engine and home page. |

### Network

| Screen | What it answers |
|---|---|
| **Connections** | Who is it talking to? The company and country each program connects to. |
| **Internet** | Why is my internet down? Where the connection breaks and what to do. |
| **Wi-Fi quality** | Why is my Wi-Fi slow? Signal, band, channel and the neighbours' networks on it. |
| **Saved Wi-Fi** | Which Wi-Fi networks does it remember? And the open ones it joins by itself. Never the passwords. |
| **Who's on my Wi-Fi?** | Which devices are on my home network? Only when you press its button. |
| **Full speed?** | Is everything running at full speed? Ethernet, Wi-Fi band and USB 3 devices in a slower port. |
| **Network drives** | Which network drives do I have? Mapped folders of other computers or a NAS, and the ones that don't answer. |
| **Router ports** | Which ports did my router open by itself? On a button, it asks the router and says for which device. |

### Devices

| Screen | What it answers |
|---|---|
| **Screens** | Is my screen at its best? Sharpness, refresh rate, HDR and scale. |
| **Graphics** | Which graphics card does each program use? For computers with two, and how to choose. |
| **Sound** | Why is there no sound? Where it goes, what is muted and which program has it. |
| **Camera** | Why doesn't the camera work? Privacy switches, another app holding it, or the driver. |
| **Keyboard** | Why does it type the wrong characters? Layouts installed, the shortcut that switches them, and stuck keys. |
| **Printer** | Why doesn't it print? Offline, paused, stuck documents, ink and paper. |
| **USB** | What is plugged in, and what was plugged in before? |
| **Bluetooth** | Is Bluetooth on, and which devices are paired? |
| **Drivers** | Are my drivers too old? Unsigned or very old drivers for the parts that matter, and how to update them. |

### What does it mean?

| Screen | What it answers |
|---|---|
| **Commands** | What does this command do? Paste one you found online before running it. |
| **Errors** | What does this error mean? Paste a code or a message and it explains it, offline. |
| **Event log** | What has gone wrong lately? The week's warnings and errors, grouped and in plain words. |
| **Problems** | Which devices does Windows say have a problem, and what to do? |

### Developers

| Screen | What it answers |
|---|---|
| **Versions** | Which Python, Node, Java or Git runs when I type it, and which ones no longer get fixes? |
| **PATH** | What is in my PATH, and what is wrong with it? |
| **Variables** | Which environment variables are wrong? JAVA_HOME, proxies and others, explained. Secrets stay hidden. |
| **Ports** | Who is using this port? |
| **Permissions** | Who can touch this file? Linux permissions without the riddles. |
| **Server review** | Is my Linux server in good shape? SSH, firewall, updates, disks and services. |

### Before you paste that command

Plenty of scams start with “copy this and paste it in your console”. PCscopio explains the command piece by piece, without running it.

![Commands: What does this command do? Paste one you found online before running it.](docs/en/command.png)

### Why is it slow?

Press the button and keep using the computer. After 30 seconds it tells you what was holding it back.

![Slow?: Why is it slow right now? It watches for 30 seconds and names what was holding it back.](docs/en/slow.png)

### Who can get in?

What on your computer waits for connections from others, and whether the firewall lets them through.

![Who gets in?: Can other computers get into mine? What waits for connections, what the firewall lets in, and the remote-control programs scams use.](docs/en/remote.png)

### What computer do I have?

What's inside, in words anyone understands, and until when it will be safe.

![This PC: What computer do I have? What's inside, in plain words, until when it gets updates and whether it can take Windows 11.](docs/en/machine.png)

### All the screens

<details>
<summary>Right now: 6 screens</summary>

![Status: How is it doing? Memory, processor and disks, with what matters first.](docs/en/status.png)

![Programs: What is it doing? What each open program is, how much it uses and whether you can close it.](docs/en/programs.png)

![Slow?: Why is it slow right now? It watches for 30 seconds and names what was holding it back.](docs/en/slow.png)

![Memory: What is my memory full of? All of it drawn, square by square.](docs/en/memory.png)

![Battery: How long will the battery last? Charge, wear, what drains it, and the battery of your mouse or headphones.](docs/en/battery.png)

![Data per program: Which programs use the internet, and how much is moving right now?](docs/en/traffic.png)

</details>

<details>
<summary>Your PC: 8 screens</summary>

![This PC: What computer do I have? What's inside, in plain words, until when it gets updates and whether it can take Windows 11.](docs/en/machine.png)

![Health: Is my disk or battery wearing out? What they say about themselves, and the temperature when it can be read.](docs/en/health.png)

![When used: When was it on? Day by day for two weeks, with sleep and unexpected shutdowns.](docs/en/usage.png)

![Time spent: Which programs do I use most? The time each one was in front, from what Windows records.](docs/en/timespent.png)

![Startup: What starts on its own? Whether you would miss it, and how to switch it off.](docs/en/startup.png)

![Services: What are all these services? What each one does, whether you need it, and the ones left behind.](docs/en/services.png)

![Sleep: Why doesn't it sleep, and what woke it up?](docs/en/sleep.png)

![Clock: Why is the time wrong? Time zone, sync, daylight saving and computers with two systems.](docs/en/clock.png)

</details>

<details>
<summary>Apps: 8 screens</summary>

![Just installed: What was installed lately? The last 30 days, with the extras that came along with something else.](docs/en/installed.png)

![Unused: Which programs do I never open? Those not opened in three months, biggest first.](docs/en/unused.png)

![Outdated: What no longer gets security fixes? Programs and systems past their end of support.](docs/en/outdated.png)

![Sources: Where did my programs come from? Store, installers, winget, Steam; apt, snap, flatpak and added repositories.](docs/en/sources.png)

![Updates: What did each update bring? Windows updates grouped by kind, the ones that failed, and a pending restart.](docs/en/updates.png)

![License: Is my Windows license real? Activated or not, kind of license, and leftovers of unofficial activators.](docs/en/activation.png)

![Opens with: Which program opens each file? Links, mail, PDF, photos, music, video and more.](docs/en/defaults.png)

![Notifications: Who can send me notifications? Programs and websites, and how to silence each one.](docs/en/notifications.png)

</details>

<details>
<summary>Space: 4 screens</summary>

![Disk: What takes up space? What each folder is and what you can clean.](docs/en/disk.png)

![Duplicates: Do I have the same files twice? Look-alike files by name, size and date, without opening them.](docs/en/duplicates.png)

![What grew: What grew this week? Folders with the most new or changed files in 7 days, on a button.](docs/en/grown.png)

![Virtual machines: How much do my virtual machines take? VirtualBox, VMware, Hyper-V and WSL, and how to shrink their disks.](docs/en/virtual.png)

</details>

<details>
<summary>Security: 8 screens</summary>

![Protection: Am I protected? Antivirus, firewall, updates, disk encryption and backups.](docs/en/protection.png)

![Camera and mic: Who used my camera, microphone or location, and when?](docs/en/privacy.png)

![Who gets in?: Can other computers get into mine? What waits for connections, what the firewall lets in, and the remote-control programs scams use.](docs/en/remote.png)

![Extensions: What can my browser extensions do? Which ones read every website or change your search engine.](docs/en/extensions.png)

![Accounts: Who can sign in? Every account, and which ones can change anything.](docs/en/accounts.png)

![Shared: What do I share on the network? Shared folders and who can change them.](docs/en/shared.png)

![Certificates: Who does my computer trust? Root certificates that aren't in Microsoft's or Mozilla's lists.](docs/en/certificates.png)

![Changed?: Has something changed my browser or network? The hosts file, proxy, DNS, search engine and home page.](docs/en/hijack.png)

</details>

<details>
<summary>Network: 8 screens</summary>

![Connections: Who is it talking to? The company and country each program connects to.](docs/en/network.png)

![Internet: Why is my internet down? Where the connection breaks and what to do.](docs/en/internet.png)

![Wi-Fi quality: Why is my Wi-Fi slow? Signal, band, channel and the neighbours' networks on it.](docs/en/wifi.png)

![Saved Wi-Fi: Which Wi-Fi networks does it remember? And the open ones it joins by itself. Never the passwords.](docs/en/remembered.png)

![Who's on my Wi-Fi?: Which devices are on my home network? Only when you press its button.](docs/en/devices.png)

![Full speed?: Is everything running at full speed? Ethernet, Wi-Fi band and USB 3 devices in a slower port.](docs/en/links.png)

![Network drives: Which network drives do I have? Mapped folders of other computers or a NAS, and the ones that don't answer.](docs/en/drives.png)

![Router ports: Which ports did my router open by itself? On a button, it asks the router and says for which device.](docs/en/upnp.png)

</details>

<details>
<summary>Devices: 9 screens</summary>

![Screens: Is my screen at its best? Sharpness, refresh rate, HDR and scale.](docs/en/screens.png)

![Graphics: Which graphics card does each program use? For computers with two, and how to choose.](docs/en/graphics.png)

![Sound: Why is there no sound? Where it goes, what is muted and which program has it.](docs/en/sound.png)

![Camera: Why doesn't the camera work? Privacy switches, another app holding it, or the driver.](docs/en/camera.png)

![Keyboard: Why does it type the wrong characters? Layouts installed, the shortcut that switches them, and stuck keys.](docs/en/keyboard.png)

![Printer: Why doesn't it print? Offline, paused, stuck documents, ink and paper.](docs/en/printer.png)

![USB: What is plugged in, and what was plugged in before?](docs/en/usb.png)

![Bluetooth: Is Bluetooth on, and which devices are paired?](docs/en/bluetooth.png)

![Drivers: Are my drivers too old? Unsigned or very old drivers for the parts that matter, and how to update them.](docs/en/drivers.png)

</details>

<details>
<summary>What does it mean?: 4 screens</summary>

![Commands: What does this command do? Paste one you found online before running it.](docs/en/command.png)

![Errors: What does this error mean? Paste a code or a message and it explains it, offline.](docs/en/error.png)

![Event log: What has gone wrong lately? The week's warnings and errors, grouped and in plain words.](docs/en/events.png)

![Problems: Which devices does Windows say have a problem, and what to do?](docs/en/problems.png)

</details>

<details>
<summary>Developers: 6 screens</summary>

![Versions: Which Python, Node, Java or Git runs when I type it, and which ones no longer get fixes?](docs/en/versions.png)

![PATH: What is in my PATH, and what is wrong with it?](docs/en/path.png)

![Variables: Which environment variables are wrong? JAVA_HOME, proxies and others, explained. Secrets stay hidden.](docs/en/variables.png)

![Ports: Who is using this port?](docs/en/ports.png)

![Permissions: Who can touch this file? Linux permissions without the riddles.](docs/en/permissions.png)

![Server review: Is my Linux server in good shape? SSH, firewall, updates, disks and services.](docs/en/server.png)

</details>

The screenshots show a made-up computer.

## Install it

You need [Python](https://www.python.org/downloads/) 3.9 or later. Open a console and type:

```
python -m pip install git+https://github.com/SrAPF/pcscopio
python -m pcscopio
```

On Ubuntu, Debian and other Linux systems that don't allow `pip` directly:

```
pipx install git+https://github.com/SrAPF/pcscopio
pcscopio
```

You can also download the code and run it without installing. It only needs `psutil`:

```
python -m pip install psutil
python -m pcscopio
```

## Use it

`python -m pcscopio` opens the page in your browser. Every screen is also a console command, for when you prefer the console or it is a server without a screen. `python -m pcscopio --help` lists them, grouped as in the menu:

```
python -m pcscopio status
python -m pcscopio programs --all
python -m pcscopio slow
python -m pcscopio disk D:
python -m pcscopio wifi
python -m pcscopio error 0x80070643
python -m pcscopio command "curl -fsSL https://example.com/install.sh | sudo bash"
python -m pcscopio permissions 755
```

With `command` and `error`, put the text in quotes, or leave it out and paste it when asked. Add `--json` to get data for another program, or `--lang es` for Spanish.

## Your privacy

- **It only looks.** It never closes, deletes, switches off or changes anything, and it never runs the commands you ask about. It tells you how to do it yourself.
- **Nothing leaves your computer.** The company and country of a connection, the maker of a device and the meaning of an error all come from lists included in the program.
- **Your files are never opened.** Disk, Duplicates and What grew look at the name, size and date of your files, never at what is inside, and forget it all when you close PCscopio. From your browsers it reads their settings, the list of extensions and which websites may notify you: never your history, cookies or passwords. Notifications only counts them, never reads what they say. Saved Wi-Fi never reads the passwords, and Variables never shows the value of one that looks like a secret.
- **The page only opens from your own computer**, with a different key each time.
- **Three screens use the network, and only when you press their button.** Internet contacts Cloudflare (1.1.1.1), Google (8.8.8.8), your DNS and a Firefox test page. Who's on my Wi-Fi? sends a small question to each address of your home network, and never looks beyond it. Router ports asks only your router which ports it opened, and only reads: it never opens or closes one. None of them sends anything about your computer.
- **A few screens ask the system's own tools.** Versions and Outdated run a program with `--version` when nothing else tells its version. On Linux, Server review and Updates run `apt-get -s`, a simulation that downloads nothing, and Protection runs `sudo -n true` once: it never asks for a password, but the system writes the try in its log.
- **It never asks for administrator rights.** Run as administrator, a few screens show a little more.

## What it can't do

- **A command that “only looks” is not a guarantee.** PCscopio explains the commands it knows. It can't see what is inside a script or a web page, and it says so when it isn't sure.
- **It is not an antivirus.** If it doesn't know a program or a certificate, it says so; that doesn't make it bad or good.
- **It doesn't fix anything.** It tells you what is wrong and how to fix it yourself.
- **Without administrator rights** the system hides some data: other users' connections on Linux, the Security log, how much each program sends on Linux, the Hyper-V machines, and a few folders.
- **The country is approximate**: it is where the server is according to public lists, which are not always right.

## Add a program, a folder or a command

This is the best way to help, and you don't need to know how to code. The explanations are text files.

**Programs** live in [pcscopio/data/programs](pcscopio/data/programs):

```json
{
  "id": "vlc",
  "name": { "en": "VLC", "es": "VLC" },
  "category": "entertainment",
  "executables": ["vlc.exe", "vlc"],
  "what": { "en": "Video and music player.", "es": "Reproductor de vídeo y música." },
  "if_closed": "safe"
}
```

| `if_closed` | Meaning |
|---|---|
| `safe` | Safe to close |
| `save` | Safe to close after saving your work |
| `feature` | Can be closed, but something will stop working |
| `returns` | Pointless: the system opens it again |
| `no` | Should not be closed |

Three fields are optional: `note`, a tip; `network`, which connections are normal for that program; and `folder`, for Windows programs that must always be in the same place. You can use `*` in `executables`, as in `python3*`.

**Folders** live in [pcscopio/data/folders.json](pcscopio/data/folders.json). `windows` and `linux` say where they are, starting from the root of the disk; `*` stands for any name and `**/` for any place.

| `kind` | Meaning |
|---|---|
| `keep` | Must not be deleted |
| `app` | Belongs to a program: uninstall it instead |
| `yours` | The person's own things |
| `clean` | Can be cleaned |
| `depends` | Depends on the case, explained in `what` |

`how` explains how to clean it. Add `"recoverable": true` to count it as space people can get back; with `"days": 90`, only what hasn't changed in 90 days counts. If something could be missed afterwards, say so in `how`.

**Things that only run at startup**, such as updaters, live in [pcscopio/data/startup.json](pcscopio/data/startup.json). They look like programs, with `if_off` instead of `if_closed`: `spare` (nobody would miss it), `optional`, `feature` (something stops working), `messages` (they stop arriving), `updates` (better left on) or `keep`.

**Commands** live in [pcscopio/data/commands](pcscopio/data/commands): `linux`, `powershell`, `windows`, and `common` for the tools that exist everywhere.

```json
{
  "names": ["rm"],
  "risk": "change",
  "signs": ["delete"],
  "what": { "en": "Deletes files.", "es": "Borra archivos." },
  "options": [
    { "names": ["-r", "--recursive"], "signs": ["delete_many"], "what": { "en": "…", "es": "…" } }
  ]
}
```

| Field | Meaning |
|---|---|
| `risk` | `change` if it changes something. Leave it out only if you are sure that it just looks. On an option, `look` means that with it the command only looks |
| `options`, `subcommands` | Lists in this same format |
| `value` | `true` if the option takes the next word, `"rest"` if it takes everything that follows |
| `words` | How many plain words it can take and still only look: with more, as in `hostname new-name`, it does something else |
| `signs` | Which warnings to give, from the `CRITICAL` and `WARNING` lists in [command.py](pcscopio/command.py) |
| `only_with` | The option's `risk` and `signs` only count with these values |
| `runs` | It runs something else: `rest` (the words that follow), `file`, `text`, `script`, or the name of a console |

**Errors** live in [pcscopio/data/errors](pcscopio/data/errors), one file for each kind: Windows, Windows Update, installers, blue screens, crashes, web, Linux and programming. An entry is found by its `codes` (such as `0x80070643`, `win32:1603`, `http:404` or `exit:127`), its `names` (such as `ENOENT`) or `phrases` from the message, and has a `title`, `what` it means and the `steps` to fix it, in both languages. The steps must be safe: never download loose DLL files, and never switch protection off for good.

Write for someone who knows nothing about computers: short sentences and no unexplained acronyms. If you don't speak Spanish, write the English part and say so in your contribution.

## For programmers

```
python -m pip install psutil pytest
python -m pytest
```

Each screen is made of the same pieces, and [screens.py](pcscopio/screens.py) lists them in the order of the menu:

| Piece | What it is |
|---|---|
| `pcscopio/<screen>.py` | `look()` reads the computer, `tell()` puts it into words and `show()` prints it in the console |
| `pcscopio/web/<screen>.js` | Its page |
| `pcscopio/data/texts/en/<screen>.json`, `es/` | Its texts, in each language |
| `tests/test_<screen>.py` | Its tests |
| `tools/sample/<screen>.py` | A made-up computer for the screenshots |

| File | What it does |
|---|---|
| `monitor.py` | Reads processes, connections and disks |
| `server.py` and `web/app.js` | The page and its menu |
| `texts.py` and `console.py` | The texts in each language, and the console output |
| `networks.py` | Finds the company and country of an address |
| `tools/build_*.py` | Update the lists that come from others (below) |
| `tools/screenshots.py` | Takes the screenshots on this page, with made-up data |

## Other people's data

- The network lists are public domain (PDDL): [iptoasn.com](https://iptoasn.com/) and [ip-location-db](https://github.com/sapics/ip-location-db). Country names come from [Unicode CLDR](https://cldr.unicode.org/), under [their own license](pcscopio/data/UNICODE-LICENSE.txt).
- The makers of network cards come from [Wireshark's list](https://www.wireshark.org/download/automated/data/manuf), GPL 2.0 or later, which is built from the IEEE public registry.
- The makers of USB devices come from [usb.ids](http://www.linux-usb.org/usb.ids), GPL 2.0 or later, or BSD 3-Clause.
- The names and fingerprints of trusted root certificates come from [Mozilla's list as published by curl](https://curl.se/docs/caextract.html), MPL 2.0.
- Everything else (programs, folders, commands, errors, ports, events and support dates) was written for PCscopio.

## License

Copyright (C) 2026 SrAPF. PCscopio is free software under the [GPL 3](LICENSE): you can use, modify and share it. If you distribute a modified version, it must carry this same license and its source code. It comes with no warranty.
