"""Merge a patch translation file into a base translation file.

Both files are the JSON produced by parse_gemini.py: a mapping of segment
name to {"rec", "conc", "orig", "orig_lines"}.  Entries in the patch win, the
remaining base entries are kept.
"""
import argparse
import json
import sys


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--base", required=True)
    ap.add_argument("--patch", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--report", action="store_true")
    args = ap.parse_args(argv)

    base = json.load(open(args.base, encoding="utf-8"))
    patch = json.load(open(args.patch, encoding="utf-8"))

    missing = [k for k in patch if k not in base]
    if missing:
        raise SystemExit("patch has unknown segments: %s" % ", ".join(missing))

    merged = dict(base)
    merged.update(patch)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(merged, fh, ensure_ascii=False, indent=1)

    if args.report:
        print("base=%d patch=%d merged=%d replaced=%d"
              % (len(base), len(patch), len(merged), len(patch)))
        for k in sorted(patch):
            rec = patch[k].get("rec", "")
            flag = "  <-- PLACEHOLDER" if any(
                t in rec for t in ("\uff3b", "\uff3d", "[\u3000\uff3b")) else ""
            print("  %s: %s%s" % (k, rec[:70], flag))
    return 0


if __name__ == "__main__":
    sys.exit(main())
