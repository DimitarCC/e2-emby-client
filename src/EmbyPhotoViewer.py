from twisted.internet import reactor, threads

from enigma import eTimer, getDesktop
from Components.ActionMap import ActionMap
from Components.Label import Label
from Components.Pixmap import Pixmap
from Screens.Screen import Screen

from .EmbyRestClient import EmbyApiClient
from . import _

SLIDESHOW_INTERVAL_MS = 5000
INFO_HIDE_DELAY_MS = 4000


class EmbyPhotoViewer(Screen):
	"""Full screen photo viewer: left/right = previous/next, OK = show/hide info, play = slideshow."""

	skin = ["""<screen name="EmbyPhotoViewer" position="fill" flags="wfNoBorder" backgroundColor="#ff000000">
					<widget name="photo" position="fill" zPosition="1" scale="1" alphatest="off"/>
					<widget name="bar" position="0,e-90" size="e,90" backgroundColor="#99000000" zPosition="2"/>
					<widget name="title" position="40,e-80" size="e-380,40" font="Regular;30" halign="left" valign="center" foregroundColor="#ffffff" backgroundColor="#99000000" transparent="1" zPosition="3"/>
					<widget name="status" position="e-340,e-80" size="300,40" font="Regular;28" halign="right" valign="center" foregroundColor="#c2c2c2" backgroundColor="#99000000" transparent="1" zPosition="3"/>
					<widget name="hint" position="40,e-42" size="e-80,30" font="Regular;22" halign="left" valign="center" foregroundColor="#c2c2c2" backgroundColor="#99000000" transparent="1" zPosition="3"/>
				</screen>"""]  # noqa: E101

	def __init__(self, session, photos, index=0):
		Screen.__init__(self, session)
		self.photos = photos
		self.index = max(0, min(index, len(photos) - 1))
		self.generation = 0
		self.slideshow = False
		self.info_visible = True
		self.pix = None
		size = getDesktop(0).size()
		self.screen_w, self.screen_h = size.width(), size.height()
		self["photo"] = Pixmap()
		self["bar"] = Label()
		self["title"] = Label()
		self["status"] = Label()
		self["hint"] = Label(_("OK: info   Play: slideshow   Left/Right: previous/next   Exit: close"))
		self["actions"] = ActionMap(["E2EmbyActions", "E2EmbyPlayActions", "NavigationActions"],
									{
			"cancel": self.close,
			"ok": self.toggleInfo,
			"play": self.toggleSlideshow,
			"left": self.previous,
			"up": self.previous,
			"pageUp": self.previous,
			"right": self.next,
			"down": self.next,
			"pageDown": self.next,
		}, -2)
		self.slideshow_timer = eTimer()
		self.slideshow_timer.callback.append(self.next)
		self.info_timer = eTimer()
		self.info_timer.callback.append(self.hideInfo)
		self.onShown.append(self.__onShown)
		self.onClose.append(self.slideshow_timer.stop)
		self.onClose.append(self.info_timer.stop)

	def __onShown(self):
		self.onShown.remove(self.__onShown)
		self.showCurrent()

	def showCurrent(self):
		photo = self.photos[self.index]
		self.generation += 1
		self.updateInfo()
		threads.deferToThread(self.loadPhoto, self.generation, photo)

	def loadPhoto(self, generation, photo):
		tag = photo.get("ImageTags", {}).get("Primary")
		pix = EmbyApiClient.getPhoto(photo.get("Id"), tag, self.screen_w, self.screen_h)
		reactor.callFromThread(self.photoLoaded, generation, pix)

	def photoLoaded(self, generation, pix):
		if generation != self.generation:  # the user already moved on
			return
		if pix:
			self.pix = pix
			self["photo"].setPixmap(pix)
		self.updateInfo()
		if self.slideshow:
			self.slideshow_timer.start(SLIDESHOW_INTERVAL_MS, True)

	def updateInfo(self):
		photo = self.photos[self.index]
		self["title"].text = photo.get("Name", "")
		status = f"{self.index + 1} / {len(self.photos)}"
		if self.slideshow:
			status = f"{_('Slideshow')}  {status}"
		self["status"].text = status

	def step(self, delta):
		self.slideshow_timer.stop()
		self.index = (self.index + delta) % len(self.photos)
		self.showCurrent()

	def next(self):
		self.step(1)

	def previous(self):
		self.step(-1)

	def toggleSlideshow(self):
		self.slideshow = not self.slideshow
		self.updateInfo()
		if self.slideshow:
			self.slideshow_timer.start(SLIDESHOW_INTERVAL_MS, True)
			self.armInfoTimer()
		else:
			self.slideshow_timer.stop()

	def toggleInfo(self):
		self.setInfoVisible(not self.info_visible)

	def armInfoTimer(self):
		if self.info_visible:
			self.info_timer.start(INFO_HIDE_DELAY_MS, True)

	def hideInfo(self):
		self.setInfoVisible(False)

	def setInfoVisible(self, visible):
		self.info_visible = visible
		for name in ("bar", "title", "status", "hint"):
			(self[name].show if visible else self[name].hide)()
		if not visible:
			self.info_timer.stop()
