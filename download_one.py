import os
import time

from PIL import Image
from streetlevel import streetview

Image.MAX_IMAGE_PIXELS = 16384 * 8192


def is_good_image(path, size):
    """True only if the file fully decodes and has the expected (width, height)."""
    try:
        with Image.open(path) as image:
            if image.size != tuple(size):
                return False
            image.load()
        return True
    except Exception:
        return False


def download_one(pano, final_path, zoom, quality=95, attempts=3, wait=2.0):
    """Download and validate one panorama, replacing the final path atomically."""
    z = max(0, min(zoom, len(pano.image_sizes) - 1))
    size = (pano.image_sizes[z].x, pano.image_sizes[z].y)
    if os.path.exists(final_path) and is_good_image(final_path, size):
        return "skipped"

    part = final_path[:-4] + ".part.jpg"
    last_error = None
    for attempt in range(attempts):
        try:
            streetview.download_panorama(
                pano, part, zoom=z, pil_args={"quality": quality}
            )
            if not is_good_image(part, size):
                raise IOError("downloaded image is incomplete or has the wrong size")
            os.replace(part, final_path)
            return "done"
        except Exception as error:
            last_error = error
            if attempt + 1 < attempts:
                time.sleep(wait * (attempt + 1))

    if os.path.exists(part):
        os.remove(part)
    raise last_error
