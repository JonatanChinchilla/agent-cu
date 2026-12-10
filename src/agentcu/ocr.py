"""The tesseract adapter: a `Reader` that turns a Shot into text.

Word boxes come back in the PNG's *pixel* space; callers map them to the desktop with
the Shot's scale. Reading pixels is the only option for windows that publish no
accessibility tree (Electron, Qt, terminals).
"""

from __future__ import annotations

import csv
import io
from pathlib import Path

from .errors import MissingCapability
from .proc import have, run


class Tesseract:
    """A `Reader` over the tesseract CLI."""

    def __init__(self, binary: str = "tesseract", lang: str = "eng") -> None:
        self.binary = binary
        self.lang = lang

    def available(self) -> tuple[bool, str]:
        if not have(self.binary):
            return False, "tesseract is not installed"
        return True, f"{self.binary} present; languages: {self.lang}"

    def text(self, image: Path) -> str:
        out = run(
            [self.binary, str(image), "-", "-l", self.lang],
            capability="ocr",
            timeout=60.0,
        )
        return out.decode(errors="replace").strip()

    def words(self, image: Path) -> list[dict[str, object]]:
        """Recognised words with their pixel boxes, skipped when confidence is low."""
        raw = run(
            [self.binary, str(image), "-", "-l", self.lang, "tsv"],
            capability="ocr",
            timeout=60.0,
        ).decode(errors="replace")
        reader = csv.DictReader(io.StringIO(raw), delimiter="\t", quoting=csv.QUOTE_NONE)
        words: list[dict[str, object]] = []
        for row in reader:
            text = (row.get("text") or "").strip()
            if not text:
                continue
            try:
                confidence = float(row.get("conf") or -1)
            except ValueError:
                confidence = -1.0
            if confidence < 30:
                continue
            words.append(
                {
                    "text": text,
                    "confidence": confidence,
                    "x": int(float(row.get("left") or 0)),
                    "y": int(float(row.get("top") or 0)),
                    "width": int(float(row.get("width") or 0)),
                    "height": int(float(row.get("height") or 0)),
                }
            )
        return words


__all__ = ["MissingCapability", "Tesseract"]
