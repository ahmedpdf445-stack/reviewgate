import unittest

from reviewgate import diffparse


SAMPLE = """diff --git a/app/x.py b/app/x.py
index 111..222 100644
--- a/app/x.py
+++ b/app/x.py
@@ -1,3 +1,4 @@
 import os
-old = 1
+new = 2
+extra = 3
 def f():
diff --git a/app/y.py b/app/y.py
new file mode 100644
--- /dev/null
+++ b/app/y.py
@@ -0,0 +1,2 @@
+y = 1
+z = 2
"""


class TestParse(unittest.TestCase):
    def test_two_files(self):
        ds = diffparse.parse(SAMPLE)
        self.assertEqual(len(ds.files), 2)
        self.assertEqual(ds.files[0].path, "app/x.py")
        self.assertEqual(ds.files[1].status, "added")

    def test_line_counts(self):
        ds = diffparse.parse(SAMPLE)
        f = ds.files[0]
        self.assertEqual(f.added_count, 2)
        self.assertEqual(f.removed_count, 1)
        self.assertEqual(f.churn, 3)

    def test_line_numbers(self):
        ds = diffparse.parse(SAMPLE)
        adds = ds.files[0].added()
        self.assertEqual(adds[0].new_no, 2)
        self.assertEqual(adds[1].new_no, 3)

    def test_sha_is_stable_and_content_bound(self):
        a = diffparse.parse(SAMPLE).sha256()
        b = diffparse.parse(SAMPLE).sha256()
        c = diffparse.parse(SAMPLE.replace("+z = 2", "+z = 3")).sha256()
        self.assertEqual(a, b)
        self.assertNotEqual(a, c)

    def test_empty(self):
        ds = diffparse.parse("")
        self.assertEqual(ds.files, [])
        self.assertEqual(ds.churn, 0)

    def test_binary(self):
        ds = diffparse.parse("diff --git a/logo.png b/logo.png\nBinary files a/logo.png and b/logo.png differ\n")
        self.assertTrue(ds.files[0].is_binary)
