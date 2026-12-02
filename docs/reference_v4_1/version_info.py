"""Card G1. One place for the app version and for stamping tour_info.json at WRITE time only."""
APP_VERSION = "4.1.0"
TOUR_INFO_SCHEMA_VERSION = 1      # additive optional fields do NOT bump this
PINNED_STREETLEVEL = "0.13.0"


def streetlevel_version():
    """Installed version, or the pinned one when metadata is not bundled (PyInstaller)."""
    try:
        from importlib.metadata import version
        return version("streetlevel")
    except Exception:
        return PINNED_STREETLEVEL


def stamp_info(info, modifying=True, creating=False):
    """Stamp a tour_info dict in place and return it. Call ONLY where the app is already
    writing tour_info.json for another reason. Never call it from a read/view path.
      creating=True  -> this call creates a NEW tour: record created_with_version (only if absent).
      modifying=True -> record last_modified_with_version.
    A tour made by an older version is NEVER given a created_with_version (we do not know it);
    a legacy tour with no tour_info.json gets only schema_version + last_modified_with_version."""
    if not isinstance(info.get("schema_version"), int) or isinstance(info.get("schema_version"), bool):
        info["schema_version"] = TOUR_INFO_SCHEMA_VERSION
    if creating and not info.get("created_with_version"):
        info["created_with_version"] = APP_VERSION       # never overwritten afterwards
    if modifying:
        info["last_modified_with_version"] = APP_VERSION
    return info
