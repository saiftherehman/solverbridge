"""Tests for the result documents (single run and comparison).

They need the "Result documents" environment, so run them with its Python:
    ~/solverbridge/envs/reports/bin/python -m unittest discover tests
With another Python they are skipped. ParaView is kept out of reach (empty
PATH and install folder), so these tests check the documents without pictures.
"""

import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
FIXTURES = os.path.join(ROOT, "tests", "fixtures")
sys.path.insert(0, os.path.join(ROOT, "scripts", "reports"))

try:
    import docx
    import pptx
    import reportlab              # noqa: F401
    import matplotlib             # noqa: F401
except ImportError:
    pptx = None


def run_summary(folder, name, f06):
    """A run.json as the Run page writes it, for a MYSTRAN run whose .F06 is f06."""
    model = os.path.join(folder, name + ".bdf")
    open(model, "w").close()
    shutil.copy(os.path.join(FIXTURES, f06), os.path.join(folder, name + ".F06"))
    results = os.path.join(folder, name + "_results")
    os.makedirs(results)
    run = {"version": 1, "model": model, "name": name, "format": "Nastran bulk data deck", "solver_id": "mystran",
           "solver": "MYSTRAN", "command": ["mystran", name + ".bdf"], "threads": 1,
           "started": "2026-12-19T11:00:00", "finished": "2026-12-19T11:00:01", "elapsed_s": 1.0,
           "status": "finished", "exit_code": 0, "normal_end": True, "warnings": [], "fields": [["Link", "9"]],
           "series": {}, "plot_title": "", "plot_log": False, "results_dir": results,
           "solver_log": os.path.join(results, "solver.log")}
    path = os.path.join(results, "run.json")
    with open(path, "w") as f:
        json.dump(run, f)
    return path, run


@unittest.skipIf(pptx is None, "needs the Result documents environment (python-pptx, python-docx, reportlab)")
class Documents(unittest.TestCase):

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        self.nowhere = os.path.join(self.dir, "no_install")
        old_path = os.environ.get("PATH", "")
        os.environ["PATH"] = self.nowhere
        self.addCleanup(os.environ.__setitem__, "PATH", old_path)
        import collect, deck, pdf, word
        self.collect, self.deck, self.pdf, self.word = collect, deck, pdf, word

    def test_single_run_all_formats(self):
        _path, run = run_summary(self.dir, "plate", "modal.F06")
        out = os.path.join(self.dir, "docs")
        author = {"name": "A. Tester", "project": "Plate modes"}
        content = self.collect.collect(run, out, author, self.nowhere)
        headings = [s.heading for s in content.sections]
        self.assertIn("Natural frequencies", headings)
        self.assertIn("Frequencies by mode", headings)
        self.assertTrue(any("ParaView" in n or "MYSTRAN writes no files" in n for n in content.notes))

        deck = self.deck.write(content, os.path.join(out, "r.pptx"))
        prs = pptx.Presentation(deck)
        self.assertEqual(len(prs.slides), len(content.sections) + 2)        # title + sections + notes
        self.assertEqual(prs.core_properties.author, "A. Tester")
        doc = docx.Document(self.word.write(content, os.path.join(out, "r.docx")))
        self.assertEqual(doc.core_properties.author, "A. Tester")
        self.assertIn("Project: Plate modes", "\n".join(p.text for p in doc.paragraphs))
        self.assertGreater(os.path.getsize(self.pdf.write(content, os.path.join(out, "r.pdf"))), 1000)

    def test_without_author_details(self):
        _path, run = run_summary(self.dir, "plate", "static.F06")
        content = self.collect.collect(run, os.path.join(self.dir, "docs"), {}, self.nowhere)
        doc = docx.Document(self.word.write(content, os.path.join(self.dir, "r.docx")))
        self.assertEqual(doc.core_properties.author, "")
        self.assertNotIn("python-docx", doc.core_properties.comments)

    def test_template_slides_are_replaced(self):
        template = os.path.join(self.dir, "company.pptx")
        prs = pptx.Presentation()
        for _ in range(3):
            prs.slides.add_slide(prs.slide_layouts[1]).shapes.title.text = "Example"
        prs.save(template)
        _path, run = run_summary(self.dir, "plate", "modal.F06")
        content = self.collect.collect(run, os.path.join(self.dir, "docs"), {}, self.nowhere)
        out = pptx.Presentation(self.deck.write(content, os.path.join(self.dir, "r.pptx"), template))
        titles = [s.shapes.title.text for s in out.slides if s.shapes.title is not None]
        self.assertNotIn("Example", titles)
        self.assertEqual(titles[0], content.title)

    def test_comparison_of_two_variants(self):
        variants = []
        for i, name in enumerate(("soft", "stiff")):
            folder = os.path.join(self.dir, name)
            os.makedirs(folder)
            variants.append(run_summary(folder, name, "modal.F06")[1])
        out = os.path.join(self.dir, "compare")
        content = self.collect.compare(variants, ["Soft", "Stiff"], out, {}, self.nowhere)
        key = next(s for s in content.sections if s.heading == "Key results").table
        self.assertEqual(key[0], ["Result", "Soft", "Stiff", "Stiff vs Soft"])
        self.assertEqual(key[1][-1], "+0.0 %")                   # same input, no change
        self.assertTrue(os.path.isfile(os.path.join(out, "images", "frequencies.png")))
        self.assertTrue(os.path.isfile(os.path.join(out, "csv", "key_results.csv")))

    def test_logo_and_credit_only_when_asked(self):
        from PIL import Image
        logo = os.path.join(self.dir, "logo.png")
        Image.new("RGBA", (400, 100), (239, 108, 0, 255)).save(logo)
        _path, run = run_summary(self.dir, "plate", "modal.F06")
        pictures = {}
        for case, (with_logo, credit) in {"plain": (None, False), "both": (logo, True)}.items():
            content = self.collect.collect(run, os.path.join(self.dir, case), {}, self.nowhere)
            content.logo, content.credit = with_logo, credit
            prs = pptx.Presentation(self.deck.write(content, os.path.join(self.dir, case + ".pptx")))
            pictures[case] = [sum(1 for sh in slide.shapes if sh.shape_type == 13) for slide in prs.slides]
            doc = docx.Document(self.word.write(content, os.path.join(self.dir, case + ".docx")))
            pictures[case + "-word-header"] = len(doc.sections[0].header._element.xpath(".//pic:pic"))
            self.pdf.write(content, os.path.join(self.dir, case + ".pdf"))
        plain, both = pictures["plain"], pictures["both"]
        self.assertEqual(both[0], plain[0] + 2)                      # title slide: logo and credit icon
        self.assertEqual(both[1:], [n + 1 for n in plain[1:]])       # every other slide: the logo
        self.assertEqual((pictures["plain-word-header"], pictures["both-word-header"]), (0, 1))

    def test_logo_check(self):
        import make_documents
        good = os.path.join(self.dir, "logo.png")
        from PIL import Image
        Image.new("RGB", (10, 10)).save(good)
        broken = os.path.join(self.dir, "broken.png")
        with open(broken, "w") as f:
            f.write("not an image")
        self.assertTrue(make_documents.usable_logo(good))
        self.assertFalse(make_documents.usable_logo(broken))
        self.assertFalse(make_documents.usable_logo(os.path.join(self.dir, "logo.svg")))

    def test_side_by_side(self):
        from PIL import Image
        import pictures
        paths = []
        for i in range(3):
            paths.append(os.path.join(self.dir, "%d.png" % i))
            Image.new("RGB", (160, 90), (i * 80, 0, 0)).save(paths[-1])
        out = pictures.side_by_side(paths, ["A", "B", "C"], os.path.join(self.dir, "all.png"))
        with Image.open(out) as img:
            self.assertEqual(img.size, (320, 2 * (90 + pictures.LABEL_HEIGHT)))


if __name__ == "__main__":
    unittest.main()
