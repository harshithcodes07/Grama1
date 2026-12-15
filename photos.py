"""Photo helpers: read the GPS location from a photo and shrink it for storage."""
import io

from PIL import Image, ImageOps

GPS_IFD, EXIF_IFD = 0x8825, 0x8769


def _degrees(value, ref):
    d, m, s = (float(x) for x in value)
    if isinstance(ref, bytes):
        ref = ref.decode(errors="ignore")
    deg = d + m / 60 + s / 3600
    return -deg if ref in ("S", "W") else deg


def prepare(data):
    """Return (jpeg_bytes, lat, lon, taken_at). lat/lon are None if the photo has no GPS."""
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except Exception:
        raise ValueError("ಇದು ಸರಿಯಾದ ಚಿತ್ರ ಅಲ್ಲ.")
    lat = lon = taken = None
    try:
        exif = img.getexif()
        gps = exif.get_ifd(GPS_IFD)
        if gps and 2 in gps and 4 in gps:
            lat, lon = _degrees(gps[2], gps.get(1)), _degrees(gps[4], gps.get(3))
            if not (-90 <= lat <= 90 and -180 <= lon <= 180) or (lat == 0 and lon == 0):
                lat = lon = None
        taken = exif.get_ifd(EXIF_IFD).get(36867)  # DateTimeOriginal
    except Exception:
        lat = lon = None
    img = ImageOps.exif_transpose(img).convert("RGB")
    img.thumbnail((1280, 1280))
    out = io.BytesIO()
    img.save(out, "JPEG", quality=80)  # re-saving drops the EXIF; we keep lat/lon in the DB
    return out.getvalue(), lat, lon, taken
