from enigma import eListbox, eListboxPythonMultiContent, eSize, gFont, RT_VALIGN_CENTER, RT_HALIGN_LEFT, RT_HALIGN_RIGHT, RT_HALIGN_CENTER, RT_BLEND
from skin import parseFont

from Components.GUIComponent import GUIComponent
from Components.MultiContent import MultiContentEntryText, MultiContentEntryRectangle, MultiContentEntryPixmapAlphaBlend
from Tools.LoadPixmap import LoadPixmap

from os.path import join

from . import _
from .Variables import plugin_dir


ACTIVE_COLOR = 0xd4a82a
CHIP_COLORS = {
	"4K": 0xb8860b,
	"1080p": 0x1f5f9f,
	"HDR": 0x8a3fa0,
	"DV": 0x8a3fa0,
	"codec": 0x505050,
	"low": 0x505050,
}
AUDIO_NAMES = {"truehd": "TrueHD", "eac3": "DD+", "ac3": "DD", "dts": "DTS", "aac": "AAC", "flac": "FLAC", "opus": "Opus", "mp3": "MP3"}
CHANNEL_NAMES = {1: "1.0", 2: "2.0", 6: "5.1", 7: "6.1", 8: "7.1"}


def getVideoChips(media_source):
	"""Return [(text, color)] chips for the video stream: resolution, HDR/DV, codec."""
	video_stream = next((s for s in media_source.get("MediaStreams", []) if s.get("Type") == "Video"), None)
	chips = []
	if not video_stream:
		return chips
	resolution = describeResolution(video_stream)
	if resolution:
		chips.append((resolution, CHIP_COLORS.get(resolution, CHIP_COLORS["low"])))
	range_type = (video_stream.get("VideoRangeType") or "").upper()
	if "DOVI" in range_type:
		chips.append(("Dolby Vision", CHIP_COLORS["DV"]))
	elif "HDR10PLUS" in range_type:
		chips.append(("HDR10+", CHIP_COLORS["HDR"]))
	elif "HDR10" in range_type:
		chips.append(("HDR10", CHIP_COLORS["HDR"]))
	elif "HLG" in range_type:
		chips.append(("HLG", CHIP_COLORS["HDR"]))
	codec = video_stream.get("Codec")
	if codec:
		chips.append((codec.upper(), CHIP_COLORS["codec"]))
	return chips


def getAudioSubtitleLine(media_source):
	streams = media_source.get("MediaStreams", [])
	audio = [s for s in streams if s.get("Type") == "Audio"]
	subs = [s for s in streams if s.get("Type") == "Subtitle"]
	parts = []
	if audio:
		track = next((s for s in audio if s.get("IsDefault")), audio[0])
		codec = (track.get("Codec") or "").lower()
		text = AUDIO_NAMES.get(codec, codec.upper())
		channels = track.get("Channels")
		if channels:
			text += " " + CHANNEL_NAMES.get(channels, "%dch" % channels)
		langs = []
		for s in audio:
			lang = (s.get("Language") or "").upper()[:3]
			if lang and lang not in langs:
				langs.append(lang)
		if langs:
			text += " · " + ", ".join(langs[:3])
		parts.append(text.strip())
	if subs:
		parts.append(_("%d subs") % len(subs))
	return " · ".join(parts)


def getFileInfoLine(media_source):
	parts = []
	container = media_source.get("Container")
	if container:
		parts.append(container.split(",")[0].upper())
	size = media_source.get("Size")
	if size:
		parts.append(formatFileSize(size))
	bitrate = media_source.get("Bitrate")
	if bitrate:
		parts.append("%d Mbps" % round(bitrate / 1000000.0))
	return " · ".join(parts)


def getVersionName(media_source):
	return media_source.get("Name") or (media_source.get("Container") or "").upper() or _("Version")


def describeResolution(video_stream):
	width = video_stream.get("Width")
	height = video_stream.get("Height")
	if not width and not height:
		return None
	# Classify by width: ultra-wide/cropped sources (e.g. 1280x694 for a
	# 2.35:1 720p movie) report a shorter height than the nominal bucket,
	# but the width still matches the source's real resolution class.
	if width:
		if width >= 3800:
			return "4K"
		if width >= 1900:
			return "1080p"
		if width >= 1280:
			return "720p"
	if height:
		return f"{height}p"
	return None


def formatFileSize(size_bytes):
	size = float(size_bytes)
	for unit in ("B", "KB", "MB", "GB", "TB"):
		if size < 1024:
			return f"{size:.1f}{unit}"
		size /= 1024
	return f"{size:.1f}PB"


class EmbyVersionPanel(GUIComponent):
	def __init__(self, screen):
		GUIComponent.__init__(self)
		self.screen = screen
		self.entries = []
		self.cursorIndex = 0
		self.selectionEnabled = True
		self.cursorVisible = True
		self.tagText = _("ACTIVE")
		self.selectedMediaSourceId = None
		self.rowHeight = 72
		self.compact = False  # single line: icon, name, then the chips on the right
		self.versionIcon = None
		self.maxHeight = 0
		self.panelWidth = 0
		self.font = gFont("Regular", 24)
		self.l = eListboxPythonMultiContent()  # noqa: E741
		self.l.setBuildFunc(self.buildEntry)
		self.l.setOrientation(eListbox.orVertical)

	GUI_WIDGET = eListbox

	def postWidgetCreate(self, instance):
		instance.setSelectionEnable(False)
		instance.setContent(self.l)
		instance.hide()

	def applySkin(self, desktop, parent):
		attribs = []
		if self.skinAttributes is not None:
			for (attrib, value) in self.skinAttributes[:]:
				if attrib == "font":
					self.font = parseFont(value, parent.scale)
				elif attrib == "rowHeight":
					self.rowHeight = int(value)
				else:
					attribs.append((attrib, value))
		self.skinAttributes = attribs
		self.l.setFont(0, self.font)
		try:
			small_font = gFont(self.font.family, max(16, self.font.pointSize - 4))
		except AttributeError:
			small_font = gFont("Regular", 20)
		self.l.setFont(1, small_font)
		res = GUIComponent.applySkin(self, desktop, parent)
		self.l.setItemHeight(self.rowHeight)
		self.maxHeight = self.instance.size().height()
		self.panelWidth = self.instance.size().width()
		return res

	def toggleSelection(self, enabled):
		self.selectionEnabled = enabled

	def loadVersions(self, media_sources, selectedMediaSourceId):
		self.entries = media_sources
		self.selectedMediaSourceId = selectedMediaSourceId or (media_sources[0].get("Id") if media_sources else None)
		self.cursorIndex = next((i for i, ms in enumerate(media_sources) if ms.get("Id") == self.selectedMediaSourceId), 0)
		self.resizeToContent()
		self.refresh()

	def resizeToContent(self):
		if not self.instance or not self.maxHeight:
			return
		max_visible = max(1, self.maxHeight // self.rowHeight)
		visible_count = max(1, min(len(self.entries), max_visible))
		self.instance.resize(eSize(self.panelWidth, visible_count * self.rowHeight))

	def refresh(self):
		self.l.setList([(i, ms) for i, ms in enumerate(self.entries)])
		if self.instance:
			self.instance.moveSelectionTo(self.cursorIndex)

	def moveUp(self):
		if self.cursorIndex > 0:
			self.cursorIndex -= 1
			self.refresh()

	def moveDown(self):
		if self.cursorIndex < len(self.entries) - 1:
			self.cursorIndex += 1
			self.refresh()

	def getSelectedMediaSource(self):
		if 0 <= self.cursorIndex < len(self.entries):
			return self.entries[self.cursorIndex]
		return None

	def buildEntry(self, index, media_source):
		res = [None]
		selected = index == self.cursorIndex and self.cursorVisible
		is_current = media_source.get("Id") == self.selectedMediaSourceId
		back_color = 0x32772b if selected else 0x222222
		border_color = ACTIVE_COLOR if is_current else (0x32772b if selected else 0x404040)
		width = self.instance.size().width()
		h = self.rowHeight
		line_h = (h - 12) // 2

		res.append(MultiContentEntryRectangle(
			pos=(4, 3), size=(width - 8, h - 6),
			cornerRadius=8,
			borderWidth=2, borderColor=border_color,
			backgroundColor=back_color, backgroundColorSelected=back_color))
		if selected:
			# accent bar on the left edge of the cursor row
			res.append(MultiContentEntryRectangle(
				pos=(4, 12), size=(6, h - 24), cornerRadius=3,
				backgroundColor=0x6fd35f, backgroundColorSelected=0x6fd35f))

		left_x = 24
		right_edge = width - 24
		if is_current:
			# gold "ACTIVE" tag at the right edge, vertically centered
			tag_text = self.tagText
			tag_w = len(tag_text) * 12 + 24
			tag_h = 30
			tag_x = width - 24 - tag_w
			res.append(MultiContentEntryRectangle(
				pos=(tag_x, (h - tag_h) // 2), size=(tag_w, tag_h), cornerRadius=15,
				backgroundColor=ACTIVE_COLOR, backgroundColorSelected=ACTIVE_COLOR))
			res.append(MultiContentEntryText(
				pos=(tag_x, (h - tag_h) // 2), size=(tag_w, tag_h), font=1,
				flags=RT_HALIGN_CENTER | RT_BLEND | RT_VALIGN_CENTER,
				text=tag_text, color=0x1a1a1a, color_sel=0x1a1a1a))
			right_edge = tag_x - 16

		if self.compact:
			if self.versionIcon is None:
				self.versionIcon = LoadPixmap(join(plugin_dir, "version.png"))
			res.append(MultiContentEntryPixmapAlphaBlend(pos=(left_x, (h - 26) // 2), size=(26, 26), png=self.versionIcon))
			chips = getVideoChips(media_source)
			chip_h = 28
			chip_y = (h - chip_h) // 2
			widths = [len(text) * 12 + 20 for text, _color in chips]
			chip_x = right_edge - (sum(widths) + 8 * max(0, len(widths) - 1))
			name_x = left_x + 26 + 14
			chip_x = max(chip_x, name_x + 120)
			for (text, color), chip_w in zip(chips, widths):
				res.append(MultiContentEntryRectangle(
					pos=(chip_x, chip_y), size=(chip_w, chip_h), cornerRadius=6,
					backgroundColor=color, backgroundColorSelected=color))
				res.append(MultiContentEntryText(
					pos=(chip_x, chip_y), size=(chip_w, chip_h), font=1,
					flags=RT_HALIGN_CENTER | RT_BLEND | RT_VALIGN_CENTER,
					text=text, color=0xffffff, color_sel=0xffffff))
				chip_x += chip_w + 8
			chips_start = chip_x - sum(widths) - 8 * len(widths)
			res.append(MultiContentEntryText(
				pos=(name_x, 0), size=(max(40, chips_start - 12 - name_x), h), font=0,
				flags=RT_HALIGN_LEFT | RT_BLEND | RT_VALIGN_CENTER,
				text=getVersionName(media_source), color=0xffffff, color_sel=0xffffff))
			return res

		# line 1: video chips (left) + version name (right)
		chip_x = left_x
		chip_h = min(28, line_h)
		chip_y = 6 + (line_h - chip_h) // 2 + 2
		for text, color in getVideoChips(media_source):
			chip_w = len(text) * 12 + 20
			res.append(MultiContentEntryRectangle(
				pos=(chip_x, chip_y), size=(chip_w, chip_h), cornerRadius=6,
				backgroundColor=color, backgroundColorSelected=color))
			res.append(MultiContentEntryText(
				pos=(chip_x, chip_y), size=(chip_w, chip_h), font=1,
				flags=RT_HALIGN_CENTER | RT_BLEND | RT_VALIGN_CENTER,
				text=text, color=0xffffff, color_sel=0xffffff))
			chip_x += chip_w + 8
		name_x = chip_x + 12
		res.append(MultiContentEntryText(
			pos=(name_x, 6), size=(max(40, right_edge - name_x), line_h), font=0,
			flags=RT_HALIGN_RIGHT | RT_BLEND | RT_VALIGN_CENTER,
			text=getVersionName(media_source), color=0xffffff, color_sel=0xffffff))

		# line 2: audio/subtitles (left) + container/size/bitrate (right)
		sub_color = 0xdddddd if selected else 0xaaaaaa
		res.append(MultiContentEntryText(
			pos=(left_x, 6 + line_h), size=((right_edge - left_x) // 2, line_h), font=1,
			flags=RT_HALIGN_LEFT | RT_BLEND | RT_VALIGN_CENTER,
			text=getAudioSubtitleLine(media_source), color=sub_color, color_sel=sub_color))
		res.append(MultiContentEntryText(
			pos=(left_x + (right_edge - left_x) // 2, 6 + line_h), size=((right_edge - left_x) // 2, line_h), font=1,
			flags=RT_HALIGN_RIGHT | RT_BLEND | RT_VALIGN_CENTER,
			text=getFileInfoLine(media_source), color=sub_color, color_sel=sub_color))
		return res


class EmbyActiveVersionCard(EmbyVersionPanel):
	"""Single-row, non-interactive card showing the version that will be played."""

	def __init__(self):
		EmbyVersionPanel.__init__(self, None)
		self.cursorVisible = False
		self.compact = True
		self.expanded = False
		self.tagText = _("WILL PLAY")

	def resizeToContent(self):
		pass

	def setFocused(self, focused):
		self.cursorVisible = focused
		self.refreshTag()

	def setExpanded(self, expanded):
		self.expanded = expanded
		self.refreshTag()

	def refreshTag(self):
		if self.expanded:
			self.tagText = _("SELECT VERSION")
		elif self.cursorVisible:
			self.tagText = _("OK · CHANGE")
		else:
			self.tagText = _("WILL PLAY")
		if self.instance and self.entries:
			self.l.setList([(0, self.entries[0])])

	def setVersion(self, media_source):
		if not self.instance:
			return
		if not media_source:
			self.instance.hide()
			return
		self.entries = [media_source]
		self.selectedMediaSourceId = media_source.get("Id")
		self.cursorIndex = 0
		self.l.setList([(0, media_source)])
		self.instance.show()
