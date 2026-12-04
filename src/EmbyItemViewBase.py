from os.path import join
from PIL import Image
from twisted.internet import threads
from enigma import eSize, ePoint, eTimer
from Components.ActionMap import ActionMap
from Components.Label import Label
from Components.Pixmap import Pixmap
from Screens.Screen import Screen, ScreenSummary

from .EmbyRestClient import EmbyApiClient
from .EmbyInfoLine import EmbyInfoLine
from .EmbyItemFunctionButtons import EmbyItemFunctionButtons
from .EmbyItemInfoScreen import EmbyItemInfoScreen
from .EmbyListController import EmbyListController
from .EmbyNotification import NotificationalScreen
from .EmbyThemeMusic import playThemeMusicForItem, stopThemeMusicIfOwner
from .EmbyVersionPanel import EmbyVersionPanel, EmbyActiveVersionCard
from .Variables import plugin_dir
from . import _


EXIT_RESULT_MOVIE = 1
EXIT_RESULT_SERIES = 2
EXIT_RESULT_BOXSET = 3
EXIT_RESULT_EPISODE = 4
EXIT_RESULT_SEASON = 5


VERSION_EXPAND_STEPS = 6


class EmbyItemViewBase(NotificationalScreen):
	supportsThemeMusic = False

	def __init__(self, session, item, backdrop=None, logo=None):
		NotificationalScreen.__init__(self, session)
		self.setTitle(_("Emby") + item.get("Name"))
		self.exitResult = None
		self.init_loaded = False
		self.backdrop = backdrop
		self.logo = logo
		self.item_id = item.get("Id")
		self.item = item
		self.onShown.append(self.__onShown)
		self.onLayoutFinish.append(self.__onLayoutFinished)
		self.onClose.append(self.__onThemeMusicClose)
		self.top_widget_pos_y = 0

		self.mask_alpha = Image.open(
			join(plugin_dir, "mask_l.png")).convert("RGBA").split()[3]
		if self.mask_alpha.mode != "L":
			self.mask_alpha = self.mask_alpha.convert("L")

		self.availableWidgets = ["f_buttons"]
		self.selected_widget = "f_buttons"
		self["title_logo"] = Pixmap()
		self["title"] = Label()
		self["infoline"] = EmbyInfoLine(self)
		self["plot"] = Label()
		self["backdrop"] = Pixmap()
		self["f_buttons"] = EmbyItemFunctionButtons(self)
		self["f_buttons"].onPlayerExit.append(self.__onPlayerClosed)
		self.lists = {}
		self["active_version"] = EmbyActiveVersionCard()
		self["version_panel_bg"] = Label("")
		self["version_panel_bg"].hide()
		self["version_panel_title"] = Label(_("Select Version"))
		self["version_panel"] = EmbyVersionPanel(self)
		self.lists["version_panel"] = EmbyListController(self["version_panel"], self["version_panel_title"])
		self.versionPanelOpen = False
		self.activeVersionVisible = False
		self.expandTimer = eTimer()
		self.expandTimer.callback.append(self.versionPanelExpandStep)
		self["actions"] = ActionMap(["E2EmbyActions",],
									{
			"cancel": self.__closeScreen,  # KEY_RED / KEY_EXIT
			"ok": self.processItem,
		}, -1)
		self["info_actions"] = ActionMap(["E2EmbyActions", "InfobarEPGActions"],
										 {
			"info": self.showItemInfo,
			"epg": self.showItemInfo,
			"InfoPressed": self.showItemInfo,
			"EPGPressed": self.showItemInfo,
		}, -1)
		self["nav_actions"] = ActionMap(["NavigationActions",],
										{
			"up": self.up,
			"down": self.down,
			"left": self.left,
			"right": self.right,
		}, -2)

	def __closeScreen(self):
		if self.versionPanelOpen:
			self.closeVersionPanel()
			return
		self.close(self.exitResult)

	def __onThemeMusicClose(self):
		if self.supportsThemeMusic:
			stopThemeMusicIfOwner(self)

	def onPlayerClosedResult(self):
		pass

	def __onPlayerClosed(self):
		self.onPlayerClosedResult()
		self.loadItemInfoFromServer(self.item_id)
		self["infoline"].updateInfo(self.item)
		self["f_buttons"].setItem(self.item)
		self.updateActiveVersionCard()

	def preLayoutFinished(self):
		pass

	def __onLayoutFinished(self):
		if not self.init_loaded:
			self["title"].text = ""
			keys = list(self.lists.keys())
			top_widget = keys[0] if len(keys) > 1 else self.availableWidgets[0]
			if top_widget != "f_buttons":
				self.top_widget_pos_y = self.lists[top_widget].getTopLeftCornerPos()[1]
			else:
				self.top_widget_pos_y = self[top_widget].instance.position().y()
			load_res = self.loadItemInfoFromServer(self.item_id)
			self.preLayoutFinished()
			self.loadItemInUI(load_res)
			self.onLayoutFinishedInject()
			if self.supportsThemeMusic:
				playThemeMusicForItem(self.item_id, self)
			self.init_loaded = True

	def onLayoutFinishedInject(self):
		self.onLayoutFinishedLast()

	def onLayoutFinishedLast(self, result=None):
		y = self.top_widget_pos_y
		for widget in self.lists:
			if widget in self.availableWidgets:
				self.lists[widget].move(40, y).visible(True)
				y += self.lists[widget].getHeight() + 40
			else:
				self.lists[widget].visible(False)
			self.lists[widget].enableSelection(False)
			if widget == self.selected_widget:
				self.lists[widget].enableSelection(True)

	def loadItemInUI(self, result):
		self["f_buttons"].setItem(self.item)
		self.updateActiveVersionCard()
		self.loadItemDetails(self.item, self.backdrop)

	def __onShown(self):
		pass

	def processItem(self):
		if self.versionPanelOpen:
			self.confirmVersionSelection()
			return
		if self.selected_widget == "active_version":
			self.openVersionPanel()
			return
		if self.selected_widget == "f_buttons":
			self["f_buttons"].getSelectedButton()[3]()

	def showItemInfo(self):
		if self.versionPanelOpen:
			return
		self.session.open(EmbyItemInfoScreen, self.item, getattr(self, "backdrop", None))

	def openVersionPanel(self):
		if self.versionPanelOpen:
			self.closeVersionPanel()
			return
		media_sources = self.item.get("MediaSources", [])
		if len(media_sources) < 2:
			return
		# the card expands in place: one rounded container grows out of it and
		# the version rows slide open right beneath it, the card acting as header
		card = self["active_version"]
		card.setExpanded(True)
		self["f_buttons"].instance.hide()
		self["version_panel"].panelWidth = card.instance.size().width()
		self["version_panel"].loadVersions(media_sources, self["f_buttons"].selectedMediaSourceId)
		self.versionPanelOpen = True
		self.startVersionPanelExpand()

	def startVersionPanelExpand(self):
		pad = 8
		card_pos = self["active_version"].instance.position()
		card_size = self["active_version"].instance.size()
		list_size = self["version_panel"].instance.size()
		self.expandX = card_pos.x() - pad
		self.expandY = card_pos.y() - pad
		self.expandWidth = card_size.width() + 2 * pad
		self.expandStartHeight = card_size.height() + 2 * pad
		self.expandEndHeight = self.expandStartHeight + list_size.height() + 4
		self.expandStep = 0
		self["version_panel"].instance.move(ePoint(card_pos.x(), card_pos.y() + card_size.height() + pad))
		self["version_panel"].instance.hide()
		self["version_panel_bg"].instance.move(ePoint(self.expandX, self.expandY))
		self["version_panel_bg"].instance.resize(eSize(self.expandWidth, self.expandStartHeight))
		self["version_panel_bg"].show()
		self.expandTimer.start(25, True)

	def versionPanelExpandStep(self):
		if not self.versionPanelOpen:
			return
		self.expandStep += 1
		steps = VERSION_EXPAND_STEPS
		ratio = self.expandStep / float(steps)
		ratio = 1 - (1 - ratio) * (1 - ratio)  # ease out
		height = int(self.expandStartHeight + (self.expandEndHeight - self.expandStartHeight) * ratio)
		self["version_panel_bg"].instance.resize(eSize(self.expandWidth, height))
		if self.expandStep < steps:
			self.expandTimer.start(25, True)
		else:
			self["version_panel"].instance.show()

	def updateActiveVersionCard(self, keepFocus=False):
		sources = self.item.get("MediaSources", [])
		active = None
		if len(sources) > 1:
			chosen_id = self["f_buttons"].selectedMediaSourceId
			active = next((ms for ms in sources if ms.get("Id") == chosen_id), sources[0])
		self.activeVersionVisible = active is not None
		self["active_version"].setVersion(active)
		if not keepFocus:
			self["active_version"].setFocused(False)
		self.fitPlotToFreeSpace()

	def fitPlotToFreeSpace(self):
		# Let the description use all the room above the next element: above the
		# version card when it is shown, otherwise down to the buttons bar.
		card = self["active_version"].instance
		if not card or not self["plot"].instance or not self["f_buttons"].instance:
			return
		plot_pos = self["plot"].instance.position()
		plot_size = self["plot"].instance.size()
		if self.activeVersionVisible:
			limit = card.position().y() - 15
			height = max(40, limit - plot_pos.y())
		else:
			limit = self["f_buttons"].instance.position().y() - 20
			height = max(plot_size.height(), limit - plot_pos.y())
		self["plot"].instance.resize(eSize(plot_size.width(), height))

	def focusActiveVersionCard(self, focus):
		self["active_version"].setFocused(focus)
		if focus:
			self.selected_widget = "active_version"
			self["f_buttons"].enableSelection(False)
		else:
			self.selected_widget = "f_buttons"
			self["f_buttons"].enableSelection(True)
			self["f_buttons"].focusButton(self["f_buttons"].playButtonIndex)

	def confirmVersionSelection(self):
		chosen_source = self["version_panel"].getSelectedMediaSource()
		self.closeVersionPanel()
		if chosen_source:
			self["f_buttons"].selectedMediaSourceId = chosen_source.get("Id")
			self.updateActiveVersionCard(keepFocus=True)
			self.updateChaptersForMediaSource(chosen_source)

	def closeVersionPanel(self):
		self.versionPanelOpen = False
		self.expandTimer.stop()
		self["active_version"].setExpanded(False)
		self["version_panel"].instance.hide()
		self["version_panel_bg"].hide()
		self["f_buttons"].instance.show()
		# the dropdown was opened from the card, so hand focus back to it
		self.focusActiveVersionCard(self.activeVersionVisible)

	def updateChaptersForMediaSource(self, media_source):
		pass

	def up(self):
		if self.versionPanelOpen:
			self["version_panel"].moveUp()
			return
		if self.selected_widget == "active_version":
			return
		if self.selected_widget == "f_buttons" and self.activeVersionVisible:
			self.focusActiveVersionCard(True)
			return
		keys = list(self.lists.keys())
		keys = [key for key in keys if key in self.availableWidgets]
		if self.selected_widget == "episodes_list":
			self.selected_widget = "seasons_list"
			self["episodes_list"].toggleSelection(False)
			self["seasons_list"].enableSelection(True)
		elif self.selected_widget == "seasons_list":
			self["seasons_list"].enableSelection(False)
			self.selected_widget = "f_buttons"
			self["f_buttons"].enableSelection(True)
		elif self.selected_widget != "f_buttons":
			current_widget_index = keys.index(self.selected_widget)
			if current_widget_index == 0:
				self.lists[self.selected_widget].enableSelection(False)
				self.selected_widget = "f_buttons"
				self["f_buttons"].enableSelection(True)
				return

			y = self.top_widget_pos_y

			prevWidgetName = keys[current_widget_index - 1]
			prevItem = self.lists[prevWidgetName]
			prevItem.move(40, y).visible(True).enableSelection(True)
			y += prevItem.getHeight() + 40
			self.selected_widget = prevWidgetName

			for item in keys[current_widget_index:]:
				self.lists[item].move(40, y).enableSelection(False)
				y += self.lists[item].getHeight() + 40

	def down(self):
		if self.versionPanelOpen:
			self["version_panel"].moveDown()
			return
		if self.selected_widget == "active_version":
			self.focusActiveVersionCard(False)
			return
		keys = list(self.lists.keys())
		keys = [key for key in keys if key in self.availableWidgets]
		if self.selected_widget == "f_buttons":
			if "seasons_list" in self:
				self.selected_widget = "seasons_list"
				self["f_buttons"].enableSelection(False)
				self["seasons_list"].enableSelection(True)
			else:
				self.selected_widget = keys[0]
				self.lists[self.selected_widget].enableSelection(True)
				self["f_buttons"].enableSelection(False)
		elif self.selected_widget == "seasons_list":
			self.selected_widget = keys[0]
			self.lists[self.selected_widget].enableSelection(True)
			self["seasons_list"].enableSelection(False)
		elif self.selected_widget != "f_buttons":
			current_widget_index = keys.index(self.selected_widget)
			if current_widget_index == len(keys) - 1:
				return
			safe_index = min(current_widget_index + 1, len(keys))
			for item in keys[:safe_index]:
				self.lists[item].visible(False).enableSelection(False)

			y = self.top_widget_pos_y
			selEnabled = True
			for item in keys[safe_index:]:
				self.lists[item].move(40, y).enableSelection(selEnabled)
				y += self.lists[item].getHeight() + 40
				if selEnabled:
					self.selected_widget = item
				selEnabled = False

	def left(self):
		if self.versionPanelOpen or self.selected_widget == "active_version":
			return
		if self.selected_widget == "f_buttons":
			self["f_buttons"].movePrevious()
		else:
			self[self.selected_widget].instance.moveSelection(self[self.selected_widget].moveLeft)

	def right(self):
		if self.versionPanelOpen or self.selected_widget == "active_version":
			return
		if self.selected_widget == "f_buttons":
			self["f_buttons"].moveNext()
		else:
			if hasattr(self[self.selected_widget].instance, "nextItem"):
				self[self.selected_widget].instance.moveSelection(
					self[self.selected_widget].instance.nextItem)
			else:
				self[self.selected_widget].instance.moveSelection(
					self[self.selected_widget].instance.moveRight)

	def infoRetrieveInject(self, item):
		pass

	def loadItemInfoFromServer(self, item_id):
		self.item = EmbyApiClient.getSingleItem(item_id=item_id)
		return True

	def injectAfterLoad(self, item):
		pass

	def loadLogo(self, logo_pix):
		if logo_pix:
			self.logo = logo_pix
			self["title_logo"].setPixmap(self.logo)
			self["title"].text = ""
		else:
			itemType = self.item.get("Type", None)
			if itemType == "Episode":
				self["title"].text = " ".join(
					self.item.get("SeriesName", "").splitlines())
			else:
				self["title"].text = " ".join(
					self.item.get("Name", "").splitlines())
			self["title_logo"].setPixmap(None)

	def loadItemDetails(self, item, backdrop_pix):
		item_id = item.get("Id")
		parent_b_item_id = item.get("ParentLogoItemId")
		if parent_b_item_id:
			item_id = parent_b_item_id

		logo_tag = item.get("ImageTags", {}).get("Logo", None)
		parent_logo_tag = item.get("ParentLogoImageTag", None)
		if parent_logo_tag:
			logo_tag = parent_logo_tag

		itemType = item.get("Type", None)

		if logo_tag:
			if self.logo:
				self.loadLogo(self.logo)
			else:
				logo_widget_size = self["title_logo"].instance.size()
				max_w = logo_widget_size.width()
				max_h = logo_widget_size.height()
				threads.deferToThread(lambda: EmbyApiClient.getItemImage(item_id=item_id, logo_tag=logo_tag, max_width=max_w, max_height=max_h, image_type="Logo", format="png")).addCallback(self.loadLogo)
		else:
			if itemType == "Episode":
				self["title"].text = " ".join(
					item.get("SeriesName", "").splitlines())
			else:
				self["title"].text = " ".join(
					item.get("Name", "").splitlines())
			self["title_logo"].setPixmap(None)

		self["infoline"].updateInfo(item)

		self.infoRetrieveInject(item=item)

		self["plot"].text = item.get("Overview", "")

		if backdrop_pix:
			self["backdrop"].setPixmap(backdrop_pix)
		else:
			backdrop_image_tags = item.get("BackdropImageTags", [])
			parent_backdrop_image_tags = item.get(
				"ParentBackdropImageTags", [])
			if parent_backdrop_image_tags:
				backdrop_image_tags = parent_backdrop_image_tags

			if not backdrop_image_tags or len(backdrop_image_tags) == 0:
				self["backdrop"].setPixmap(None)
			else:
				icon_img = backdrop_image_tags[0]
				parent_b_item_id = item.get("ParentBackdropItemId")
				if parent_b_item_id:
					item_id = parent_b_item_id

				threads.deferToThread(self.downloadCover, item_id, icon_img)

		self.injectAfterLoad(item)

	def downloadCover(self, item_id, icon_img):
		backdrop_pix = EmbyApiClient.getItemImage(
			item_id=item_id, logo_tag=icon_img, width=1280, image_type="Backdrop", alpha_channel=self.mask_alpha)
		if backdrop_pix:
			self["backdrop"].setPixmap(backdrop_pix)
		else:
			self["backdrop"].setPixmap(None)
