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


def test_columns_keep_nested_blocks_and_menu_links():
    block = PageBlock(
        id="columns-1",
        type="columns",
        props={"columns": 9, "align": "right"},
        children=[
            PageBlock(
                id="menu-1",
                type="menu",
                props={
                    "column": 1,
                    "links": [
                        {"label": "Inicio", "url": "/", "text_color": "#112233"},
                        {"label": "Bad", "url": "javascript:alert(1)"},
                    ],
                },
            )
        ],
    )
    assert block.props["columns"] == 4
    assert block.props["align"] == "right"
    links = block.children[0].props["links"]
    assert links[0]["text_color"] == "#112233"
    assert links[1]["url"] == "/"


def test_columns_cannot_nest_columns():
    with pytest.raises(ValidationError):
        PageBlock(
            id="columns-1",
            type="columns",
            children=[PageBlock(id="columns-2", type="columns")],
        )


def test_new_product_blocks_are_allowed():
    for block_type in ("featured_products", "best_sellers", "search", "menu"):
        assert PageBlock(id=f"{block_type}-1", type=block_type).type == block_type


def test_slider_and_contact_blocks_keep_their_content():
    slider = PageBlock(
        id="slider-1",
        type="slider",
        props={
            "source": "custom",
            "autoplay": False,
            "slides": [
                {
                    "title": "Oferta",
                    "image_url": "https://example.com/slide.jpg",
                    "button_url": "javascript:alert(1)",
                }
            ],
        },
    )
    assert slider.props["source"] == "custom"
    assert slider.props["autoplay"] is False
    assert slider.props["slides"][0]["title"] == "Oferta"
    assert slider.props["slides"][0]["image_url"] == "https://example.com/slide.jpg"
    assert slider.props["slides"][0]["button_url"] == "/"

    contact = PageBlock(
        id="contact-1",
        type="contact",
        props={
            "success_message": "Gracias",
            "fields": [
                {"id": "name", "label": "Nombre", "placeholder": "Tu nombre", "type": "text", "required": True},
                {"id": "bad id!", "label": "Otro", "type": "unknown"},
            ],
        },
    )
    assert contact.props["success_message"] == "Gracias"
    assert contact.props["fields"][0] == {
        "id": "name",
        "label": "Nombre",
        "placeholder": "Tu nombre",
        "type": "text",
        "required": True,
    }
    assert contact.props["fields"][1]["id"] == "badid"
    assert contact.props["fields"][1]["type"] == "text"


def test_relative_link_is_kept():
    block = PageBlock(id="button-1", type="button", props={"button_url": "/category/shoes", "limit": 100})
    assert block.props["button_url"] == "/category/shoes"
    assert block.props["limit"] == 24
