"""The agents view (D120): every open agent on the left, under its folder,
in place of the folder list. A click shows the agent's terminal at the right."""

from __future__ import annotations

from pathlib import Path

from gi.repository import Adw, Gtk, Pango

from arboretum import agents
from arboretum.gui.i18n import _
from arboretum.gui.terminal import AGENT_ICONS, AGENT_NAMES, Session


def state_text(session: Session) -> str:
    if session.child is not None:
        return _("Working") if session.running else _("Finished")
    if session.working is None:
        return ""
    return _("Working") if session.working else _("Waiting for you")


def is_working(session: Session) -> bool:
    return session.running if session.child is not None else bool(session.working)


def texts(session: Session, key: str) -> tuple[str, str]:
    """Title and subtitle of a row: what the conversation is about, then who
    leads it, its subfolder below the group's folder, and its state."""
    name = AGENT_NAMES[session.agent]
    topic = session.child.title if session.child is not None else session.topic
    below = session.path[len(key):].lstrip("/") if session.child is None else ""
    return topic or name, " · ".join(x for x in (name if topic else "", below, state_text(session)) if x)


class AgentList:
    """`view` is what the window shows; it calls `fill` on every change."""

    def __init__(self, win, back):
        self.win = win
        self._drawn = None
        self.box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18, margin_start=12, margin_end=12,
                           margin_top=6, margin_bottom=24, valign=Gtk.Align.START)
        scroll = Gtk.ScrolledWindow(child=self.box, vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        button = Gtk.Button(label=_("Show Folders"), halign=Gtk.Align.CENTER, css_classes=["pill"])
        button.connect("clicked", lambda *_a: back())
        empty = Adw.StatusPage(icon_name="arboretum-agents-symbolic", title=_("No agent is open"),
                               child=button,
                               description=_("Start Claude Code, Codex or OpenCode in a folder's terminal "
                                             "panel; it is listed here under that folder."))
        self.view = Gtk.Stack(transition_type=Gtk.StackTransitionType.NONE, vexpand=True)
        self.view.add_named(empty, "empty")
        self.view.add_named(scroll, "list")

    def fill(self) -> None:
        term = self.win.term
        shown = term.shown_item()
        groups = agents.by_folder(term.agent_units(), lambda s: s.opener)
        # Rebuilt only for a visible change, so a row is not replaced under
        # the pointer by every status refresh.
        drawn = [(key, term._mark_info(key)[:2],
                  [(s, depth, texts(s, key), is_working(s), s is shown) for s, depth in rows])
                 for key, rows in groups]
        if drawn == self._drawn:
            return
        self._drawn = drawn
        while (child := self.box.get_first_child()) is not None:
            self.box.remove(child)
        for key, (icon, classes), rows in drawn:
            self.box.append(self._group(key, icon, classes, rows))
        self.view.set_visible_child_name("list" if drawn else "empty")

    def _group(self, key: str, icon: str, classes: list[str], rows: list) -> Gtk.Widget:
        name = Path(key).name if key else Path(self.win.ws.cfg.root).name
        head = Gtk.Box(spacing=8, margin_bottom=6, tooltip_text=self.win.display_path(key))
        head.append(Gtk.Image(icon_name=icon, css_classes=[c for c in classes if c != "folder-mark"]))
        head.append(Gtk.Label(label=name, xalign=0, css_classes=["heading"]))
        # Folders of the same name are told apart by where they are.
        head.append(Gtk.Label(label=str(Path(key).parent) if "/" in key else "", xalign=0, hexpand=True,
                              css_classes=["caption", "dim-label"], ellipsize=Pango.EllipsizeMode.START))
        rows_box = Gtk.ListBox(css_classes=["boxed-list"], selection_mode=Gtk.SelectionMode.NONE,
                               activate_on_single_click=True)
        rows_box.connect("row-activated", lambda _l, row: self.win.show_agent(row.session))
        for row in rows:
            rows_box.append(self._row(*row))
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.append(head)
        box.append(rows_box)
        return box

    def _row(self, session: Session, depth: int, text: tuple[str, str], working: bool, shown: bool):
        row = Adw.ActionRow(activatable=True, use_markup=False, title=text[0], subtitle=text[1],
                            title_lines=1, subtitle_lines=1, tooltip_text=text[0])
        row.session = session
        if shown:
            row.add_css_class("current")        # as in the folder list (D79)
        row.add_prefix(Gtk.Image(icon_name=AGENT_ICONS[session.agent]))
        if depth:
            link = Gtk.Image(icon_name="arboretum-under-symbolic", margin_start=24 * (depth - 1) + 4,
                             css_classes=["agent-link", "running"] if working else ["agent-link"])
            row.add_prefix(link)
        if working:
            row.add_suffix(Adw.Spinner(valign=Gtk.Align.CENTER))
        close = Gtk.Button(icon_name="window-close-symbolic", valign=Gtk.Align.CENTER,
                           css_classes=["flat", "circular"],
                           tooltip_text=_("Close Tab (the agent keeps running)") if session.running
                           else _("Close Terminal"))
        close.connect("clicked", lambda *_a: self.win.term._ask_close(session))
        row.add_suffix(close)
        return row
