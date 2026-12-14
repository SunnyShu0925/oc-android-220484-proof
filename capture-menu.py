#!/usr/bin/env python3
"""Capture the Android Chat actions menu for PR 220992 on the running emulator.

Runs the debug build in the screenshot-fixture Chat scene, opens the Chat
actions menu, and captures the menu at English/German locales and default/200%
font scale. Every frame writes the raw PNG plus the UIAutomator tree so the
reviewer can read the rendered label text next to the pixels.
"""

import pathlib
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

adb, serial, destination = sys.argv[1:]
out = pathlib.Path(destination)
out.mkdir(parents=True, exist_ok=True)
package = "ai.openclaw.app.debug"
activity = f"{package}/ai.openclaw.app.MainActivity"


def run(*args, check=True):
    return subprocess.run(
        [adb, "-s", serial, *args], capture_output=True, text=True, check=check
    )


def sh(*args):
    return run("shell", *args).stdout


def dump_tree(path):
    raw = run("exec-out", "uiautomator", "dump", "/dev/tty", check=False).stdout
    path.write_text(raw)
    if "<?xml" not in raw or "</hierarchy>" not in raw:
        return None
    xml = raw[raw.index("<?xml"): raw.rindex("</hierarchy>") + len("</hierarchy>")]
    try:
        return ET.fromstring(xml)
    except ET.ParseError:
        return None


def find(root, label):
    for node in root.iter("node"):
        if label in (node.get("text"), node.get("content-desc")):
            return node
    return None


def wait_for(label, timeout=90):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        root = dump_tree(out / "last-ui-dump.xml")
        node = find(root, label) if root is not None else None
        if node is not None:
            return node
        time.sleep(0.5)
    raise RuntimeError(f"timed out waiting for {label!r}")


def tap(node):
    left, top, right, bottom = map(int, re.findall(r"\d+", node.get("bounds")))
    sh("input", "tap", str((left + right) // 2), str((top + bottom) // 2))


def set_locale(tag):
    # A full locale change reboots the framework; the emulator keeps the AVD state.
    sh("setprop", "persist.sys.locale", tag)
    sh("setprop", "persist.sys.language", tag.split("-")[0])
    sh("setprop", "persist.sys.region", tag.split("-")[-1] if "-" in tag else "")
    sh("am", "broadcast", "-a", "android.intent.action.LOCALE_CHANGED")
    time.sleep(3)


def set_font_scale(scale):
    sh("settings", "put", "system", "font_scale", str(scale))
    sh("am", "broadcast", "-a", "android.intent.action.CONFIGURATION_CHANGED")
    time.sleep(3)


def open_menu():
    sh("am", "force-stop", package)
    sh("input", "keyevent", "224")
    sh("wm", "dismiss-keyguard")
    run(
        "shell", "am", "start", "-W", "-n", activity,
        "--ez", "openclaw.screenshotMode", "true",
        "--es", "openclaw.screenshotScene", "chat",
    )
    # The Chat scene settles on the rendered Mermaid diagram.
    wait_for("Mermaid diagram")
    time.sleep(1.5)
    tap(wait_for("Chat actions"))
    time.sleep(1.5)


def capture(name):
    raw = out / f"{name}.png"
    with open(raw, "wb") as handle:
        subprocess.run(
            [adb, "-s", serial, "exec-out", "screencap", "-p"],
            stdout=handle, check=True,
        )
    dump_tree(out / f"{name}.xml")
    print(f"captured {raw}")


cases = [
    ("en-default", "en-US", "1.0"),
    ("en-200", "en-US", "2.0"),
    ("de-default", "de-DE", "1.0"),
    ("de-200", "de-DE", "2.0"),
]

for name, locale, font in cases:
    set_locale(locale)
    set_font_scale(font)
    open_menu()
    capture(name)

# Report the rendered worktree row text from the final tree of each frame.
for name, _, _ in cases:
    tree = out / f"{name}.xml"
    text = tree.read_text() if tree.exists() else ""
    matches = [
        value for value in re.findall(r'(?:text|content-desc)="([^"]*)"', text)
        if "orktree" in value or "Chat" in value
    ]
    print(f"{name}: {sorted(set(matches))}")
