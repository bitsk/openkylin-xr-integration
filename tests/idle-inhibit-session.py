#!/usr/bin/python3
"""Exercise the installed session inhibitor with two clients and a real logind."""
import os
import subprocess
import sys
import time

import dbus

bus = dbus.SessionBus()
manager = dbus.Interface(dbus.SystemBus().get_object("org.freedesktop.login1", "/org/freedesktop/login1"),
                         "org.freedesktop.login1.Manager")
first = dbus.bus.BusConnection(os.environ["DBUS_SESSION_BUS_ADDRESS"])
second = dbus.bus.BusConnection(os.environ["DBUS_SESSION_BUS_ADDRESS"])
name = "org.freedesktop.ScreenSaver"
label = "xr-inhibit-integration"
proc = subprocess.Popen([sys.argv[1]])
try:
    for attempt in range(100):
        if bus.name_has_owner(name):
            break
        if proc.poll() is not None:
            raise RuntimeError("ScreenSaver exited before acquiring its bus name")
        time.sleep(0.05)
    else:
        raise TimeoutError(name)

    def client(connection, path):
        return dbus.Interface(connection.get_object(name, path), name)

    def count():
        return sum(what == "idle" and who == label and mode == "block"
                   for what, who, why, mode, uid, pid in manager.ListInhibitors())

    def await_count(expected):
        for attempt in range(100):
            if count() == expected:
                return
            time.sleep(0.05)
        raise AssertionError((expected, count()))

    a = client(first, "/org/freedesktop/ScreenSaver")
    b = client(second, "/ScreenSaver")
    await_count(0)
    cookie = a.Inhibit(label, "presentation")
    another = b.Inhibit(label, "video")
    assert cookie != another
    await_count(2)
    try:
        b.UnInhibit(cookie)
    except dbus.DBusException as e:
        assert e.get_dbus_name() == "org.freedesktop.DBus.Error.AccessDenied", e
    else:
        raise AssertionError("Unrelated owner released an inhibitor")
    await_count(2)
    a.UnInhibit(cookie)
    await_count(1)
    second.close()
    await_count(0)
    print("LOGIN1_IDLE_LOCKS before=0 held=2 cross_owner=denied released=1 disconnected=0", flush=True)
finally:
    proc.terminate()
    proc.wait(timeout=10)
