"""Home page load: timings and payload measured in the browser. The numbers land in
.qwen/tmp/home_perf.txt so every change to the shell can be compared against them."""

from pathlib import Path

import pytest

pytest.importorskip("playwright.sync_api")

# Largest Contentful Paint has no sync API: watch it from the first millisecond on.
LCP_WATCH = """
window.__lcp = null;
new PerformanceObserver((list) => {
  for (const e of list.getEntries()) window.__lcp = Math.round(e.startTime);
}).observe({ type: "largest-contentful-paint", buffered: true });
"""

METRICS = """() => {
  const nav = performance.getEntriesByType("navigation")[0];
  const res = performance.getEntriesByType("resource");
  const paint = Object.fromEntries(
    performance.getEntriesByType("paint").map(p => [p.name, Math.round(p.startTime)]));
  const bytes = r => r.transferSize || r.encodedBodySize || 0;
  const by = (name) => res.filter(r => r.name.split("?")[0].endsWith(name))
    .reduce((s, r) => s + bytes(r), 0);
  return {
    fcp_ms: paint["first-contentful-paint"] ?? null,
    dcl_ms: Math.round(nav.domContentLoadedEventEnd - nav.startTime),
    load_ms: Math.round(nav.loadEventEnd - nav.startTime),
    lcp_ms: window.__lcp,
    requests: res.length,
    total_kb: Math.round(res.reduce((s, r) => s + bytes(r), 0) / 1024),
    css_kb: Math.round(by(".css") / 1024),
    js_kb: Math.round(by(".js") / 1024),
    img_count: res.filter(r => r.initiatorType === "img").length,
    lazy_imgs: document.querySelectorAll("img[loading='lazy']").length,
  };
}"""

TOP_RESOURCES = """() => performance.getEntriesByType("resource")
  .sort((a, b) => (b.transferSize || b.encodedBodySize) - (a.transferSize || a.encodedBodySize))
  .slice(0, 10)
  .map(r => `${r.name.replace(location.origin, "")} ${Math.round(r.duration)}ms ` +
           `${Math.round((r.transferSize || r.encodedBodySize) / 1024)}kb`)"""


def test_home_page_load_metrics(browser, base_url):
    # A raw context (no offline stubs from the shared Page fixture): real Google Fonts
    # and TMDB images, so the payload numbers mean something for production too.
    context = browser.new_context(
        locale="en-US", viewport={"width": 1280, "height": 800}
    )
    page = context.new_page()
    page.add_init_script(LCP_WATCH)
    page.goto(base_url + "/")
    page.wait_for_load_state("load")
    metrics = page.evaluate(METRICS)
    top = page.evaluate(TOP_RESOURCES)

    # The gate: everything painted, nothing pathological.
    assert metrics["fcp_ms"] is not None and metrics["fcp_ms"] >= 0
    assert metrics["dcl_ms"] > 0 and metrics["load_ms"] >= metrics["dcl_ms"]
    assert metrics["requests"] >= 5

    lines = [f"{k}: {v}" for k, v in metrics.items()] + ["", "largest resources:", *top]
    Path(".qwen/tmp").mkdir(parents=True, exist_ok=True)
    Path(".qwen/tmp/home_perf.txt").write_text(
        "\n".join(lines) + "\n", encoding="utf-8"
    )
    context.close()
