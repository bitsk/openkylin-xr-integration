#!/usr/bin/python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the real system Polkit authority in a disposable, local active login."""
import json
import os
import socket
import subprocess
import sys
import uuid

import dbus
from dbus.mainloop.glib import DBusGMainLoop
from gi.repository import GLib

AUTH = "org.freedesktop.PolicyKit1"
PATH = "/org/openkylin/XR/AuthenticationAgent"
ACTION = "org.freedesktop.policykit.exec"


def requester():
    DBusGMainLoop(set_as_default=True)
    bus = dbus.SystemBus()
    authority = dbus.Interface(bus.get_object(AUTH, "/org/freedesktop/PolicyKit1/Authority"), AUTH + ".Authority")
    loop = GLib.MainLoop()
    result = []
    cancel_id = str(uuid.uuid4())

    def completed(reply):
        result.append("authorized" if reply[0] else "denied")
        loop.quit()

    def failed(error):
        result.append(error.get_dbus_name())
        loop.quit()

    def cancel(fd, condition):
        if os.read(fd, 1) == b"c":
            authority.CancelCheckAuthorization(cancel_id)
        return GLib.SOURCE_REMOVE

    GLib.io_add_watch(0, GLib.IO_IN, cancel)
    authority.CheckAuthorization(("system-bus-name", {"name": bus.get_unique_name()}), ACTION,
                                 dbus.Dictionary(signature="ss"), dbus.UInt32(1), cancel_id,
                                 reply_handler=completed, error_handler=failed, timeout=30)
    loop.run()
    print(result[0], flush=True)


def run(binary):
    channel, child = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
    channel.settimeout(30)
    def read():
        packet = channel.recv(8192)
        if not packet:
            raise RuntimeError("agent closed the inherited channel")
        return json.loads(packet)
    def send(command, nonce):
        channel.sendall(json.dumps(dict(command=command, nonce=nonce)).encode())

    with subprocess.Popen([sys.executable, binary, "--channel-fd", str(child.fileno())],
                          pass_fds=(child.fileno(),)) as agent:
        child.close()
        try:
            registered = read()
            assert registered["event"] == "registered"
            print("POLKIT_REGISTERED local_active_seat=true", flush=True)
            bus = dbus.SystemBus()
            fake = dbus.Interface(bus.get_object(registered["bus_name"], PATH, introspect=False), AUTH + ".AuthenticationAgent")
            try:
                fake.CancelAuthentication("not-an-authority-cookie")
            except dbus.DBusException as error:
                assert error.get_dbus_name() == "org.freedesktop.DBus.Error.AccessDenied", error
                print("POLKIT_FOREIGN_CANCEL access_denied=true", flush=True)
            else:
                raise AssertionError("foreign authority callback accepted")
            previous = None
            for mode in ("operator", "authority", "subject-exit"):
                with subprocess.Popen([sys.executable, __file__, "--request"], stdin=subprocess.PIPE,
                                      stdout=subprocess.PIPE, text=True) as app:
                    try:
                        challenge = read()
                        assert challenge["event"] == "challenge", challenge
                        assert challenge["action"] == ACTION and challenge["subject_pid"] == app.pid
                        assert challenge["subject_uid"] == os.getuid() and challenge["session"] == registered["session"]
                        assert challenge["identities"] and "cookie" not in challenge
                        nonce = challenge["nonce"]
                        assert len(nonce) >= 32 and nonce != previous
                        send("approve", nonce)
                        assert read() == {"event": "rejected", "reason": "unsupported-command"}
                        send("cancel", previous or "unknown")
                        assert read() == {"event": "rejected", "reason": "unknown-challenge"}
                        if mode == "operator":
                            send("cancel", nonce)
                        elif mode == "subject-exit":
                            app.kill()
                        else:
                            app.stdin.write("c")
                            app.stdin.flush()
                        retired = read()
                        expected = ("subject-exited", "authority-cancelled") if mode == "subject-exit" else (mode+"-cancelled",)
                        assert retired["event"] == "cancelled" and retired["nonce"] == nonce and retired["reason"] in expected, retired
                        out, _ = app.communicate(timeout=10)
                        if mode == "subject-exit":
                            assert app.returncode == -9
                        else:
                            assert app.returncode == 0 and out.strip() in ("denied", AUTH+".Error.Cancelled"), out
                        previous = nonce
                        print("POLKIT_CHALLENGE mode=" + mode +
                              " subject_action_bound=true fresh_nonce=true self_approval=rejected authorization=false",
                              flush=True)
                    finally:
                        if app.poll() is None:
                            app.kill()
        finally:
            channel.close()
            try:
                agent.wait(timeout=10)
            except subprocess.TimeoutExpired:
                agent.kill()
                agent.wait()
        assert agent.returncode == 0


if __name__ == "__main__":
    if sys.argv[1:] == ["--request"]:
        requester()
    else:
        run(sys.argv[1])
