from io import BytesIO
import struct

from PIL import Image

from app.models.device_lifecycle import DeviceModel
from app.services.device_inventory import seed_models
from test_route_authorization import reader


ROOT = "/api/v1/admin/device-models"
STL = bytes(80) + struct.pack(
    "<I12fH", 1, 0, 0, 1, 0, 0, 0, 25, 0, 0, 0, 25, 0, 0
)
ASCII_STL = b"""solid panel
facet normal 0 0 1
  outer loop
    vertex 0 0 0
    vertex 30 0 0
    vertex 0 20 0
  endloop
endfacet
endsolid panel
"""


def test_attach_and_replace_print_design(client, db, admin):
    seed_models(db)
    model = db.get(DeviceModel, "lily_led_strip")
    firmware = model.firmware_program_key
    path = f"{ROOT}/{model.key}/print-design"
    photo = BytesIO()
    Image.new("RGB", (4, 3), "navy").save(photo, format="PNG")
    stl = ("panel.stl", STL)
    image = ("product.png", photo.getvalue())

    assert client.get(path + "/stl", headers=admin).status_code == 404
    assert client.put(path, headers=admin, files={"stl": stl}).status_code == 422
    assert client.get(path + "/image", headers=admin).status_code == 404
    saved = client.put(path, headers=admin, files={"stl": stl, "image": image})
    assert saved.json() == {"print_design_filename": "panel.stl"}

    read_only = reader(db)
    response = client.get(path + "/stl", headers=read_only)
    assert response.content == STL
    assert response.headers["content-disposition"] == 'attachment; filename="panel.stl"'
    assert client.get(path + "/stl").status_code == 401
    normalized = client.get(path + "/image", headers=read_only)
    assert normalized.headers["content-type"] == "image/webp"
    with Image.open(BytesIO(normalized.content)) as loaded:
        assert loaded.size == (4, 3)

    replacement = ("replacement.stl", ASCII_STL)
    assert client.put(path, headers=read_only, files={"stl": replacement}).status_code == 403
    invalid = client.put(
        path, headers=admin, files={"stl": replacement, "image": ("bad.png", b"invalid")}
    )
    assert invalid.status_code == 422
    assert client.get(path + "/stl", headers=admin).content == STL
    assert client.put(path, headers=admin, files={"stl": replacement}).status_code == 200
    assert client.get(path + "/stl", headers=admin).content == ASCII_STL
    assert client.get(path + "/image", headers=admin).content == normalized.content

    products = client.get(ROOT, headers=admin).json()
    updated = next(item for item in products if item["key"] == model.key)
    assert updated["print_design_filename"] == "replacement.stl"
    assert updated["firmware_program_key"] == firmware
    assert "print_design_stl" not in updated
