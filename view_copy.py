import io, os, pyexiv2
from PIL import Image

Image.MAX_IMAGE_PIXELS = 16384 * 8192

def make_view_copy(master_path, view_path, width=8192, quality=90):
    """Write a smaller viewing copy, keeping EXIF and GPano XMP. Returns False if not needed."""
    with open(master_path, "rb") as f:
        master_bytes = f.read()
    with Image.open(io.BytesIO(master_bytes)) as im:
        if im.width <= width:
            return False
        height = round(im.height * width / im.width)
        im.draft("RGB", (width, height))
        small = im.convert("RGB").resize((width, height), Image.LANCZOS)
    buf = io.BytesIO()
    small.save(buf, "JPEG", quality=quality)
    with pyexiv2.ImageData(master_bytes) as src:
        exif, xmp = src.read_exif(), src.read_xmp()
    for key, value in (("CroppedAreaImageWidthPixels", width), ("FullPanoWidthPixels", width),
                       ("CroppedAreaImageHeightPixels", height), ("FullPanoHeightPixels", height)):
        if f"Xmp.GPano.{key}" in xmp:
            xmp[f"Xmp.GPano.{key}"] = str(value)
    with pyexiv2.ImageData(buf.getvalue()) as dst:
        dst.modify_exif(exif)
        dst.modify_xmp(xmp)
        data = dst.get_bytes()
    os.makedirs(os.path.dirname(view_path), exist_ok=True)
    part = view_path[:-4] + ".part.jpg"
    with open(part, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(part, view_path)
    return True
