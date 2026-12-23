"""The in-page extractor run in a real browser on a saved page layout."""

import pytest

from agent_framework.config import AgentConfig
from agent_framework.modules.browser_executor import BrowserExecutor, async_playwright

# The shape of a books.toscrape.com category page: relative links, a picture
# link ahead of the heading, a shortened link text, and a price inside a box
# that is itself named "price".
CARD = """
<article class="product_pod">
  <div class="image_container"><a href="../../../{slug}/index.html"><img alt="{title}"></a></div>
  <h3><a href="../../../{slug}/index.html" title="{title}">{short}</a></h3>
  <div class="product_price">
    <p class="price_color">{price}</p>
    <p class="availability">In stock</p>
    <button>Add to basket</button>
  </div>
</article>
"""
PAGE = (
    CARD.format(slug="himalayas_981", title="It's Only the Himalayas",
                short="It's Only the ...", price="£45.17")
    + CARD.format(slug="full-moon_811", title="Full Moon over Noah's Ark",
                  short="Full Moon over ...", price="£49.43")
)


@pytest.mark.asyncio
async def test_items_with_relative_links_are_extracted_in_full():
    if async_playwright is None:
        pytest.skip("playwright is not installed")
    async with async_playwright() as pw:
        try:
            browser = await pw.chromium.launch()
        except Exception as exc:
            pytest.skip(f"no browser available: {exc}")
        page = await browser.new_page()
        await page.route("**/*", lambda route: route.fulfill(
            content_type="text/html; charset=utf-8", body=PAGE))
        await page.goto("https://shop.test/catalogue/category/travel/index.html")
        executor = BrowserExecutor(AgentConfig())
        executor._page = page

        items = await executor._extract_page_products_or_items()
        await browser.close()

    assert [(i["title"], i["price"], i["price_num"], i["url"]) for i in items] == [
        ("It's Only the Himalayas", "£45.17", 45.17,
         "https://shop.test/himalayas_981/index.html"),
        ("Full Moon over Noah's Ark", "£49.43", 49.43,
         "https://shop.test/full-moon_811/index.html"),
    ]
