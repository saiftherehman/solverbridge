"""The HTML guides must work as single files: a sandboxed browser (snap, Flatpak) gets only the
page it opens, not the folder around it, so pictures are embedded and match the assets."""

import base64
import glob
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
GUIDES = glob.glob(os.path.join(ROOT, "docs", "*.html"))


class Guides(unittest.TestCase):

    def test_no_local_files(self):
        for path in GUIDES:
            with open(path) as f:
                sources = re.findall(r'(?:src|href)="([^"#]+)"', f.read())
            local = [s for s in sources if not s.startswith(("data:", "http://", "https://", "mailto:"))
                     and not s.endswith(".html")]
            self.assertEqual(local, [], os.path.basename(path))

    def test_embedded_logo_matches_asset(self):
        with open(os.path.join(ROOT, "assets", "logo.svg"), "rb") as f:
            logo = "data:image/svg+xml;base64," + base64.b64encode(f.read()).decode()
        for path in GUIDES:
            with open(path) as f:
                self.assertIn(logo, f.read(), os.path.basename(path))


    def test_built_pages_match_their_sources(self):
        import sys
        sys.path.insert(0, os.path.join(ROOT, "scripts"))
        import build_docs
        for name, text in build_docs.render_all().items():
            with open(os.path.join(ROOT, "docs", name)) as f:
                self.assertEqual(f.read(), text, "%s is older than its source: python3 scripts/build_docs.py" % name)

    def test_links_between_guides_carry_the_page(self):
        import base64
        import json
        import re
        with open(os.path.join(ROOT, "docs", "SolverBridge_Manual.html")) as f:
            text = f.read()
        self.assertIn('data-page="SolverBridge_Introduction.html"', text)
        pages = json.loads(re.search(r'id="embedded-pages">(.*?)</script>', text, re.S).group(1))
        with open(os.path.join(ROOT, "docs", "SolverBridge_Introduction.html")) as f:
            self.assertEqual(base64.b64decode(pages["SolverBridge_Introduction.html"]).decode(), f.read())

    def test_window_opens_the_manual(self):
        with open(os.path.join(ROOT, "scripts", "qtwindow", "main_window.py")) as f:
            self.assertIn('"SolverBridge_Manual.html"', f.read())
        self.assertTrue(os.path.isfile(os.path.join(ROOT, "docs", "SolverBridge_Manual.html")))


    def test_every_guide_has_the_theme_control(self):
        for path in GUIDES:
            with open(path) as f:
                text = f.read()
            name = os.path.basename(path)
            self.assertIn('class="theme-switch"', text, name)
            self.assertIn(':root[data-theme="dark"]', text, name)
            self.assertNotIn("@ICON:", text, name)


if __name__ == "__main__":
    unittest.main()
