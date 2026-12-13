import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import word_count as wc  # noqa: E402

SAMPLE = """---
title: x
---
# Heading words here

One two three four five.

\x60\x60\x60python
print("code is excluded")
\x60\x60\x60

| a | b |
|---|---|
| 1 | 2 |

<!-- a comment -->
<!-- exclude:start -->
Excluded prose here.
<!-- exclude:end -->

**Figure 1.1.** A caption that is excluded.

> Prediction pause with six words.

See [the glossary](https://example.com/x) and \x60inline\x60 code at https://example.com now.

Next: Session 1.2
"""


class WordCount(unittest.TestCase):
    def test_methods_agree_on_sample(self):
        a, _, _ = wc.method_a(SAMPLE)
        b, _ = wc.method_b(SAMPLE)
        # 5 + 5 ("Prediction pause with six words.") + 7 (See the glossary and code at now.)
        self.assertEqual(a, 17)
        self.assertEqual(b, 17)

    def test_duplicates_counted_once(self):
        para = "This sentence has exactly twelve words in it so it qualifies here.\n\n"
        a, da, _ = wc.method_a(para * 3)
        b, db = wc.method_b(para * 3)
        self.assertEqual((a, b), (12, 12))
        self.assertEqual((da, db), (24, 24))

    def test_headings_optional(self):
        self.assertEqual(wc.method_a("# Two words\n\nOne.", include_headings=True)[0], 3)
        self.assertEqual(wc.method_b("# Two words\n\nOne.", include_headings=True)[0], 3)


if __name__ == "__main__":
    unittest.main()
