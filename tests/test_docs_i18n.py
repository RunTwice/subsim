from __future__ import annotations

import re
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SITE_BASE = "https://runtwice.github.io/subsim/"
LOCALES = ("en", "zh-CN", "zh-TW", "ja", "ko", "es", "fr", "de", "pt-BR")
REL_MD_LINK_RE = re.compile(r"\]\(([^)#?\s]+)")
REL_HTML_ATTR_RE = re.compile(r'(?:src|srcset|href)="([^"]+)"')


def _is_external(target: str) -> bool:
    return target.startswith(("http://", "https://", "mailto:", "#"))


class DocsI18nTests(unittest.TestCase):
    def test_multilingual_readme_and_static_site(self) -> None:
        expected_urls = {
            loc: SITE_BASE if loc == "en" else f"{SITE_BASE}{loc}/"
            for loc in LOCALES
        }
        for loc in LOCALES:
            readme = REPO_ROOT / ("README.md" if loc == "en" else f"docs/{loc}/README.md")
            rtext = readme.read_text(encoding="utf-8")
            for other in LOCALES:
                if other == loc:
                    continue
                if loc == "en":
                    link = f"docs/{other}/README.md"
                elif other == "en":
                    link = "../../README.md"
                else:
                    link = f"../{other}/README.md"
                self.assertIn(f'href="{link}"', rtext, f"{readme} missing {other}")

            for raw in REL_MD_LINK_RE.findall(rtext) + REL_HTML_ATTR_RE.findall(rtext):
                if _is_external(raw):
                    continue
                rel = raw.split("#", 1)[0].split("?", 1)[0]
                if not rel:
                    continue
                self.assertTrue((readme.parent / rel).resolve().exists(), f"broken link {raw!r} in {readme}")

            html_path = REPO_ROOT / ("docs/index.html" if loc == "en" else f"docs/{loc}/index.html")
            htext = html_path.read_text(encoding="utf-8")
            self.assertIn(f'lang="{loc}"', htext)
            self.assertIn(f'<link rel="canonical" href="{expected_urls[loc]}">', htext)
            self.assertIn('class="lang-menu"', htext)
            self.assertIn('property="og:image"', htext)
            self.assertIn('name="twitter:card" content="summary_large_image"', htext)
            self.assertIn('class="table-scroll"', htext)
            for alt_loc, alt_url in expected_urls.items():
                self.assertIn(f'<link rel="alternate" hreflang="{alt_loc}" href="{alt_url}">', htext)
            self.assertIn(f'<link rel="alternate" hreflang="x-default" href="{SITE_BASE}">', htext)

            prefix = "" if loc == "en" else "../"
            self.assertIn(f'srcset="{prefix}logo-dark.svg"', htext)
            for asset in ("style.css", "logo-light.svg", "logo-dark.svg", "favicon.svg", "og-image.png"):
                self.assertTrue((html_path.parent / f"{prefix}{asset}").resolve().is_file())

        css = (REPO_ROOT / "docs/style.css").read_text(encoding="utf-8")
        for token in (
            "RunTwice Design Language v1.0.0",
            "#0f172a",
            "prefers-color-scheme: dark",
            "#080e1a",
            "--rt-accent: #006b5b",
        ):
            self.assertIn(token, css)

        og = (REPO_ROOT / "docs/og-image.png").read_bytes()
        self.assertTrue(og.startswith(b"\x89PNG\r\n\x1a\n"))
        w = int.from_bytes(og[16:20], "big")
        h = int.from_bytes(og[20:24], "big")
        self.assertEqual((w, h), (1200, 630))

        tree = ET.parse(REPO_ROOT / "docs/sitemap.xml")
        root = tree.getroot()
        ns = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9", "xhtml": "http://www.w3.org/1999/xhtml"}
        urls = root.findall("sm:url", ns)
        self.assertEqual(len(urls), len(LOCALES))
        self.assertEqual({el.findtext("sm:loc", namespaces=ns) for el in urls}, set(expected_urls.values()))
        robots = (REPO_ROOT / "docs/robots.txt").read_text(encoding="utf-8")
        self.assertIn(f"Sitemap: {SITE_BASE}sitemap.xml", robots)


if __name__ == "__main__":
    unittest.main()
