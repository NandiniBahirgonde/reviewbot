from reviewbot.bench import make_diff
from reviewbot.diff import parse

GIT_DIFF = """diff --git a/app.py b/app.py
index 111..222 100644
--- a/app.py
+++ b/app.py
@@ -1,4 +1,5 @@
 import os
-x = 1
+x = 2
+--- not a header, just content
 y = 3
 z = 4
diff --git a/logo.png b/logo.png
Binary files a/logo.png and b/logo.png differ
diff --git a/old.py b/old.py
deleted file mode 100644
--- a/old.py
+++ /dev/null
@@ -1 +0,0 @@
-print("bye")
"""


def test_line_numbers_and_headers():
    files = parse(GIT_DIFF)
    assert [f.path for f in files] == ["app.py", "logo.png", "old.py"]
    app = files[0]
    assert app.added_lines == {2: "x = 2", 3: "--- not a header, just content"}
    assert app.commentable_lines == {1, 2, 3, 4, 5}
    assert files[1].is_binary and not files[1].should_review
    assert files[2].is_deleted and not files[2].should_review


def test_plain_diff_u_multiple_files():
    text = make_diff("a.py", "a\nb\n", "a\nc\n") + make_diff("b.js", "x\n", "x\ny\n")
    files = parse(text)
    assert [f.path for f in files] == ["a.py", "b.js"]
    assert files[1].added_lines == {2: "y"}
    assert files[1].language == "javascript"


def test_lockfiles_are_skipped():
    files = parse(make_diff("package-lock.json", "{}\n", "{\"a\": 1}\n"))
    assert not files[0].should_review


def test_render_shows_new_side_numbers():
    rendered = parse(make_diff("a.py", "a\nb\n", "a\nc\n"))[0].render()
    assert "    2 +c" in rendered and "      -b" in rendered
