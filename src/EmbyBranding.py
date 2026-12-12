from .EmbyRestClient import EmbyApiClient


def applyServerBranding(screen):
	"""Show the logo of the server flavour that is currently loaded (Emby or Jellyfin).

	The screen's skin must define the two Pixmap widgets "logo_emby" and "logo_jellyfin".
	"""
	jellyfin = EmbyApiClient.isJellyfin
	if jellyfin:
		screen["logo_emby"].hide()
		screen["logo_jellyfin"].show()
	else:
		screen["logo_jellyfin"].hide()
		screen["logo_emby"].show()


