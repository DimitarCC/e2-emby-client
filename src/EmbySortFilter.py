from os.path import join
from urllib.parse import quote

from enigma import eListbox, eListboxPythonMultiContent, eRect, ePoint, eSize, eTimer, gFont, RT_VALIGN_CENTER, RT_HALIGN_LEFT, RT_HALIGN_RIGHT, RT_BLEND, RT_ELLIPSIS
from skin import parseColor, parseFont

from Components.GUIComponent import GUIComponent
from Components.Label import Label
from Components.MultiContent import MultiContentEntryText, MultiContentEntryRectangle, MultiContentEntryPixmapAlphaBlend
from Components.Pixmap import Pixmap
from Tools.LoadPixmap import LoadPixmap

from . import _
from .EmbyToolbarChips import textWidth
from .Variables import plugin_dir

ASC = "Ascending"
DESC = "Descending"

# views the grid can be in, each has its own sort options and filter categories
KIND_MOVIES = "movies"
KIND_SERIES = "tvshows"
KIND_BOXSETS = "boxsets"
KIND_ALBUMS = "albums"
KIND_ARTISTS = "artists"
KIND_PHOTOS = "photos"

# Remote control key colours, shared by the library toolbar and the dialogs' hint rows
KEY_COLORS = {
	"red": "#c0392b",
	"green": "#32772b",
	"yellow": "#d4a82a",
	"blue": "#2d6db5",
}


def getSortOptions(kind):
	"""[(emby SortBy field, label, default order)] in the order Emby's web UI lists them."""
	name = ("SortName", _("Name"), ASC)
	random = ("Random", _("Random"), ASC)
	community = ("CommunityRating", _("Community rating"), DESC)
	added = ("DateCreated", _("Date added"), DESC)
	played = ("DatePlayed", _("Date played"), DESC)
	release = ("PremiereDate", _("Release date"), DESC)
	if kind == KIND_SERIES:
		return [name, random, community, added, ("DateLastContentAdded", _("Date episode added"), DESC), played, ("OfficialRating", _("Parental rating"), ASC), release]
	if kind == KIND_ALBUMS:
		return [name, ("AlbumArtist", _("Album artist"), ASC), community, added, played, ("PlayCount", _("Play count"), DESC), release, random]
	if kind == KIND_ARTISTS:
		return [name, random, added]
	if kind == KIND_PHOTOS:
		return [name, random, added, ("PremiereDate", _("Date taken"), DESC)]
	return [name, random, community, ("CriticRating", _("Critic rating"), DESC), added, played, ("OfficialRating", _("Parental rating"), ASC), ("PlayCount", _("Play count"), DESC), release, ("Runtime", _("Runtime"), ASC)]


def getSortLabel(kind, sort_by):
	for key, label, _order in getSortOptions(kind):
		if key == sort_by:
			return label
	return sort_by


def getDefaultSort(kind, artist_albums=False):
	if artist_albums:
		return "PremiereDate", DESC
	return "SortName", ASC


# Filter categories. "fixed" categories carry their own options, the rest are filled from the
# server (/Items/Filters). The option value is what ends up in the query string.
def getFilterCategories(kind, favorites_only=False):
	status = [("IsPlayed", _("Played")), ("IsUnplayed", _("Unplayed")), ("IsFavorite", _("Favorites")), ("IsResumable", _("Resumable")), ("Likes", _("Liked")), ("Dislikes", _("Disliked"))]
	cats = []
	if kind == KIND_MOVIES:
		cats.append(("status", _("Status"), status))
		cats.append(("features", _("Features"), [("HasSubtitles", _("Subtitles")), ("HasTrailer", _("Trailer")), ("HasSpecialFeature", _("Special features")), ("HasThemeSong", _("Theme song")), ("HasThemeVideo", _("Theme video"))]))
		cats.append(("quality", _("Video quality"), [("IsHD", _("HD")), ("IsSD", _("SD")), ("Is4K", _("4K")), ("Is3D", _("3D"))]))
	elif kind == KIND_SERIES:
		cats.append(("status", _("Status"), [s for s in status if s[0] != "IsResumable"]))
		cats.append(("seriesstatus", _("Series status"), [("Continuing", _("Continuing")), ("Ended", _("Ended"))]))
		cats.append(("features", _("Features"), [("HasTrailer", _("Trailer")), ("HasThemeSong", _("Theme song")), ("HasThemeVideo", _("Theme video"))]))
	elif kind == KIND_BOXSETS:
		cats.append(("status", _("Status"), [s for s in status if s[0] in ("IsPlayed", "IsUnplayed", "IsFavorite")]))
	else:
		cats.append(("status", _("Status"), [("IsFavorite", _("Favorites"))]))
	if favorites_only:
		cats = [(k, label, [o for o in opts if o[0] != "IsFavorite"]) for k, label, opts in cats]
		cats = [c for c in cats if c[2]]
	if kind == KIND_PHOTOS:
		return cats
	cats.append(("genres", _("Genres"), None))
	if kind in (KIND_MOVIES, KIND_SERIES, KIND_BOXSETS):
		cats.append(("ratings", _("Parental rating"), None))
	if kind in (KIND_MOVIES, KIND_SERIES):
		cats.append(("tags", _("Tags"), None))
	if kind != KIND_ARTISTS:
		cats.append(("years", _("Years"), None))
	return cats


# options which cannot be combined: picking one drops the other
EXCLUSIVE = {
	"IsPlayed": "IsUnplayed", "IsUnplayed": "IsPlayed",
	"Likes": "Dislikes", "Dislikes": "Likes",
	"IsHD": "IsSD", "IsSD": "IsHD",
	"Continuing": "Ended", "Ended": "Continuing",
}


class EmbySortFilterState:
	"""Sort order + filters of one grid view, and how they translate to an Emby query."""

	def __init__(self, kind, default_sort=None):
		self.kind = kind
		self.default_sort = default_sort or getDefaultSort(kind)
		self.sort_by, self.sort_order = self.default_sort
		self.filters = {}

	def isSortDefault(self):
		return (self.sort_by, self.sort_order) == self.default_sort

	def filterCount(self):
		return sum(len(v) for v in self.filters.values())

	def isDefault(self):
		return self.isSortDefault() and self.filterCount() == 0

	def reset(self):
		self.sort_by, self.sort_order = self.default_sort
		self.filters = {}

	def copyFilters(self):
		return {k: set(v) for k, v in self.filters.items() if v}

	def sortParams(self):
		sort_by = self.sort_by
		if sort_by not in ("SortName", "Random"):
			sort_by += ",SortName"  # tie-breaker, like Emby's web client
		return sort_by, self.sort_order

	def query(self, always_filters=()):
		"""Extra query string ("&Filters=...&Genres=...") for the item endpoints."""
		f = self.filters
		parts = []
		flags = set(f.get("status", ())) | set(always_filters)
		if flags:
			parts.append("&Filters=" + ",".join(sorted(flags)))
		for key in ("features",):
			for opt in sorted(f.get(key, ())):
				parts.append(f"&{opt}=true")
		for opt in sorted(f.get("quality", ())):
			parts.append("&IsHD=false" if opt == "IsSD" else f"&{opt}=true")
		if f.get("seriesstatus"):
			parts.append("&SeriesStatus=" + "|".join(sorted(f["seriesstatus"])))
		for key, param in (("genres", "Genres"), ("ratings", "OfficialRatings"), ("tags", "Tags")):
			if f.get(key):
				parts.append(f"&{param}=" + quote("|".join(sorted(f[key]))))
		if f.get("years"):
			parts.append("&Years=" + ",".join(sorted(f["years"])))
		return "".join(parts)


def toggleFilterValue(filters, category, value):
	values = filters.setdefault(category, set())
	if value in values:
		values.discard(value)
	else:
		values.add(value)
		other = EXCLUSIVE.get(value)
		if other:
			values.discard(other)
	if not values:
		del filters[category]


class EmbyOptionList(GUIComponent):
	"""Vertical list of rows ({"text", "checkbox", "checked", "arrow", "right"}) in the plugin's look.
	Selection is drawn by us (green when the list has focus, grey otherwise) instead of by eListbox."""

	GUI_WIDGET = eListbox

	def __init__(self):
		GUIComponent.__init__(self)
		self.rows = []
		self.selectedIndex = 0
		self.active = True
		self.font = gFont("Regular", 26)
		self.itemHeight = 56
		self.onSelectionChanged = []
		self.check = LoadPixmap(join(plugin_dir, "check_24.png"))
		self.arrows = {ASC: LoadPixmap(join(plugin_dir, "arrow_up.png")), DESC: LoadPixmap(join(plugin_dir, "arrow_down.png"))}
		self.l = eListboxPythonMultiContent()  # noqa: E741
		self.l.setBuildFunc(self.buildEntry)
		self.l.setItemHeight(self.itemHeight)

	def postWidgetCreate(self, instance):
		instance.setContent(self.l)
		instance.selectionChanged.get().append(self.selectionChanged)
		instance.allowNativeKeys(False)
		self.l.setSelectionClip(eRect(0, 0, 0, 0), False)

	def preWidgetRemove(self, instance):
		instance.selectionChanged.get().remove(self.selectionChanged)

	def applySkin(self, desktop, parent):
		attribs = []
		for (attrib, value) in self.skinAttributes[:]:
			if attrib == "font":
				self.font = parseFont(value, parent.scale)
			elif attrib == "itemHeight":
				self.itemHeight = int(value)
			else:
				attribs.append((attrib, value))
		self.skinAttributes = attribs
		self.l.setFont(0, self.font)
		self.l.setFont(1, gFont("Regular", 22))
		self.instance.setOrientation(eListbox.orVertical)
		self.l.setOrientation(eListbox.orVertical)
		self.l.setItemHeight(self.itemHeight)
		return GUIComponent.applySkin(self, desktop, parent)

	def selectionChanged(self):
		self.selectedIndex = max(self.l.getCurrentSelectionIndex(), 0)
		for cb in self.onSelectionChanged:
			cb()

	def setRows(self, rows, keep_index=False):
		index = self.selectedIndex if keep_index else 0
		self.rows = rows
		self.l.setList([(i,) for i in range(len(rows))])
		index = min(index, max(len(rows) - 1, 0))
		self.selectedIndex = index
		if self.instance and rows:
			self.instance.moveSelectionTo(index)

	def refresh(self):
		self.l.invalidate()

	def setActive(self, active):
		self.active = active
		self.refresh()

	def current(self):
		return self.rows[self.selectedIndex] if 0 <= self.selectedIndex < len(self.rows) else None

	def up(self):
		self.instance.moveSelection(self.instance.moveUp)

	def down(self):
		self.instance.moveSelection(self.instance.moveDown)

	def pageUp(self):
		self.instance.moveSelection(getattr(self.instance, "prevPage", self.instance.pageUp))

	def pageDown(self):
		self.instance.moveSelection(getattr(self.instance, "nextPage", self.instance.pageDown))

	def buildEntry(self, index):
		row = self.rows[index]
		width = self.instance.size().width()
		height = self.itemHeight
		res = [None]
		selected = index == self.selectedIndex
		if selected:
			color = 0x32772b if self.active else 0x3a3a3a
			res.append(MultiContentEntryRectangle(pos=(2, 2), size=(width - 4, height - 4), cornerRadius=10, backgroundColor=color, backgroundColorSelected=color))
		x = 18
		if row.get("checkbox"):
			box = 28
			checked = row.get("checked")
			fill = 0x32772b if checked else 0x1a1a1a
			res.append(MultiContentEntryRectangle(
				pos=(x, (height - box) // 2), size=(box, box), cornerRadius=7,
				borderWidth=2, borderColor=0xffffff if checked or selected else 0x888888, borderColorSelected=0xffffff if checked or selected else 0x888888,
				backgroundColor=fill, backgroundColorSelected=fill))
			if checked:
				res.append(MultiContentEntryPixmapAlphaBlend(pos=(x + 2, (height - box) // 2 + 2), size=(24, 24), png=self.check))
			x += box + 16
		right_w = 0
		if row.get("arrow"):
			right_w = 40
			res.append(MultiContentEntryPixmapAlphaBlend(pos=(width - 18 - 24, (height - 24) // 2), size=(24, 24), png=self.arrows[row["arrow"]]))
		elif row.get("checked") and not row.get("checkbox"):
			right_w = 40
			res.append(MultiContentEntryPixmapAlphaBlend(pos=(width - 18 - 24, (height - 24) // 2), size=(24, 24), png=self.check))
		if row.get("right"):
			badge_color = 0xffffff if selected and self.active else 0xaaaaaa
			res.append(MultiContentEntryText(
				pos=(width - 18 - 120 - right_w, 0), size=(120, height), font=1,
				flags=RT_HALIGN_RIGHT | RT_VALIGN_CENTER | RT_BLEND, text=row["right"], color=badge_color, color_sel=badge_color))
			right_w += 130
		res.append(MultiContentEntryText(
			pos=(x, 0), size=(width - x - 18 - right_w, height), font=0,
			flags=RT_HALIGN_LEFT | RT_VALIGN_CENTER | RT_BLEND | RT_ELLIPSIS, text=row["text"], color=0xffffff, color_sel=0xffffff))
		return res


OV_ROW = 52
OV_SLOTS = 5
OV_EXPAND_STEPS = 7
OV_START_HEIGHT = 40
OV_GAP = 12  # space between the chip and the card growing out of it
OV_WIDGETS = ("ov_bg", "ov_icon", "ov_title", "ov_active", "ov_line", "ov_div", "ov_foot", "ov_empty", "ov_cats", "ov_opts") + tuple(f"ov_cap{i}" for i in range(OV_SLOTS)) + tuple(f"ov_hint{i}" for i in range(OV_SLOTS))


class EmbyOptionsOverlay:
	"""Sort / filter card that expands upwards out of its toolbar chip, drawn inside the host screen
	(like the version panel) instead of being a screen of its own.

	The host screen must declare the "ov_*" widgets (see OV_WIDGETS), call finish() from onLayoutFinish,
	route its keys to up/down/left/right/pageUp/pageDown/ok/cancel/yellow/green while isOpen() is true,
	and gets the result through the callback given to openSort()/openFilter():
	sort -> (sort_by, sort_order) or None, filter -> {category: set(values)} or None."""

	def __init__(self, screen):
		self.screen = screen
		self.mode = None
		self.ready = False
		self.callback = None
		self.state = None
		self.pixmaps = {}
		self.timer = eTimer()
		self.timer.callback.append(self.expandStep)
		for name in ("ov_bg", "ov_title", "ov_active", "ov_line", "ov_div", "ov_foot", "ov_empty") + tuple(f"ov_cap{i}" for i in range(OV_SLOTS)) + tuple(f"ov_hint{i}" for i in range(OV_SLOTS)):
			screen[name] = Label()
		screen["ov_icon"] = Pixmap()
		screen["ov_cats"] = EmbyOptionList()
		screen["ov_opts"] = EmbyOptionList()
		screen["ov_cats"].onSelectionChanged.append(self.onCatsChanged)
		screen["ov_opts"].onSelectionChanged.append(self.onOptsChanged)

	def __getitem__(self, name):
		return self.screen[name]

	def layoutFinished(self):
		self.pixmaps = {"sort": LoadPixmap(join(plugin_dir, "sort.png")), "filter": LoadPixmap(join(plugin_dir, "filter.png"))}
		self.hideAll()

	def isOpen(self):
		return self.mode is not None

	def stop(self):
		self.timer.stop()

	def hideAll(self):
		for name in OV_WIDGETS:
			self[name].hide()

	# ---- geometry ----

	def place(self, name, rx, ry, w, h):
		widget = self[name]
		widget.instance.move(ePoint(self.x + rx, self.y + ry))
		widget.instance.resize(eSize(w, h))

	def begin(self, width, height, anchor):
		ax, ay = anchor
		self.w = width
		self.h = min(height, ay - OV_GAP - 10)
		self.x = max(20, min(ax, 1920 - width - 20))
		self.bottom = ay - OV_GAP
		self.y = self.bottom - OV_START_HEIGHT
		self.step = 0
		self.ready = False
		bg = self["ov_bg"]
		bg.instance.move(ePoint(self.x, self.y))
		bg.instance.resize(eSize(width, OV_START_HEIGHT))
		bg.show()
		self.timer.start(25, True)

	def expandStep(self):
		if self.mode is None:
			return
		self.step += 1
		ratio = self.step / float(OV_EXPAND_STEPS)
		ratio = 1 - (1 - ratio) * (1 - ratio)  # ease out
		height = int(OV_START_HEIGHT + (self.h - OV_START_HEIGHT) * ratio)
		self.y = self.bottom - height
		self["ov_bg"].instance.move(ePoint(self.x, self.y))
		self["ov_bg"].instance.resize(eSize(self.w, height))
		if self.step < OV_EXPAND_STEPS:
			self.timer.start(25, True)
		else:
			self.showContent()

	def layoutHints(self, hints, x, y):
		for i in range(OV_SLOTS):
			cap, txt = self[f"ov_cap{i}"], self[f"ov_hint{i}"]
			if i >= len(hints):
				cap.hide()
				txt.hide()
				continue
			kind, text = hints[i]
			if kind in KEY_COLORS:
				cw, ch, cy, color, cap.text = 44, 16, y + 8, KEY_COLORS[kind], ""
			else:
				cw, ch, cy, color, cap.text = 20 + 14 * len(kind), 28, y + 2, "#555555", kind
			cap.instance.setBackgroundColor(parseColor(color))
			cap.instance.move(ePoint(self.x + x, self.y + cy))
			cap.instance.resize(eSize(cw, ch))
			cap.show()
			tw = textWidth(text) + 6
			txt.text = text
			txt.instance.move(ePoint(self.x + x + cw + 10, self.y + y))
			txt.instance.resize(eSize(tw, 32))
			txt.show()
			x += cw + 10 + tw + 16

	def showContent(self):
		w = self.w
		self["ov_icon"].setPixmap(self.pixmaps["sort" if self.mode == "sort" else "filter"])
		self["ov_title"].text = _("Sort by") if self.mode == "sort" else _("Filter")
		self.place("ov_icon", 20, 14, 32, 32)
		self.place("ov_title", 64, 10, w // 2, 40)
		self.place("ov_line", 18, 58, w - 36, 2)
		for name in ("ov_icon", "ov_title", "ov_line", "ov_foot"):
			self[name].show()
		if self.mode == "sort":
			list_h = len(self.options) * OV_ROW
			foot = 70 + list_h + 8
			self.place("ov_opts", 14, 70, w - 28, list_h)
			self["ov_opts"].setRows(self.sortRows())
			self["ov_opts"].setActive(True)
			start = next((i for i, o in enumerate(self.options) if o[0] == self.current_key), 0)
			self["ov_opts"].instance.moveSelectionTo(start)
			self["ov_opts"].show()
		else:
			list_h = 9 * OV_ROW
			foot = 70 + list_h + 8
			self.place("ov_active", w - 440, 10, 420, 40)
			self.place("ov_cats", 14, 70, 280, list_h)
			self.place("ov_div", 304, 74, 1, list_h - 8)
			self.place("ov_opts", 316, 70, w - 330, list_h)
			self.place("ov_empty", 316, 70, w - 330, list_h)
			self["ov_active"].show()
			self["ov_div"].show()
			self["ov_cats"].setRows(self.categoryRows())
			self.fillOptions()
			self["ov_cats"].show()
			self["ov_opts"].show()
			self.updateFocus()
		self.place("ov_foot", 18, foot, w - 36, 1)
		self.ready = True
		if self.mode == "sort":
			self.onOptsChanged()
		self.updateHints()
		if self.mode == "filter":
			self.updateSummary()

	def updateHints(self):
		foot_y = self.h - 14 - 32
		if self.mode == "sort":
			hints = [("OK", _("Apply")), ("yellow", _("Order")), ("EXIT", _("Cancel"))]
		else:
			hints = [("green", _("Apply")), ("yellow", _("Clear all")), ("red", _("Cancel")), ("OK", _("Toggle"))]
			hints.append(("LEFT", _("Categories")) if self.on_options else ("RIGHT", _("Options")))
		self.layoutHints(hints, 24, foot_y)

	def finish(self, result):
		self.timer.stop()
		self.hideAll()
		callback, self.callback = self.callback, None
		self.mode = None
		self.ready = False
		if callback:
			callback(result)

	# ---- sort ----

	def openSort(self, state, anchor, callback):
		if self.mode:
			return
		self.mode = "sort"
		self.state = state
		self.callback = callback
		self.options = getSortOptions(state.kind)
		self.current_key = state.sort_by
		self.order = state.sort_order
		self.order_touched = False
		self.begin(480, len(self.options) * OV_ROW + 138, anchor)

	def sortHighlighted(self):
		return self.options[self["ov_opts"].selectedIndex]

	def sortRows(self):
		rows = []
		hi = self["ov_opts"].selectedIndex
		for i, (key, label, _default) in enumerate(self.options):
			row = {"text": label, "checked": key == self.current_key}
			if i == hi and key != "Random":
				row["arrow"] = self.order
			rows.append(row)
		return rows

	def onOptsChanged(self):
		if self.mode != "sort" or not self.ready:
			return
		if not self.order_touched:
			key, _label, default = self.sortHighlighted()
			self.order = self.state.sort_order if key == self.current_key else default
		self["ov_opts"].rows = self.sortRows()
		self["ov_opts"].refresh()

	def toggleOrder(self):
		if self.sortHighlighted()[0] == "Random":
			return
		self.order_touched = True
		self.order = DESC if self.order == ASC else ASC
		self.onOptsChanged()

	def applySort(self):
		key, _label, default = self.sortHighlighted()
		self.finish((key, self.order if (self.order_touched or key == self.current_key) else default))

	# ---- filter ----

	def openFilter(self, state, values, favorites_only, anchor, callback):
		if self.mode:
			return
		self.mode = "filter"
		self.state = state
		self.callback = callback
		self.filters = state.copyFilters()
		self.categories = []
		for key, label, opts in getFilterCategories(state.kind, favorites_only):
			if opts is None:
				opts = self.serverOptions(key, values)
			if opts:
				self.categories.append((key, label, opts))
		self.on_options = False
		self.begin(900, 70 + 9 * OV_ROW + 8 + 14 + 32 + 14, anchor)

	@staticmethod
	def serverOptions(key, values):
		if key == "genres":
			return [(v, v) for v in values.get("Genres", [])]
		if key == "ratings":
			return [(v, v) for v in values.get("OfficialRatings", [])]
		if key == "tags":
			return [(v, v) for v in values.get("Tags", [])]
		if key == "years":
			return [(str(v), str(v)) for v in sorted(values.get("Years", []), reverse=True)]
		return []

	def categoryRows(self):
		rows = []
		for key, label, _opts in self.categories:
			n = len(self.filters.get(key, ()))
			rows.append({"text": label, "right": str(n) if n else ""})
		return rows

	def currentCategory(self):
		idx = self["ov_cats"].selectedIndex
		return self.categories[idx] if 0 <= idx < len(self.categories) else None

	def optionRows(self):
		cat = self.currentCategory()
		if not cat:
			return []
		chosen = self.filters.get(cat[0], ())
		return [{"text": label, "checkbox": True, "checked": value in chosen} for value, label in cat[2]]

	def fillOptions(self):
		self["ov_opts"].setRows(self.optionRows())
		if self.categories:
			self["ov_empty"].hide()
		else:
			self["ov_empty"].text = _("Nothing to filter by in this library")
			self["ov_empty"].show()

	def onCatsChanged(self):
		if self.mode == "filter" and self.ready:
			self.fillOptions()

	def updateSummary(self):
		count = sum(len(v) for v in self.filters.values())
		self["ov_active"].text = _("%d active") % count if count else _("No filters")
		self["ov_cats"].rows = self.categoryRows()
		self["ov_cats"].refresh()
		self.updateHints()

	def updateFocus(self):
		self["ov_cats"].setActive(not self.on_options)
		self["ov_opts"].setActive(self.on_options)

	def toggleOption(self):
		cat = self.currentCategory()
		if not cat or not cat[2]:
			return
		toggleFilterValue(self.filters, cat[0], cat[2][self["ov_opts"].selectedIndex][0])
		self["ov_opts"].rows = self.optionRows()
		self["ov_opts"].refresh()
		self.updateSummary()

	def clearAll(self):
		self.filters = {}
		self["ov_opts"].rows = self.optionRows()
		self["ov_opts"].refresh()
		self.updateSummary()

	# ---- keys ----

	def activeList(self):
		if self.mode == "filter" and not self.on_options:
			return self["ov_cats"]
		return self["ov_opts"]

	def up(self):
		if self.ready:
			self.activeList().up()

	def down(self):
		if self.ready:
			self.activeList().down()

	def pageUp(self):
		if self.ready:
			self.activeList().pageUp()

	def pageDown(self):
		if self.ready:
			self.activeList().pageDown()

	def left(self):
		if self.ready and self.mode == "filter" and self.on_options:
			self.on_options = False
			self.updateFocus()
			self.updateSummary()

	def right(self):
		if self.ready and self.mode == "filter" and not self.on_options and self["ov_opts"].rows:
			self.on_options = True
			self.updateFocus()
			self.updateSummary()

	def ok(self):
		if not self.ready:
			return
		if self.mode == "sort":
			self.applySort()
		elif self.on_options:
			self.toggleOption()
		else:
			self.right()

	def cancel(self):
		self.finish(None)

	def yellow(self):
		if not self.ready:
			return
		if self.mode == "sort":
			self.toggleOrder()
		else:
			self.clearAll()

	def green(self):
		if self.ready and self.mode == "filter":
			self.finish(self.filters)
