"""Plan limits of the coding agents, one card each, under the folder list (D113)."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from datetime import datetime

from gi.repository import GLib, Gtk, Pango

from arboretum.gui import labels
from arboretum.gui.i18n import _
from arboretum.quota import AGENTS, Quota, QuotaError
from arboretum.workspace import Workspace

NAMES = {"claude": "Claude", "codex": "Codex", "opencode": "OpenCode"}
REFRESH_SECONDS = 5 * 60
FRESH_SECONDS = 60          # coming back to the window does not ask again sooner


class _FirstThatFits(Gtk.LayoutManager):
    """Shows only the first child the width has room for, else the last.
    (Adw.Squeezer does this but is deprecated; Adw.BreakpointBin wants a fixed
    width, and this one depends on how many limits the agents report.)"""

    def do_get_request_mode(self, _widget) -> Gtk.SizeRequestMode:
        return Gtk.SizeRequestMode.CONSTANT_SIZE

    def do_measure(self, widget, orientation, _for_size) -> tuple[int, int, int, int]:
        sizes = [child.measure(orientation, -1)[:2] for child in widget]
        if orientation == Gtk.Orientation.HORIZONTAL:
            return min(s[0] for s in sizes), max(s[1] for s in sizes), -1, -1
        # The tallest form's height for all: the line keeps still on a switch.
        return max(s[0] for s in sizes), max(s[1] for s in sizes), -1, -1

    def do_allocate(self, widget, width, height, _baseline) -> None:
        children = list(widget)
        chosen = next((c for c in children if c.measure(Gtk.Orientation.HORIZONTAL, -1)[0] <= width),
                      children[-1])
        for child in children:
            child.set_child_visible(child is chosen)
        chosen.allocate(width, height, -1, None)


class _Card(Gtk.Box):
    def __init__(self, agent: str) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8, hexpand=True,
                         css_classes=["quota-card"])
        # The same reading on one line, for the folded panel (D114).
        # As bars where the width allows, else as numbers alone (D117).
        self.brief_bars, self.brief_numbers = (
            Gtk.Box(spacing=6, hexpand=True, css_classes=["quota-brief"]),
            Gtk.Box(spacing=4, css_classes=["quota-brief"]))
        self.briefs = (self.brief_bars, self.brief_numbers)
        self.bars_body, self.numbers_body = Gtk.Box(spacing=4, hexpand=True), Gtk.Box(spacing=4)
        for brief, body in zip(self.briefs, (self.bars_body, self.numbers_body), strict=True):
            brief.append(Gtk.Image(icon_name=f"arboretum-{agent}"))
            brief.append(body)
        self.agent = agent
        self.quota: Quota | None = None
        self.read_at: datetime | None = None
        self.head = head = Gtk.Box(spacing=6)
        head.append(Gtk.Image(icon_name=f"arboretum-{agent}"))
        head.append(Gtk.Label(label=NAMES[agent], xalign=0, css_classes=["heading"],
                              ellipsize=Pango.EllipsizeMode.END))
        self.append(head)
        self.body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.append(self.body)
        self._note(_("Reading…"), "…")

    def _clear(self) -> None:
        for body in (self.body, self.bars_body, self.numbers_body):
            while (child := body.get_first_child()) is not None:
                body.remove(child)

    def _note(self, text: str, short: str = "–") -> None:
        self._clear()
        for body in (self.bars_body, self.numbers_body):
            body.append(Gtk.Label(label=short, css_classes=["dim-label"]))
        for brief in self.briefs:
            brief.set_tooltip_text(f"{NAMES[self.agent]}: {text}")
        self.body.append(Gtk.Label(label=text, xalign=0, wrap=True, css_classes=["caption", "dim-label"]))

    def show_quota(self, quota: Quota) -> None:
        self.quota, self.read_at = quota, datetime.now()
        for widget in (self, *self.briefs):
            widget.set_visible(quota.installed)
            widget.remove_css_class("stale")
        if not quota.meters:
            self._note(_("No plan limits: not signed in, or paid per use"))
            self.set_tooltip_text(None)
            return
        self._clear()
        for meter in quota.meters:
            self.body.append(self._meter(meter))
            self.bars_body.append(self._brief_bar(meter))
            self.numbers_body.append(Gtk.Label(
                label=_("{n}%").format(n=meter.percent),
                css_classes=["quota-meter", labels.quota_level(meter.percent), "quota-used", "numeric"]))
        self._tip()

    def show_failure(self) -> None:
        """Keep the last numbers, dimmed: old is more use than nothing."""
        if self.quota is None or not self.quota.meters:
            self._note(_("Could not be read"))
            return
        for widget in (self, *self.briefs):
            widget.add_css_class("stale")
        self._tip()

    def _tip(self) -> None:
        now = datetime.now()
        lines = [labels.quota_tip(m, now) for m in self.quota.meters]
        lines.append(_("Read at {time}").format(time=self.read_at.strftime("%H:%M")))
        self.set_tooltip_text("\n".join(lines))
        for brief in self.briefs:
            brief.set_tooltip_text("\n".join([NAMES[self.agent], *lines]))

    @staticmethod
    def _brief_bar(meter) -> Gtk.Widget:
        """The percentage written inside its bar."""
        bar = Gtk.ProgressBar(fraction=meter.percent / 100, hexpand=True)
        over = Gtk.Overlay(child=bar, hexpand=True, valign=Gtk.Align.CENTER,
                           css_classes=["quota-meter", "quota-bar", labels.quota_level(meter.percent)])
        number = Gtk.Label(label=_("{n}%").format(n=meter.percent), halign=Gtk.Align.CENTER,
                           valign=Gtk.Align.CENTER, css_classes=["caption", "numeric"])
        over.add_overlay(number)
        over.set_measure_overlay(number, True)      # a large text size widens the bar
        return over

    @staticmethod
    def _meter(meter) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4,
                      css_classes=["quota-meter", labels.quota_level(meter.percent)])
        line = Gtk.Box(spacing=6)
        line.append(Gtk.Label(label=labels.quota_window(meter.window), xalign=0, css_classes=["caption"]))
        # In a narrow window the reset time gives way first; the tooltip has it.
        line.append(Gtk.Label(label=labels.quota_reset(meter.resets_at, datetime.now()), xalign=0,
                              hexpand=True, ellipsize=Pango.EllipsizeMode.END,
                              css_classes=["caption", "dim-label", "numeric"]))
        line.append(Gtk.Label(label=_("{n}%").format(n=meter.percent), xalign=1,
                              css_classes=["quota-used", "numeric"]))
        box.append(line)
        box.append(Gtk.ProgressBar(fraction=meter.percent / 100))
        return box


FOLD_ROOM = 24             # what the fold button covers of the row under it


class QuotaPanel(Gtk.Box):
    """Asks only while its window is on screen: nobody reads it otherwise.
    Folds to one line and back; `on_fold` is told the choice (D114)."""

    def __init__(self, ws: Workspace, folded: bool, on_fold: Callable[[bool], None]) -> None:
        super().__init__(css_classes=["quota-panel"])
        self.ws = ws
        self.on_fold = on_fold
        self.cards = {a: _Card(a) for a in AGENTS}
        self.full = Gtk.Box(spacing=8, homogeneous=True, hexpand=True)
        self.line = Gtk.Box(layout_manager=_FirstThatFits(), hexpand=True, margin_end=FOLD_ROOM,
                            css_classes=["quota-line"])
        bars, numbers = Gtk.Box(spacing=8), Gtk.Box(spacing=5)
        self.line.append(bars)
        self.line.append(numbers)
        for card in self.cards.values():
            self.full.append(card)
            bars.append(card.brief_bars)
            numbers.append(card.brief_numbers)
        forms = Gtk.Box(hexpand=True)
        forms.append(self.full)
        forms.append(self.line)
        # Laid over the free end of the last card's title row (or of the
        # line), so it takes no width from the limits (D115).
        over = Gtk.Overlay(child=forms, hexpand=True)
        self.append(over)
        self.fold_btn = Gtk.Button(halign=Gtk.Align.END, valign=Gtk.Align.START,
                                   css_classes=["flat", "circular", "quota-fold"])
        self.fold_btn.connect("clicked", self._fold_clicked)
        over.add_overlay(self.fold_btn)
        self._make_room()
        self.set_folded(folded)
        self._pending: set[str] = set()
        self._asked: float | None = None
        self._timer = 0
        self.connect("map", self._shown)
        self.connect("unmap", self._hidden)

    def set_folded(self, folded: bool) -> None:
        self.folded = folded
        self.full.set_visible(not folded)
        self.line.set_visible(folded)
        self.fold_btn.set_icon_name("pan-up-symbolic" if folded else "pan-down-symbolic")
        self.fold_btn.set_tooltip_text(_("Show Plan Limits in Full") if folded
                                       else _("Shrink Plan Limits to One Line"))
        if folded:
            self.add_css_class("folded")
        else:
            self.remove_css_class("folded")

    def _make_room(self) -> None:
        """Only the last card on screen has the button over its title."""
        shown = [c for c in self.cards.values() if c.get_visible()]
        for card in shown:
            card.head.set_margin_end(FOLD_ROOM if card is shown[-1] else 0)

    def _fold_clicked(self, *_a) -> None:
        self.set_folded(not self.folded)
        self.on_fold(self.folded)

    def _shown(self, *_a) -> None:
        self.refresh(FRESH_SECONDS)
        if not self._timer:
            self._timer = GLib.timeout_add_seconds(REFRESH_SECONDS, self._tick)

    def _hidden(self, *_a) -> None:
        if self._timer:
            GLib.source_remove(self._timer)
            self._timer = 0

    def _tick(self) -> bool:
        self.refresh()
        return GLib.SOURCE_CONTINUE

    def refresh(self, older_than: float = 0) -> None:
        now = time.monotonic()
        if self._pending or (self._asked is not None and now - self._asked < older_than):
            return
        self._asked = now
        self._pending = set(self.cards)
        # A thread each: a slow agent does not hold up the others' numbers.
        for agent in self.cards:
            threading.Thread(target=self._ask, args=(agent,), daemon=True).start()

    def _ask(self, agent: str) -> None:
        try:
            quota = self.ws.quota(agent)
        except QuotaError:
            quota = None
        except Exception:
            GLib.idle_add(self._answered, agent, None)
            raise
        GLib.idle_add(self._answered, agent, quota)

    def _answered(self, agent: str, quota: Quota | None) -> bool:
        self._pending.discard(agent)
        card = self.cards[agent]
        if quota is None:
            card.show_failure()
        else:
            card.show_quota(quota)
        self._make_room()
        # No agent on this computer: no empty bar either.
        self.set_visible(any(c.get_visible() for c in self.cards.values()))
        return GLib.SOURCE_REMOVE
