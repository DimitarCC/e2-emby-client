from os.path import dirname
from sys import modules
from Components.SystemInfo import BoxInfo

try:
	from Components.Addons.Pager import Pager
	PAGERSUPPORT = True
except ImportError:
	PAGERSUPPORT = False

# User Agents
USER_AGENTS = {
	"android": "Mozilla/5.0 (Linux; Android 15) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/132.0.6834.79 Mobile Safari/537.36",
	"ios": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_7_2 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) CriOS/132.0.6834.78 Mobile/15E148 Safari/604.1",
	"windows": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/132.0.0.0 Safari/537.36 Edg/131.0.2903.86",
	"vlc": "VLC/3.0.18 LibVLC/3.0.11"
}

REQUEST_USER_AGENT = USER_AGENTS["windows"]

plugin_dir = dirname(modules[__name__].__file__)

EMBY_DATA_DIR = "/emby"
EMBY_THUMB_CACHE_DIR = EMBY_DATA_DIR + "/thumbCache"

DISTRO = BoxInfo.getItem("distro")

SUBTITLE_TUPLE_SIZE = 6 if DISTRO == "openatv" else 5

# accent green used throughout the plugin's skin (progress bars, selection, spinner, buttons)
EMBY_ACCENT_GREEN = "#32772b"
EMBY_ACCENT_GREEN_RGB = (0x32, 0x77, 0x2b)

# supported server flavours; a connection is either one of these or "auto" (detected on login)
SERVER_AUTO = "auto"
SERVER_EMBY = "emby"
SERVER_JELLYFIN = "jellyfin"
