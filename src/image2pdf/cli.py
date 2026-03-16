from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .core import (
    Image2PDFError,
    append_images,
    apply_cover_mode,
    compose_pages,
    export_pdf,
    scan_images_from_dir,
)
from .models import CoverConfig, ExportOptions, ImageItem


def _flatten_add_args(add_args: list[list[str]] | None) -> list[str]:
    if not add_args:
        return []
    flattened: list[str] = []
    for group in add_args:
        flattened.extend(group)
    return flattened


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="image2pdf",
        description="Pack ordered images into a PDF (one image per page).",
    )
    parser.add_argument("--from-dir", help="Import images from a directory (sorted by filename)")
    parser.add_argument(
        "--add",
        nargs="+",
        action="append",
        help="Manually add image paths; can be repeated",
    )
    parser.add_argument(
        "--cover-mode",
        choices=["first", "image", "text"],
        default="first",
        help="Cover mode",
    )
    parser.add_argument("--cover-image", help="Cover image path (required for --cover-mode image)")
    parser.add_argument("--cover-title", help="Text cover title")
    parser.add_argument("--cover-author", help="Text cover author")
    parser.add_argument("--cover-note", help="Text cover note")
    parser.add_argument("--font-path", help="Font file path for text cover (optional)")
    parser.add_argument(
        "--output",
        default="output.pdf",
        help="Output PDF path (default: ./output.pdf)",
    )
    parser.add_argument("--page-size", default="A4", choices=["A4"], help="Page size")
    parser.add_argument(
        "--on-conflict",
        choices=["rename", "overwrite", "error"],
        default="rename",
        help="Output file conflict strategy (default: rename)",
    )
    parser.add_argument(
        "--gui",
        action="store_true",
        help="Launch GUI (ignore other CLI business args)",
    )
    return parser


def _build_cover_config(args: argparse.Namespace) -> CoverConfig:
    return CoverConfig(
        mode=args.cover_mode,
        image_path=args.cover_image,
        title=args.cover_title,
        author=args.cover_author,
        note=args.cover_note,
        font_path=args.font_path,
    )


def _collect_items(args: argparse.Namespace) -> list[ImageItem]:
    items: list[ImageItem] = []
    if args.from_dir:
        items = scan_images_from_dir(args.from_dir)
    manual_paths = _flatten_add_args(args.add)
    if manual_paths:
        items = append_images(manual_paths, items)
    return items


def run_cli(args: argparse.Namespace) -> str:
    items = _collect_items(args)
    if not items and args.cover_mode != "text":
        raise Image2PDFError("No images found. Use --from-dir or --add.")

    output_path = Path(args.output)
    cover_config = _build_cover_config(args)
    cover, filtered_items = apply_cover_mode(items, cover_config)
    pages = compose_pages(cover, filtered_items)
    if not pages:
        raise Image2PDFError("No pages to export.")

    export_options = ExportOptions(
        pdf_name=output_path.name,
        output_dir=str(output_path.parent),
        page_size=args.page_size,
        conflict_strategy=args.on_conflict,
    )
    return export_pdf(pages, export_options)


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.gui:
        from .gui import launch_gui

        launch_gui()
        return 0

    try:
        out = run_cli(args)
        print(f"Exported: {out}")
        return 0
    except Image2PDFError as exc:
        print(f"Input/logic error: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # noqa: BLE001
        print(f"Unexpected error: {exc}", file=sys.stderr)
        return 1

