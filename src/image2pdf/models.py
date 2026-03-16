from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal


CoverMode = Literal["first", "image", "text"]
ImageSource = Literal["directory", "manual"]
ConflictStrategy = Literal["rename", "overwrite", "error"]


@dataclass(slots=True)
class ImageItem:
    path: str
    source: ImageSource

    def as_path(self) -> Path:
        return Path(self.path)


@dataclass(slots=True)
class CoverConfig:
    mode: CoverMode = "first"
    image_path: str | None = None
    title: str | None = None
    author: str | None = None
    note: str | None = None
    font_path: str | None = None


@dataclass(slots=True)
class ExportOptions:
    pdf_name: str
    output_dir: str
    page_size: str = "A4"
    conflict_strategy: ConflictStrategy = "rename"

    @property
    def output_path(self) -> Path:
        return Path(self.output_dir) / self.pdf_name

