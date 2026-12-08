import pytest


@pytest.mark.parametrize("family", ["NotoSansTC", "NotoSerifTC"])
@pytest.mark.parametrize("weight", ["Regular", "Bold"])
def test_bundled_fonts_are_served_to_the_browser(client, family, weight):
    response = client.get(f"/api/fonts/{family}-{weight}.ttf")

    assert response.status_code == 200
    assert response.content[:4] == b"\x00\x01\x00\x00"
