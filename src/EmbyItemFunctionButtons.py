from twisted.internet import threads
from enigma import eLabel, eListbox, eListboxPythonMultiContent, BT_SCALE, BT_KEEP_ASPECT_RATIO, gFont, RT_VALIGN_CENTER, RT_HALIGN_LEFT, RT_HALIGN_CENTER, getDesktop, eSize, RT_BLEND
from skin import parseColor, parseFont
from urllib.parse import quote

from Components.GUIComponent import GUIComponent
from Components.Label import Label
from Components.MultiContent import MultiContentEntryPixmapAlphaBlend, MultiContentEntryText, MultiContentEntryRectangle
from Screens.InfoBar import InfoBar
from Tools.Directories import resolveFilename, SCOPE_GUISKIN
from Tools.LoadPixmap import LoadPixmap
from Tools.BoundFunction import boundFunction

from .EmbyLoadingScreen import showLoadingScreen, hideLoadingScreen
from .EmbyRestClient import EmbyApiClient
from .EmbyThemeMusic import stopThemeMusicThenPlay
from .HelperFunctions import convert_ticks_to_time
from .Variables import plugin_dir
from . import _

try:
    from yt_dlp import YoutubeDL
    ydl_opts = {"quiet": True, "skip_download": True, "no_warnings": True, "youtube_skip_dash_manifest": True, "format": "b/bv*+ba/bv*", "no_color": True, "usenetrc": True, "js_runtimes": {"deno": {}, "node": {}, "quickjs": {}, "bun": {}}, "remote_components": ["ejs:github"]}
    YDL = YoutubeDL(ydl_opts)
except ImportError:
    YDL = None


def playItem(selected_item, session, callback, startPos=0, media_source_id=None):
	from .EmbyPlayer import EmbyPlayer
	infobar = InfoBar.instance
	if infobar:
		play_item = selected_item
		if media_source_id:
			media_sources = selected_item.get("MediaSources", [])
			chosen_source = next((ms for ms in media_sources if ms.get("Id") == media_source_id), None)
			if chosen_source:
				# EmbyPlayer always plays MediaSources[0], so move the chosen version to the front
				play_item = dict(selected_item)
				play_item["MediaSources"] = [chosen_source] + [ms for ms in media_sources if ms is not chosen_source]
		LastService = session.nav.getCurrentServiceReferenceOriginal()
		stopThemeMusicThenPlay(session, lambda: session.openWithCallback(callback, EmbyPlayer, item=play_item, startPos=startPos, slist=infobar.servicelist, lastservice=LastService))
	else:
		hideLoadingScreen()


def playQueue(queue, start_index, session, callback, startPos=0):
	from .EmbyPlayer import EmbyPlayer
	infobar = InfoBar.instance
	if infobar:
		LastService = session.nav.getCurrentServiceReferenceOriginal()
		stopThemeMusicThenPlay(session, lambda: session.openWithCallback(callback, EmbyPlayer, item=queue[start_index], startPos=startPos, slist=infobar.servicelist, lastservice=LastService, queue=queue, queue_index=start_index))
	else:
		hideLoadingScreen()


def trailerFailed(failure):
	print(f"[EmbyPlayer] trailer failed: {failure.getTraceback()}")
	hideLoadingScreen()


def playItemTrailer(selected_item, session, callback, startPos=0):
	trailers = selected_item.get("RemoteTrailers", []) if YDL else []
	trailer = trailers[0] if trailers else None
	url_trailer = trailer.get("Url", "").strip() if trailer else ""
	if url_trailer and "youtube" in url_trailer:
		deferred = threads.deferToThread(getYoutubePlaybleUrl, url_trailer)
		deferred.addCallback(boundFunction(openTrailerPlayer, selected_item, session, callback))
		deferred.addErrback(trailerFailed)
	else:
		hideLoadingScreen()


def getYoutubePlaybleUrl(source_url):
	url = ""
	if source_url and "youtube" in source_url:
		try:
			result = YDL.extract_info(source_url, download=False)
			result = YDL.sanitize_info(result)
			stream = result.get("url") if result else None
			if not stream and result:
				# Video and audio come as separate streams, which the player cannot
				# merge. Hand it the master playlist holding both instead.
				for fmt in (result.get("requested_formats") or []) + (result.get("formats") or []):
					stream = fmt.get("manifest_url")
					if stream:
						break
			if stream:
				url = quote(stream)
		except Exception as e:
			print(f" failed {e}")
	return url


def openTrailerPlayer(selected_item, session, callback, result):
	from .EmbyPlayer import EmbyPlayer
	infobar = InfoBar.instance
	if infobar and result:
		LastService = session.nav.getCurrentServiceReferenceOriginal()
		stopThemeMusicThenPlay(session, lambda: session.openWithCallback(callback, EmbyPlayer, item=selected_item, startPos=0, slist=infobar.servicelist, lastservice=LastService, is_trailer=True, trailer_url=result))
	else:
		hideLoadingScreen()


class EmbyItemFunctionButtons(GUIComponent):
	def __init__(self, screen):
		GUIComponent.__init__(self)
		self.screen = screen
		self.onPlayerExit = []
		self.buttons = []
		self.selectedIndex = 0
		self.selectionEnabled = True
		self.isMoveLeftRight = False
		self.collapsible = True
		self.screen.onShow.append(self.onContainerShown)
		self.data = []
		self.resumeIcon = LoadPixmap("%s/resume.png" % plugin_dir)
		self.playIcon = LoadPixmap("%s/play.png" % plugin_dir)
		self.playStartIcon = LoadPixmap("%s/playstart.png" % plugin_dir)
		self.watchedIcon = LoadPixmap("%s/watched.png" % plugin_dir)
		self.trailerIcon = LoadPixmap("%s/trailer.png" % plugin_dir)
		self.unWatchedIcon = LoadPixmap("%s/unwatched.png" % plugin_dir)
		self.favoriteIcon = LoadPixmap("%s/favorite.png" % plugin_dir)
		self.notFavoriteIcon = LoadPixmap("%s/notfavorite.png" % plugin_dir)
		self.tvIcon = LoadPixmap("%s/tv.png" % plugin_dir)
		self.versionsIcon = LoadPixmap("%s/videoversions.png" % plugin_dir)
		self.infoIcon = LoadPixmap("%s/notify_info.png" % plugin_dir)
		# the active skin's INFO key icon, used for the Info button
		self.infoKeyIcon = LoadPixmap(resolveFilename(SCOPE_GUISKIN, "buttons/key_info.png")) or self.infoIcon
		self.selectedMediaSourceId = None
		self.playButtonIndex = 0
		self.font = gFont("Regular", 22)
		self.fontAdditional = gFont("Regular", 22)
		self.foreColorAdditional = 0xffffff
		self.l = eListboxPythonMultiContent()  # noqa: E741
		self.l.setBuildFunc(self.buildEntry)
		self.spacing = 10
		self.orientation = eListbox.orHorizontal
		self.l.setItemHeight(35)
		self.l.setItemWidth(35)

	GUI_WIDGET = eListbox

	def postWidgetCreate(self, instance):
		instance.setSelectionEnable(False)
		instance.setContent(self.l)
		instance.allowNativeKeys(False)

	def onContainerShown(self):
		self.l.setItemHeight(self.instance.size().height())
		self.l.setItemWidth(self.instance.size().width())

	def applySkin(self, desktop, parent):
		attribs = []
		for (attrib, value) in self.skinAttributes[:]:
			if attrib == "font":
				self.font = parseFont(value, parent.scale)
			elif attrib == "fontAdditional":
				self.fontAdditional = parseFont(value, parent.scale)
			elif attrib == "foregroundColor":
				self.foreColor = parseColor(value).argb()
			elif attrib == "foregroundColorAdditional":
				self.foreColorAdditional = parseColor(value).argb()
			elif attrib == "spacing":
				self.spacing = int(value)
			else:
				attribs.append((attrib, value))
		self.skinAttributes = attribs
		self.l.setFont(0, self.font)
		self.l.setFont(1, self.fontAdditional)
		self.instance.setOrientation(self.orientation)
		self.l.setOrientation(self.orientation)
		return GUIComponent.applySkin(self, desktop, parent)

	def moveSelection(self, dir):
		self.isMoveLeftRight = True
		nextPos = self.selectedIndex + dir
		if nextPos < 0 or nextPos >= len(self.buttons):
			return
		self.selectedIndex = nextPos
		self.updateInfo()

	def moveNext(self):
		self.moveSelection(1)

	def movePrevious(self):
		self.moveSelection(-1)

	def focusButton(self, index):
		if not self.buttons:
			return
		self.selectedIndex = max(0, min(index, len(self.buttons) - 1))
		self.isMoveLeftRight = True
		self.updateInfo()

	def isAtHome(self):
		return self.selectedIndex == 0

	def isAtEnd(self):
		return self.selectedIndex == len(self.buttons) - 1

	def getSelectedButton(self):
		return self.buttons[self.selectedIndex]

	def playerExitCallback(self, *result):
		for x in self.onPlayerExit:
			x()

	def resumePlay(self):
		showLoadingScreen(self.screen.session)
		startPos = int(self.item.get("UserData", {}).get("PlaybackPositionTicks", "0")) / 10_000_000
		playItem(self.item, self.screen.session, self.playerExitCallback, startPos=startPos, media_source_id=self.selectedMediaSourceId)

	def playFromBeguinning(self):
		showLoadingScreen(self.screen.session)
		playItem(self.item, self.screen.session, self.playerExitCallback, media_source_id=self.selectedMediaSourceId)

	def playTrailer(self):
		showLoadingScreen(self.screen.session)
		playItemTrailer(self.item, self.screen.session, self.playerExitCallback)

	def playAlbum(self):
		# EmbyItemFunctionButtons doesn't hold the fetched track list itself -
		# the hosting EmbyAlbumItemView does (it already fetched tracks for its
		# track-list widget) - so delegate, same pattern as openVersionsPanel().
		self.screen.playAlbumFromTrack(0)

	def openItemInfo(self):
		self.screen.showItemInfo()

	def openVersionsPanel(self):
		self.screen.openVersionPanel()

	def toggleWatched(self):
		played = self.item.get("UserData", {}).get("Played", False)
		if played:
			threads.deferToThread(EmbyApiClient.sendUnWatched, self.item).addCallback(self.setWatchedCallback)
		else:
			threads.deferToThread(EmbyApiClient.sendWatched, self.item).addCallback(self.setWatchedCallback)

	def toggleFavorite(self):
		isFavorite = self.item.get("UserData", {}).get("IsFavorite", False)
		if isFavorite:
			threads.deferToThread(EmbyApiClient.sendNotFavorite, self.item).addCallback(self.setFavoriteCallback)
		else:
			threads.deferToThread(EmbyApiClient.sendFavorite, self.item).addCallback(self.setFavoriteCallback)

	def gotoSeries(self):
		series_id = self.item.get("SeriesId")
		threads.deferToThread(EmbyApiClient.getSingleItem, series_id).addCallback(self.seriesItemRetrieveCallback)

	def seriesItemRetrieveCallback(self, result):
		from .EmbySeriesItemView import EmbySeriesItemView
		self.screen.session.open(EmbySeriesItemView, result)

	def setWatchedCallback(self, result):
		res, val = result
		if res:
			self.item["UserData"]["Played"] = val
			if val:
				self.item["UserData"]["PlaybackPositionTicks"] = 0
			self.setItem(self.item)
			if val:
				self.screen.exitResult = 4 if self.item.get("Type", None) == "Episode" else 1

	def setFavoriteCallback(self, result):
		res, val = result
		if res:
			self.item["UserData"]["IsFavorite"] = val
			self.setItem(self.item)

	def setItem(self, item):
		is_new_item = not getattr(self, "item", None) or self.item.get("Id") != item.get("Id")
		if is_new_item:
			self.selectedMediaSourceId = None
		self.buttons = []
		self.item = item
		type = item.get("Type", None)
		runtime_ticks = int(item.get("RunTimeTicks", "0"))
		position_ticks = int(item.get("UserData", {}).get("PlaybackPositionTicks", "0"))
		trailers = item.get("RemoteTrailers", [])
		played = item.get("UserData", {}).get("Played", False)
		isFavorite = item.get("UserData", {}).get("IsFavorite", False)
		self.playButtonIndex = 0
		if type == "MusicAlbum":
			self.playButtonIndex = len(self.buttons)
			self.buttons.append((len(self.buttons), self.playIcon, _("Play album"), self.playAlbum))
		elif type != "Series" and type != "BoxSet":
			self.playButtonIndex = len(self.buttons)
			if position_ticks:
				self.buttons.append((len(self.buttons), self.resumeIcon, _("Resume") + " (" + convert_ticks_to_time(position_ticks, is_chapters=True) + ")", self.resumePlay))
				self.buttons.append((len(self.buttons), self.playStartIcon, _("Play from start"), self.playFromBeguinning))
			else:
				self.buttons.append(
					(len(self.buttons), self.playIcon, _("Play"), self.playFromBeguinning))

		if len(trailers) > 0:
			self.buttons.append(
				(len(self.buttons), self.trailerIcon, _("Play trailer"), self.playTrailer))

		self.buttons.append((len(self.buttons), self.watchedIcon if played else self.unWatchedIcon, _("Watched"), self.toggleWatched))

		self.buttons.append((len(self.buttons), self.favoriteIcon if isFavorite else self.notFavoriteIcon, _("Favorite"), self.toggleFavorite))
		if type == "Episode":
			self.buttons.append((len(self.buttons), self.tvIcon, _("Go to series"), self.gotoSeries))
		self.buttons.append((len(self.buttons), self.infoKeyIcon, _("Info"), self.openItemInfo))
		if is_new_item:
			self.focusButton(self.playButtonIndex)
		else:
			self.updateInfo()

	def setSimpleButtons(self, item, playCallback, infoCallback, keepSelection=False):
		self.item = item
		self.selectedMediaSourceId = None
		self.collapsible = False
		self.buttons = [
			(0, self.playIcon, _("Play"), playCallback),
			(1, self.infoIcon, _("More info"), infoCallback),
		]
		self.playButtonIndex = 0
		if keepSelection:
			self.selectedIndex = max(0, min(self.selectedIndex, len(self.buttons) - 1))
			self.isMoveLeftRight = True
			self.updateInfo()
		else:
			self.selectedIndex = self.playButtonIndex
			self.isMoveLeftRight = True
			self.selectionEnabled = False
			self.updateInfo()

	def updateInfo(self):
		l_list = []
		l_list.append((self.buttons,))
		self.l.setList(l_list)

	def enableSelection(self, selection):
		if not selection:
			self.selectedIndex = 0
		self.selectionEnabled = selection
		self.isMoveLeftRight = False
		self.updateInfo()

	def _calcTextSize(self, text, font=None, size=None):
		size = eLabel.calculateTextSize(font, text, size)
		res_width = size.width()
		res_height = size.height()
		return res_width, res_height

	def getDesktopWith(self):
		return getDesktop(0).size().width()

	def getSize(self):
		s = self.instance.size()
		return s.width(), s.height()

	def constructButton(self, res, current_draw_idex, icon, text, height, xPos, yPos, selected=False, spacing=None, backColorSelected=0x32772b, backColor=0x222222, textColor=0xffffff):
		if not spacing:
			spacing = self.spacing

		textWidth = self._calcTextSize(
			text, font=self.font, size=eSize(self.getDesktopWith() // 3, 0))[0]
		if self.collapsible and not selected and (current_draw_idex > 0 or self.isMoveLeftRight):
			textWidth = 0
			text = ""
		rec_height = height
		pixd_width = 0
		pixd_height = 0
		if icon:
			pixd_size = icon.size()
			pixd_width = pixd_size.width()
			pixd_height = pixd_size.height()
			if icon is self.infoKeyIcon and self.playIcon and pixd_width and pixd_height:
				# skins ship the INFO key icon small and wide (about 35x25): fit it
				# into the box of the other button icons keeping its aspect ratio,
				# limited by whichever side is the tighter one
				box = self.playIcon.size()
				scale = min(box.width() / float(pixd_width), box.height() / float(pixd_height))
				pixd_width = max(1, int(round(pixd_width * scale)))
				pixd_height = max(1, int(round(pixd_height * scale)))

		back_color = backColorSelected if selected else backColor
		border_color = 0x404040 if not selected else backColorSelected
		offset = 0

		res.append(MultiContentEntryRectangle(
			pos=(xPos, yPos), size=(textWidth + pixd_width + (55 if text else 40), rec_height),
			cornerRadius=8,
			borderWidth=2, borderColor=border_color,
			backgroundColor=back_color, backgroundColorSelected=back_color))
		offset = xPos + textWidth + pixd_width + (55 if text else 40)

		if icon:
			res.append(MultiContentEntryPixmapAlphaBlend(
				pos=(xPos + 20, yPos + (height - pixd_height) // 2),
				size=(pixd_width, pixd_height),
				png=icon,
				backcolor=None, backcolor_sel=None,
				flags=BT_SCALE | BT_KEEP_ASPECT_RATIO))
			xPos += 30 + pixd_width

		if text:
			res.append(MultiContentEntryText(
				pos=(xPos, yPos + (height - rec_height) // 2), size=(textWidth + 16, rec_height),
				font=0, flags=RT_HALIGN_LEFT | RT_BLEND | RT_VALIGN_CENTER,
				text=text,
				color=textColor, color_sel=textColor))
		offset += spacing
		return offset

	def buildEntry(self, buttons):
		xPos = 0
		yPos = 0
		height = self.instance.size().height()
		res = [None]

		for button in buttons:
			selected = button[0] == self.selectedIndex and self.selectionEnabled
			xPos = self.constructButton(res, button[0], button[1], button[2], height, xPos, yPos, selected)

		return res
