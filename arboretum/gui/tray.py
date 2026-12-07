"""Top bar icon (D50): a StatusNotifierItem with a com.canonical.dbusmenu menu,
spoken over D-Bus with Gio alone.

GTK4 has no tray API and libayatana-appindicator is GTK3 only, so the two
small protocols are served here directly. GNOME shows the icon through the
"AppIndicator and KStatusNotifierItem Support" extension; without a host the
icon simply does not appear and the app keeps working. When a host comes up
later (extension turned on), the item registers then."""

from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import dataclass

from gi.repository import Gio, GLib

WATCHER = "org.kde.StatusNotifierWatcher"
WATCHER_PATH = "/StatusNotifierWatcher"
ITEM_PATH = "/StatusNotifierItem"
MENU_PATH = "/MenuBar"

ITEM_XML = """
<node>
  <interface name="org.kde.StatusNotifierItem">
    <property name="Category" type="s" access="read"/>
    <property name="Id" type="s" access="read"/>
    <property name="Title" type="s" access="read"/>
    <property name="Status" type="s" access="read"/>
    <property name="IconName" type="s" access="read"/>
    <property name="IconThemePath" type="s" access="read"/>
    <property name="ToolTip" type="(sa(iiay)ss)" access="read"/>
    <property name="ItemIsMenu" type="b" access="read"/>
    <property name="Menu" type="o" access="read"/>
    <method name="ContextMenu">
      <arg name="x" type="i" direction="in"/><arg name="y" type="i" direction="in"/>
    </method>
    <method name="Activate">
      <arg name="x" type="i" direction="in"/><arg name="y" type="i" direction="in"/>
    </method>
    <method name="SecondaryActivate">
      <arg name="x" type="i" direction="in"/><arg name="y" type="i" direction="in"/>
    </method>
    <method name="Scroll">
      <arg name="delta" type="i" direction="in"/>
      <arg name="orientation" type="s" direction="in"/>
    </method>
    <signal name="NewTitle"/>
    <signal name="NewIcon"/>
    <signal name="NewToolTip"/>
    <signal name="NewStatus"><arg name="status" type="s"/></signal>
  </interface>
</node>
"""

MENU_XML = """
<node>
  <interface name="com.canonical.dbusmenu">
    <property name="Version" type="u" access="read"/>
    <property name="TextDirection" type="s" access="read"/>
    <property name="Status" type="s" access="read"/>
    <property name="IconThemePath" type="as" access="read"/>
    <method name="GetLayout">
      <arg name="parentId" type="i" direction="in"/>
      <arg name="recursionDepth" type="i" direction="in"/>
      <arg name="propertyNames" type="as" direction="in"/>
      <arg name="revision" type="u" direction="out"/>
      <arg name="layout" type="(ia{sv}av)" direction="out"/>
    </method>
    <method name="GetGroupProperties">
      <arg name="ids" type="ai" direction="in"/>
      <arg name="propertyNames" type="as" direction="in"/>
      <arg name="properties" type="a(ia{sv})" direction="out"/>
    </method>
    <method name="GetProperty">
      <arg name="id" type="i" direction="in"/>
      <arg name="name" type="s" direction="in"/>
      <arg name="value" type="v" direction="out"/>
    </method>
    <method name="Event">
      <arg name="id" type="i" direction="in"/>
      <arg name="eventId" type="s" direction="in"/>
      <arg name="data" type="v" direction="in"/>
      <arg name="timestamp" type="u" direction="in"/>
    </method>
    <method name="EventGroup">
      <arg name="events" type="a(isvu)" direction="in"/>
      <arg name="idErrors" type="ai" direction="out"/>
    </method>
    <method name="AboutToShow">
      <arg name="id" type="i" direction="in"/>
      <arg name="needUpdate" type="b" direction="out"/>
    </method>
    <method name="AboutToShowGroup">
      <arg name="ids" type="ai" direction="in"/>
      <arg name="updatesNeeded" type="ai" direction="out"/>
      <arg name="idErrors" type="ai" direction="out"/>
    </method>
    <signal name="ItemsPropertiesUpdated">
      <arg type="a(ia{sv})"/><arg type="a(ias)"/>
    </signal>
    <signal name="LayoutUpdated"><arg type="u"/><arg type="i"/></signal>
    <signal name="ItemActivationRequested"><arg type="i"/><arg type="u"/></signal>
  </interface>
</node>
"""

SEPARATOR = None  # in a menu list: a separator line


@dataclass
class MenuItem:
    label: str
    callback: Callable[[], None]


def item_props(item: MenuItem | None) -> dict[str, GLib.Variant]:
    if item is None:
        return {"type": GLib.Variant("s", "separator")}
    return {"label": GLib.Variant("s", item.label), "enabled": GLib.Variant("b", True),
            "visible": GLib.Variant("b", True)}


def layout(items: list[MenuItem | None]) -> GLib.Variant:
    """The whole menu as dbusmenu's (ia{sv}av): root 0, items 1..n."""
    children = [GLib.Variant("(ia{sv}av)", (i + 1, item_props(it), []))
                for i, it in enumerate(items)]
    return GLib.Variant("(ia{sv}av)", (0, {"children-display": GLib.Variant("s", "submenu")},
                                       children))


class Tray:
    """Register with *bus* (the session bus by default) and keep registering
    whenever a StatusNotifierWatcher appears. *activate* runs on a click on
    the icon; *items* make its menu."""

    def __init__(self, icon: str, title: str, activate: Callable[[], None],
                 items: list[MenuItem | None], bus: Gio.DBusConnection | None = None):
        self.icon, self.title, self.activate, self.items = icon, title, activate, items
        self.bus = bus or Gio.bus_get_sync(Gio.BusType.SESSION, None)
        self.name = f"org.kde.StatusNotifierItem-{os.getpid()}-1"
        self.registered = False
        self._ids: list[int] = []
        item_info = Gio.DBusNodeInfo.new_for_xml(ITEM_XML).interfaces[0]
        menu_info = Gio.DBusNodeInfo.new_for_xml(MENU_XML).interfaces[0]
        for path, info, call, prop in ((ITEM_PATH, item_info, self._item_call, self._item_prop),
                                       (MENU_PATH, menu_info, self._menu_call, self._menu_prop)):
            self._ids.append(self.bus.register_object_with_closures2(path, info, call, prop, None))
        self._own = Gio.bus_own_name_on_connection(self.bus, self.name, Gio.BusNameOwnerFlags.NONE,
                                                   None, None)
        self._watch = Gio.bus_watch_name_on_connection(
            self.bus, WATCHER, Gio.BusNameWatcherFlags.NONE, self._watcher_up, self._watcher_down)

    def close(self) -> None:
        Gio.bus_unwatch_name(self._watch)
        Gio.bus_unown_name(self._own)
        for i in self._ids:
            self.bus.unregister_object(i)
        self._ids = []

    # ---- registration --------------------------------------------------

    def _watcher_up(self, _bus, _name, _owner) -> None:
        self.bus.call(WATCHER, WATCHER_PATH, WATCHER, "RegisterStatusNotifierItem",
                      GLib.Variant("(s)", (self.name,)), None, Gio.DBusCallFlags.NONE, -1, None,
                      self._registered)

    def _registered(self, bus, result) -> None:
        try:
            bus.call_finish(result)
            self.registered = True
        except GLib.Error:
            self.registered = False   # no icon this time; the app works on

    def _watcher_down(self, *_a) -> None:
        self.registered = False

    # ---- org.kde.StatusNotifierItem --------------------------------------

    def _item_prop(self, _conn, _sender, _path, _iface, prop):
        values = {
            "Category": GLib.Variant("s", "ApplicationStatus"),
            "Id": GLib.Variant("s", "arboretum"),
            "Title": GLib.Variant("s", self.title),
            "Status": GLib.Variant("s", "Active"),
            "IconName": GLib.Variant("s", self.icon),
            "IconThemePath": GLib.Variant("s", ""),
            "ToolTip": GLib.Variant("(sa(iiay)ss)", (self.icon, [], self.title, "")),
            "ItemIsMenu": GLib.Variant("b", False),
            "Menu": GLib.Variant("o", MENU_PATH),
        }
        return values.get(prop)

    def _item_call(self, _conn, _sender, _path, _iface, method, _params, invocation) -> None:
        if method in ("Activate", "SecondaryActivate"):
            GLib.idle_add(self._run, self.activate)
        invocation.return_value(None)

    # ---- com.canonical.dbusmenu ------------------------------------------

    def _menu_prop(self, _conn, _sender, _path, _iface, prop):
        return {"Version": GLib.Variant("u", 3), "TextDirection": GLib.Variant("s", "ltr"),
                "Status": GLib.Variant("s", "normal"),
                "IconThemePath": GLib.Variant("as", [])}.get(prop)

    def _props_of(self, item_id: int) -> dict[str, GLib.Variant]:
        if item_id == 0:
            return {"children-display": GLib.Variant("s", "submenu")}
        if 1 <= item_id <= len(self.items):
            return item_props(self.items[item_id - 1])
        return {}

    def _menu_call(self, _conn, _sender, _path, _iface, method, params, invocation) -> None:
        args = params.unpack()
        if method == "GetLayout":
            invocation.return_value(GLib.Variant.new_tuple(GLib.Variant("u", 1), layout(self.items)))
        elif method == "GetGroupProperties":
            ids = args[0] or list(range(len(self.items) + 1))
            invocation.return_value(GLib.Variant("(a(ia{sv}))", ([(i, self._props_of(i)) for i in ids],)))
        elif method == "GetProperty":
            invocation.return_value(GLib.Variant(
                "(v)", (self._props_of(args[0]).get(args[1], GLib.Variant("s", "")),)))
        elif method == "Event":
            self._event(args[0], args[1])
            invocation.return_value(None)
        elif method == "EventGroup":
            for item_id, event, _data, _ts in args[0]:
                self._event(item_id, event)
            invocation.return_value(GLib.Variant("(ai)", ([],)))
        elif method == "AboutToShow":
            invocation.return_value(GLib.Variant("(b)", (False,)))
        elif method == "AboutToShowGroup":
            invocation.return_value(GLib.Variant("(aiai)", ([], [])))
        else:
            invocation.return_dbus_error("org.freedesktop.DBus.Error.UnknownMethod", method)

    def _event(self, item_id: int, event: str) -> None:
        if event == "clicked" and 1 <= item_id <= len(self.items):
            item = self.items[item_id - 1]
            if item is not None:
                GLib.idle_add(self._run, item.callback)

    @staticmethod
    def _run(fn) -> bool:
        fn()
        return GLib.SOURCE_REMOVE
