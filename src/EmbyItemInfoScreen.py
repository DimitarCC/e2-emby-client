from twisted.internet import threads

from Components.ActionMap import ActionMap
from Components.Label import Label
from Components.Pixmap import Pixmap
from Components.ScrollLabel import ScrollLabel
from Screens.Screen import Screen
from Tools.LoadPixmap import LoadPixmap

from . import _
from .EmbyInfoLine import EmbyInfoLine
from .EmbyRestClient import EmbyApiClient

POSTER_WIDTH = 360
POSTER_HEIGHT = 540


def loadPosterPixmap(item):
	item_id = item.get("Id")
	tag = item.get("ImageTags", {}).get("Primary")
	if item.get("Type") == "Episode" and item.get("SeriesPrimaryImageTag"):
		# an episode's own Primary image is a landscape thumbnail, show the series poster
		item_id = item.get("SeriesId") or item_id
		tag = item.get("SeriesPrimaryImageTag")
	elif not tag and item.get("PrimaryImageTag"):
		item_id = item.get("PrimaryImageItemId") or item_id
		tag = item.get("PrimaryImageTag")
	if not item_id or not tag:
		return None
	path = EmbyApiClient.getItemImage(item_id=item_id, logo_tag=tag, max_width=POSTER_WIDTH, max_height=POSTER_HEIGHT, image_type="Primary")
	return LoadPixmap(path) if path else None


class EmbyItemInfoScreen(Screen):
	"""Full-screen details card: poster, title, basic info and the whole description."""

	skin = ["""<screen name="EmbyItemInfoScreen" position="fill" flags="wfNoBorder" backgroundColor="#00000000">
					<widget name="backdrop" position="0,0" size="e,e" alphatest="blend" zPosition="-4" scaleFlags="moveRightTop"/>
					<eLabel position="0,0" size="e,e" backgroundColor="#00000000" zPosition="-3"/>
					<eLabel position="120,100" size="e-240,e-200" backgroundColor="#00141414" cornerRadius="16" widgetBorderWidth="1" widgetBorderColor="#444444" zPosition="-2"/>
					<widget name="poster" position="170,150" size="360,540" cornerRadius="12" scale="1" alphatest="blend" zPosition="1"/>
					<widget name="title" position="580,145" size="e-750,80" font="Bold;56" transparent="1" noWrap="1" valign="center"/>
					<widget name="subtitle" position="580,228" size="e-750,44" font="Bold;32" foregroundColor="#d4a82a" transparent="1" noWrap="1"/>
					<widget name="infoline" position="580,285" size="e-750,50" font="Bold;32" fontAdditional="Bold;28" transparent="1"/>
					<widget name="genres" position="580,345" size="e-750,36" font="Regular;26" foregroundColor="#aaaaaa" transparent="1" noWrap="1"/>
					<eLabel position="580,396" size="e-750,2" backgroundColor="#44d4a82a"/>
					<widget name="plot" position="580,415" size="e-750,e-690" font="Regular;30" scrollbarMode="showOnDemand" transparent="1"/>
					<widget name="key_scroll" position="580,e-172" size="150,36" font="Bold;20" halign="center" valign="center" backgroundColor="#303030" foregroundColor="#d4a82a" cornerRadius="18" widgetBorderWidth="1" widgetBorderColor="#d4a82a" zPosition="2"/>
					<widget name="txt_scroll" position="742,e-172" size="150,36" font="Regular;24" foregroundColor="#aaaaaa" valign="center" transparent="1"/>
					<widget name="key_close" position="900,e-172" size="130,36" font="Bold;20" halign="center" valign="center" backgroundColor="#303030" foregroundColor="#d4a82a" cornerRadius="18" widgetBorderWidth="1" widgetBorderColor="#d4a82a" zPosition="2"/>
					<widget name="txt_close" position="1042,e-172" size="150,36" font="Regular;24" foregroundColor="#aaaaaa" valign="center" transparent="1"/>
				</screen>"""]  # noqa: E101

	def __init__(self, session, item, backdrop=None):
		Screen.__init__(self, session)
		self.item = item
		self.backdropPixmap = backdrop
		self["backdrop"] = Pixmap()
		self["poster"] = Pixmap()
		self["title"] = Label()
		self["subtitle"] = Label()
		self["infoline"] = EmbyInfoLine(self)
		self["genres"] = Label()
		self["plot"] = ScrollLabel()
		self["key_scroll"] = Label(_("UP / DOWN"))
		self["txt_scroll"] = Label(_("Scroll"))
		self["key_close"] = Label(_("EXIT"))
		self["txt_close"] = Label(_("Close"))
		self["actions"] = ActionMap(["E2EmbyActions", "InfobarEPGActions", "NavigationActions"], {
			"cancel": self.close,
			"ok": self.close,
			"info": self.close,
			"epg": self.close,
			"InfoPressed": self.close,
			"EPGPressed": self.close,
			"up": self["plot"].pageUp,
			"down": self["plot"].pageDown,
		}, -5)
		self.onLayoutFinish.append(self.fillContent)

	def fillContent(self):
		item = self.item
		if self.backdropPixmap:
			self["backdrop"].setPixmap(self.backdropPixmap)
		name = " ".join(item.get("Name", "").splitlines())
		subtitle = ""
		if item.get("Type") == "Episode":
			season = item.get("ParentIndexNumber")
			episode = item.get("IndexNumber")
			subtitle = name
			if season is not None and episode is not None:
				subtitle = f"S{season}:E{episode} - {name}"
			name = " ".join(item.get("SeriesName", name).splitlines())
		else:
			taglines = item.get("Taglines", [])
			subtitle = taglines[0] if taglines else ""
		self["title"].setText(name)
		self["subtitle"].setText(subtitle)
		self["infoline"].updateInfo(item)
		self["genres"].setText("  ·  ".join(item.get("Genres", [])))
		self["plot"].setText(item.get("Overview", "") or _("No description available."))
		threads.deferToThread(loadPosterPixmap, item).addCallback(self.posterLoaded)

	def posterLoaded(self, pixmap):
		if pixmap:
			self["poster"].setPixmap(pixmap)
