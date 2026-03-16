from __future__ import annotations

from pathlib import Path
from typing import Iterable

from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from .models import CoverConfig, ExportOptions, ImageItem

SUPPORTED_EXTENSIONS = {".webp", ".jpg", ".jpeg", ".png"}
PAGE_SIZES = {"A4": A4}


class Image2PDFError(ValueError):
    pass


def ensure_safe_output_path(path: Path, strategy: str = "rename") -> Path:
    if strategy not in {"rename", "overwrite", "error"}:
        raise Image2PDFError("冲突策略仅支持 rename、overwrite、error")

    if not path.exists():
        return path

    if strategy == "overwrite":
        return path
    if strategy == "error":
        raise Image2PDFError(f"输出文件已存在: {path}")

    stem = path.stem
    suffix = path.suffix or ".pdf"
    parent = path.parent
    counter = 1
    while True:
        candidate = parent / f"{stem}({counter}){suffix}"
        if not candidate.exists():
            return candidate
        counter += 1


def _is_supported_image(path: Path) -> bool:
    return path.suffix.lower() in SUPPORTED_EXTENSIONS


def _validate_image_path(path: Path) -> None:
    if not path.exists():
        raise Image2PDFError(f"图片不存在: {path}")
    if not path.is_file():
        raise Image2PDFError(f"不是文件: {path}")
    if not _is_supported_image(path):
        raise Image2PDFError(f"不支持的图片格式: {path}")


def _open_rgb_image(path: Path) -> Image.Image:
    _validate_image_path(path)
    with Image.open(path) as img:
        return img.convert("RGB")


def scan_images_from_dir(dir_path: str) -> list[ImageItem]:
    folder = Path(dir_path)
    if not folder.exists() or not folder.is_dir():
        raise Image2PDFError(f"目录不存在: {folder}")

    candidates = [
        p for p in folder.iterdir() if p.is_file() and _is_supported_image(p)
    ]
    candidates.sort(key=lambda p: p.name.lower())
    return [ImageItem(path=str(p), source="directory") for p in candidates]


def append_images(paths: Iterable[str], current_items: list[ImageItem]) -> list[ImageItem]:
    new_items = list(current_items)
    for raw_path in paths:
        p = Path(raw_path)
        _validate_image_path(p)
        new_items.append(ImageItem(path=str(p), source="manual"))
    return new_items


def split_supported_image_paths(paths: Iterable[str]) -> tuple[list[str], list[str]]:
    valid: list[str] = []
    invalid: list[str] = []
    for raw_path in paths:
        p = Path(raw_path)
        if p.exists() and p.is_file() and _is_supported_image(p):
            valid.append(str(p))
        else:
            invalid.append(str(p))
    return valid, invalid


def move_item(items: list[ImageItem], index: int, direction: str) -> list[ImageItem]:
    if not items:
        return items
    if index < 0 or index >= len(items):
        return items
    if direction not in {"up", "down"}:
        raise Image2PDFError("direction 仅支持 'up' 或 'down'")

    target = index - 1 if direction == "up" else index + 1
    if target < 0 or target >= len(items):
        return items

    moved = list(items)
    moved[index], moved[target] = moved[target], moved[index]
    return moved


def _resolve_page_size(page_size: str) -> tuple[float, float]:
    if page_size not in PAGE_SIZES:
        raise Image2PDFError(f"不支持的页面尺寸: {page_size}")
    return PAGE_SIZES[page_size]


def _candidate_font_paths(font_path: str | None) -> list[Path]:
    fonts: list[Path] = []
    if font_path:
        fonts.append(Path(font_path))

    windows_fonts = Path(r"C:\Windows\Fonts")
    fallback_names = [
        "msyh.ttc",
        "simhei.ttf",
        "simsun.ttc",
        "meiryo.ttc",
        "msgothic.ttc",
        "arialuni.ttf",
    ]
    fonts.extend(windows_fonts / name for name in fallback_names)
    return fonts


def _load_cover_font(font_path: str | None, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for path in _candidate_font_paths(font_path):
        if path.exists():
            try:
                return ImageFont.truetype(str(path), size=size, encoding="unic")
            except OSError:
                continue
    return ImageFont.load_default()


def build_cover_image(
    cover_config: CoverConfig, page_size: str = "A4"
) -> Image.Image | None:
    if cover_config.mode == "first":
        return None

    if cover_config.mode == "image":
        if not cover_config.image_path:
            raise Image2PDFError("封面模式为 image 时必须提供 image_path")
        return _open_rgb_image(Path(cover_config.image_path))

    if cover_config.mode != "text":
        raise Image2PDFError(f"未知封面模式: {cover_config.mode}")

    page_w, page_h = _resolve_page_size(page_size)
    # A4 点尺寸映射到 150dpi 像素，便于生成更清晰的文字封面。
    px_w = int(page_w / 72 * 150)
    px_h = int(page_h / 72 * 150)

    title = (cover_config.title or "").strip()
    author = (cover_config.author or "").strip()
    note = (cover_config.note or "").strip()
    if not any([title, author, note]):
        raise Image2PDFError("文字封面至少需要填写标题、作者、备注之一")

    image = Image.new("RGB", (px_w, px_h), color=(255, 255, 255))
    draw = ImageDraw.Draw(image)

    title_font = _load_cover_font(cover_config.font_path, size=max(38, px_w // 22))
    body_font = _load_cover_font(cover_config.font_path, size=max(24, px_w // 35))

    lines = []
    if title:
        lines.append(("title", _truncate_text(title, 80)))
    if author:
        lines.append(("body", f"Author: {_truncate_text(author, 120)}"))
    if note:
        lines.append(("body", f"Note: {_truncate_text(note, 300)}"))

    top = int(px_h * 0.28)
    for line_type, text in lines:
        font = title_font if line_type == "title" else body_font
        text_bbox = draw.textbbox((0, 0), text, font=font)
        text_w = text_bbox[2] - text_bbox[0]
        text_h = text_bbox[3] - text_bbox[1]
        x = max(40, (px_w - text_w) // 2)
        draw.text((x, top), text, fill=(20, 20, 20), font=font)
        top += text_h + int(px_h * 0.035)

    return image


def _truncate_text(text: str, max_len: int) -> str:
    text = text.strip()
    if len(text) <= max_len:
        return text
    return text[: max_len - 3] + "..."


def compose_pages(cover: Image.Image | None, items: list[ImageItem]) -> list[Image.Image]:
    pages: list[Image.Image] = []
    if cover is not None:
        pages.append(cover)

    for item in items:
        pages.append(_open_rgb_image(Path(item.path)))

    return pages


def apply_cover_mode(items: list[ImageItem], cover_config: CoverConfig) -> tuple[Image.Image | None, list[ImageItem]]:
    if not items and cover_config.mode in {"first", "image"}:
        raise Image2PDFError("图片列表为空，无法使用图片封面")

    if cover_config.mode == "first":
        return None, items

    if cover_config.mode == "image":
        if not cover_config.image_path:
            raise Image2PDFError("请选择封面图片")

        cover_path = Path(cover_config.image_path).resolve()
        filtered = [i for i in items if Path(i.path).resolve() != cover_path]
        cover = build_cover_image(cover_config)
        return cover, filtered

    cover = build_cover_image(cover_config)
    return cover, items


def export_pdf(pages: list[Image.Image], export_options: ExportOptions) -> str:
    if not pages:
        raise Image2PDFError("没有可导出的页面")

    page_size = _resolve_page_size(export_options.page_size)
    output_dir = Path(export_options.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = ensure_safe_output_path(
        export_options.output_path, strategy=export_options.conflict_strategy
    )

    c = canvas.Canvas(str(output_path), pagesize=page_size)
    page_w, page_h = page_size
    for image in pages:
        img_w, img_h = image.size
        ratio = min(page_w / img_w, page_h / img_h)
        draw_w = img_w * ratio
        draw_h = img_h * ratio
        x = (page_w - draw_w) / 2
        y = (page_h - draw_h) / 2
        c.drawImage(ImageReader(image), x, y, width=draw_w, height=draw_h)
        c.showPage()
    c.save()
    return str(output_path)

