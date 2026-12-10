"""The tray speaks D-Bus; checked on a private test bus with a fake watcher,
so nothing reaches the maintainer's session."""

import sys
import time

import pytest

if not sys.platform.startswith("linux"):
    pytest.skip("the tray is a Linux desktop protocol (D88)", allow_module_level=True)
gi = pytest.importorskip("gi")
from gi.repository import Gio, GLib  # noqa: E402

from arboretum.gui import tray  # noqa: E402

WATCHER_XML = """
<node><interface name="org.kde.StatusNotifierWatcher">
  <method name="RegisterStatusNotifierItem"><arg name="service" type="s" direction="in"/></method>
</interface></node>
"""


def spin(cond, timeout=5.0):
    ctx = GLib.MainContext.default()
    end = time.monotonic() + timeout
    while not cond() and time.monotonic() < end:
        ctx.iteration(False)
        time.sleep(0.005)
    return cond()


@pytest.fixture
def bus():
    test_bus = Gio.TestDBus.new(Gio.TestDBusFlags.NONE)
    test_bus.up()
    conn = Gio.DBusConnection.new_for_address_sync(
        test_bus.get_bus_address(),
        Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION,
        None, None)
    yield conn
    conn.close_sync(None)
    test_bus.down()


def fake_watcher(conn, seen):
    info = Gio.DBusNodeInfo.new_for_xml(WATCHER_XML).interfaces[0]

    def call(_c, _sender, _path, _iface, _method, params, invocation):
        seen.append(params.unpack()[0])
        invocation.return_value(None)
    reg = conn.register_object_with_closures2(tray.WATCHER_PATH, info, call, None, None)
    owned = []
    Gio.bus_own_name_on_connection(conn, tray.WATCHER, Gio.BusNameOwnerFlags.NONE,
                                   lambda *_a: owned.append(1), None)
    assert spin(lambda: owned)
    return reg


def call(conn, name, path, iface, method, args, reply):
    # Async and spun: the item answers on this same main loop.
    out = []
    conn.call(name, path, iface, method, args, GLib.VariantType(reply), Gio.DBusCallFlags.NONE, 2000,
              None, lambda c, r: out.append(c.call_finish(r)))
    assert spin(lambda: out)
    return out[0].unpack()


def test_tray_registers_when_the_watcher_appears_and_runs_menu_items(bus):
    clicks = []
    t = tray.Tray("io.github.timemrah.Arboretum", "Arboretum", lambda: clicks.append("icon"),
                  [tray.MenuItem("Open", lambda: clicks.append("open")), tray.SEPARATOR,
                   tray.MenuItem("Quit", lambda: clicks.append("quit"))], bus=bus)
    seen = []
    fake_watcher(bus, seen)                   # comes up after the item: registers then
    assert spin(lambda: t.registered) and seen == [t.name]

    icon = call(bus, t.name, tray.ITEM_PATH, "org.freedesktop.DBus.Properties", "Get",
                GLib.Variant("(ss)", ("org.kde.StatusNotifierItem", "IconName")), "(v)")[0]
    assert icon == "io.github.timemrah.Arboretum"

    _rev, (root, _props, children) = call(bus, t.name, tray.MENU_PATH, "com.canonical.dbusmenu", "GetLayout",
                                          GLib.Variant("(iias)", (0, -1, [])), "(u(ia{sv}av))")
    assert root == 0
    assert [(c[0], c[1].get("label"), c[1].get("type")) for c in children] == [
        (1, "Open", None), (2, None, "separator"), (3, "Quit", None)]

    call(bus, t.name, tray.MENU_PATH, "com.canonical.dbusmenu", "Event",
         GLib.Variant("(isvu)", (3, "clicked", GLib.Variant("s", ""), 0)), "()")
    call(bus, t.name, tray.ITEM_PATH, "org.kde.StatusNotifierItem", "Activate",
         GLib.Variant("(ii)", (0, 0)), "()")
    assert spin(lambda: len(clicks) == 2) and clicks == ["quit", "icon"]
    t.close()
