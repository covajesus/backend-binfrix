import pytest
from pydantic import ValidationError

from app.schemas.store_page_layout import PageBlock, StorePageLayoutUpdate


def test_block_rejects_script_url():
    block = PageBlock(
        id="hero-1",
        type="hero",
        props={"button_url": "javascript:alert(1)", "image_url": "https://example.com/a.jpg"},
    )
    assert block.props["button_url"] == ""
    assert block.props["image_url"] == "https://example.com/a.jpg"


def test_unknown_block_type_is_rejected():
    with pytest.raises(ValidationError):
        PageBlock(id="x", type="unknown", props={})


def test_layout_limits_block_count():
    blocks = [PageBlock(id=f"text-{index}", type="text", props={}) for index in range(41)]
    with pytest.raises(ValidationError):
        StorePageLayoutUpdate(enabled=True, blocks=blocks)


def test_relative_link_is_kept():
    block = PageBlock(id="button-1", type="button", props={"button_url": "/category/shoes", "limit": 100})
    assert block.props["button_url"] == "/category/shoes"
    assert block.props["limit"] == 24
