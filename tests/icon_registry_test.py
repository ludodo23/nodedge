import pytest
from PySide6.QtCore import QSize

from nodedge.icon_registry import IconRegistry


@pytest.mark.parametrize("identifier", sorted(IconRegistry._catalogue))
def test_registered_icon_renders(qapp, identifier):
    icon = IconRegistry.icon(identifier)
    assert not icon.isNull()
    image = icon.pixmap(QSize(24, 24)).toImage()
    assert any(image.pixelColor(x, y).alpha() for x in range(24) for y in range(24))


def test_unknown_icon():
    with pytest.raises(KeyError):
        IconRegistry.icon("unknown")
