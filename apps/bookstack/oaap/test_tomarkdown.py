"""HTML des visuellen Editors -> Markdown: einfach geht, alles andere wird benannt."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tomarkdown import NotSimple, convert  # noqa: E402


class Simple(unittest.TestCase):
    def ok(self, html, md):
        self.assertEqual(convert(html), md + "\n")

    def test_interview_page(self):
        self.ok('<blockquote id="bkmrk-a"><p>Aus der Persona.</p></blockquote>\n'
                '<h2 id="bkmrk-b"><a href="https://p.example/e/q-tag">Wie ist dein Tag?</a></h2>\n'
                '<p id="bkmrk-"><a id="bkmrk--1"></a></p><p>Gut &amp; <strong>voll</strong>.</p>',
                "> Aus der Persona.\n\n## [Wie ist dein Tag?](https://p.example/e/q-tag)\n\nGut & **voll**.")

    def test_lists(self):
        self.ok("<ul>\n<li>a</li>\n<li>b\n<ol>\n<li>c</li>\n</ol>\n</li>\n</ul>", "- a\n- b\n  1. c")

    def test_code_and_break(self):
        self.ok('<pre><code class="language-sql">a\n  b</code></pre><p>x<br>y <code>z*</code></p>',
                "```sql\na\n  b\n```\n\nx\\\ny `z*`")

    def test_text_is_not_markup(self):
        self.ok("<p>1. *kein* [Link] &lt;b&gt; q_tag</p>", "1\\. \\*kein\\* \\[Link\\] \\<b\\> q\\_tag")
        self.ok("<p># nein</p><p>- auch nicht</p>", "\\# nein\n\n\\- auch nicht")
        self.ok("<p>&amp;amp;</p>", "&amp;amp;")

    def test_space_moves_out_of_marks(self):
        self.ok("<p>ein <strong>Wort </strong>mehr</p>", "ein **Wort** mehr")

    def test_empty(self):
        self.assertEqual(convert(""), "")
        self.assertEqual(convert("<p>&nbsp;</p>"), "")


class Refused(unittest.TestCase):
    def test_what_would_be_lost(self):
        for html, word in (("<table><tbody></tbody></table>", "Tabelle"),
                           ('<p class="callout info">x</p>', "Hinweiskasten"),
                           ('<p><span style="color:red">x</span></p>', "Formatierung"),
                           ('<div drawio-diagram="3"></div>', "Zeichnung"),
                           ('<p><img src="/a.png" width="20"></p>', "width"),
                           ('<p><a href="/x" target="_blank">x</a></p>', "Fenster"),
                           ("<!-- x --><p>a</p>", "Kommentar"),
                           ("<p><strong>a:</strong>b</p>", "Hervorhebungen"),
                           ("<p><strong>a</strong><strong>b</strong></p>", "Hervorhebungen"),
                           ('<p id="eigen">x</p>', "Sprungmarke"),
                           ("<ul><li><p>a</p></li></ul>", "mitten"),
                           ("<p>a", "unvollständig"), ("lose", "außerhalb")):
            with self.subTest(html), self.assertRaises(NotSimple) as e:
                convert(html)
            self.assertIn(word, str(e.exception))


if __name__ == "__main__":
    unittest.main()
