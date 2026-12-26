from io import BytesIO
import math
import re
import struct

from fastapi import HTTPException, UploadFile
from PIL import Image, ImageOps, UnidentifiedImageError


MAX_TRIANGLES = 120_000
MAX_STL_BYTES = 8 * 1024 * 1024
MAX_IMAGE_BYTES = 5 * 1024 * 1024
MAX_IMAGE_PIXELS = 20_000_000

NUMBER = rb"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[Ee][+-]?\d+)?"
VECTOR = rb"\s+".join([NUMBER] * 3)
# The ASCII facet layout matches the storefront STL importer.
FACET = re.compile(
    rb"facet\s+normal\s+" + VECTOR + rb"\s+outer\s+loop\s+"
    + (rb"vertex\s+(" + VECTOR + rb")\s+") * 3 + rb"endloop\s+endfacet\s*"
)
BINARY_FACET = struct.Struct("<12fH")


def _read(upload: UploadFile, limit: int, title: str) -> bytes:
    data = upload.file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, f"{title} exceeds the upload limit.")
    return data


def _ascii_faces(data):
    solid = re.compile(rb"\s*solid[^\r\n]*[\r\n]+\s*")
    end = re.compile(rb"endsolid[^\r\n]*\s*")
    position = 0
    while position < len(data):
        header = solid.match(data, position)
        if not header:
            raise ValueError("Invalid STL header")
        position = header.end()
        while face := FACET.match(data, position):
            position = face.end()
            yield tuple(float(value) for vertex in face.groups() for value in vertex.split())
        footer = end.match(data, position)
        if not footer:
            raise ValueError("Invalid STL footer")
        position = footer.end()


def _has_area(vertices):
    ax, ay, az, bx, by, bz, cx, cy, cz = vertices
    x, y, z = bx - ax, by - ay, bz - az
    u, v, w = cx - ax, cy - ay, cz - az
    return any((y * w - z * v, z * u - x * w, x * v - y * u))


def read_stl(upload: UploadFile) -> tuple[str, bytes]:
    filename = (upload.filename or "").replace("\\", "/").rsplit("/", 1)[-1]
    if not filename.lower().endswith(".stl"):
        raise HTTPException(422, "Choose an STL file.")
    data = _read(upload, MAX_STL_BYTES, "STL")
    count = struct.unpack_from("<I", data, 80)[0] if len(data) >= 84 else 0
    faces = (
        (face[3:12] for face in BINARY_FACET.iter_unpack(memoryview(data)[84:]))
        if count and len(data) == 84 + 50 * count
        else _ascii_faces(data)
    )
    try:
        has_area = False
        for index, vertices in enumerate(faces, 1):
            if index > MAX_TRIANGLES:
                raise ValueError("Too many triangles")
            if any(not math.isfinite(value) or abs(value) > 1e7 for value in vertices):
                raise ValueError("Invalid coordinate")
            has_area = has_area or _has_area(vertices)
        if not has_area:
            raise ValueError("Empty STL")
    except ValueError:
        raise HTTPException(422, "Choose a valid STL with usable geometry and at most 120,000 triangles.") from None
    safe_name = re.sub(r"[^a-zA-Z0-9._ -]", "_", filename[:-4]).strip(" .")[:116]
    return f"{safe_name or 'design'}.stl", data


def read_photo(upload: UploadFile) -> bytes:
    data = _read(upload, MAX_IMAGE_BYTES, "Image")
    try:
        with Image.open(BytesIO(data), formats=["JPEG", "PNG", "WEBP"]) as image:
            if image.width * image.height > MAX_IMAGE_PIXELS or getattr(image, "is_animated", False):
                raise ValueError("Unsupported image size or animation")
            photo = ImageOps.exif_transpose(image).convert("RGBA")
            photo.thumbnail((1800, 1800))
            output = BytesIO()
            photo.save(output, format="WEBP", quality=86)
            return output.getvalue()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, ValueError):
        raise HTTPException(422, "Choose a still JPEG, PNG or WebP under 20 megapixels.") from None
