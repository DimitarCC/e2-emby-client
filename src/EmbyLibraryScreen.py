from os.path import join
from urllib.parse import quote
from twisted.internet import reactor, threads
from PIL import Image

from enigma import eServiceReference, eTimer
from Components.ActionMap import ActionMap, HelpableActionMap, NumberActionMap
from Components.config import config
from Components.Label import Label
from Components.Pixmap import Pixmap
from Screens.InfoBar import InfoBar
from Screens.Screen import Screen

from .EmbyGridList import EmbyGridList
from .EmbyList import EmbyList
from .EmbyListController import EmbyListController
from .EmbyMusicRowList import EmbyMusicRowList
from .EmbyRestClient import EmbyApiClient
from .EmbyBranding import applyServerBranding
from .EmbyInfoLine import EmbyInfoLine
from .EmbyItemFunctionButtons import playQueue
from .EmbyMovieItemView import EmbyMovieItemView
from .EmbyEpisodeItemView import EmbyEpisodeItemView
from .EmbyBoxSetItemView import EmbyBoxSetItemView
from .EmbySeriesItemView import EmbySeriesItemView
from .EmbyLibraryHeaderButtons import EmbyLibraryHeaderButtons
from .EmbyLibraryCharacterBar import EmbyLibraryCharacterBar
from .EmbyLoadingScreen import showLoadingScreen
from .EmbyNotification import NotificationalScreen
from .EmbyToolbarChips import EmbyChip, EmbyChipBar, loadChipPixmaps
from .EmbySortFilter import EmbySortFilterState, EmbyOptionsOverlay, getDefaultSort, getSortLabel, KIND_MOVIES, KIND_SERIES, KIND_BOXSETS, KIND_ALBUMS, KIND_ARTISTS, KIND_PHOTOS
from .Variables import plugin_dir, PAGERSUPPORT
from . import _


GRID_ROW_WIDGETS = ("list_music_recent", "list_music_frequent")


MODE_RECOMMENDATIONS = 0
MODE_LIST = 1
MODE_FAVORITES = 2
MODE_ALBUMS = 3
MODE_ARTISTS = 4
MODE_ARTIST_ALBUMS = 5
MODE_BROWSE = 6  # the "Folders" tab
MODE_VIDEOS = 7
MODE_PHOTOS = 8
MODE_TAGS = 9
MODE_TAG_ITEMS = 10
PHOTO_MODES = (MODE_BROWSE, MODE_VIDEOS, MODE_PHOTOS, MODE_TAGS, MODE_TAG_ITEMS)
# header tab command -> the mode it shows (a tag's items belong to the "tags" tab)
PHOTO_TAB_MODES = {"videos": MODE_VIDEOS, "photos": MODE_PHOTOS, "tags": MODE_TAGS, "browse": MODE_BROWSE}

PHOTO_LIBRARY_TYPES = ("homevideos", "photos")
FOLDER_ITEM_TYPES = ("Folder", "PhotoAlbum", "CollectionFolder", "UserView")


class E2EmbyLibrary(NotificationalScreen):
	pager = """<widget addon="Pager" connection="list" position="745,145+e-220+10" size="500,25" transparent="1" backgroundColor="background" zPosition="40" />"""
	skin = [f"""<screen name="E2EmbyLibrary" position="fill">
					<widget name="header" position="center,30" size="700,50" font="Bold;32" transparent="1" alphaBlend="1"/>
					<widget name="logo_emby" position="60,30" size="198,60" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/E2EmbyClient/emby-verysmall.png" alphatest="blend"/>
					<widget name="logo_jellyfin" position="60,30" size="198,60" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/E2EmbyClient/jellyfin-logo.svg" alphatest="blend"/>
					<widget backgroundColor="background" font="Bold; 50" alphatest="blend" foregroundColor="white" halign="right" position="e-275,25" render="Label" size="220,60" source="global.CurrentTime" valign="center" zPosition="20" cornerRadius="20" transparent="1"  shadowColor="black" shadowOffset="-1,-1">
						<convert type="ClockToText">Default</convert>
					</widget>
					<widget name="charbar" position="40,130" size="40,e-130-70" scrollbarMode="showNever" itemHeight="40" font="Regular;20" transparent="1" />
					<widget name="list" position="90,130" size="e-20-90,e-130-70" scrollbarMode="showOnDemand" iconWidth="225" iconHeight="315" font="Regular;22" transparent="1" />
					{(pager if PAGERSUPPORT else "")}
					<widget name="count_txt" position="e-350,e-62" size="300,34" font="Regular;22" foregroundColor="#aaaaaa" halign="right" valign="center" transparent="1" noWrap="1" zPosition="3"/>
					<widget name="sort_bg" position="90,e-62" size="84,34" backgroundColor="#001e1e1e" cornerRadius="17" widgetBorderWidth="1" widgetBorderColor="#555555" zPosition="3"/>
					<widget name="sort_cap" position="100,e-51" size="28,12" backgroundColor="#d4a82a" cornerRadius="6" zPosition="4"/>
					<widget name="sort_icon" position="136,e-58" size="26,26" scale="1" alphatest="blend" zPosition="4"/>
					<widget name="sort_txt" position="168,e-62" size="100,34" font="Regular;22" valign="center" transparent="1" noWrap="1" zPosition="4"/>
					<widget name="sort_arrow" position="168,e-55" size="20,20" scale="1" alphatest="blend" zPosition="4"/>
					<widget name="filter_bg" position="90,e-62" size="84,34" backgroundColor="#001e1e1e" cornerRadius="17" widgetBorderWidth="1" widgetBorderColor="#555555" zPosition="3"/>
					<widget name="filter_cap" position="100,e-51" size="28,12" backgroundColor="#2d6db5" cornerRadius="6" zPosition="4"/>
					<widget name="filter_icon" position="136,e-58" size="26,26" scale="1" alphatest="blend" zPosition="4"/>
					<widget name="filter_txt" position="168,e-62" size="100,34" font="Regular;22" valign="center" transparent="1" noWrap="1" zPosition="4"/>
					<widget name="reset_bg" position="90,e-62" size="84,34" backgroundColor="#001e1e1e" cornerRadius="17" widgetBorderWidth="1" widgetBorderColor="#555555" zPosition="3"/>
					<widget name="reset_cap" position="100,e-51" size="28,12" backgroundColor="#32772b" cornerRadius="6" zPosition="4"/>
					<widget name="reset_txt" position="136,e-62" size="100,34" font="Regular;22" valign="center" transparent="1" noWrap="1" zPosition="4"/>
					<widget name="empty_txt" position="90,420" size="e-110,120" font="Regular;32" halign="center" valign="center" foregroundColor="#888888" transparent="1" zPosition="5"/>
					<widget name="ov_bg" position="0,0" size="100,100" backgroundColor="#00141414" cornerRadius="14" widgetBorderWidth="1" widgetBorderColor="#555555" zPosition="10"/>
					<widget name="ov_icon" position="0,0" size="32,32" scale="1" alphatest="blend" zPosition="11"/>
					<widget name="ov_title" position="0,0" size="100,40" font="Bold;30" valign="center" transparent="1" zPosition="11"/>
					<widget name="ov_active" position="0,0" size="100,40" font="Regular;24" halign="right" valign="center" foregroundColor="#d4a82a" transparent="1" zPosition="11"/>
					<widget name="ov_line" position="0,0" size="100,2" backgroundColor="#d4a82a" zPosition="11"/>
					<widget name="ov_div" position="0,0" size="1,100" backgroundColor="#444444" zPosition="11"/>
					<widget name="ov_foot" position="0,0" size="100,1" backgroundColor="#444444" zPosition="11"/>
					<widget name="ov_cats" position="0,0" size="100,100" itemHeight="52" font="Regular;24" scrollbarMode="showNever" transparent="1" zPosition="11"/>
					<widget name="ov_opts" position="0,0" size="100,100" itemHeight="52" font="Regular;24" scrollbarMode="showOnDemand" transparent="1" zPosition="11"/>
					<widget name="ov_empty" position="0,0" size="100,100" font="Regular;26" halign="center" valign="center" foregroundColor="#888888" transparent="1" zPosition="12"/>
					<widget name="ov_cap0" position="0,0" size="44,16" font="Bold;18" halign="center" valign="center" backgroundColor="#555555" foregroundColor="#ffffff" cornerRadius="8" zPosition="11"/>
					<widget name="ov_hint0" position="0,0" size="100,32" font="Regular;22" foregroundColor="#cccccc" valign="center" transparent="1" noWrap="1" zPosition="11"/>
					<widget name="ov_cap1" position="0,0" size="44,16" font="Bold;18" halign="center" valign="center" backgroundColor="#555555" foregroundColor="#ffffff" cornerRadius="8" zPosition="11"/>
					<widget name="ov_hint1" position="0,0" size="100,32" font="Regular;22" foregroundColor="#cccccc" valign="center" transparent="1" noWrap="1" zPosition="11"/>
					<widget name="ov_cap2" position="0,0" size="44,16" font="Bold;18" halign="center" valign="center" backgroundColor="#555555" foregroundColor="#ffffff" cornerRadius="8" zPosition="11"/>
					<widget name="ov_hint2" position="0,0" size="100,32" font="Regular;22" foregroundColor="#cccccc" valign="center" transparent="1" noWrap="1" zPosition="11"/>
					<widget name="ov_cap3" position="0,0" size="44,16" font="Bold;18" halign="center" valign="center" backgroundColor="#555555" foregroundColor="#ffffff" cornerRadius="8" zPosition="11"/>
					<widget name="ov_hint3" position="0,0" size="100,32" font="Regular;22" foregroundColor="#cccccc" valign="center" transparent="1" noWrap="1" zPosition="11"/>
					<widget name="ov_cap4" position="0,0" size="44,16" font="Bold;18" halign="center" valign="center" backgroundColor="#555555" foregroundColor="#ffffff" cornerRadius="8" zPosition="11"/>
					<widget name="ov_hint4" position="0,0" size="100,32" font="Regular;22" foregroundColor="#cccccc" valign="center" transparent="1" noWrap="1" zPosition="11"/>
					<widget name="backdrop" position="0,0" size="e,e" alphatest="blend" zPosition="-3" scaleFlags="moveRightTop"/>
					<widget name="title_logo" position="60,140" size="924,80" alphatest="blend"/>
					<widget name="title" position="60,130" size="924,80" alphatest="blend" font="Bold;70" transparent="1" noWrap="1"/>
					<widget name="subtitle" position="60,235" size="924,40" alphatest="blend" font="Bold;35" transparent="1"/>
					<widget name="infoline" position="60,240" size="e-120,60" font="Bold;32" fontAdditional="Bold;28" transparent="1" />
					<widget name="plot" position="60,310" size="924,168" alphatest="blend" font="Regular;30" transparent="1"/>
					<widget name="list_watching_header" position="55,570" size="900,40" alphatest="blend" font="Regular;28" valign="center" halign="left" transparent="1" noWrap="1"/>
					<widget name="list_watching" position="40,620" size="e-80,268" iconWidth="338" iconHeight="192" scrollbarMode="showNever" iconType="Thumb" transparent="1" />
					<widget name="list_recent_added_header" position="55,928" size="900,40" alphatest="blend" font="Regular;28" valign="center" halign="left" transparent="1" noWrap="1"/>
					<widget name="list_recent_added" position="40,978" size="e-80,426" iconWidth="232" iconHeight="330" scrollbarMode="showNever" iconType="Primary" transparent="1" />
					<widget name="list_latest_music_header" position="55,928" size="900,40" alphatest="blend" font="Regular;28" valign="center" halign="left" transparent="1" noWrap="1"/>
					<widget name="list_latest_music" position="40,978" size="e-80,300" iconWidth="225" iconHeight="225" scrollbarMode="showNever" iconType="Primary" transparent="1" />
					<widget name="list_music_recent_header" position="55,1330" size="900,40" alphatest="blend" font="Regular;28" valign="center" halign="left" transparent="1" noWrap="1"/>
					<widget name="list_music_recent" position="40,1380" size="e-80,180" columns="3" iconHeight="64" font="Regular;24" badgeFont="Regular;20" scrollbarMode="showNever" transparent="1" />
					<widget name="list_music_frequent_header" position="55,1610" size="900,40" alphatest="blend" font="Regular;28" valign="center" halign="left" transparent="1" noWrap="1"/>
					<widget name="list_music_frequent" position="40,1660" size="e-80,180" columns="3" iconHeight="64" font="Regular;24" badgeFont="Regular;20" scrollbarMode="showNever" transparent="1" />
					<widget name="list_recommend_header_0" position="55,1286" size="1400,40" alphatest="blend" font="Regular;28" valign="center" halign="left" transparent="1" noWrap="1"/>
					<widget name="list_recommend_0" position="40,1336" size="e-80,426" iconWidth="232" iconHeight="330" scrollbarMode="showNever" iconType="Primary" transparent="1" />
					<widget name="list_recommend_header_1" position="55,1644" size="1400,40" alphatest="blend" font="Regular;28" valign="center" halign="left" transparent="1" noWrap="1"/>
					<widget name="list_recommend_1" position="40,1694" size="e-80,426" iconWidth="232" iconHeight="330" scrollbarMode="showNever" iconType="Primary" transparent="1" />
					<widget name="list_recommend_header_2" position="55,2002" size="1400,40" alphatest="blend" font="Regular;28" valign="center" halign="left" transparent="1" noWrap="1"/>
					<widget name="list_recommend_2" position="40,2052" size="e-80,426" iconWidth="232" iconHeight="330" scrollbarMode="showNever" iconType="Primary" transparent="1" />
					<widget name="list_recommend_header_3" position="55,2360" size="1400,40" alphatest="blend" font="Regular;28" valign="center" halign="left" transparent="1" noWrap="1"/>
					<widget name="list_recommend_3" position="40,2410" size="e-80,426" iconWidth="232" iconHeight="330" scrollbarMode="showNever" iconType="Primary" transparent="1" />
					<widget name="list_recommend_header_4" position="55,2718" size="1400,40" alphatest="blend" font="Regular;28" valign="center" halign="left" transparent="1" noWrap="1"/>
					<widget name="list_recommend_4" position="40,2768" size="e-80,426" iconWidth="232" iconHeight="330" scrollbarMode="showNever" iconType="Primary" transparent="1" />
					<widget name="list_recommend_header_5" position="55,3076" size="1400,40" alphatest="blend" font="Regular;28" valign="center" halign="left" transparent="1" noWrap="1"/>
					<widget name="list_recommend_5" position="40,3126" size="e-80,426" iconWidth="232" iconHeight="330" scrollbarMode="showNever" iconType="Primary" transparent="1" />
				</screen>"""]  # noqa: E101

	def __init__(self, session, library):
		NotificationalScreen.__init__(self, session)
		self.exitResult = 0
		self.library = library
		self.library_id = library.get("Id", "0") if EmbyApiClient.isJellyfin else int(library.get("Id", "0"))
		self["logo_emby"] = Pixmap()
		self["logo_jellyfin"] = Pixmap()
		self.type = library.get("CollectionType")
		self.is_photo_lib = self.type in PHOTO_LIBRARY_TYPES
		# folders entered so far while browsing a photo library: [(folder id, name)]
		self.folder_stack = []
		self.selected_tag = None
		self.is_init = False
		self.selected_widget = None
		self.last_selected_widget = None
		self.last_item_id = None
		self.backdrop_pix = None
		self.logo_pix = None
		self.mode = MODE_RECOMMENDATIONS
		self.selected_artist_id = None
		# Movies/Series use portrait poster art; Albums/Artists use square
		# covers - EmbyGridList is a single shared widget instance, so its icon
		# size is switched at runtime (see setIconSize()) rather than skinned
		# per-mode. Matches the skin's "list" widget iconWidth/iconHeight.
		self.list_portrait_icon_size = (225, 315)
		self.list_square_icon_size = 225
		self.plot_posy_orig = 310
		self.plot_height_orig = 168
		self.plot_width_orig = 924
		self.top_pos = 570
		self.setTitle(_("Emby Library"))
		self.sel_timer = eTimer()
		self.sel_timer.callback.append(self.trigger_sel_changed_event)
		self.mask_alpha = Image.open(join(plugin_dir, "mask_l.png")).convert("RGBA").split()[3]
		if self.mask_alpha.mode != "L":
			self.mask_alpha = self.mask_alpha.convert("L")
		self.list_data = []
		self.available_widgets = []
		# sort/filter state per grid mode, kept for as long as the screen lives
		self.views = {}
		self.filter_values = {}
		self.filter_loading = False
		self["count_txt"] = Label()
		self["empty_txt"] = Label()
		self["sort_bg"] = Label()
		self["sort_cap"] = Label()
		self["sort_icon"] = Pixmap()
		self["sort_txt"] = Label()
		self["sort_arrow"] = Pixmap()
		self["filter_bg"] = Label()
		self["filter_cap"] = Label()
		self["filter_icon"] = Pixmap()
		self["filter_txt"] = Label()
		self["reset_bg"] = Label()
		self["reset_cap"] = Label()
		self["reset_txt"] = Label()
		# compact chips that unfold to show their value (see EmbyToolbarChips)
		self.chip_sort = EmbyChip(self, "sort", has_arrow=True, always_expanded=True)
		self.chip_filter = EmbyChip(self, "filter")
		self.chip_reset = EmbyChip(self, "reset", always_expanded=True, has_icon=False)
		self.chip_bar = EmbyChipBar([self.chip_sort, self.chip_filter, self.chip_reset])
		self.chip_pixmaps = {}
		self.overlay = EmbyOptionsOverlay(self)  # sort/filter card expanding out of its chip
		self.onClose.append(self.chip_bar.stop)
		self.onClose.append(self.overlay.stop)
		self["header"] = EmbyLibraryHeaderButtons(self)
		self["charbar"] = EmbyLibraryCharacterBar()
		self["list"] = EmbyGridList()
		self["list"].fit_icons = self.is_photo_lib
		self["title_logo"] = Pixmap()
		self["title"] = Label()
		self["subtitle"] = Label()
		self["infoline"] = EmbyInfoLine(self)
		self["plot"] = Label()
		self["backdrop"] = Pixmap()
		# self["backdrop_full"] = Pixmap()
		self["list_watching_header"] = Label(_("Continue watching"))
		self["list_watching"] = EmbyList(type="item_fit")

		recently_added_header_text = _("Recently added")
		if self.type == "tvshows":
			recently_added_header_text = _("Recently added series")
		self["list_recent_added_header"] = Label(recently_added_header_text)
		self["list_recent_added"] = EmbyList()

		self["list_latest_music_header"] = Label(_("Latest Music"))
		self["list_latest_music"] = EmbyList()
		self["list_music_recent_header"] = Label(_("Recently Played"))
		self["list_music_recent"] = EmbyMusicRowList()
		self["list_music_frequent_header"] = Label(_("Frequently Played"))
		self["list_music_frequent"] = EmbyMusicRowList()

		self["list_recommend_header_0"] = Label("")
		self["list_recommend_0"] = EmbyList()
		self["list_recommend_header_1"] = Label("")
		self["list_recommend_1"] = EmbyList()
		self["list_recommend_header_2"] = Label("")
		self["list_recommend_2"] = EmbyList()
		self["list_recommend_header_3"] = Label("")
		self["list_recommend_3"] = EmbyList()
		self["list_recommend_header_4"] = Label("")
		self["list_recommend_4"] = EmbyList()
		self["list_recommend_header_5"] = Label("")
		self["list_recommend_5"] = EmbyList()
		self.lists = {}
		self.lists["list_watching"] = EmbyListController(self["list_watching"], self["list_watching_header"])
		self.lists["list_recent_added"] = EmbyListController(self["list_recent_added"], self["list_recent_added_header"])
		self.lists["list_latest_music"] = EmbyListController(self["list_latest_music"], self["list_latest_music_header"])
		self.lists["list_music_recent"] = EmbyListController(self["list_music_recent"], self["list_music_recent_header"])
		self.lists["list_music_frequent"] = EmbyListController(self["list_music_frequent"], self["list_music_frequent_header"])
		self.lists["list_recommend_0"] = EmbyListController(self["list_recommend_0"], self["list_recommend_header_0"])
		self.lists["list_recommend_1"] = EmbyListController(self["list_recommend_1"], self["list_recommend_header_1"])
		self.lists["list_recommend_2"] = EmbyListController(self["list_recommend_2"], self["list_recommend_header_2"])
		self.lists["list_recommend_3"] = EmbyListController(self["list_recommend_3"], self["list_recommend_header_3"])
		self.lists["list_recommend_4"] = EmbyListController(self["list_recommend_4"], self["list_recommend_header_4"])
		self.lists["list_recommend_5"] = EmbyListController(self["list_recommend_5"], self["list_recommend_header_5"])
		self["list_watching"].onSelectionChanged.append(self.onSelectedIndexChanged)
		self["list_recent_added"].onSelectionChanged.append(self.onSelectedIndexChanged)
		self["list_latest_music"].onSelectionChanged.append(self.onSelectedIndexChanged)
		self["list_music_recent"].onSelectionChanged.append(self.onSelectedIndexChanged)
		self["list_music_frequent"].onSelectionChanged.append(self.onSelectedIndexChanged)
		self["list_recommend_0"].onSelectionChanged.append(self.onSelectedIndexChanged)
		self["list_recommend_1"].onSelectionChanged.append(self.onSelectedIndexChanged)
		self["list_recommend_2"].onSelectionChanged.append(self.onSelectedIndexChanged)
		self["list_recommend_3"].onSelectionChanged.append(self.onSelectedIndexChanged)
		self["list_recommend_4"].onSelectionChanged.append(self.onSelectedIndexChanged)
		self["list_recommend_5"].onSelectionChanged.append(self.onSelectedIndexChanged)
		self.onShown.append(self.__onShown)
		self.onLayoutFinish.append(self.__onLayoutFinished)

		self["actions"] = ActionMap(["E2EmbyActions",],
									{
			"cancel": self.__closeScreen,  # KEY_RED / KEY_EXIT
			"ok": self.processItem,
		}, -1)

		# colour keys: yellow = sort, blue = filter, green = reset (all only act while a grid is shown)
		self["sortfilter_actions"] = ActionMap(["E2EmbyActions",],
											   {
			"yellow": self.keyYellow,  # KEY_YELLOW
			"blue": self.keyBlue,  # KEY_BLUE
			"save": self.keyGreen,  # KEY_GREEN
		}, -1)

		self["nav_actions"] = ActionMap(["NavigationActions", "MenuActions"],
										{
			"up": self.up,
			"down": self.down,
			"left": self.left,
			"right": self.right,
			"pageUp": self.pageUp,
			"pageDown": self.pageDown,
			"menu": self.menu
		}, -2)

	def __closeScreen(self):
		if self.overlay.isOpen():
			self.overlay.cancel()
			return
		if self.is_photo_lib and self.mode == MODE_BROWSE and self.folder_stack:
			self.folder_stack.pop()
			self.openPhotoMode(MODE_BROWSE)
			return
		if self.is_photo_lib and self.mode == MODE_TAG_ITEMS:
			self.selected_tag = None
			self.openPhotoMode(MODE_TAGS)
			return
		self.close(self.exitResult)

	def __onShown(self):
		if not self.is_init:
			self.is_init = True
			self["header"].setItem(self.library)
			threads.deferToThread(self.loadSuggestedTabItems)
			if self.is_photo_lib:
				self.selected_widget = "list"
				self.openPhotoMode(PHOTO_TAB_MODES[self["header"].buttons[0][2]])
			elif self.type != "boxsets":
				self["list"].hide()
				self["charbar"].hide()
				self["charbar"].enableSelection(False)
				self["list"].toggleSelection(False)
			else:
				self.mode = MODE_LIST
				threads.deferToThread(self.loadItems)
				self.toggleSuggestionSectionVisibility(False)
				self.toggleItemsSectionVisibility(True)
				self.selected_widget = "list"

	def __onLayoutFinished(self):
		applyServerBranding(self)
		plot = self["plot"]
		plot_pos = plot.instance.position()
		plot_size = plot.instance.size()
		self.plot_posy_orig = plot_pos.y()
		self.plot_height_orig = plot_size.height()
		self.plot_width_orig = plot_size.width()
		self.top_pos = self["list_watching_header"].instance.position().y()
		for item in self.lists:
			self.lists[item].visible(False)
		self.chip_pixmaps = loadChipPixmaps()
		self["sort_icon"].setPixmap(self.chip_pixmaps["sort"])
		self["filter_icon"].setPixmap(self.chip_pixmaps["filter"])
		self.chip_bar.setOrigin(self["sort_bg"].instance.position().x(), self["sort_bg"].instance.position().y())
		self.setToolbarVisible(False)
		self.overlay.layoutFinished()

	def onSelectedIndexChanged(self, widget=None, item_id=None):
		sel_widget = self.selected_widget if self.selected_widget != "header" else (self.available_widgets[0] if self.available_widgets else "list")
		if not sel_widget or isinstance(self[sel_widget].selectedItem, tuple):
			return
		if not self[sel_widget].selectedItem and self.mode != MODE_RECOMMENDATIONS:
			return
		if self.last_item_id and self.last_item_id == self[sel_widget].selectedItem.get("Id"):
			return
		self.last_item_id = self[sel_widget].selectedItem.get("Id")

		if not item_id:
			item_id = self[sel_widget].selectedItem.get("Id")

		self.sel_timer.stop()
		self.sel_timer.start(config.plugins.e2embyclient.changedelay.value, True)

	def trigger_sel_changed_event(self):
		sel_widget = self.selected_widget if self.selected_widget != "header" else (self.available_widgets[0] if self.available_widgets else "list")
		threads.deferToThread(self.loadSelectedItemDetails, self[sel_widget].selectedItem, self[sel_widget])

	def pageUp(self):
		if self.overlay.isOpen():
			self.overlay.pageUp()
			return
		self[self.selected_widget].instance.moveSelection(self[self.selected_widget].instance.prevPage)

	def pageDown(self):
		if self.overlay.isOpen():
			self.overlay.pageDown()
			return
		self[self.selected_widget].instance.moveSelection(self[self.selected_widget].instance.nextPage)

	def menu(self):
		if self.overlay.isOpen():
			return
		if self.type == "boxsets":
			return
		if self.selected_widget == "charbar":
			self["charbar"].enableSelection(False)
		else:
			if hasattr(self[self.selected_widget], "enableSelection"):
				self[self.selected_widget].enableSelection(False)
			else:
				self[self.selected_widget].toggleSelection(False)
		self.last_selected_widget = self.selected_widget
		self.selected_widget = "header"
		self[self.selected_widget].setFocused(True)

	def left(self):
		if self.overlay.isOpen():
			self.overlay.left()
			return
		if self.selected_widget is None:
			return

		if self.selected_widget == "charbar" and self.mode in [MODE_LIST, MODE_FAVORITES, MODE_ALBUMS, MODE_ARTISTS, MODE_ARTIST_ALBUMS, *PHOTO_MODES]:
			return
		if self.mode in [MODE_LIST, MODE_FAVORITES, MODE_ALBUMS, MODE_ARTISTS, MODE_ARTIST_ALBUMS, *PHOTO_MODES] and self.selected_widget == "list" and self["list"].getIsAtFirstColumn() and self.charbarAvailable():
			self.selected_widget = "charbar"
			self["list"].toggleSelection(False)
			self["charbar"].enableSelection(True)
			return

		if self.selected_widget == "header":
			self[self.selected_widget].movePrevious()
		else:
			if self[self.selected_widget].selectedIndex > 0:
				self.backdrop_pix = None
				self["backdrop"].setPixmap(None)
			self[self.selected_widget].instance.moveSelection(self[self.selected_widget].moveLeft)

	def right(self):
		if self.overlay.isOpen():
			self.overlay.right()
			return
		if self.selected_widget is None:
			return

		if self.selected_widget == "charbar":
			self.selected_widget = "list"
			self["list"].toggleSelection(True)
			self["charbar"].instance.moveSelectionTo(0)
			self["charbar"].enableSelection(False)
			return

		if self.selected_widget == "header":
			self[self.selected_widget].moveNext()
		else:
			if self[self.selected_widget].selectedIndex < len(self[self.selected_widget].data) - 1:
				self.backdrop_pix = None
				self["backdrop"].setPixmap(None)
			self[self.selected_widget].instance.moveSelection(self[self.selected_widget].moveRight)

	def up(self):
		if self.overlay.isOpen():
			self.overlay.up()
			return
		if self.selected_widget == "header":
			return

		if self.selected_widget in GRID_ROW_WIDGETS and not self[self.selected_widget].getIsAtFirstRow():
			self[self.selected_widget].instance.moveSelection(self[self.selected_widget].instance.moveUp)
			return

		current_widget_index = self.available_widgets.index(self.selected_widget) if self.selected_widget in self.available_widgets else -1
		if (self.selected_widget == "list" and self["list"].getIsAtFirstRow()) or current_widget_index == 0:
			if self.type != "boxsets":
				self[self.selected_widget].toggleSelection(False)
				self.last_selected_widget = self.selected_widget
				self.selected_widget = "header"
				self[self.selected_widget].setFocused(True)
		else:
			if self.selected_widget == "list":
				self[self.selected_widget].instance.moveSelection(self[self.selected_widget].instance.moveUp)
			elif self.selected_widget == "charbar":
				self[self.selected_widget].instance.moveSelection(self[self.selected_widget].moveUp)
			else:
				self.last_item_id = None
				current_widget_index = self.available_widgets.index(self.selected_widget)
				y = self.top_pos

				prevWidgetName = self.available_widgets[current_widget_index - 1]
				prevItem = self.lists[prevWidgetName]
				prevItem.move(40, y).visible(True).enableSelection(True)
				y += prevItem.getHeight() + 40
				self.selected_widget = prevWidgetName

				for item in self.available_widgets[current_widget_index:]:
					self.lists[item].move(40, y).enableSelection(False)
					y += self.lists[item].getHeight() + 40

				self.backdrop_pix = None
				self["backdrop"].setPixmap(None)

				self.onSelectedIndexChanged()

	def down(self):
		if self.overlay.isOpen():
			self.overlay.down()
			return
		current_widget_index = self.available_widgets.index(self.selected_widget) if self.selected_widget in self.available_widgets else -1
		if self.selected_widget == "header":
			self[self.selected_widget].setFocused(False)
			self[self.selected_widget].setSelectedIndex(self.headerIndexForMode())
			self.selected_widget = self.available_widgets[0] if self.mode == MODE_RECOMMENDATIONS and self.available_widgets else "list"
			self[self.selected_widget].toggleSelection(True)
			self.last_selected_widget = self.selected_widget
		else:
			if self.selected_widget == "list":
				self[self.selected_widget].instance.moveSelection(self[self.selected_widget].instance.moveDown)
			elif self.selected_widget == "charbar":
				self[self.selected_widget].instance.moveSelection(self[self.selected_widget].moveDown)
			elif self.selected_widget in GRID_ROW_WIDGETS and not self[self.selected_widget].getIsAtLastRow():
				self[self.selected_widget].instance.moveSelection(self[self.selected_widget].instance.moveDown)
			else:
				if current_widget_index == len(self.available_widgets) - 1:
					return
				self.last_item_id = None
				safe_index = min(current_widget_index + 1, len(self.available_widgets))
				for item in self.available_widgets[:safe_index]:
					self.lists[item].visible(False).enableSelection(False)

				y = self.top_pos
				selEnabled = True
				for item in self.available_widgets[safe_index:]:
					self.lists[item].move(40, y).enableSelection(selEnabled)
					y += self.lists[item].getHeight() + 40
					if selEnabled:
						self.selected_widget = item
					selEnabled = False

				self.backdrop_pix = None
				self["backdrop"].setPixmap(None)
				self.onSelectedIndexChanged()

	def toggleItemsSectionVisibility(self, visible):
		if visible:
			self["list"].show()
			if self.charbarAvailable():
				self["charbar"].show()
			else:
				self["charbar"].hide()
			self.updateToolbar()
		else:
			self["list"].hide()
			self["charbar"].hide()
			self.setToolbarVisible(False)

	def toggleSuggestionSectionVisibility(self, visible):
		if visible:
			self["title_logo"].show()
			self["title"].show()
			self["subtitle"].show()
			self["infoline"].show()
			self["plot"].show()
			self["backdrop"].show()
			self.lists["list_watching"].visible("list_watching" in self.available_widgets)
			self.lists["list_recent_added"].visible("list_recent_added" in self.available_widgets)
			self.lists["list_latest_music"].visible("list_latest_music" in self.available_widgets)
			self.lists["list_music_recent"].visible("list_music_recent" in self.available_widgets)
			self.lists["list_music_frequent"].visible("list_music_frequent" in self.available_widgets)
			self.lists["list_recommend_0"].visible("list_recommend_0" in self.available_widgets)
			self.lists["list_recommend_1"].visible("list_recommend_1" in self.available_widgets)
			self.lists["list_recommend_2"].visible("list_recommend_2" in self.available_widgets)
			self.lists["list_recommend_3"].visible("list_recommend_3" in self.available_widgets)
			self.lists["list_recommend_4"].visible("list_recommend_4" in self.available_widgets)
			self.lists["list_recommend_5"].visible("list_recommend_5" in self.available_widgets)
			self.setWidgetsPosition(True)
		else:
			self["title_logo"].hide()
			self["title"].hide()
			self["subtitle"].hide()
			self["infoline"].hide()
			self["plot"].hide()
			self["backdrop"].hide()
			self.lists["list_watching"].visible(False)
			self.lists["list_recent_added"].visible(False)
			self.lists["list_latest_music"].visible(False)
			self.lists["list_music_recent"].visible(False)
			self.lists["list_music_frequent"].visible(False)
			self.lists["list_recommend_0"].visible(False)
			self.lists["list_recommend_1"].visible(False)
			self.lists["list_recommend_2"].visible(False)
			self.lists["list_recommend_3"].visible(False)
			self.lists["list_recommend_4"].visible(False)
			self.lists["list_recommend_5"].visible(False)

	def headerIndexForMode(self):
		if self.is_photo_lib:
			mode = MODE_TAGS if self.mode == MODE_TAG_ITEMS else self.mode
			for button in self["header"].buttons:
				if PHOTO_TAB_MODES.get(button[2]) == mode:
					return button[0]
			return 0
		return self.mode

	def openPhotoMode(self, mode):
		"""Show one of the photo library tabs (or a tag's items / a sub folder) in the grid."""
		self.list_data = []
		self["list"].loadData([])
		self["charbar"].setList([])
		self.mode = mode
		self["list"].setCompactIcons()
		self.toggleSuggestionSectionVisibility(False)
		self.toggleItemsSectionVisibility(True)
		self.updateCharbar()
		self.updateToolbar()
		self["count_txt"].text = _("Loading...")
		threads.deferToThread(self.photoLoaders()[mode])

	def photoLoaders(self):
		return {MODE_BROWSE: self.loadBrowse, MODE_VIDEOS: self.loadVideos, MODE_PHOTOS: self.loadPhotos, MODE_TAGS: self.loadTags, MODE_TAG_ITEMS: self.loadTagItems}

	def openPhoto(self, selected_item):
		photos = [row[1] for row in self.list_data if row[1].get("Type") == "Photo"]
		start = next((i for i, p in enumerate(photos) if p.get("Id") == selected_item.get("Id")), 0)
		from .EmbyPhotoViewer import EmbyPhotoViewer
		self.session.open(EmbyPhotoViewer, photos, start)

	def clearListWidget(self, target_mode):
		if self.list_data and self.mode != target_mode:
			self["list"].loadData([])
			self.list_data = []
			self["charbar"].setList([])
			self.onSelectedIndexChanged()

	def processItem(self):
		if self.overlay.isOpen():
			self.overlay.ok()
			return
		if self.selected_widget == "header":
			selected_item = self[self.selected_widget].getSelectedButton()
			command = selected_item[2]
			if command == "recommend":
				self.mode = MODE_RECOMMENDATIONS
				self.toggleSuggestionSectionVisibility(True)
				self.toggleItemsSectionVisibility(False)
			elif command == "list":
				self.clearListWidget(MODE_LIST)
				self.mode = MODE_LIST
				self["list"].setIconSize(self.list_portrait_icon_size[0], self.list_portrait_icon_size[1])
				threads.deferToThread(self.loadItems)
				self.toggleSuggestionSectionVisibility(False)
				self.toggleItemsSectionVisibility(True)
			elif command in PHOTO_TAB_MODES:
				self.folder_stack = []
				self.selected_tag = None
				self.openPhotoMode(PHOTO_TAB_MODES[command])
			elif command == "favlist":
				self.clearListWidget(MODE_FAVORITES)
				self.mode = MODE_FAVORITES
				self["list"].setIconSize(self.list_portrait_icon_size[0], self.list_portrait_icon_size[1])
				threads.deferToThread(self.loadFavItems)
				self.toggleSuggestionSectionVisibility(False)
				self.toggleItemsSectionVisibility(True)
			elif command == "albums":
				self.clearListWidget(MODE_ALBUMS)
				self.mode = MODE_ALBUMS
				self["list"].setIconSize(self.list_square_icon_size, self.list_square_icon_size)
				threads.deferToThread(self.loadAlbums)
				self.toggleSuggestionSectionVisibility(False)
				self.toggleItemsSectionVisibility(True)
			elif command == "artists":
				self.clearListWidget(MODE_ARTISTS)
				self.mode = MODE_ARTISTS
				self["list"].setIconSize(self.list_square_icon_size, self.list_square_icon_size)
				threads.deferToThread(self.loadArtists)
				self.toggleSuggestionSectionVisibility(False)
				self.toggleItemsSectionVisibility(True)
		elif self.selected_widget == "charbar":
			char = self[self.selected_widget].selectedItem
			index = 0
			if char != "#":
				index = next((i for i, x in enumerate(self.list_data)
							if x[1].get("Name")[0].upper() == char), -1)
			self.selected_widget = "list"
			self[self.selected_widget].toggleSelection(True)
			self[self.selected_widget].instance.moveSelectionTo(index)
			self["charbar"].enableSelection(False)
		else:
			selected_item = self[self.selected_widget].getCurrentItem()
			if not selected_item:
				return
			item_type = selected_item.get("Type")
			if self.is_photo_lib:
				if item_type == "Tag":
					self.selected_tag = selected_item.get("Name")
					self.openPhotoMode(MODE_TAG_ITEMS)
				elif item_type in FOLDER_ITEM_TYPES or selected_item.get("IsFolder"):
					self.folder_stack.append((selected_item.get("Id"), selected_item.get("Name", "")))
					self.openPhotoMode(MODE_BROWSE)
				elif item_type == "Photo":
					self.openPhoto(selected_item)
				else:
					showLoadingScreen(self.session)
					start_pos = int(selected_item.get("UserData", {}).get("PlaybackPositionTicks", "0")) / 10_000_000
					playQueue([selected_item], 0, self.session, self.playerExitCallback, startPos=start_pos)
				return
			if item_type == "Audio":
				showLoadingScreen(self.session)
				start_pos = int(selected_item.get("UserData", {}).get("PlaybackPositionTicks", "0")) / 10_000_000
				# Build the queue from whichever widget the click actually came
				# from - self.list_data only reflects the main "list" widget
				# (MODE_LIST/MODE_ALBUMS/etc.), but an Audio item can just as
				# well be selected from a MODE_RECOMMENDATIONS music row
				# (list_music_recent/list_music_frequent), whose own .data is
				# what actually matches selected_item in that case.
				source_data = self[self.selected_widget].data
				queue = [row[1] for row in source_data] or [selected_item]
				start_index = next((i for i, row in enumerate(source_data) if row[1].get("Id") == selected_item.get("Id")), 0)
				playQueue(queue, start_index, self.session, self.playerExitCallback, startPos=start_pos)
				return
			elif item_type == "MusicAlbum":
				from .EmbyAlbumItemView import EmbyAlbumItemView
				# Unlike Movies/Series, the library screen's currently-cached
				# backdrop_pix/logo_pix belong to whatever item was highlighted
				# in the grid, not necessarily this album, and albums have no
				# backdrop widget or Logo art of their own anyway - always let
				# EmbyAlbumItemView fetch its own cover instead of reusing these.
				self.session.openWithCallback(self.exitCallback, EmbyAlbumItemView, selected_item)
				return
			elif item_type == "MusicArtist":
				self.selected_artist_id = selected_item.get("Id")
				self.clearListWidget(MODE_ARTIST_ALBUMS)
				self.mode = MODE_ARTIST_ALBUMS
				self.views.pop(MODE_ARTIST_ALBUMS, None)  # every artist starts with the default order
				self.updateCharbar()
				self.updateToolbar()
				self["list"].setIconSize(self.list_square_icon_size, self.list_square_icon_size)
				threads.deferToThread(self.loadArtistAlbums)
				return
			embyScreenClass = EmbyMovieItemView
			if item_type == "Episode":
				embyScreenClass = EmbyEpisodeItemView
			elif item_type == "BoxSet":
				embyScreenClass = EmbyBoxSetItemView
			elif item_type == "Series":
				embyScreenClass = EmbySeriesItemView
			self.session.openWithCallback(self.exitCallback, embyScreenClass,
										selected_item, self.mode == MODE_RECOMMENDATIONS and self.backdrop_pix, self.mode != MODE_LIST and self.logo_pix)

	def exitCallback(self, *result):
		if not len(result):
			return
		result = result[0]
		self.exitResult = result
		if result != 0:
			threads.deferToThread(self.loadSuggestedTabItems)
			if self.mode == MODE_LIST:
				threads.deferToThread(self.loadItems)
			elif self.mode in PHOTO_MODES:
				threads.deferToThread(self.photoLoaders()[self.mode])
			elif self.mode == MODE_FAVORITES:
				threads.deferToThread(self.loadFavItems)
			elif self.mode == MODE_ALBUMS:
				threads.deferToThread(self.loadAlbums)
			elif self.mode == MODE_ARTISTS:
				threads.deferToThread(self.loadArtists)
			elif self.mode == MODE_ARTIST_ALBUMS:
				threads.deferToThread(self.loadArtistAlbums)

	def playerExitCallback(self, *result):
		self.last_item_id = None
		self.onSelectedIndexChanged()

	def viewArgs(self):
		"""Sort/filter arguments for the loader of the current mode."""
		view = self.getView()
		sort_by, sort_order = view.sortParams()
		always = ("IsFavorite",) if self.mode == MODE_FAVORITES else ()
		return {"sort_by": sort_by, "sort_order": sort_order, "query": view.query(always)}

	def fillGrid(self, items):
		list = []
		for i, item in enumerate(items or []):
			played_perc = item.get("UserData", {}).get("PlayedPercentage", "0")
			list.append((i, item, item.get('Name'), None, played_perc, True))
		self["list"].loadData(list)
		self.list_data = list
		self["charbar"].setList(list)
		reactor.callFromThread(self.updateCount)  # show/hide of widgets belongs to the main thread
		self.onSelectedIndexChanged()

	def loadItems(self):
		self.fillGrid(EmbyApiClient.getItemsFromLibrary(self.library_id, self.type, **self.viewArgs()))

	def loadBrowse(self):
		parent_id = self.folder_stack[-1][0] if self.folder_stack else self.library_id
		items = EmbyApiClient.getFolderItems(parent_id, **self.viewArgs()) or []
		# folders first, like the official client (the sort is stable, so the chosen order is kept within each group)
		items = sorted(items, key=lambda i: not (i.get("Type") in FOLDER_ITEM_TYPES or i.get("IsFolder")))
		self.fillGrid(items)

	def loadVideos(self):
		self.fillGrid(EmbyApiClient.getMediaItemsRecursive(self.library_id, "Video", **self.viewArgs()))

	def loadPhotos(self):
		self.fillGrid(EmbyApiClient.getMediaItemsRecursive(self.library_id, "Photo", **self.viewArgs()))

	def loadTags(self):
		# tags are plain strings on the server, show each one as a tile that opens its items
		self.fillGrid([{"Id": f"tag:{tag}", "Name": tag, "Type": "Tag", "ImageTags": {}} for tag in EmbyApiClient.getLibraryTags(self.library_id)])

	def loadTagItems(self):
		args = self.viewArgs()
		args["query"] += "&Tags=" + quote(self.selected_tag or "")
		self.fillGrid(EmbyApiClient.getMediaItemsRecursive(self.library_id, "Video,Photo", **args))

	def loadFavItems(self):
		self.fillGrid(EmbyApiClient.getFavItemsFromLibrary(self.library_id, self.type, **self.viewArgs()))

	def loadAlbums(self):
		self.fillGrid(EmbyApiClient.getAlbumsForLibrary(self.library_id, **self.viewArgs()))

	def loadArtists(self):
		self.fillGrid(EmbyApiClient.getArtistsForLibrary(self.library_id, **self.viewArgs()))

	def loadArtistAlbums(self):
		self.fillGrid(EmbyApiClient.getAlbumsForArtist(self.library_id, self.selected_artist_id, **self.viewArgs()))

	# ---- sorting & filtering of the grid views ----

	def gridActive(self):
		return self.is_init and self.mode != MODE_RECOMMENDATIONS

	def viewKind(self, mode=None):
		mode = self.mode if mode is None else mode
		if self.is_photo_lib:
			return KIND_PHOTOS
		if mode in (MODE_ALBUMS, MODE_ARTIST_ALBUMS):
			return KIND_ALBUMS
		if mode == MODE_ARTISTS:
			return KIND_ARTISTS
		if self.type == "boxsets":
			return KIND_BOXSETS
		return KIND_SERIES if self.type == "tvshows" else KIND_MOVIES

	def getView(self, mode=None):
		mode = self.mode if mode is None else mode
		view = self.views.get(mode)
		if view is None:
			kind = self.viewKind(mode)
			view = EmbySortFilterState(kind, getDefaultSort(kind, mode == MODE_ARTIST_ALBUMS))
			self.views[mode] = view
		return view

	def charbarAvailable(self):
		# the A-Z jump bar only makes sense while the grid is ordered by name
		return self.getView().sort_by == "SortName"

	def updateCharbar(self):
		if self.mode == MODE_RECOMMENDATIONS:
			return
		if self.charbarAvailable():
			self["charbar"].show()
		else:
			self["charbar"].hide()
			if self.selected_widget == "charbar":
				self["charbar"].enableSelection(False)
				self.selected_widget = "list"
				self["list"].toggleSelection(True)

	def setToolbarVisible(self, visible):
		self.chip_bar.setShown(visible)
		if visible:
			self["count_txt"].show()
		else:
			self["count_txt"].hide()
			self["empty_txt"].hide()

	def updateToolbar(self):
		if self.mode == MODE_RECOMMENDATIONS:
			return
		view = self.getView()
		label = getSortLabel(view.kind, view.sort_by)
		sort = self.chip_sort
		sort.visible = True
		sort.active = not view.isSortDefault()
		sort.active_text = sort.peek_text = label
		sort.arrow = None if view.sort_by == "Random" else view.sort_order
		if sort.arrow:
			self["sort_arrow"].setPixmap(self.chip_pixmaps[sort.arrow])
		count = view.filterCount()
		flt = self.chip_filter
		flt.visible = True
		flt.active = count > 0
		flt.active_text = _("%d active") % count
		flt.peek_text = f"{_('Filter')} · {count}" if count else _("Filter")
		if self.mode == MODE_TAGS:  # a plain list of names, nothing to sort or filter
			sort.visible = flt.visible = False
		self.chip_reset.visible = not view.isDefault()
		self.chip_reset.active_text = self.chip_reset.peek_text = _("Reset")
		self.chip_bar.setShown(True)
		self.chip_bar.refresh()
		self.updateCount()
		self["count_txt"].show()

	def peekChip(self, chip, peek):
		chip.peeking = peek
		self.chip_bar.refresh()

	def updateCount(self):
		if self.mode == MODE_RECOMMENDATIONS:
			return
		count = len(self.list_data)
		self["count_txt"].text = _("%d items") % count if count else ""
		crumb = None
		if self.mode == MODE_BROWSE and self.folder_stack:
			crumb = self.folder_stack[-1][1]
		elif self.mode == MODE_TAG_ITEMS:
			crumb = self.selected_tag
		if crumb and count:
			self["count_txt"].text = f"{crumb} · {self['count_txt'].text}"
		if count or not self.is_init:
			self["empty_txt"].hide()
		else:
			self["empty_txt"].text = _("No items match the current filters") if self.getView().filterCount() else _("No items")
			self["empty_txt"].show()

	def reloadGrid(self):
		loader = {
			MODE_LIST: self.loadItems,
			MODE_BROWSE: self.loadBrowse,
			MODE_VIDEOS: self.loadVideos,
			MODE_PHOTOS: self.loadPhotos,
			MODE_TAGS: self.loadTags,
			MODE_TAG_ITEMS: self.loadTagItems,
			MODE_FAVORITES: self.loadFavItems,
			MODE_ALBUMS: self.loadAlbums,
			MODE_ARTISTS: self.loadArtists,
			MODE_ARTIST_ALBUMS: self.loadArtistAlbums,
		}.get(self.mode)
		if loader:
			self["count_txt"].text = _("Loading...")
			self["empty_txt"].hide()
			threads.deferToThread(loader)

	def viewChanged(self):
		self.updateCharbar()
		self.updateToolbar()
		self.reloadGrid()

	def keyYellow(self):
		if self.overlay.isOpen():
			self.overlay.yellow()
		else:
			self.openSort()

	def keyBlue(self):
		if not self.overlay.isOpen():
			self.openFilter()

	def keyGreen(self):
		if self.overlay.isOpen():
			self.overlay.green()
		else:
			self.resetSortFilter()

	def openSort(self):
		if not self.gridActive():
			return
		self.peekChip(self.chip_sort, True)
		self.overlay.openSort(self.getView(), (self.chip_sort.x, self.chip_sort.y), self.sortClosed)

	def sortClosed(self, result=None):
		self.peekChip(self.chip_sort, False)
		if not result:
			return
		view = self.getView()
		if (view.sort_by, view.sort_order) == tuple(result):
			return
		view.sort_by, view.sort_order = result
		self.viewChanged()

	def openFilter(self):
		if not self.gridActive() or self.filter_loading or self.overlay.isOpen():
			return
		kind = self.viewKind()
		if kind in self.filter_values:
			self.showFilterDialog((kind, self.filter_values[kind]))
			return
		self.filter_loading = True
		self.peekChip(self.chip_filter, True)
		self["count_txt"].text = _("Loading...")
		threads.deferToThread(self.fetchFilterValues, kind).addCallback(self.showFilterDialog)

	def fetchFilterValues(self, kind):
		include = {KIND_BOXSETS: "BoxSet", KIND_ALBUMS: "MusicAlbum", KIND_ARTISTS: "MusicAlbum"}.get(kind, "Movie,Series")
		return kind, EmbyApiClient.getFilterValues(self.library_id, include) or {}

	def showFilterDialog(self, result):
		self.filter_loading = False
		kind, values = result
		if values:
			self.filter_values[kind] = values
		self.updateCount()
		if not self.gridActive():
			self.peekChip(self.chip_filter, False)
			return
		self.peekChip(self.chip_filter, True)
		self.overlay.openFilter(self.getView(), values, self.mode == MODE_FAVORITES, (self.chip_filter.x, self.chip_filter.y), self.filterClosed)

	def filterClosed(self, result=None):
		self.peekChip(self.chip_filter, False)
		if result is None:
			return
		view = self.getView()
		if result == view.filters:
			return
		view.filters = result
		self.viewChanged()

	def resetSortFilter(self):
		if not self.gridActive():
			return
		view = self.getView()
		if view.isDefault():
			return
		view.reset()
		self.viewChanged()

	def loadMusicRow(self, widget_name, items):
		list = []
		if items:
			i = 0
			for item in items:
				played_perc = item.get("UserData", {}).get("PlayedPercentage", "0")
				list.append((i, item, item.get('Name'), None, played_perc, True))
				i += 1
			self[widget_name].loadData(list)
		is_available = len(list) > 0
		if is_available:
			self.available_widgets.append(widget_name)
			if not self.selected_widget:
				self.selected_widget = widget_name
				if self.lists is None:
					return
				self.lists[self.selected_widget].enableSelection(True)
		is_visible = is_available and self.mode == MODE_RECOMMENDATIONS and self.selected_widget == widget_name
		if self.lists is None:
			return
		self.lists[widget_name].visible(is_visible).enableSelection(is_visible)

	def loadMusicSuggestionRows(self):
		self.loadMusicRow("list_latest_music", EmbyApiClient.getRecentlyAddedItemsForLibrary(self.library_id))
		self.loadMusicRow("list_music_recent", EmbyApiClient.getRecentlyPlayedItemsForLibrary(self.library_id, self.type))
		self.loadMusicRow("list_music_frequent", EmbyApiClient.getFrequentlyPlayedItemsForLibrary(self.library_id, self.type))

	def loadSuggestionTabbleItems(self):
		if self.lists is None:
			return

		self.available_widgets = []

		if self.type == "music":
			self.loadMusicSuggestionRows()
			self.onSelectedIndexChanged()
			return

		items = EmbyApiClient.getResumableItemsForLibrary(self.library_id, self.type)
		list = []
		if items:
			i = 0
			for item in items:
				played_perc = item.get("UserData", {}).get("PlayedPercentage", "0")
				list.append((i, item, item.get('Name'), None, played_perc, True))
				i += 1
			self["list_watching"].loadData(list)
			is_available = len(list) > 0
			if is_available:
				self.available_widgets.append("list_watching")
				if not self.selected_widget:
					self.selected_widget = self.available_widgets[0]
					if self.lists is None:
						return
					self.lists[self.selected_widget].enableSelection(True)
			else:
				self.available_widgets.remove("list_watching")
			is_visible = is_available and self.mode == MODE_RECOMMENDATIONS and self.selected_widget == "list_watching"
			if self.lists is None:
				return
			self.lists["list_watching"].visible(is_visible).enableSelection(is_visible)

		items = EmbyApiClient.getRecentlyAddedItemsForLibrary(self.library_id)
		list = []
		if items:
			i = 0
			for item in items:
				played_perc = item.get("UserData", {}).get("PlayedPercentage", "0")
				list.append((i, item, item.get('Name'), None, played_perc, True))
				i += 1
			self["list_recent_added"].loadData(list)
			is_available = len(list) > 0
			if is_available:
				self.available_widgets.append("list_recent_added")
				if not self.selected_widget:
					self.selected_widget = self.available_widgets[0]
					if self.lists is None:
						return
					self.lists[self.selected_widget].enableSelection(True)
			else:
				self.available_widgets.remove("list_recent_added")

			is_visible = is_available and self.mode == MODE_RECOMMENDATIONS
			if self.lists is None:
				return
			self.lists["list_recent_added"].visible(is_visible and (self.selected_widget in ["list_recent_added", "list_watching"])).enableSelection(is_visible and (self.selected_widget == "list_recent_added"))
		if self.type == "movies":
			categories = EmbyApiClient.getRecommendedMoviesForLibrary(self.library_id)
			ki = 0
			for category in categories:
				widget_name = f"list_recommend_{ki}"
				recomm_type = category.get("RecommendationType")
				base_item = category.get("BaselineItemName", "")
				h_text = ""
				if recomm_type == "SimilarToRecentlyPlayed":
					h_text = "%s %s" % (_('Because you recently watched'), base_item)
				elif recomm_type == "SimilarToLikedItem":
					h_text = "%s %s" % (_('Because you liked'), base_item)
				elif recomm_type == "HasDirectorFromRecentlyPlayed":
					h_text = "%s %s" % (_('From director'), base_item)
				elif recomm_type == "HasActorFromRecentlyPlayed":
					h_text = "%s %s" % (_('With actor'), base_item)
				if self.lists is None:
					return
				self.lists[widget_name].setHeaderText(h_text)
				ki += 1
				items = category.get("Items")
				list = []
				if items:
					i = 0
					for item in items:
						played_perc = item.get("UserData", {}).get("PlayedPercentage", "0")
						list.append((i, item, item.get('Name'), None, played_perc, True))
						i += 1
					if self.lists is None:
						return
					self[widget_name].loadData(list)
					is_available = len(list) > 0
					if is_available:
						self.available_widgets.append(widget_name)
						if not self.selected_widget:
							self.selected_widget = self.available_widgets[0]
							if self.lists is None:
								return
							self.lists[self.selected_widget].enableSelection(True)
					else:
						self.available_widgets.remove(widget_name)

					is_visible = is_available and self.mode == MODE_RECOMMENDATIONS and self.selected_widget == widget_name
					if self.lists is None:
						return
					self.lists[widget_name].visible(is_visible).enableSelection(is_visible)
		self.onSelectedIndexChanged()

	def setWidgetsPosition(self, result):
		sel_widget = self.selected_widget
		if result:
			sel_widget = self.available_widgets[0]

		current_widget_index = self.available_widgets.index(sel_widget) if sel_widget in self.available_widgets else -1
		if current_widget_index == -1:
			return

		for item in self.available_widgets[:current_widget_index]:
			self.lists[item].visible(False).enableSelection(False)

		y = self.top_pos
		for widget in self.available_widgets[current_widget_index:]:
			h = self.lists[widget].getHeight()
			x = 40
			self.lists[widget].move(x, y).visible(self.mode == MODE_RECOMMENDATIONS)
			y += h + 40
		self.onSelectedIndexChanged()

	def loadSuggestedTabItems(self):
		if self.is_photo_lib:
			return  # photo libraries have no recommendation rows
		threads.deferToThread(self.loadSuggestionTabbleItems).addCallback(self.setWidgetsPosition)

	def loadSelectedItemDetails(self, item, widget):
		if not self.is_init:
			return

		orig_item_id = item.get("Id")
		item_id = orig_item_id

		if orig_item_id != self.last_item_id:
			return

		parent_b_item_id = item.get("ParentLogoItemId")
		if parent_b_item_id:
			item_id = parent_b_item_id

		logo_tag = item.get("ImageTags", {}).get("Logo", None)
		parent_logo_tag = item.get("ParentLogoImageTag", None)
		if parent_logo_tag:
			logo_tag = parent_logo_tag

		itemType = item.get("Type", None)

		if logo_tag:
			logo_widget_size = self["title_logo"].instance.size()
			max_w = logo_widget_size.width()
			max_h = logo_widget_size.height()
			logo_pix = EmbyApiClient.getItemImage(
				item_id=item_id, logo_tag=logo_tag, max_width=max_w, max_height=max_h, image_type="Logo", format="png")
			self.logo_pix = logo_pix
			if logo_pix:
				self["title_logo"].setPixmap(self.logo_pix)
				self["title"].text = ""
			else:
				if itemType == "Episode":
					self["title"].text = " ".join(
						item.get("SeriesName", "").splitlines())
				else:
					self["title"].text = " ".join(
						item.get("Name", "").splitlines())
				self["title_logo"].setPixmap(None)
		else:
			if itemType == "Episode":
				self["title"].text = " ".join(
					item.get("SeriesName", "").splitlines())
			else:
				self["title"].text = " ".join(
					item.get("Name", "").splitlines())
			self["title_logo"].setPixmap(None)

		if itemType == "Episode":
			sub_title = f"S{item.get("ParentIndexNumber", 0)}:E{item.get("IndexNumber", 0)} - {" ".join(item.get("Name", "").splitlines())}"
			self["subtitle"].text = sub_title
			subtitlesize = self["subtitle"].getSize()
			plotpos = self["plot"].instance.position()
			self["plot"].move(
				plotpos.x(), self.plot_posy_orig + subtitlesize[1])
			self["plot"].resize(self.plot_width_orig,
								self.plot_height_orig - subtitlesize[1] - 20)
			infolinesize = self["infoline"].getSize()
			infolinepos = self["infoline"].instance.position()
			self["infoline"].move(
				infolinepos.x(), self.plot_posy_orig + subtitlesize[1] - infolinesize[1] - 10)
		else:
			plotpos = self["plot"].instance.position()
			self["plot"].move(plotpos.x(), self.plot_posy_orig)
			self["plot"].resize(self.plot_width_orig, self.plot_height_orig)
			self["subtitle"].text = ""
			infolinesize = self["infoline"].getSize()
			infolinepos = self["infoline"].instance.position()
			self["infoline"].move(
				infolinepos.x(), self.plot_posy_orig - infolinesize[1] - 10)

		self["infoline"].updateInfo(item)

		self["plot"].text = item.get("Overview", "")

		backdrop_image_tags = item.get("BackdropImageTags")
		parent_backdrop_image_tags = item.get("ParentBackdropImageTags")
		if parent_backdrop_image_tags:
			backdrop_image_tags = parent_backdrop_image_tags

		if not backdrop_image_tags or len(backdrop_image_tags) == 0:
			# Audio items never have their own BackdropImageTags - fall back to
			# the track's (or its album's) cover art, cropped/masked the same
			# way a real backdrop would be, so music rows aren't left blank.
			if itemType == "Audio":
				cover_item_id = orig_item_id
				cover_tag = item.get("ImageTags", {}).get("Primary")
				if not cover_tag:
					album_id = item.get("AlbumId")
					album_tag = item.get("AlbumPrimaryImageTag")
					if album_id and album_tag:
						cover_item_id = album_id
						cover_tag = album_tag
				if cover_tag:
					if orig_item_id != self.last_item_id:
						return
					threads.deferToThread(self.downloadCover, cover_item_id, cover_tag, orig_item_id, "Primary")
					return
			self["backdrop"].setPixmap(None)
			self.backdrop_pix = None
			return

		icon_img = backdrop_image_tags[0]
		parent_b_item_id = item.get("ParentBackdropItemId")
		if parent_b_item_id:
			item_id = parent_b_item_id
		if orig_item_id != self.last_item_id:
			return
		threads.deferToThread(self.downloadCover, item_id, icon_img, orig_item_id)

	def downloadCover(self, item_id, icon_img, orig_item_id, image_type="Backdrop"):
		try:
			backdrop_pix = EmbyApiClient.getItemImage(item_id=item_id, logo_tag=icon_img, width=1280, image_type=image_type, alpha_channel=self.mask_alpha)
			if orig_item_id != self.last_item_id:
				return
			if backdrop_pix:
				self["backdrop"].setPixmap(backdrop_pix)
				self.backdrop_pix = backdrop_pix
			else:
				self["backdrop"].setPixmap(None)
				self.backdrop_pix = None
		except:
			pass
