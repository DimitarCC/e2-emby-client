from os.path import join

from enigma import eLabel, eSize, ePoint, eTimer, gFont
from skin import parseColor
from Tools.LoadPixmap import LoadPixmap

from .Variables import plugin_dir

CHIP_H = 34
IDLE_W = 84  # key cap + icon only
TEXT_X = 78
PAD = 14
ARROW = 20
COLOR_IDLE = "#001e1e1e"
COLOR_ACTIVE = "#001f4a1c"
FONT = gFont("Regular", 22)
ANIM_INTERVAL = 30


def textWidth(text):
	return eLabel.calculateTextSize(FONT, text, eSize(1200, 0)).width() if text else 0


class EmbyChip:
	"""A compact toolbar chip (key cap + icon) that unfolds to show its value.

	Widgets used (names are prefixed): _bg, _cap, _icon and optionally _txt and _arrow.
	Collapsed it is IDLE_W wide. It unfolds while it carries a non-default value (active) or while
	its popup is open (peeking)."""

	def __init__(self, screen, prefix, has_text=True, has_arrow=False, always_expanded=False, has_icon=True):
		self.screen = screen
		self.prefix = prefix
		self.has_text = has_text
		self.has_arrow = has_arrow
		self.always_expanded = always_expanded  # show the value even while it is the default
		self.has_icon = has_icon
		self.text_x = TEXT_X if has_icon else 46
		self.visible = False
		self.active = False
		self.peeking = False
		self.active_text = ""
		self.peek_text = ""
		self.arrow = None  # ASC/DESC key of the arrow pixmap, or None
		self.cur_w = 0
		self.target_w = 0
		self.x = 0
		self.y = 0
		self.shown_text = ""

	def widget(self, suffix):
		return self.screen[f"{self.prefix}_{suffix}"]

	def expanded(self):
		return self.active or self.peeking or self.always_expanded

	def targetWidth(self):
		if not self.visible:
			return 0
		text = self.peek_text if self.peeking else self.active_text
		if not self.has_text or not self.expanded() or not text:
			return IDLE_W
		return self.text_x + textWidth(text) + (ARROW + 6 if self.arrow else 0) + PAD

	def applyColor(self):
		try:
			self.widget("bg").instance.setBackgroundColor(parseColor(COLOR_ACTIVE if self.active else COLOR_IDLE))
		except Exception:
			pass

	def _toggle(self, name, show):
		w = self.widget(name)
		if show:
			w.show()
		else:
			w.hide()

	def layout(self, x, y, shown):
		self.x = x
		self.y = y
		w = self.cur_w
		show = shown and w > 0
		parts = ["bg", "cap"] + (["icon"] if self.has_icon else []) + (["txt"] if self.has_text else []) + (["arrow"] if self.has_arrow else [])
		if not show:
			for name in parts:
				self._toggle(name, False)
			return
		bg, cap = self.widget("bg"), self.widget("cap")
		bg.instance.move(ePoint(x, y))
		bg.instance.resize(eSize(w, CHIP_H))
		cap.instance.move(ePoint(x + 10, y + 11))
		cap.instance.resize(eSize(28, 12))
		if self.has_icon:
			icon = self.widget("icon")
			icon.instance.move(ePoint(x + 46, y + 4))
			icon.instance.resize(eSize(26, 26))
		for name in ("bg", "cap") + (("icon",) if self.has_icon else ()):
			self._toggle(name, w >= IDLE_W // 2)
		if self.has_text:
			text = self.peek_text if self.peeking else self.active_text
			txt = self.widget("txt")
			room = w - self.text_x - (ARROW + 6 if self.arrow else 0)
			if text and self.expanded() and room > 8:
				if self.shown_text != text:
					txt.text = text
					self.shown_text = text
				txt.instance.move(ePoint(x + self.text_x, y))
				txt.instance.resize(eSize(room, CHIP_H))
				txt.show()
			else:
				txt.hide()
		if self.has_arrow:
			arrow = self.widget("arrow")
			if self.arrow and w >= self.targetWidth() and w > IDLE_W:
				arrow.instance.move(ePoint(x + self.text_x + textWidth(self.peek_text if self.peeking else self.active_text) + 6, y + 7))
				arrow.instance.resize(eSize(ARROW, ARROW))
				arrow.show()
			else:
				arrow.hide()


class EmbyChipBar:
	"""Lays chips out left to right and animates their width changes."""

	def __init__(self, chips, gap=10):
		self.chips = chips
		self.gap = gap
		self.x = 90
		self.y = 0
		self.shown = False
		self.timer = eTimer()
		self.timer.callback.append(self.tick)

	def setOrigin(self, x, y):
		self.x = x
		self.y = y

	def setShown(self, shown):
		self.shown = shown
		self.layout()

	def refresh(self, animate=True):
		for chip in self.chips:
			chip.applyColor()
			chip.target_w = chip.targetWidth()
			if not animate or not self.shown:
				chip.cur_w = chip.target_w
		self.layout()
		if any(c.cur_w != c.target_w for c in self.chips):
			self.timer.start(ANIM_INTERVAL)

	def tick(self):
		busy = False
		for chip in self.chips:
			diff = chip.target_w - chip.cur_w
			if not diff:
				continue
			step = max(abs(diff) // 3, 10)
			if abs(diff) <= step:
				chip.cur_w = chip.target_w
			else:
				chip.cur_w += step if diff > 0 else -step
				busy = True
		self.layout()
		if not busy:
			self.timer.stop()

	def layout(self):
		x = self.x
		for chip in self.chips:
			chip.layout(x, self.y, self.shown)
			if chip.cur_w > 0:
				x += chip.cur_w + self.gap

	def stop(self):
		self.timer.stop()


def loadChipPixmaps():
	return {
		"sort": LoadPixmap(join(plugin_dir, "sort.png")),
		"filter": LoadPixmap(join(plugin_dir, "filter.png")),
		"reset": LoadPixmap(join(plugin_dir, "reset.png")),
		"Ascending": LoadPixmap(join(plugin_dir, "arrow_up.png")),
		"Descending": LoadPixmap(join(plugin_dir, "arrow_down.png")),
	}
