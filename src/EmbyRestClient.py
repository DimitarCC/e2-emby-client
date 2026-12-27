from json import loads
from os import makedirs, remove, scandir
from requests import get, post, delete
from requests.exceptions import ReadTimeout
import random
from secrets import choice
from shutil import copyfile
from unicodedata import normalize
from urllib.parse import quote

from PIL import Image

from Components.config import config
from Components.SystemInfo import BoxInfo
from Tools.LoadPixmap import LoadPixmap

from . import _
from .EmbyNotification import ShowEmbyTimeoutNotification
from .Variables import REQUEST_USER_AGENT, EMBY_THUMB_CACHE_DIR, EMBY_ACCENT_GREEN_RGB, SERVER_AUTO, SERVER_EMBY, SERVER_JELLYFIN
from .HelperFunctions import crop_image_from_bytes, crop_to_circle, generate_generic_avatar, resize_and_center_image, resize_cover_crop, resize_fit_width_crop_height


class DirectoryParser:
	def __init__(self):
		self.THUMBS = set()

	def listDirectory(self):
		if config.plugins.e2embyclient.thumbcache_loc.value == "off":
			return
		self.THUMBS = set([entry.path for entry in scandir(f"{config.plugins.e2embyclient.thumbcache_loc.value}{EMBY_THUMB_CACHE_DIR}") if entry.is_file()])

	def addToSet(self, item):
		if config.plugins.e2embyclient.thumbcache_loc.value == "off":
			return
		self.THUMBS.add(item)

	def removeFromSet(self, item):
		if config.plugins.e2embyclient.thumbcache_loc.value == "off":
			return
		self.THUMBS.remove(item)


DIRECTORY_PARSER = DirectoryParser()


def toHeaderSafe(value, fallback="Enigma2"):
	# HTTP headers need plain ASCII. NFKD turns superscripts, subscripts etc. into normal characters, whatever has no ASCII form is dropped.
	text = normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode("ascii")
	# quotes would break the quoted header fields, control characters are rejected by requests
	text = "".join(char for char in text if char.isprintable() and char != '"')
	return " ".join(text.split()) or fallback


class EmbyRestClient():
	def __init__(self, device_name, device_id):
		self.server_root = ""
		self.access_token = None
		self.user_id = None
		self.device_name = str(device_name or "Enigma2")
		self.device_id = toHeaderSafe(device_id)
		self.userSettings = {}
		self.userData = {}
		self.authorized_connection = None
		self.server_type = SERVER_EMBY

	@property
	def isJellyfin(self):
		return self.server_type == SERVER_JELLYFIN

	@property
	def api_prefix(self):
		# Emby serves its API below /emby, Jellyfin serves it from the root
		return "" if self.isJellyfin else "/emby"

	def subtitleStreamPath(self, item_id, media_source_id, index):
		if self.isJellyfin:
			return f"/Videos/{item_id}/{media_source_id}/Subtitles/{index}/Stream.srt"
		return f"/emby/Items/{item_id}/{media_source_id}/Subtitles/{index}/stream.srt"

	def parseItemId(self, raw_id):
		# Emby ids are integers, Jellyfin ids are GUID strings
		return str(raw_id) if self.isJellyfin else int(raw_id)

	def serviceRefId(self, item_id):
		# numeric id embedded into the enigma2 service reference (%x)
		return 1111 if self.isJellyfin else item_id

	@property
	def client_name(self):
		return "Enigma2Jellyfin" if self.isJellyfin else "Enigma2Emby"

	@property
	def log_tag(self):
		return "[E2JellyfinClient]" if self.isJellyfin else "[E2EmbyClient]"

	def constructHeaders(self):
		# percent encoded: headers stay ASCII and the server decodes it back to the original name
		device_name = quote(self.device_name, safe="", errors="replace")
		headers = {'User-Agent': REQUEST_USER_AGENT}
		if self.isJellyfin:
			auth = f'MediaBrowser Client="{self.client_name}", Device="{device_name}", DeviceId="{self.device_id}", Version="1.0.0"'
			if self.access_token:
				auth += f', Token="{self.access_token}"'
			headers["Authorization"] = auth
		else:
			headers["X-Emby-Authorization"] = f'Emby UserId="", Client="{self.client_name}", Device="{device_name}", DeviceId="{self.device_id}", Version="1.0.0"'
			if self.access_token:
				headers["X-Emby-Token"] = self.access_token
		return headers

	def detectServerType(self, server_root):
		"""Ask the server who it is: Jellyfin reports ProductName "Jellyfin Server", Emby doesn't."""
		try:
			response = get(f"{server_root}/System/Info/Public", headers={'User-Agent': REQUEST_USER_AGENT}, timeout=(config.plugins.e2embyclient.con_timeout.value, config.plugins.e2embyclient.read_con_timeout.value))
			if response.status_code == 200:
				product = str(loads(response.content).get("ProductName", ""))
				if "jellyfin" in product.lower():
					return SERVER_JELLYFIN
		except Exception as ex:
			print(f"{self.log_tag}[EmbyRestClient][detectServerType] Unknown error: {ex}")
		return SERVER_EMBY

	def authorizeUser(self, server_url, server_port, username, password, server_type=SERVER_AUTO):
		connection = (server_url, server_port, username, password, server_type)
		if self.access_token and self.authorized_connection == connection:
			return 301

		self.server_root = f"{server_url}:{server_port}"
		self.access_token = None
		self.user_id = None
		self.userSettings = {}
		self.userData = {}
		self.server_type = self.detectServerType(self.server_root) if server_type == SERVER_AUTO else server_type

		headers = self.constructHeaders()
		payload = {
			'Username': username,
			'Pw': password
		}

		url = f"{self.server_root}{self.api_prefix}/Users/AuthenticateByName"
		try:
			# set a timeout to prevent blocking
			if self.isJellyfin:
				response = post(url, headers=headers, json=payload, timeout=10)
			else:
				response = post(url, headers=headers, data=payload, timeout=10)
			status_code = response.status_code
			if status_code == 200 or status_code == 204:
				auth_response = response.content
				auth_json_obj = loads(auth_response)
				self.user_id = auth_json_obj.get('User', {}).get('Id', None)
				self.access_token = auth_json_obj.get('AccessToken', None)
				self.authorized_connection = connection
				try:
					headers = self.constructHeaders()
					timeouts = (config.plugins.e2embyclient.con_timeout.value, config.plugins.e2embyclient.read_con_timeout.value)
					if self.isJellyfin:
						url = f"{self.server_root}/DisplayPreferences/usersettings?userid={self.user_id}&client={self.client_name}"
					else:
						url = f"{self.server_root}/emby/UserSettings/{self.user_id}"
					response = get(url, headers=headers, timeout=timeouts)
					status_code = response.status_code
					if status_code == 200 or status_code == 204:
						response_str = response.content
						self.userSettings = loads(response_str)
					elif status_code >= 400:
						print(f"{self.log_tag}[EmbyRestClient][authorizeUser] Authentication failed! invalid token")
					url = f"{self.server_root}{self.api_prefix}/Users/{self.user_id}"
					response = get(url, headers=headers, timeout=timeouts)
					status_code = response.status_code
					if status_code == 200 or status_code == 204:
						response_str = response.content
						self.userData = loads(response_str)
					elif status_code >= 400:
						print(f"{self.log_tag}[EmbyRestClient][authorizeUser] Authentication failed! invalid token")
				except Exception as ex:
					print(f"{self.log_tag}[EmbyRestClient][authorizeUser] Unknown error: {ex}")
					return 500
			elif status_code >= 400:
				print(f"{self.log_tag}[EmbyRestClient][authorizeUser] Authentication failed! Unknown username or wrong password!")
				return status_code
		except Exception as ex:
			print(f"{self.log_tag}[EmbyRestClient][authorizeUser] Unknown error: {ex}")
			return 500

	def getLibraries(self):
		libs = {}
		headers = self.constructHeaders()
		if self.access_token:
			url = f"{self.server_root}/UserViews?userid={self.user_id}" if self.isJellyfin else f"{self.server_root}/emby/Users/{self.user_id}/Views"
			has_timeout_or_error = True
			for attempt in range(config.plugins.e2embyclient.conretries.value):
				try:
					response_libs = get(url, headers=headers, timeout=(config.plugins.e2embyclient.con_timeout.value, config.plugins.e2embyclient.read_con_timeout.value))
					libs_response = response_libs.content
					libs_json_obj = loads(libs_response)
					libs = libs_json_obj.get('Items')
					has_timeout_or_error = False
					break
				except TimeoutError:
					pass
				except ReadTimeout:
					pass
				except Exception as ex:
					print(f"{self.log_tag}[EmbyRestClient][getLibraries] Unknown error: {ex}")
					break
			if has_timeout_or_error:
				ShowEmbyTimeoutNotification()
		return libs

	def getItems(self, type_part, sortBy, includeItems, parent_part, loadFullInfo=False, limit=40):
		items = {}
		headers = self.constructHeaders()
		includeItemsParam = "IncludeItemTypes="
		if type_part == "/Resume":
			includeItemsParam = "MediaTypes="
		url = f"{self.server_root}{self.api_prefix}/Users/{self.user_id}/Items{type_part}?Limit={limit}&SortBy={sortBy}&SortOrder=Descending&Fields=Overview,Genres,CriticRating,OfficialRating,Width,Height,CommunityRating,MediaStreams,PremiereDate,EndDate,DateCreated,Status,ChildCount{',Chapters,Taglines,People' if loadFullInfo else ''}&{includeItemsParam}{includeItems}{parent_part}"
		has_timeout_or_error = True
		for attempt in range(config.plugins.e2embyclient.conretries.value):
			try:
				response = get(url, headers=headers, timeout=(config.plugins.e2embyclient.con_timeout.value, config.plugins.e2embyclient.read_con_timeout.value))
				response_obj = response.content
				res_json_obj = loads(response_obj)
				items = res_json_obj.get('Items')
				has_timeout_or_error = False
				break
			except TimeoutError:
				pass
			except ReadTimeout:
				pass
			except:
				break
		if has_timeout_or_error:
			ShowEmbyTimeoutNotification()
		return items

	def getResumableItemsForLibrary(self, library_id, library_type, limit=40):
		items = {}
		headers = self.constructHeaders()
		include_items = ""
		if library_type == "movies":
			include_items = "Movie"
		elif library_type == "tvshow":
			include_items = "Episode"
		url = f"{self.server_root}{self.api_prefix}/Users/{self.user_id}/Items/Resume?IncludeItemTypes={include_items}&MediaTypes=Video&ParentId={library_id}&Fields=Overview,Genres,CriticRating,OfficialRating,Width,Height,CommunityRating,MediaStreams,PremiereDate,DateCreated&Limit={limit}"
		has_timeout_or_error = True
		for attempt in range(config.plugins.e2embyclient.conretries.value):
			try:
				response = get(url, headers=headers, timeout=(config.plugins.e2embyclient.con_timeout.value, config.plugins.e2embyclient.read_con_timeout.value))
				response_obj = response.content
				res_json_obj = loads(response_obj)
				items = res_json_obj.get('Items')
				has_timeout_or_error = False
				break
			except TimeoutError:
				pass
			except ReadTimeout:
				pass
			except:
				break
		if has_timeout_or_error:
			ShowEmbyTimeoutNotification()
		return items

	def getItemPages(self, sortBy, includeItems, parent_part, loadFullInfo=False, limit=40, start_index=0):
		# paged variant of getItems, used to pick random items without downloading a whole library (Jellyfin)
		items = {}
		total_items = 0
		headers = self.constructHeaders()
		url = f"{self.server_root}{self.api_prefix}/Users/{self.user_id}/Items?StartIndex={start_index}&Limit={limit}&SortBy={sortBy}&SortOrder=Descending&Fields=Overview,Genres,CriticRating,OfficialRating,Width,Height,CommunityRating,MediaStreams,PremiereDate,EndDate,DateCreated,Status,ChildCount{',Chapters,Taglines,People' if loadFullInfo else ''}&IncludeItemTypes={includeItems}{parent_part}"
		has_timeout_or_error = True
		for attempt in range(config.plugins.e2embyclient.conretries.value):
			try:
				response = get(url, headers=headers, timeout=(config.plugins.e2embyclient.con_timeout.value, config.plugins.e2embyclient.read_con_timeout.value))
				res_json_obj = loads(response.content)
				items = res_json_obj.get('Items')
				total_items = res_json_obj.get('TotalRecordCount') or 0
				has_timeout_or_error = False
				break
			except TimeoutError:
				pass
			except ReadTimeout:
				pass
			except:
				break
		if has_timeout_or_error:
			ShowEmbyTimeoutNotification()
		return items, total_items

	def getNextUpItems(self, limit=40):
		# home screen "Next up" row (Jellyfin)
		items = []
		headers = self.constructHeaders()
		url = f"{self.server_root}{self.api_prefix}/Shows/NextUp?UserId={self.user_id}&DisableFirstEpisode=false&EnableResumable=false&Fields=Overview,Genres,CriticRating,OfficialRating,Width,Height,CommunityRating,MediaStreams,PremiereDate,DateCreated&Limit={limit}&EnableRewatching=false"
		has_timeout_or_error = True
		for attempt in range(config.plugins.e2embyclient.conretries.value):
			try:
				response = get(url, headers=headers, timeout=(config.plugins.e2embyclient.con_timeout.value, config.plugins.e2embyclient.read_con_timeout.value))
				res_json_obj = loads(response.content)
				items = res_json_obj.get('Items') or []
				has_timeout_or_error = False
				break
			except TimeoutError:
				pass
			except ReadTimeout:
				pass
			except:
				break
		if has_timeout_or_error:
			ShowEmbyTimeoutNotification()
		return items

	def getRecentlyAddedItemsForLibrary(self, library_id, limit=40):
		items = {}
		headers = self.constructHeaders()
		url = f"{self.server_root}{self.api_prefix}/Users/{self.user_id}/Items/Latest?ParentId={library_id}&Fields=Overview,Genres,CriticRating,OfficialRating,Width,Height,CommunityRating,MediaStreams,PremiereDate,DateCreated&Limit={limit}"
		has_timeout_or_error = True
		for attempt in range(config.plugins.e2embyclient.conretries.value):
			try:
				response = get(url, headers=headers, timeout=(config.plugins.e2embyclient.con_timeout.value, config.plugins.e2embyclient.read_con_timeout.value))
				response_obj = response.content
				items = loads(response_obj)
				has_timeout_or_error = False
				break
			except TimeoutError:
				pass
			except ReadTimeout:
				pass
			except:
				break
		if has_timeout_or_error:
			ShowEmbyTimeoutNotification()
		return items

	def getRecentlyReleasedItemsForLibrary(self, library_id, library_type, limit=40):
		items = {}
		headers = self.constructHeaders()
		include_items = ""
		if library_type == "movies":
			include_items = "Movie"
		elif library_type == "tvshow":
			include_items = "Episode"
		url = f"{self.server_root}{self.api_prefix}/Users/{self.user_id}/Items?Recursive=true&IncludeItemTypes={include_items}&ParentId={library_id}&SortBy=PremiereDate&SortOrder=Descending&Fields=Overview,Genres,CriticRating,OfficialRating,Width,Height,CommunityRating,MediaStreams,PremiereDate,DateCreated&Limit={limit}"
		has_timeout_or_error = True
		for attempt in range(config.plugins.e2embyclient.conretries.value):
			try:
				response = get(url, headers=headers, timeout=(config.plugins.e2embyclient.con_timeout.value, config.plugins.e2embyclient.read_con_timeout.value))
				response_obj = response.content
				res_json_obj = loads(response_obj)
				items = res_json_obj.get('Items')
				has_timeout_or_error = False
				break
			except TimeoutError:
				pass
			except ReadTimeout:
				pass
			except:
				break
		if has_timeout_or_error:
			ShowEmbyTimeoutNotification()
		return items

	def getRecentlyPlayedItemsForLibrary(self, library_id, library_type, limit=40):
		items = {}
		headers = self.constructHeaders()
		include_items = ""
		if library_type == "movies":
			include_items = "Movie"
		elif library_type == "tvshow":
			include_items = "Episode"
		elif library_type == "music":
			include_items = "Audio"
		url = f"{self.server_root}{self.api_prefix}/Users/{self.user_id}/Items?Recursive=true&IncludeItemTypes={include_items}&ParentId={library_id}&SortBy=DatePlayed&SortOrder=Descending&Filters=IsPlayed&Fields=Overview,Genres,CriticRating,OfficialRating,Width,Height,CommunityRating,MediaStreams,PremiereDate,DateCreated&Limit={limit}"
		has_timeout_or_error = True
		for attempt in range(config.plugins.e2embyclient.conretries.value):
			try:
				response = get(url, headers=headers, timeout=(config.plugins.e2embyclient.con_timeout.value, config.plugins.e2embyclient.read_con_timeout.value))
				response_obj = response.content
				res_json_obj = loads(response_obj)
				items = res_json_obj.get('Items')
				has_timeout_or_error = False
				break
			except TimeoutError:
				pass
			except ReadTimeout:
				pass
			except:
				break
		if has_timeout_or_error:
			ShowEmbyTimeoutNotification()
		return items

	def getFrequentlyPlayedItemsForLibrary(self, library_id, library_type, limit=40):
		items = {}
		headers = self.constructHeaders()
		include_items = ""
		if library_type == "movies":
			include_items = "Movie"
		elif library_type == "tvshow":
			include_items = "Episode"
		elif library_type == "music":
			include_items = "Audio"
		url = f"{self.server_root}{self.api_prefix}/Users/{self.user_id}/Items?Recursive=true&IncludeItemTypes={include_items}&ParentId={library_id}&SortBy=PlayCount&SortOrder=Descending&Filters=IsPlayed&Fields=Overview,Genres,CriticRating,OfficialRating,Width,Height,CommunityRating,MediaStreams,PremiereDate,DateCreated&Limit={limit}"
		has_timeout_or_error = True
		for attempt in range(config.plugins.e2embyclient.conretries.value):
			try:
				response = get(url, headers=headers, timeout=(config.plugins.e2embyclient.con_timeout.value, config.plugins.e2embyclient.read_con_timeout.value))
				response_obj = response.content
				res_json_obj = loads(response_obj)
				items = res_json_obj.get('Items')
				has_timeout_or_error = False
				break
			except TimeoutError:
				pass
			except ReadTimeout:
				pass
			except:
				break
		if has_timeout_or_error:
			ShowEmbyTimeoutNotification()
		return items

	def getSingleItem(self, item_id):
		item = {}
		headers = self.constructHeaders()
		url = f"{self.server_root}{self.api_prefix}/Users/{self.user_id}/Items/{item_id}"
		has_timeout_or_error = True
		for attempt in range(config.plugins.e2embyclient.conretries.value):
			try:
				response = get(url, headers=headers, timeout=(config.plugins.e2embyclient.con_timeout.value, config.plugins.e2embyclient.read_con_timeout.value))
				response_obj = response.content
				item = loads(response_obj)
				has_timeout_or_error = False
				break
			except TimeoutError:
				pass
			except ReadTimeout:
				pass
			except:
				break
		if has_timeout_or_error:
			ShowEmbyTimeoutNotification()
		return item

	def getThemeSongs(self, item_id):
		songs = []
		headers = self.constructHeaders()
		url = f"{self.server_root}{self.api_prefix}/Items/{item_id}/{'ThemeSongs' if self.isJellyfin else 'ThemeMedia'}?UserId={self.user_id}&InheritFromParent=true"
		has_timeout_or_error = True
		for attempt in range(config.plugins.e2embyclient.conretries.value):
			try:
				response = get(url, headers=headers, timeout=(config.plugins.e2embyclient.con_timeout.value, config.plugins.e2embyclient.read_con_timeout.value))
				if response.status_code != 404:
					res_json_obj = loads(response.content)
					songs = res_json_obj.get("Items", []) if self.isJellyfin else res_json_obj.get("ThemeSongsResult", {}).get("Items", [])
				has_timeout_or_error = False
				break
			except TimeoutError:
				pass
			except ReadTimeout:
				pass
			except:
				break
		if has_timeout_or_error:
			ShowEmbyTimeoutNotification()
		return songs

	def getEpisodesForSeries(self, item_id):
		items = []
		headers = self.constructHeaders()
		url = f"{self.server_root}{self.api_prefix}/Shows/{item_id}/Episodes?UserId={self.user_id}&Fields=Overview"
		has_timeout_or_error = True
		for attempt in range(config.plugins.e2embyclient.conretries.value):
			try:
				response = get(url, headers=headers, timeout=(config.plugins.e2embyclient.con_timeout.value, config.plugins.e2embyclient.read_con_timeout.value))
				response_obj = response.content
				json_obj = loads(response_obj)
				items.extend(json_obj.get("Items", []))
				has_timeout_or_error = False
				break
			except TimeoutError:
				pass
			except ReadTimeout:
				pass
			except:
				break
		if has_timeout_or_error:
			ShowEmbyTimeoutNotification()
		return items

	def getResumeEpisodeForSeries(self, item_id):
		items = []
		headers = self.constructHeaders()
		url = f"{self.server_root}{self.api_prefix}/Users/{self.user_id}/Items/Resume?IncludeItemTypes=Episode&ParentId={item_id}&Limit=1&EnableTotalRecordCount=false&EnableImages=false"
		has_timeout_or_error = True
		for attempt in range(config.plugins.e2embyclient.conretries.value):
			try:
				response = get(url, headers=headers, timeout=(config.plugins.e2embyclient.con_timeout.value, config.plugins.e2embyclient.read_con_timeout.value))
				response_obj = response.content
				res_json_obj = loads(response_obj)
				items = res_json_obj.get('Items', [])
				has_timeout_or_error = False
				break
			except TimeoutError:
				pass
			except ReadTimeout:
				pass
			except:
				break
		if has_timeout_or_error:
			ShowEmbyTimeoutNotification()
		return items

	def getNextUpEpisodeForSeries(self, item_id):
		items = []
		headers = self.constructHeaders()
		url = f"{self.server_root}{self.api_prefix}/Shows/NextUp?UserId={self.user_id}&SeriesId={item_id}&Limit=1&EnableTotalRecordCount=false&EnableImages=false"
		has_timeout_or_error = True
		for attempt in range(config.plugins.e2embyclient.conretries.value):
			try:
				response = get(url, headers=headers, timeout=(config.plugins.e2embyclient.con_timeout.value, config.plugins.e2embyclient.read_con_timeout.value))
				response_obj = response.content
				res_json_obj = loads(response_obj)
				items = res_json_obj.get('Items', [])
				has_timeout_or_error = False
				break
			except TimeoutError:
				pass
			except ReadTimeout:
				pass
			except:
				break
		if has_timeout_or_error:
			ShowEmbyTimeoutNotification()
		return items

	def getSeasonsForSeries(self, item_id):
		items = []
		headers = self.constructHeaders()
		url = f"{self.server_root}{self.api_prefix}/Shows/{item_id}/Seasons?UserId={self.user_id}"
		has_timeout_or_error = True
		for attempt in range(config.plugins.e2embyclient.conretries.value):
			try:
				response = get(url, headers=headers, timeout=(config.plugins.e2embyclient.con_timeout.value, config.plugins.e2embyclient.read_con_timeout.value))
				response_obj = response.content
				items_obj = loads(response_obj)
				items.extend(items_obj.get("Items"))
				has_timeout_or_error = False
				break
			except TimeoutError:
				pass
			except ReadTimeout:
				pass
			except:
				break
		if has_timeout_or_error:
			ShowEmbyTimeoutNotification()
		return items

	def getBoxsetsForItem(self, item_id, limit=40):
		items = []
		if self.isJellyfin:
			return items  # Jellyfin has no ListItemIds filter to look up the collections an item belongs to
		headers = self.constructHeaders()
		url = f"{self.server_root}{self.api_prefix}/Users/{self.user_id}/Items?IncludeItemTypes=Playlist%2CBoxSet&Recursive=true&SortBy=SortName&ListItemIds={item_id}&Limit={limit}"
		has_timeout_or_error = True
		for attempt in range(config.plugins.e2embyclient.conretries.value):
			try:
				response = get(url, headers=headers, timeout=(config.plugins.e2embyclient.con_timeout.value, config.plugins.e2embyclient.read_con_timeout.value))
				response_obj = response.content
				items_obj = loads(response_obj)
				items.extend(items_obj.get("Items"))
				has_timeout_or_error = False
				break
			except TimeoutError:
				pass
			except ReadTimeout:
				pass
			except:
				break
		if has_timeout_or_error:
			ShowEmbyTimeoutNotification()
		return items

	def getSimilarForItem(self, item_id, limit=40):
		items = []
		headers = self.constructHeaders()
		url = f"{self.server_root}{self.api_prefix}/Items/{item_id}/Similar?UserId={self.user_id}&Limit={limit}"
		has_timeout_or_error = True
		for attempt in range(config.plugins.e2embyclient.conretries.value):
			try:
				response = get(url, headers=headers, timeout=(config.plugins.e2embyclient.con_timeout.value, config.plugins.e2embyclient.read_con_timeout.value))
				response_obj = response.content
				res_json_obj = loads(response_obj)
				items.extend(res_json_obj.get('Items'))
				has_timeout_or_error = False
				break
			except TimeoutError:
				pass
			except ReadTimeout:
				pass
			except:
				break
		if has_timeout_or_error:
			ShowEmbyTimeoutNotification()
		return items

	def getExtrasForItem(self, item_id, limit=40):
		items = []
		headers = self.constructHeaders()
		url = f"{self.server_root}{self.api_prefix}/Users/{self.user_id}/Items/{item_id}/SpecialFeatures"
		has_timeout_or_error = True
		for attempt in range(config.plugins.e2embyclient.conretries.value):
			try:
				response = get(url, headers=headers, timeout=(config.plugins.e2embyclient.con_timeout.value, config.plugins.e2embyclient.read_con_timeout.value))
				if response.status_code != 404:
					response_obj = response.content
					items.extend(loads(response_obj))
				has_timeout_or_error = False
				break
			except TimeoutError:
				pass
			except ReadTimeout:
				pass
			except:
				break
		if has_timeout_or_error:
			ShowEmbyTimeoutNotification()
		return items

	def getBoxsetsFromLibrary(self, library_id):
		items = []
		headers = self.constructHeaders()
		url = f"{self.server_root}{self.api_prefix}/Users/{self.user_id}/Items?Recursive=true&SortBy=SortName&SortOrder=Ascending&IncludeItemTypes=BoxSet&CollapseBoxSetItems=true&ParentId={library_id}&Fields=Genres,SortName,Path,Overview,RunTimeTicks,ProviderIds,DateCreated&Filter=IsFolder"
		has_timeout_or_error = True
		for attempt in range(config.plugins.e2embyclient.conretries.value):
			try:
				response = get(url, headers=headers, timeout=(config.plugins.e2embyclient.con_timeout.value, config.plugins.e2embyclient.read_con_timeout.value))
				if response.status_code != 404:
					response_obj = response.content
					res_json_obj = loads(response_obj)
					items.extend(res_json_obj.get('Items'))
				has_timeout_or_error = False
				break
			except TimeoutError:
				pass
			except ReadTimeout:
				pass
			except:
				break
		if has_timeout_or_error:
			ShowEmbyTimeoutNotification()
		return items

	def getBoxsetsChildren(self, boxset_id):
		items = []
		headers = self.constructHeaders()
		url = f"{self.server_root}{self.api_prefix}/Users/{self.user_id}/Items?Recursive=true&IncludeItemTypes=Movie&ParentId={boxset_id}"
		has_timeout_or_error = True
		for attempt in range(config.plugins.e2embyclient.conretries.value):
			try:
				response = get(url, headers=headers, timeout=(config.plugins.e2embyclient.con_timeout.value, config.plugins.e2embyclient.read_con_timeout.value))
				if response.status_code != 404:
					response_obj = response.content
					res_json_obj = loads(response_obj)
					items.extend(res_json_obj.get('Items'))
				has_timeout_or_error = False
				break
			except TimeoutError:
				pass
			except ReadTimeout:
				pass
			except:
				break
		if has_timeout_or_error:
			ShowEmbyTimeoutNotification()
		return items

	def getItemsFromLibrary(self, library_id, library_type=None, sort_by="SortName", sort_order="Ascending", query=""):
		shouldShowBoxsets = self.userSettings.get(f"{library_id}-1-videos-groupItemsIntoCollections", "false") == "true"
		items = []
		headers = self.constructHeaders()
		url = f"{self.server_root}{self.api_prefix}/Users/{self.user_id}/Items?Recursive=true&SortBy={sort_by}&SortOrder={sort_order}&IncludeItemTypes=Movie,Series&ParentId={library_id}&GroupItemsIntoCollections={'true' if shouldShowBoxsets else 'false'}&Fields=SortName,PremiereDate,DateCreated{query}"
		if library_type and library_type == "boxsets":
			url = f"{self.server_root}{self.api_prefix}/Users/{self.user_id}/Items?SortBy={sort_by}&SortOrder={sort_order}&ParentId={library_id}{query}"
		has_timeout_or_error = True
		for attempt in range(config.plugins.e2embyclient.conretries.value):
			try:
				response = get(url, headers=headers, timeout=(config.plugins.e2embyclient.con_timeout.value, config.plugins.e2embyclient.read_con_timeout.value))
				if response.status_code != 404:
					response_obj = response.content
					res_json_obj = loads(response_obj)
					items.extend(res_json_obj.get('Items'))
				has_timeout_or_error = False
				break
			except TimeoutError:
				pass
			except ReadTimeout:
				pass
			except:
				break

		# sorted_items = sorted(items, key=lambda x: x.get("SortName"))
		if has_timeout_or_error:
			ShowEmbyTimeoutNotification()
		return items  # sorted_items

	def getFavItemsFromLibrary(self, library_id, library_type=None, sort_by="SortName", sort_order="Ascending", query="&Filters=IsFavorite"):
		shouldShowBoxsets = self.userSettings.get(f"{library_id}-1-videos-groupItemsIntoCollections", "false") == "true"
		items = []
		headers = self.constructHeaders()
		url = f"{self.server_root}{self.api_prefix}/Users/{self.user_id}/Items?Recursive=true&SortBy={sort_by}&SortOrder={sort_order}&IncludeItemTypes=Movie,Series&ParentId={library_id}&GroupItemsIntoCollections={'true' if shouldShowBoxsets else 'false'}&Fields=SortName,PremiereDate,DateCreated{query}"
		if library_type and library_type == "boxsets":
			url = f"{self.server_root}{self.api_prefix}/Users/{self.user_id}/Items?SortBy={sort_by}&SortOrder={sort_order}&ParentId={library_id}{query}"
		has_timeout_or_error = True
		for attempt in range(config.plugins.e2embyclient.conretries.value):
			try:
				response = get(url, headers=headers, timeout=(config.plugins.e2embyclient.con_timeout.value, config.plugins.e2embyclient.read_con_timeout.value))
				if response.status_code != 404:
					response_obj = response.content
					res_json_obj = loads(response_obj)
					items.extend(res_json_obj.get('Items'))
				has_timeout_or_error = False
				break
			except TimeoutError:
				pass
			except ReadTimeout:
				pass
			except:
				break

		# sorted_items = sorted(items, key=lambda x: x.get("SortName"))
		if has_timeout_or_error:
			ShowEmbyTimeoutNotification()
		return items  # sorted_items

	def _getItemsList(self, url):
		items = []
		headers = self.constructHeaders()
		has_timeout_or_error = True
		for attempt in range(config.plugins.e2embyclient.conretries.value):
			try:
				response = get(url, headers=headers, timeout=(config.plugins.e2embyclient.con_timeout.value, config.plugins.e2embyclient.read_con_timeout.value))
				if response.status_code != 404:
					items = loads(response.content).get('Items') or []
				has_timeout_or_error = False
				break
			except TimeoutError:
				pass
			except ReadTimeout:
				pass
			except:
				break
		if has_timeout_or_error:
			ShowEmbyTimeoutNotification()
		return items

	def getFolderItems(self, parent_id, sort_by="SortName", sort_order="Ascending", query=""):
		"""Direct children (sub folders, photos, videos) of a folder in a photo / home video library."""
		url = f"{self.server_root}{self.api_prefix}/Users/{self.user_id}/Items?ParentId={parent_id}&SortBy={sort_by}&SortOrder={sort_order}&Fields=SortName,PremiereDate,DateCreated,Overview,ChildCount{query}"
		return self._getItemsList(url)

	def getMediaItemsRecursive(self, library_id, include_types, sort_by="SortName", sort_order="Ascending", query=""):
		"""All items of the given types (e.g. "Video", "Photo") anywhere below a library; query may add &Tags=..."""
		url = f"{self.server_root}{self.api_prefix}/Users/{self.user_id}/Items?Recursive=true&SortBy={sort_by}&SortOrder={sort_order}&IncludeItemTypes={include_types}&ParentId={library_id}&Fields=SortName,PremiereDate,DateCreated,Overview{query}"
		return self._getItemsList(url)

	def getLibraryTags(self, library_id):
		values = self.getFilterValues(library_id, "Video,Photo")
		return sorted(values.get("Tags") or [], key=str.casefold)

	def getPhoto(self, item_id, tag, width, height):
		"""Download a photo scaled to fit width x height (centered on black); returns a pixmap or None."""
		url = f"{self.server_root}{self.api_prefix}/Items/{item_id}/Images/Primary?quality=85&format=jpg&MaxWidth={width}&MaxHeight={height}"
		if tag:
			url += f"&tag={tag}"
		try:
			response = get(url, headers=self.constructHeaders(), timeout=(config.plugins.e2embyclient.con_timeout.value, config.plugins.e2embyclient.read_con_timeout.value * 3))
			if response.status_code != 200:
				return None
			path = f"/tmp{EMBY_THUMB_CACHE_DIR}/photo_{item_id}.jpg"
			resize_and_center_image(response.content, (width, height), path)
			pix = LoadPixmap(path)
			try:
				remove(path)
			except OSError:
				pass
			return pix
		except Exception as ex:
			print(f"{self.log_tag}[EmbyRestClient][getPhoto] error: {ex}")
			return None

	def getAlbumsForLibrary(self, library_id, sort_by="SortName", sort_order="Ascending", query=""):
		items = []
		headers = self.constructHeaders()
		url = f"{self.server_root}{self.api_prefix}/Users/{self.user_id}/Items?Recursive=true&IncludeItemTypes=MusicAlbum&SortBy={sort_by}&SortOrder={sort_order}&ParentId={library_id}&Fields=SortName,PremiereDate,DateCreated{query}"
		has_timeout_or_error = True
		for attempt in range(config.plugins.e2embyclient.conretries.value):
			try:
				response = get(url, headers=headers, timeout=(config.plugins.e2embyclient.con_timeout.value, config.plugins.e2embyclient.read_con_timeout.value))
				response_obj = response.content
				res_json_obj = loads(response_obj)
				items = res_json_obj.get('Items')
				has_timeout_or_error = False
				break
			except TimeoutError:
				pass
			except ReadTimeout:
				pass
			except:
				break
		if has_timeout_or_error:
			ShowEmbyTimeoutNotification()
		return items

	def getArtistsForLibrary(self, library_id, sort_by="SortName", sort_order="Ascending", query=""):
		items = []
		headers = self.constructHeaders()
		url = f"{self.server_root}{self.api_prefix}/Artists/AlbumArtists?UserId={self.user_id}&ParentId={library_id}&SortBy={sort_by}&SortOrder={sort_order}&Fields=SortName{query}"
		has_timeout_or_error = True
		for attempt in range(config.plugins.e2embyclient.conretries.value):
			try:
				response = get(url, headers=headers, timeout=(config.plugins.e2embyclient.con_timeout.value, config.plugins.e2embyclient.read_con_timeout.value))
				response_obj = response.content
				res_json_obj = loads(response_obj)
				items = res_json_obj.get('Items')
				has_timeout_or_error = False
				break
			except TimeoutError:
				pass
			except ReadTimeout:
				pass
			except:
				break
		if has_timeout_or_error:
			ShowEmbyTimeoutNotification()
		return items

	def getAlbumsForArtist(self, library_id, artist_id, sort_by="PremiereDate", sort_order="Descending", query=""):
		items = []
		headers = self.constructHeaders()
		url = f"{self.server_root}{self.api_prefix}/Users/{self.user_id}/Items?Recursive=true&IncludeItemTypes=MusicAlbum&ArtistIds={artist_id}&ParentId={library_id}&SortBy={sort_by}&SortOrder={sort_order}&Fields=SortName,PremiereDate,DateCreated{query}"
		has_timeout_or_error = True
		for attempt in range(config.plugins.e2embyclient.conretries.value):
			try:
				response = get(url, headers=headers, timeout=(config.plugins.e2embyclient.con_timeout.value, config.plugins.e2embyclient.read_con_timeout.value))
				response_obj = response.content
				res_json_obj = loads(response_obj)
				items = res_json_obj.get('Items')
				has_timeout_or_error = False
				break
			except TimeoutError:
				pass
			except ReadTimeout:
				pass
			except:
				break
		if has_timeout_or_error:
			ShowEmbyTimeoutNotification()
		return items

	def getFilterValues(self, library_id, include_types):
		"""Genres/Tags/OfficialRatings/Years available in a library, used to build the filter dialog."""
		values = {}
		headers = self.constructHeaders()
		url = f"{self.server_root}{self.api_prefix}/Items/Filters?UserId={self.user_id}&ParentId={library_id}&IncludeItemTypes={include_types}&Recursive=true"
		for attempt in range(config.plugins.e2embyclient.conretries.value):
			try:
				response = get(url, headers=headers, timeout=(config.plugins.e2embyclient.con_timeout.value, config.plugins.e2embyclient.read_con_timeout.value))
				if response.status_code == 200:
					values = loads(response.content)
				break
			except TimeoutError:
				pass
			except ReadTimeout:
				pass
			except:
				break
		return values

	def getTracksForAlbum(self, album_id):
		items = []
		headers = self.constructHeaders()
		url = f"{self.server_root}{self.api_prefix}/Users/{self.user_id}/Items?ParentId={album_id}&IncludeItemTypes=Audio&SortBy=IndexNumber&SortOrder=Ascending&Fields=Overview,MediaSources"
		has_timeout_or_error = True
		for attempt in range(config.plugins.e2embyclient.conretries.value):
			try:
				response = get(url, headers=headers, timeout=(config.plugins.e2embyclient.con_timeout.value, config.plugins.e2embyclient.read_con_timeout.value))
				response_obj = response.content
				res_json_obj = loads(response_obj)
				items = res_json_obj.get('Items')
				has_timeout_or_error = False
				break
			except TimeoutError:
				pass
			except ReadTimeout:
				pass
			except:
				break
		if has_timeout_or_error:
			ShowEmbyTimeoutNotification()
		return items

	def getRandomItemFromLibrary(self, parent_id, type, limit=2000):
		includeItems = "Movie"
		if type == "movies":
			includeItems = "Movie&IsMovie=true&Recursive=true&Filters=IsNotFolder"
		elif type == "tvshows":
			includeItems = "Series&IsFolder=true&Recursive=true"
		elif type == "music":
			includeItems = "Audio&Recursive=true"
		elif type in ("homevideos", "photos"):
			includeItems = "Photo,Video&Recursive=true"
		if self.isJellyfin and type != "music":
			# pick a random page of 100 instead of fetching the entire library
			items, total_items = self.getItemPages("DateCreated", includeItems, f"&ParentId={parent_id}", limit=1, start_index=0)
			max_rand = (total_items or 0) // 100
			rand_page = random.randint(0, max_rand) if max_rand > 0 else 0
			items, total_items = self.getItemPages("DateCreated", includeItems, f"&ParentId={parent_id}", limit=100, start_index=rand_page * 100)
		else:
			items = self.getItems("", "DateCreated", includeItems, f"&ParentId={parent_id}", limit)
		return items and choice(items) or {}

	def getRecommendedMoviesForLibrary(self, library_id, limit=40):
		items = []
		headers = self.constructHeaders()
		url = f"{self.server_root}{self.api_prefix}/Movies/Recommendations?UserId={self.user_id}&categoryLimit=6&GroupProgramsBySeries=true&ParentId={library_id}&Fields=Overview,Genres,CriticRating,OfficialRating,Width,Height,CommunityRating,MediaStreams,PremiereDate,DateCreated&ItemLimit={limit}"
		has_timeout_or_error = True
		for attempt in range(config.plugins.e2embyclient.conretries.value):
			try:
				response = get(url, headers=headers, timeout=(config.plugins.e2embyclient.con_timeout.value, config.plugins.e2embyclient.read_con_timeout.value))
				response_obj = response.content
				items.extend(loads(response_obj))
				has_timeout_or_error = False
				break
			except TimeoutError:
				pass
			except ReadTimeout:
				pass
			except:
				break
		if has_timeout_or_error:
			ShowEmbyTimeoutNotification()
		return items

	def getItemImage(self, item_id, logo_tag, image_type, width=-1, height=-1, max_width=-1, max_height=-1, format="jpg", image_index=-1, alpha_channel=None, req_width=-1, req_height=-1, orig_item_id="", widget_id="", fit_type="fill", on_timeout=None):
		filename_suffix = ""

		addon = ""
		orig_image_type = image_type
		file_addon = ""

		if width > 0:
			addon += f"&Width={width}"
			filename_suffix += f"_{width}"
			file_addon += f"{width}"
		if height > 0:
			addon += f"&Height={height}"
			filename_suffix += f"_{height}"
			file_addon += f"x{height}"
		if max_width > 0:
			addon += f"&MaxWidth={max_width}"
			filename_suffix += f"_{max_width}"
		if max_height > 0:
			addon += f"&MaxHeight={max_height}"
			filename_suffix += f"_{max_height}"

		if image_type in ["Backdrop", "Chapter"]:
			image_type = f"{image_type}/{image_index if image_index > -1 else 0}"

		logo_url = f"{self.server_root}{self.api_prefix}/Items/{item_id}/Images/{image_type}?tag={logo_tag}&quality=60&format={format}{addon}"
		im_tmp_path = ""
		has_timeout_or_error = True
		for attempt in range(config.plugins.e2embyclient.conretries.value):
			try:
				response = get(logo_url, timeout=(config.plugins.e2embyclient.con_timeout.value, config.plugins.e2embyclient.read_con_timeout.value))
				if response.status_code != 404:
					filename = logo_tag
					if orig_image_type == "Chapter":
						filename = f"{filename}_{image_index}"

					if config.plugins.e2embyclient.thumbcache_loc.value == "/tmp":
						im_tmp_path = f"{config.plugins.e2embyclient.thumbcache_loc.value}{EMBY_THUMB_CACHE_DIR}/{widget_id}/{orig_item_id or item_id}_{file_addon}_{filename}_{orig_item_id}.{format}"
					elif config.plugins.e2embyclient.thumbcache_loc.value == "off":
						im_tmp_path = f"/tmp{EMBY_THUMB_CACHE_DIR}/{widget_id}/{orig_item_id or item_id}_{file_addon}_{filename}_{orig_item_id}.{format}"
					else:
						im_tmp_path = f"{config.plugins.e2embyclient.thumbcache_loc.value}{EMBY_THUMB_CACHE_DIR}/{orig_item_id or item_id}_{file_addon}_{filename}_{filename_suffix}.{format}"
					if req_width > 0 and req_height > 0:
						if fit_type == "fit_width_crop_height":
							resize_fit_width_crop_height(response.content, (req_width, req_height), im_tmp_path)
						elif fit_type == "cover":
							resize_cover_crop(response.content, (req_width, req_height), im_tmp_path)
						else:
							resize_and_center_image(response.content, (req_width, req_height), im_tmp_path)
					else:
						with open(im_tmp_path, "wb") as f:
							f.write(response.content)

					if "Backdrop" in image_type:
						copyfile(im_tmp_path, f"/tmp{EMBY_THUMB_CACHE_DIR}/backdrop_orig.jpg")
						poster_url = f"{self.server_root}{self.api_prefix}/Items/{item_id}/Images/Primary?tag={logo_tag}&quality=60&format=jpg"
						response_poster = get(poster_url, timeout=(config.plugins.e2embyclient.con_timeout.value, config.plugins.e2embyclient.read_con_timeout.value))
						if response_poster.status_code != 404:
							with open(f"/tmp{EMBY_THUMB_CACHE_DIR}/poster.jpg", "wb") as f:
								f.write(response_poster.content)

					if alpha_channel:
						im = Image.open(im_tmp_path).convert("RGBA")
						im_width, im_height = im.size
						required_height = im_width // 1.77
						if im_height > required_height:
							im = im.crop((0, 0, im_width, required_height))
						if alpha_channel.size != im.size:
							alpha_channel = alpha_channel.resize(
								im.size, Image.BOX)
						im.putalpha(alpha_channel)
						im.save(f"/tmp{EMBY_THUMB_CACHE_DIR}/backdrop.png", compress_type=3)
						result = LoadPixmap(f"/tmp{EMBY_THUMB_CACHE_DIR}/backdrop.png")
					else:
						result = im_tmp_path if image_type != "Logo" else LoadPixmap(im_tmp_path)
					if image_type in ["Logo", "Backdrop"] or config.plugins.e2embyclient.thumbcache_loc.value == "off":
						try:
							remove(im_tmp_path)
						except:
							pass
					has_timeout_or_error = False
					return result
				else:
					has_timeout_or_error = False
					return None
			except TimeoutError as te:
				print(f"{self.log_tag}[EmbyRestClient][getItemImage] Timeout error: {te}")
			except ReadTimeout as rte:
				print(f"{self.log_tag}[EmbyRestClient][getItemImage] Read timeout error: {rte}")
			except Exception as ex:
				print(f"{self.log_tag}[EmbyRestClient][getItemImage] Unknown error: {ex}")
				has_timeout_or_error = False
		if has_timeout_or_error:
			ShowEmbyTimeoutNotification()
			if on_timeout:
				on_timeout()
		return None

	def getPersonImage(self, person_name, logo_tag, width=-1, height=-1, max_width=-1, max_height=-1, format="jpg", image_index=-1, req_width=-1, req_height=-1, widget_id=""):
		image_type = "Primary"
		addon = ""
		if width > 0:
			addon += f"&Width={width}"
		if height > 0:
			addon += f"&Height={height}"
		if max_width > 0:
			addon += f"&MaxWidth={max_width}"
		if max_height > 0:
			addon += f"&MaxHeight={max_height}"
		if image_index > -1:
			image_type = f"{image_type}/{image_index}"
		else:
			image_type = f"{image_type}/0"

		encoded = quote(person_name)
		logo_url = f"{self.server_root}{self.api_prefix}/Persons/{encoded}/Images/{image_type}?tag={logo_tag}&quality=60&format={format}{addon}"
		has_timeout_or_error = True
		for attempt in range(config.plugins.e2embyclient.conretries.value):
			try:
				response = get(logo_url, timeout=(config.plugins.e2embyclient.con_timeout.value, config.plugins.e2embyclient.read_con_timeout.value))
				if response.status_code != 404:
					if config.plugins.e2embyclient.thumbcache_loc.value == "off":
						im_tmp_path = f"{config.plugins.e2embyclient.thumbcache_loc.value}{EMBY_THUMB_CACHE_DIR}/{widget_id}/{logo_tag}.{format}"
					else:
						im_tmp_path = f"{config.plugins.e2embyclient.thumbcache_loc.value}{EMBY_THUMB_CACHE_DIR}/{logo_tag}.{format}"
					if req_width > 0 and req_height > 0:
						crop_image_from_bytes(response.content, req_width, req_height, im_tmp_path)
					else:
						with open(im_tmp_path, "wb") as f:
							f.write(response.content)
					pix = im_tmp_path
					if config.plugins.e2embyclient.thumbcache_loc.value == "off":
						try:
							remove(im_tmp_path)
						except:
							pass
					has_timeout_or_error = False
					return pix
				has_timeout_or_error = False
				break
			except TimeoutError as te:
				print(f"{self.log_tag}[EmbyRestClient][getPersonImage] Timeout error: {te}")
			except ReadTimeout as rte:
				print(f"{self.log_tag}[EmbyRestClient][getPersonImage] Read timeout error: {rte}")
			except Exception as ex:
				print(f"{self.log_tag}[EmbyRestClient][getPersonImage] Unknown error: {ex}")
				has_timeout_or_error = False
		if has_timeout_or_error:
			ShowEmbyTimeoutNotification()
		return None

	def getGenericUserAvatar(self, size=60, border_width=0, border_color=EMBY_ACCENT_GREEN_RGB):
		cache_dir = "/tmp" if config.plugins.e2embyclient.thumbcache_loc.value == "off" else config.plugins.e2embyclient.thumbcache_loc.value
		makedirs(f"{cache_dir}{EMBY_THUMB_CACHE_DIR}", exist_ok=True)
		im_tmp_path = f"{cache_dir}{EMBY_THUMB_CACHE_DIR}/avatar_generic_{size}_{border_width}.png"
		generate_generic_avatar(size, im_tmp_path, border_width=border_width, border_color=border_color)
		pix = LoadPixmap(im_tmp_path)
		if config.plugins.e2embyclient.thumbcache_loc.value == "off":
			try:
				remove(im_tmp_path)
			except Exception:
				pass
		return pix

	def getUserAvatar(self, size=60, border_width=0, border_color=EMBY_ACCENT_GREEN_RGB):
		if not self.access_token or not self.user_id:
			return None
		image_tag = self.userData.get("PrimaryImageTag")
		if not image_tag:
			return self.getGenericUserAvatar(size=size, border_width=border_width, border_color=border_color)

		avatar_url = f"{self.server_root}{self.api_prefix}/Users/{self.user_id}/Images/Primary?tag={image_tag}&quality=90&format=png"
		try:
			response = get(avatar_url, timeout=(config.plugins.e2embyclient.con_timeout.value, config.plugins.e2embyclient.read_con_timeout.value))
			if response.status_code == 404:
				return self.getGenericUserAvatar(size=size, border_width=border_width, border_color=border_color)
			cache_dir = "/tmp" if config.plugins.e2embyclient.thumbcache_loc.value == "off" else config.plugins.e2embyclient.thumbcache_loc.value
			makedirs(f"{cache_dir}{EMBY_THUMB_CACHE_DIR}", exist_ok=True)
			im_tmp_path = f"{cache_dir}{EMBY_THUMB_CACHE_DIR}/avatar_{self.user_id}_{image_tag}_{size}_{border_width}.png"
			crop_to_circle(response.content, size, im_tmp_path, border_width=border_width, border_color=border_color)
			pix = LoadPixmap(im_tmp_path)
			if config.plugins.e2embyclient.thumbcache_loc.value == "off":
				try:
					remove(im_tmp_path)
				except Exception:
					pass
			return pix
		except TimeoutError as te:
			print(f"{self.log_tag}[EmbyRestClient][getUserAvatar] Timeout error: {te}")
		except ReadTimeout as rte:
			print(f"{self.log_tag}[EmbyRestClient][getUserAvatar] Read timeout error: {rte}")
		except Exception as ex:
			print(f"{self.log_tag}[EmbyRestClient][getUserAvatar] Unknown error: {ex}")
		return self.getGenericUserAvatar(size=size, border_width=border_width, border_color=border_color)

	def getIsPremiere(self):
		if self.isJellyfin or not self.access_token:
			return False
		url = f"{self.server_root}{self.api_prefix}/Plugins/SecurityInfo"
		headers = self.constructHeaders()
		try:
			response = get(url, headers=headers, timeout=(config.plugins.e2embyclient.con_timeout.value, config.plugins.e2embyclient.read_con_timeout.value))
			if response.status_code == 200:
				info = loads(response.content)
				return bool(info.get("IsMBSupporter"))
		except TimeoutError as te:
			print(f"{self.log_tag}[EmbyRestClient][getIsPremiere] Timeout error: {te}")
		except ReadTimeout as rte:
			print(f"{self.log_tag}[EmbyRestClient][getIsPremiere] Read timeout error: {rte}")
		except Exception as ex:
			print(f"{self.log_tag}[EmbyRestClient][getIsPremiere] Unknown error: {ex}")
		return False

	def sendWatched(self, item):
		item_id = item.get("Id")
		headers = self.constructHeaders()
		url = f"{self.server_root}{self.api_prefix}/Users/{self.user_id}/PlayedItems/{item_id}"
		has_timeout_or_error = True
		for attempt in range(config.plugins.e2embyclient.conretries.value):
			try:
				post(url, headers=headers, timeout=(config.plugins.e2embyclient.con_timeout.value, config.plugins.e2embyclient.read_con_timeout.value))
				has_timeout_or_error = False
				return True, True
			except TimeoutError:
				pass
			except ReadTimeout:
				pass
			except:
				break
		if has_timeout_or_error:
			ShowEmbyTimeoutNotification()
		return False, False

	def sendUnWatched(self, item):
		item_id = item.get("Id")
		headers = self.constructHeaders()
		url = f"{self.server_root}{self.api_prefix}/Users/{self.user_id}/PlayedItems/{item_id}{'' if self.isJellyfin else '/Delete'}"
		send = delete if self.isJellyfin else post
		has_timeout_or_error = True
		for attempt in range(config.plugins.e2embyclient.conretries.value):
			try:
				send(url, headers=headers, timeout=(config.plugins.e2embyclient.con_timeout.value, config.plugins.e2embyclient.read_con_timeout.value))
				has_timeout_or_error = False
				return True, False
			except TimeoutError:
				pass
			except ReadTimeout:
				pass
			except:
				break
		if has_timeout_or_error:
			ShowEmbyTimeoutNotification()
		return False, False

	def sendFavorite(self, item):
		item_id = item.get("Id")
		headers = self.constructHeaders()
		url = f"{self.server_root}{self.api_prefix}/Users/{self.user_id}/FavoriteItems/{item_id}"
		has_timeout_or_error = True
		for attempt in range(config.plugins.e2embyclient.conretries.value):
			try:
				post(url, headers=headers, timeout=(config.plugins.e2embyclient.con_timeout.value, config.plugins.e2embyclient.read_con_timeout.value))
				has_timeout_or_error = False
				return True, True
			except TimeoutError:
				pass
			except ReadTimeout:
				pass
			except:
				break
		if has_timeout_or_error:
			ShowEmbyTimeoutNotification()
		return False, False

	def sendNotFavorite(self, item):
		item_id = item.get("Id")
		headers = self.constructHeaders()
		url = f"{self.server_root}{self.api_prefix}/Users/{self.user_id}/FavoriteItems/{item_id}"
		has_timeout_or_error = True
		for attempt in range(config.plugins.e2embyclient.conretries.value):
			try:
				delete(url, headers=headers, timeout=config.plugins.e2embyclient.con_timeout.value)
				has_timeout_or_error = False
				return True, False
			except ReadTimeout:
				pass
			except:
				break
		if has_timeout_or_error:
			ShowEmbyTimeoutNotification()
		return False, False

	def updateTimeProgress(self, playSessionId, item_id, media_source_id, aIndex, sIndex, pos):
		self.updateProgress(playSessionId, item_id, media_source_id, "TimeUpdate", aIndex, sIndex, pos)

	def updateProgress(self, playSessionId, item_id, media_source_id, event, aIndex, sIndex, pos):
		headers = self.constructHeaders()
		url = f"{self.server_root}{self.api_prefix}/Sessions/Playing/Progress?reqformat=json"
		post_data = {}
		post_data["ItemId"] = item_id
		post_data["MediaSourceId"] = media_source_id
		post_data["PlaySessionId"] = playSessionId
		post_data["EventName"] = event
		post_data["AudioStreamIndex"] = aIndex
		post_data["IsPaused"] = event == "Pause"
		if event == "Stop":
			post_data["IsPaused"] = True
			post_data["PlaybackRate"] = 0
		if sIndex > -1:
			post_data["SubtitleStreamIndex"] = sIndex
		post_data["PositionTicks"] = pos
		has_timeout_or_error = True
		for attempt in range(config.plugins.e2embyclient.conretries.value):
			try:
				post(url, headers=headers, json=post_data, timeout=(config.plugins.e2embyclient.con_timeout.value, config.plugins.e2embyclient.read_con_timeout.value))
				has_timeout_or_error = False
			except TimeoutError:
				pass
			except ReadTimeout:
				pass
			except:
				break
		if has_timeout_or_error:
			ShowEmbyTimeoutNotification()

	def setPlaySessionParameters(self, playSessionId, item_id, media_source_id, defAudioIndex, defSubtitleIndex, playPos=-1, stopped=False):
		headers = self.constructHeaders()
		stoppedAddon = ""
		if stopped:
			stoppedAddon = "/Stopped"
		url = f"{self.server_root}{self.api_prefix}/Sessions/Playing{stoppedAddon}?reqformat=json"
		post_data = {}
		post_data["ItemId"] = item_id
		post_data["MediaSourceId"] = media_source_id
		post_data["PlaySessionId"] = playSessionId
		post_data["AudioStreamIndex"] = defAudioIndex + 1 if self.isJellyfin else defAudioIndex
		if stopped:
			post_data["IsPaused"] = True
			post_data["PlaybackRate"] = 1
		if playPos > -1:
			post_data["PositionTicks"] = playPos
		if defSubtitleIndex > -1:
			post_data["SubtitleStreamIndex"] = defSubtitleIndex
		has_timeout_or_error = True
		for attempt in range(config.plugins.e2embyclient.conretries.value):
			try:
				post(url, headers=headers, json=post_data, timeout=(config.plugins.e2embyclient.con_timeout.value, config.plugins.e2embyclient.read_con_timeout.value))
				has_timeout_or_error = False
			except TimeoutError:
				pass
			except ReadTimeout:
				pass
			except:
				break
		if has_timeout_or_error:
			ShowEmbyTimeoutNotification()

	def getPlaySession(self, item_id, media_source_id, defAudioIndex, defSubtitleIndex):
		headers = self.constructHeaders()
		url = f"{self.server_root}{self.api_prefix}/Items/{item_id}/PlaybackInfo?UserId={self.user_id}&IsPlayback=true&AutoOpenLiveStream=true&AudioStreamIndex={defAudioIndex}&SubtitleStreamIndex={defSubtitleIndex}&MediaSourceId={media_source_id}"
		has_timeout_or_error = True
		for attempt in range(config.plugins.e2embyclient.conretries.value):
			try:
				response = post(url, headers=headers, timeout=(config.plugins.e2embyclient.con_timeout.value, config.plugins.e2embyclient.read_con_timeout.value))
				json = loads(response.content)
				playSessionId = json.get("PlaySessionId")
				has_timeout_or_error = False
				return playSessionId
			except TimeoutError:
				pass
			except ReadTimeout:
				pass
			except:
				break
		if has_timeout_or_error:
			ShowEmbyTimeoutNotification()
		return ""


EmbyApiClient = EmbyRestClient(BoxInfo.getItem("displaymodel"), BoxInfo.getItem("model"))
