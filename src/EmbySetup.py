from Components.ActionMap import HelpableActionMap
from Components.config import config, ConfigSelection, ConfigSubsection, ConfigSubList, ConfigInteger, ConfigYesNo, ConfigText, ConfigNothing, ConfigDirectory
from Components.Sources.StaticText import StaticText
from Components.SystemInfo import BoxInfo
from Screens.Setup import Setup
from Tools.BoundFunction import boundFunction
from Tools.Directories import isPluginInstalled
from . import _, PluginLanguageDomain
from .HelperFunctions import isFFPlayer
from .Variables import SERVER_AUTO, SERVER_EMBY, SERVER_JELLYFIN


def initConnection(index):
	config.plugins.e2embyclient.connections.append(ConfigSubsection())
	config.plugins.e2embyclient.connections[index].name = ConfigText(default="Server", visible_width=50, fixed_size=False)
	config.plugins.e2embyclient.connections[index].ip = ConfigText(default="https://ip")
	config.plugins.e2embyclient.connections[index].port = ConfigInteger(default=8096, limits=(1, 65555))
	config.plugins.e2embyclient.connections[index].user = ConfigText(default="user", visible_width=50, fixed_size=False)
	config.plugins.e2embyclient.connections[index].password = ConfigText(default="password", visible_width=50, fixed_size=False)
	config.plugins.e2embyclient.connections[index].servertype = ConfigSelection(default=SERVER_AUTO, choices=[(SERVER_AUTO, _("Auto detect")), (SERVER_EMBY, "Emby"), (SERVER_JELLYFIN, "Jellyfin")])
	return config.plugins.e2embyclient.connections[index]


def getPlaySystemChoices():
	# with "4097" taken over by FFPlayer, "5002" would be the very same player
	if isFFPlayer("4097"):
		return [("4097", "FFPlayer")]
	choices = [("4097", "HiPlayer" if BoxInfo.getItem("mediaservice") == "servicehisilicon" else "GStreamer")]
	if isFFPlayer("5002"):
		choices.append(("5002", "FFPlayer"))
	elif isPluginInstalled("ServiceApp") or BoxInfo.getItem("distro") == "openvix":
		choices.append(("5002", "Exteplayer3"))
	return choices


def initConfig():
	config.plugins.e2embyclient = ConfigSubsection()
	config.plugins.e2embyclient.add_to_mainmenu = ConfigYesNo(default=False)
	config.plugins.e2embyclient.add_to_extensionmenu = ConfigYesNo(default=False)
	config.plugins.e2embyclient.conretries = ConfigInteger(default=5, limits=(5, 20))
	config.plugins.e2embyclient.con_timeout = ConfigInteger(default=2, limits=(1, 20))
	config.plugins.e2embyclient.read_con_timeout = ConfigInteger(default=10, limits=(2, 20))
	config.plugins.e2embyclient.nothing = ConfigNothing()
	config.plugins.e2embyclient.connectioncount = ConfigInteger(0)
	config.plugins.e2embyclient.activeconnection = ConfigInteger(0)
	config.plugins.e2embyclient.connections = ConfigSubList()
	choicelist = [(i, "%d ms" % i) for i in range(50, 1500, 50)]  # noqa: F821
	config.plugins.e2embyclient.changedelay = ConfigSelection(default=150, choices=choicelist)
	config.plugins.e2embyclient.play_system = ConfigSelection(default="4097", choices=getPlaySystemChoices())
	subs_encoddings_choices = [("latin1", "Latin"), ("windows-1251", "Cyrillic"), ("Shift_JIS", "Japanese/日本語"), ("Big5", "Chinese (Traditional)/繁體中文"), ("GB2312", "Chinese (Simplified)/简体中文"), ("Windows-1256", "Arabic/العربية")]
	config.plugins.e2embyclient.encodding_nonutf_subs = ConfigSelection(default="latin1", choices=subs_encoddings_choices)
	config.plugins.e2embyclient.show_skip_intro_button = ConfigYesNo(default=True)
	config.plugins.e2embyclient.show_up_next_screen = ConfigYesNo(default=True)
	config.plugins.e2embyclient.stop_playing_service_on_load = ConfigYesNo(default=False)
	config.plugins.e2embyclient.play_theme_music = ConfigYesNo(default=False)
	config.plugins.e2embyclient.theme_music_settle_delay = ConfigInteger(default=300, limits=(0, 5000))
	config.plugins.e2embyclient.audio_track_change_settle_delay = ConfigInteger(default=500, limits=(0, 2000))
	for idx in range(config.plugins.e2embyclient.connectioncount.value):
		initConnection(idx)


def getActiveConnection():
	try:
		name = config.plugins.e2embyclient.connections[config.plugins.e2embyclient.activeconnection.value].name.value
		url = config.plugins.e2embyclient.connections[config.plugins.e2embyclient.activeconnection.value].ip.value
		port = config.plugins.e2embyclient.connections[config.plugins.e2embyclient.activeconnection.value].port.value
		username = config.plugins.e2embyclient.connections[config.plugins.e2embyclient.activeconnection.value].user.value
		password = config.plugins.e2embyclient.connections[config.plugins.e2embyclient.activeconnection.value].password.value
		servertype = config.plugins.e2embyclient.connections[config.plugins.e2embyclient.activeconnection.value].servertype.value
		return (name, url, port, username, password, servertype)
	except:
		return ("", "", 0, "", "", SERVER_AUTO)


class EmbySetup(Setup):
	def __init__(self, session, args=None):
		self.connections = []
		self.connectionItems = []
		self.createItems()
		# the 4097 player can be switched in the system settings at any time
		config.plugins.e2embyclient.play_system.setChoices(getPlaySystemChoices(), default="4097")
		Setup.__init__(self, session, "e2embyclient", plugin="Extensions/E2EmbyClient", PluginLanguageDomain=PluginLanguageDomain)
		self["key_yellow"] = StaticText(_("Add"))
		self["key_blue"] = StaticText(_("Remove"))
		self["selectEntriesActions"] = HelpableActionMap(self, ["ColorActions"],
		{
			"yellow": (self.keyYellow, _("Add Connection")),
			"blue": (self.keyBlue, _("Remove Connection"))
		}, prio=0, description=_("Setup Actions"))

	def updateButtons(self):
		current = self["config"].getCurrent()
		if current:
			if len(current) > 3:
				self["key_yellow"].setText(_("Edit"))
				self["key_blue"].setText(_("Remove"))
			else:
				self["key_yellow"].setText(_("Add"))
				self["key_blue"].setText("")
			self["selectEntriesActions"].setEnabled(True)
		else:
			self["selectEntriesActions"].setEnabled(False)

	def createItems(self):
		self.connectionItems = []
		for index in range(config.plugins.e2embyclient.connectioncount.value):
			item = config.plugins.e2embyclient.connections[index]
			self.connectionItems.append((f"{item.name.value}", ConfigYesNo(default=config.plugins.e2embyclient.activeconnection.value == index), "", index, item))

	def createSetup(self):  # NOSONAR silence S2638
		Setup.createSetup(self)
		if not config.plugins.e2embyclient.stop_playing_service_on_load.value:
			self.list = [item for item in self.list if not (len(item) > 1 and item[1] is config.plugins.e2embyclient.play_theme_music)]
		self.list = self.list + self.connectionItems
		currentItem = self["config"].getCurrent()
		self["config"].setList(self.list)
		self.moveToItem(currentItem)

	def selectionChanged(self):
		self.updateButtons()
		Setup.selectionChanged(self)

	def calculateActive(self, index, active):
		config.plugins.e2embyclient.activeconnection.value = index if active else 0
		config.plugins.e2embyclient.activeconnection.save()
		config.plugins.e2embyclient.save()
		self.createItems()
		self.createSetup()
		newItem = next((item for item in self.connectionItems if item[3] == index), None)
		if newItem:
			self.moveToItem(newItem)

	def changedEntry(self):
		current = self["config"].getCurrent()
		if current and len(current) == 5:
			self.calculateActive(current[3], current[1].value)
			return
		Setup.changedEntry(self)
		if current and len(current) > 1 and current[1] is config.plugins.e2embyclient.stop_playing_service_on_load:
			self.createSetup()

	def keyBlue(self):
		current = self["config"].getCurrent()
		if current and len(current) == 5:  # Remove
			config.plugins.e2embyclient.connections.remove(current[4])
			config.plugins.e2embyclient.connections.save()
			config.plugins.e2embyclient.connectioncount.value = len(config.plugins.e2embyclient.connections)
			config.plugins.e2embyclient.connectioncount.save()
			self.calculateActive(0, True)

	def keyYellow(self):
		def connectionCallback(index, result=None):
			if result:
				config.plugins.e2embyclient.connections[index] = result
				config.plugins.e2embyclient.connections.save()
				config.plugins.e2embyclient.connectioncount.value = index + 1
				config.plugins.e2embyclient.connectioncount.save()
				self.calculateActive(index, True)

		current = self["config"].getCurrent()
		if current and len(current) == 5:  # Edit
			currentItem = current[4]
			index = config.plugins.e2embyclient.connections.index(currentItem)
		else:  # Add
			index = len(config.plugins.e2embyclient.connections)
			currentItem = initConnection(index)
		self.session.openWithCallback(boundFunction(connectionCallback, index), EmbyConnections, currentItem)


class EmbyConnections(Setup):
	def __init__(self, session, entry):
		self.entry = entry
		Setup.__init__(self, session, "e2embyclientconnection", plugin="Extensions/E2EmbyClient", PluginLanguageDomain=PluginLanguageDomain)

	def keySave(self):
		Setup.saveAll(self)
		self.close(self.entry)
