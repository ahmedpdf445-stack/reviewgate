from reviewgate import diffparse


def diff_of(path: str, body: str, status: str = "modified", old: str | None = None) -> diffparse.DiffSet:
    """Build a one-file diff from a hunk body ('+'/'-'/' ' prefixed lines)."""
    lines = [ln for ln in body.strip("\n").split("\n")]
    n_add = sum(1 for ln in lines if ln.startswith("+"))
    n_del = sum(1 for ln in lines if ln.startswith("-"))
    n_ctx = sum(1 for ln in lines if ln.startswith(" "))
    header = "diff --git a/%s b/%s\n" % (old or path, path)
    if status == "added":
        header += "new file mode 100644\n--- /dev/null\n+++ b/%s\n" % path
    elif status == "deleted":
        header += "deleted file mode 100644\n--- a/%s\n+++ /dev/null\n" % path
    else:
        header += "--- a/%s\n+++ b/%s\n" % (old or path, path)
    hunk = "@@ -1,%d +1,%d @@\n" % (n_ctx + n_del, n_ctx + n_add)
    return diffparse.parse(header + hunk + "\n".join(lines) + "\n")
