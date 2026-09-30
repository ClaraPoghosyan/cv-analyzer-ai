"""Generate `tests/data/sample_cv.pdf` and `tests/data/sample_cv.docx` from `sample_cv.txt`.

Usage (from the backend directory):  python scripts/generate_sample_cv.py
The candidate in the sample CV is entirely fictional.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests.fixtures import build_docx, build_pdf  # noqa: E402

DATA_DIR = Path(__file__).resolve().parents[1] / "tests" / "data"


def main() -> None:
    text = (DATA_DIR / "sample_cv.txt").read_text(encoding="utf-8")
    (DATA_DIR / "sample_cv.pdf").write_bytes(build_pdf(text))
    (DATA_DIR / "sample_cv.docx").write_bytes(build_docx(text))
    print(f"Wrote sample_cv.pdf and sample_cv.docx to {DATA_DIR}")


if __name__ == "__main__":
    main()
