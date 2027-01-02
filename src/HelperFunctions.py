from datetime import datetime, timedelta
from io import BytesIO
from os import makedirs
from shutil import rmtree
from typing import Iterable, Callable, TypeVar
from PIL import Image, ImageDraw

from Components.config import config
from Components.SystemInfo import BoxInfo

from .Variables import EMBY_THUMB_CACHE_DIR, EMBY_ACCENT_GREEN_RGB
from . import _


def isFFPlayer(play_system):
	# OpenViX's built in FFPlayer always plays "5002" and also takes over
	# "4097" when "Play 4097 services with FFPlayer" is enabled. That setting
	# can change at runtime, so don't cache the result across playbacks.
	if play_system == "4097":
		return bool(BoxInfo.getItem("FFPlayerFor4097"))
	return play_system == "5002" and bool(BoxInfo.getItem("Ext3Service"))


def convert_ticks_to_time(ticks, is_chapters=False):
	seconds_total = ticks / 10_000_000
	minutes = int(seconds_total // 60)
	hours = int(minutes // 60)
	minutes = int(minutes % 60)
	seconds = int(seconds_total % 60)
	if is_chapters:
		if hours == 0:
			return f"{minutes}:{seconds:02d}"
		return f"{hours}:{minutes:02d}:{seconds:02d}"
	if hours == 0:
		return f"{minutes}min"
	return f"{hours}h {minutes}min"


def embyDateToString(dateString, type):
	cleaned_date = dateString.rstrip('Z')[:26]
	dt = datetime.fromisoformat(cleaned_date)

	if type == "Episode":
		return dt.strftime("%d.%m.%Y")
	return dt.strftime("%Y")


def embyEndsAtToString(totalTicks, positionTicks):
	if not totalTicks:
		return ""
	remainingSecs = (totalTicks - positionTicks) / 10_000_000
	end_time = datetime.now() + timedelta(seconds=remainingSecs)
	return _("Ends at") + " " + end_time.strftime("%H:%M")


def crop_image_from_bytes(image_bytes, target_width, target_height, dest_file):
	with Image.open(BytesIO(image_bytes)) as img:
		# Center crop to exact dimensions
		left = (img.width - target_width) / 2
		top = (img.height - target_height) / 2
		right = (img.width + target_width) / 2
		bottom = (img.height + target_height) / 2

		cropped_img = img.crop((left, top, right, bottom))

		cropped_img.save(dest_file, format='JPEG')


def resize_cover_crop(image_bytes, target_size, dest_file):
	"""Scale the image so it covers target_size completely, then center-crop the overflow."""
	img = Image.open(BytesIO(image_bytes)).convert("RGB")
	target_width, target_height = target_size
	ratio = max(target_width / img.width, target_height / img.height)
	img = img.resize((max(target_width, round(img.width * ratio)), max(target_height, round(img.height * ratio))), Image.LANCZOS)
	left = (img.width - target_width) // 2
	top = (img.height - target_height) // 2
	img.crop((left, top, left + target_width, top + target_height)).save(dest_file, format='JPEG')


def resize_and_center_image(image_bytes, target_size, dest_file, background_color=(0, 0, 0)):
	# Open image
	img = Image.open(BytesIO(image_bytes)).convert("RGBA")
	original_width, original_height = img.size
	target_width, target_height = target_size

	# Calculate scaling factor
	ratio = min(target_width / original_width, target_height / original_height)
	new_size = (int(original_width * ratio), int(original_height * ratio))

	# Resize using anti-aliasing
	resized_img = img.resize(new_size, Image.LANCZOS)

	# Create background
	background = Image.new("RGBA", target_size, background_color + (255,))

	# Compute position to center the resized image
	x = (target_width - new_size[0]) // 2
	y = (target_height - new_size[1]) // 2

	# Paste resized image onto background
	background.paste(resized_img, (x, y), resized_img)

	# Convert to RGB if you don't need alpha
	background.convert("RGB").save(dest_file, format='JPEG')


def resize_fit_width_crop_height(image_bytes, target_size, dest_file, background_color=(0, 0, 0)):
    # Open image
    img = Image.open(BytesIO(image_bytes)).convert("RGBA")
    original_width, original_height = img.size
    target_width, target_height = target_size

    # Scale by width
    ratio = target_width / original_width
    new_height = int(original_height * ratio)
    resized_img = img.resize((target_width, new_height), Image.LANCZOS)

    # Crop vertically to target height
    if new_height > target_height:
        top = (new_height - target_height) // 2
        bottom = top + target_height
        cropped_img = resized_img.crop((0, top, target_width, bottom))
    else:
        # If height is smaller, pad with background
        cropped_img = Image.new("RGBA", target_size, background_color + (255,))
        y = (target_height - new_height) // 2
        cropped_img.paste(resized_img, (0, y), resized_img)

    # Save as JPEG
    cropped_img.convert("RGB").save(dest_file, format='JPEG')


def crop_to_circle(image_bytes, size, dest_file, border_width=0, border_color=EMBY_ACCENT_GREEN_RGB):
	with Image.open(BytesIO(image_bytes)) as img:
		img = img.convert("RGBA")
		short_side = min(img.width, img.height)
		left = (img.width - short_side) // 2
		top = (img.height - short_side) // 2
		img = img.crop((left, top, left + short_side, top + short_side))

		# supersample so the circle (and border) edges are antialiased
		supersample = 4
		big_size = size * supersample
		big_border = border_width * supersample
		photo_size = big_size - 2 * big_border

		img = img.resize((photo_size, photo_size), Image.LANCZOS)
		photo_mask = Image.new("L", (photo_size, photo_size), 0)
		ImageDraw.Draw(photo_mask).ellipse((0, 0, photo_size, photo_size), fill=255)
		img.putalpha(photo_mask)

		canvas = Image.new("RGBA", (big_size, big_size), (0, 0, 0, 0))
		if big_border > 0:
			ring_mask = Image.new("L", (big_size, big_size), 0)
			ImageDraw.Draw(ring_mask).ellipse((0, 0, big_size, big_size), fill=255)
			ring = Image.new("RGBA", (big_size, big_size), border_color + (255,))
			canvas.paste(ring, (0, 0), ring_mask)
		canvas.paste(img, (big_border, big_border), img)

		canvas = canvas.resize((size, size), Image.LANCZOS)
		canvas.save(dest_file, format="PNG")


def generate_generic_avatar(size, dest_file, border_width=0, border_color=EMBY_ACCENT_GREEN_RGB, bg_color=(90, 90, 90), fg_color=(200, 200, 200)):
	supersample = 4
	big_size = size * supersample
	big_border = border_width * supersample
	photo_size = big_size - 2 * big_border

	canvas = Image.new("RGBA", (big_size, big_size), (0, 0, 0, 0))
	if big_border > 0:
		ring_mask = Image.new("L", (big_size, big_size), 0)
		ImageDraw.Draw(ring_mask).ellipse((0, 0, big_size, big_size), fill=255)
		ring = Image.new("RGBA", (big_size, big_size), border_color + (255,))
		canvas.paste(ring, (0, 0), ring_mask)

	photo = Image.new("RGBA", (photo_size, photo_size), bg_color + (255,))
	draw = ImageDraw.Draw(photo)
	head_r = photo_size * 0.19
	head_cx, head_cy = photo_size / 2, photo_size * 0.38
	draw.ellipse((head_cx - head_r, head_cy - head_r, head_cx + head_r, head_cy + head_r), fill=fg_color + (255,))
	body_w, body_h = photo_size * 0.62, photo_size * 0.5
	body_left, body_top = (photo_size - body_w) / 2, photo_size * 0.62
	draw.ellipse((body_left, body_top, body_left + body_w, body_top + body_h), fill=fg_color + (255,))

	photo_mask = Image.new("L", (photo_size, photo_size), 0)
	ImageDraw.Draw(photo_mask).ellipse((0, 0, photo_size, photo_size), fill=255)
	photo.putalpha(photo_mask)

	canvas.paste(photo, (big_border, big_border), photo)
	canvas = canvas.resize((size, size), Image.LANCZOS)
	canvas.save(dest_file, format="PNG")


def insert_at_position(d, key, value, index):
	# Ensure index is within bounds
	index = max(0, min(index, len(d)))
	# Build a new dict in desired order
	items = list(d.items())
	items.insert(index, (key, value))
	return dict(items)


T = TypeVar('T')


def find_index(items: Iterable[T], predicate: Callable[[T], bool], default: int = -1) -> int:
	return next((i for i, x in enumerate(items) if predicate(x)), default)


def create_thumb_cache_dir(widget_id):
	if config.plugins.e2embyclient.thumbcache_loc.value == "off":
		makedirs(f"/tmp{EMBY_THUMB_CACHE_DIR}/{widget_id}", exist_ok=True)
	elif config.plugins.e2embyclient.thumbcache_loc.value == "/tmp":
		makedirs(f"{config.plugins.e2embyclient.thumbcache_loc.value}{EMBY_THUMB_CACHE_DIR}/{widget_id}", exist_ok=True)
	else:
		makedirs(f"{config.plugins.e2embyclient.thumbcache_loc.value}{EMBY_THUMB_CACHE_DIR}", exist_ok=True)


def delete_thumb_cache_dir(widget_id):
	if config.plugins.e2embyclient.thumbcache_loc.value == "off" or config.plugins.e2embyclient.thumbcache_loc.value == "/tmp":
		rmtree(f"{config.plugins.e2embyclient.thumbcache_loc.value}{EMBY_THUMB_CACHE_DIR}/{widget_id}", ignore_errors=True)
