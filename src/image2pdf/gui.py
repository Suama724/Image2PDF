from __future__ import annotations

import ctypes
import math
import sys
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageTk

from .core import (
    Image2PDFError,
    append_images,
    apply_cover_mode,
    compose_pages,
    export_pdf,
    scan_images_from_dir,
    split_supported_image_paths,
)
from .models import CoverConfig, ExportOptions, ImageItem

try:
    from tkinterdnd2 import DND_FILES, TkinterDnD

    HAS_DND = True
except Exception:  # noqa: BLE001
    DND_FILES = "DND_Files"
    TkinterDnD = None
    HAS_DND = False


class Image2PDFApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("Image2PDF Tool")
        self.root.geometry("1120x760")

        self.items: list[ImageItem] = []
        self.selected_index: int | None = None
        self.view_mode = tk.StringVar(value="list")
        self.status_text = tk.StringVar(value="就绪")

        self.cover_mode = tk.StringVar(value="first")
        self.cover_image_path = tk.StringVar(value="")
        self.cover_title = tk.StringVar(value="")
        self.cover_author = tk.StringVar(value="")
        self.output_path = tk.StringVar(value=str(Path.cwd() / "output.pdf"))

        self.thumb_size = 140
        self.grid_columns = 5
        self.grid_cell_min_width = 190
        self.thumb_cache: dict[tuple[str, int, int], ImageTk.PhotoImage] = {}
        self.grid_cells: dict[int, tuple[tk.Frame, tk.Label, tk.Label]] = {}

        self.drag_threshold = 8
        self.list_press_index: int | None = None
        self.list_press_pos: tuple[int, int] | None = None
        self.list_dragging = False
        self.list_rows: dict[int, tuple[tk.Frame, tk.Label, tk.Frame]] = {}

        self.grid_press_index: int | None = None
        self.grid_press_pos: tuple[int, int] | None = None
        self.grid_dragging = False
        self.drag_hover_index: int | None = None

        self.last_status_update = 0.0
        self.list_dirty = True
        self.grid_dirty = True

        self._build_layout()
        self._register_drop_targets()
        self._refresh_current_view()

        if not HAS_DND:
            self.status_text.set("未检测到 tkinterdnd2，外部拖拽导入不可用。")

    def _build_layout(self) -> None:
        main = ttk.Frame(self.root, padding=10)
        main.pack(fill=tk.BOTH, expand=True)

        top_ops = ttk.Frame(main)
        top_ops.pack(fill=tk.X)
        ttk.Button(top_ops, text="目录导入", command=self.on_import_dir).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(top_ops, text="手动添加", command=self.on_add_files).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(top_ops, text="删除选中", command=self.on_remove_selected).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(top_ops, text="上移", command=lambda: self.on_move("up")).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(top_ops, text="下移", command=lambda: self.on_move("down")).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(top_ops, text="清空", command=self.on_clear).pack(side=tk.LEFT, padx=(0, 12))
        ttk.Radiobutton(
            top_ops, text="列表视图", value="list", variable=self.view_mode, command=self._on_view_mode_change
        ).pack(side=tk.LEFT)
        ttk.Radiobutton(
            top_ops, text="图片视图", value="grid", variable=self.view_mode, command=self._on_view_mode_change
        ).pack(side=tk.LEFT, padx=(8, 0))

        view_frame = ttk.LabelFrame(main, text="图片列表（支持拖入文件）", padding=8)
        view_frame.pack(fill=tk.BOTH, expand=True, pady=(8, 8))

        self.list_container = ttk.Frame(view_frame)
        self.list_canvas = tk.Canvas(self.list_container, highlightthickness=0)
        self.list_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        list_scroll = ttk.Scrollbar(self.list_container, orient=tk.VERTICAL, command=self.list_canvas.yview)
        list_scroll.pack(side=tk.LEFT, fill=tk.Y)
        self.list_canvas.config(yscrollcommand=list_scroll.set)
        self.list_inner = ttk.Frame(self.list_canvas)
        self.list_window = self.list_canvas.create_window((0, 0), window=self.list_inner, anchor="nw")
        self.list_inner.bind("<Configure>", self._on_list_inner_configure)
        self.list_canvas.bind("<Configure>", self._on_list_canvas_configure)
        self.list_canvas.bind("<ButtonPress-1>", self._on_list_press)
        self.list_canvas.bind("<B1-Motion>", self._on_list_motion)
        self.list_canvas.bind("<ButtonRelease-1>", self._on_list_release)
        self.list_canvas.bind("<MouseWheel>", self._on_mousewheel)
        self.list_canvas.bind("<Button-4>", self._on_mousewheel)
        self.list_canvas.bind("<Button-5>", self._on_mousewheel)

        self.grid_container = ttk.Frame(view_frame)
        self.grid_canvas = tk.Canvas(self.grid_container, highlightthickness=0)
        self.grid_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        grid_scroll = ttk.Scrollbar(self.grid_container, orient=tk.VERTICAL, command=self.grid_canvas.yview)
        grid_scroll.pack(side=tk.LEFT, fill=tk.Y)
        self.grid_canvas.config(yscrollcommand=grid_scroll.set)
        self.grid_inner = ttk.Frame(self.grid_canvas)
        self.grid_window = self.grid_canvas.create_window((0, 0), window=self.grid_inner, anchor="nw")
        self.grid_inner.bind("<Configure>", self._on_grid_inner_configure)
        self.grid_canvas.bind("<Configure>", self._on_grid_canvas_configure)
        self.grid_canvas.bind("<MouseWheel>", self._on_mousewheel)
        self.grid_canvas.bind("<Button-4>", self._on_mousewheel)
        self.grid_canvas.bind("<Button-5>", self._on_mousewheel)

        cover_frame = ttk.LabelFrame(main, text="封面设置", padding=8)
        cover_frame.pack(fill=tk.X, pady=(0, 8))
        row1 = ttk.Frame(cover_frame)
        row1.pack(fill=tk.X, pady=2)
        ttk.Radiobutton(row1, text="第一张图作为首页", value="first", variable=self.cover_mode).pack(side=tk.LEFT)
        ttk.Radiobutton(row1, text="指定图片为封面", value="image", variable=self.cover_mode).pack(side=tk.LEFT, padx=12)
        ttk.Radiobutton(row1, text="文字封面", value="text", variable=self.cover_mode).pack(side=tk.LEFT)

        row2 = ttk.Frame(cover_frame)
        row2.pack(fill=tk.X, pady=2)
        ttk.Label(row2, text="封面图片:").pack(side=tk.LEFT)
        ttk.Entry(row2, textvariable=self.cover_image_path).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=6)
        ttk.Button(row2, text="选择", command=self.on_pick_cover_image).pack(side=tk.LEFT)

        row3 = ttk.Frame(cover_frame)
        row3.pack(fill=tk.X, pady=2)
        ttk.Label(row3, text="标题:").pack(side=tk.LEFT)
        ttk.Entry(row3, textvariable=self.cover_title, width=28).pack(side=tk.LEFT, padx=6)
        ttk.Label(row3, text="作者:").pack(side=tk.LEFT)
        ttk.Entry(row3, textvariable=self.cover_author, width=24).pack(side=tk.LEFT, padx=6)

        row4 = ttk.Frame(cover_frame)
        row4.pack(fill=tk.X, pady=2)
        ttk.Label(row4, text="备注:").pack(side=tk.LEFT)
        self.note_entry = tk.Text(row4, height=4)
        self.note_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=6)

        export_frame = ttk.LabelFrame(main, text="导出", padding=8)
        export_frame.pack(fill=tk.X)
        ttk.Label(export_frame, text="输出 PDF:").pack(side=tk.LEFT)
        ttk.Entry(export_frame, textvariable=self.output_path).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=6)
        ttk.Button(export_frame, text="浏览", command=self.on_pick_output).pack(side=tk.LEFT, padx=4)
        ttk.Button(export_frame, text="导出 PDF", command=self.on_export).pack(side=tk.LEFT)

        status_bar = ttk.Label(main, textvariable=self.status_text, anchor="w")
        status_bar.pack(fill=tk.X, pady=(6, 0))

    def _register_drop_targets(self) -> None:
        if not HAS_DND:
            return
        for widget in (self.root, self.list_canvas, self.list_inner, self.grid_canvas, self.grid_inner):
            widget.drop_target_register(DND_FILES)
            widget.dnd_bind("<<Drop>>", self._on_external_drop)

    def _on_external_drop(self, event: tk.Event) -> None:
        dropped_paths = self._parse_drop_data(getattr(event, "data", ""))
        if dropped_paths:
            self._append_paths_with_filter(dropped_paths)

    def _parse_drop_data(self, data: str) -> list[str]:
        try:
            return [str(Path(part)) for part in self.root.tk.splitlist(data)]
        except tk.TclError:
            text = data.strip().strip("{}")
            return [text] if text else []

    def _append_paths_with_filter(self, paths: list[str]) -> None:
        valid_paths, invalid_paths = split_supported_image_paths(paths)
        if not valid_paths:
            messagebox.showwarning("导入提示", "没有检测到可用图片文件。")
            return
        try:
            self.items = append_images(valid_paths, self.items)
        except Image2PDFError as exc:
            messagebox.showerror("导入失败", str(exc))
            return

        self.selected_index = len(self.items) - 1
        self._mark_dirty(all_views=True)
        self._refresh_current_view()
        if invalid_paths:
            self._set_status(f"已导入 {len(valid_paths)} 张，忽略 {len(invalid_paths)} 个无效文件。")
        else:
            self._set_status(f"已导入 {len(valid_paths)} 张图片。")

    def _set_status(self, text: str, throttle_ms: int = 0) -> None:
        if throttle_ms <= 0:
            self.status_text.set(text)
            return
        now = time.perf_counter()
        if (now - self.last_status_update) * 1000 >= throttle_ms:
            self.last_status_update = now
            self.status_text.set(text)

    def _mark_dirty(self, all_views: bool = False, list_view: bool = False, grid_view: bool = False) -> None:
        if all_views:
            self.list_dirty = True
            self.grid_dirty = True
            return
        if list_view:
            self.list_dirty = True
        if grid_view:
            self.grid_dirty = True

    def _on_view_mode_change(self) -> None:
        self._refresh_current_view()

    def _refresh_current_view(self) -> None:
        if self.view_mode.get() == "grid":
            self.list_container.pack_forget()
            if self.grid_dirty:
                self._refresh_grid_view()
                self.grid_dirty = False
            self.grid_container.pack(fill=tk.BOTH, expand=True)
        else:
            self.grid_container.pack_forget()
            if self.list_dirty:
                self._refresh_listbox()
                self.list_dirty = False
            self.list_container.pack(fill=tk.BOTH, expand=True)

    def _refresh_listbox(self) -> None:
        for child in self.list_inner.winfo_children():
            child.destroy()
        self.list_rows.clear()

        for idx, item in enumerate(self.items, start=1):
            source = "目录" if item.source == "directory" else "手动"
            row_index = idx - 1
            row = tk.Frame(
                self.list_inner,
                bg="#ffffff",
                highlightthickness=1,
                highlightbackground="#dcdcdc",
                padx=8,
                pady=6,
            )
            row.pack(fill=tk.X, expand=True)

            text = tk.Label(
                row,
                text=f"{idx:03d}. [{source}] {item.path}",
                anchor="w",
                justify="left",
                bg="#ffffff",
            )
            text.pack(fill=tk.X, expand=True)

            separator = tk.Frame(row, height=1, bg="#dcdcdc")
            separator.pack(fill=tk.X, pady=(6, 0))

            for widget in (row, text, separator):
                setattr(widget, "_list_index", row_index)
                widget.bind("<ButtonPress-1>", self._on_list_press)
                widget.bind("<B1-Motion>", self._on_list_motion)
                widget.bind("<ButtonRelease-1>", self._on_list_release)
                widget.bind("<MouseWheel>", self._on_mousewheel)
                widget.bind("<Button-4>", self._on_mousewheel)
                widget.bind("<Button-5>", self._on_mousewheel)

            self.list_rows[row_index] = (row, text, separator)

        self._update_list_highlight()

    def _update_list_highlight(self) -> None:
        for idx, widgets in self.list_rows.items():
            row, text, separator = widgets

            if idx % 2 == 0:
                bg = "#ffffff"
            else:
                bg = "#f4f4f4"
            border = "#dcdcdc"

            if idx == self.selected_index:
                bg = "#e9f2ff"
                border = "#2f78ff"

            if self._is_dragging() and idx == self.drag_hover_index:
                bg = "#fff4da"
                border = "#ff9f1a"

            row.configure(bg=bg, highlightbackground=border)
            text.configure(bg=bg)
            separator.configure(bg="#dcdcdc")

    def _refresh_grid_view(self) -> None:
        for child in self.grid_inner.winfo_children():
            child.destroy()
        self.grid_cells.clear()

        for idx, item in enumerate(self.items):
            row = idx // self.grid_columns
            col = idx % self.grid_columns

            cell = tk.Frame(
                self.grid_inner,
                bd=1,
                relief=tk.SOLID,
                bg="#f8f8f8",
                highlightthickness=2,
                highlightbackground="#d7d7d7",
                padx=6,
                pady=6,
            )
            cell.grid(row=row, column=col, padx=4, pady=4, sticky="nsew")

            image = self._get_thumbnail(item.path)
            image_label = tk.Label(cell, image=image, bg="#f8f8f8")
            image_label.image = image
            image_label.pack()

            name = Path(item.path).name
            short_name = name if len(name) <= 24 else f"{name[:21]}..."
            text_label = tk.Label(
                cell, text=short_name, bg="#f8f8f8", wraplength=self.thumb_size + 30
            )
            text_label.pack(pady=(4, 0))

            for widget in (cell, image_label, text_label):
                setattr(widget, "_grid_index", idx)
                widget.bind("<ButtonPress-1>", self._on_grid_press)
                widget.bind("<B1-Motion>", self._on_grid_motion)
                widget.bind("<ButtonRelease-1>", self._on_grid_release)
                widget.bind("<MouseWheel>", self._on_mousewheel)
                widget.bind("<Button-4>", self._on_mousewheel)
                widget.bind("<Button-5>", self._on_mousewheel)

            self.grid_cells[idx] = (cell, image_label, text_label)

        self._update_grid_highlight()

    def _update_grid_highlight(self) -> None:
        for idx, widgets in self.grid_cells.items():
            cell, image_label, text_label = widgets

            bg = "#f8f8f8"
            border = "#d7d7d7"
            if idx == self.selected_index:
                bg = "#e9f2ff"
                border = "#2f78ff"
            if self._is_dragging() and idx == self.drag_hover_index:
                bg = "#fff4da"
                border = "#ff9f1a"

            cell.configure(bg=bg, highlightbackground=border)
            image_label.configure(bg=bg)
            text_label.configure(bg=bg)

    def _get_thumbnail(self, path: str) -> ImageTk.PhotoImage:
        p = Path(path)
        cache_key = (str(p.resolve()), int(p.stat().st_mtime_ns), self.thumb_size)
        cached = self.thumb_cache.get(cache_key)
        if cached is not None:
            return cached
        with Image.open(p) as img:
            thumb = img.convert("RGB")
            thumb.thumbnail((self.thumb_size, self.thumb_size))
            photo = ImageTk.PhotoImage(thumb)
        if len(self.thumb_cache) > 500:
            self.thumb_cache.clear()
        self.thumb_cache[cache_key] = photo
        return photo

    def _on_list_press(self, event: tk.Event) -> None:
        if not self.items:
            return
        index = self._list_index_from_widget(event.widget)
        if index is None:
            index = self._list_index_from_pointer()
        if index is None:
            return
        self.list_press_index = index
        self.list_press_pos = (event.x_root, event.y_root)
        self.list_dragging = False
        self.drag_hover_index = self.list_press_index
        self.selected_index = self.list_press_index
        self._update_list_highlight()

    def _on_list_motion(self, event: tk.Event) -> None:
        if self.list_press_index is None or self.list_press_pos is None:
            return
        dx = event.x_root - self.list_press_pos[0]
        dy = event.y_root - self.list_press_pos[1]
        distance = math.hypot(dx, dy)
        if not self.list_dragging and distance >= self.drag_threshold:
            self.list_dragging = True
            self._set_status("开始拖拽（列表模式）")
        if not self.list_dragging:
            return

        target = self._list_index_from_pointer()
        if target is None:
            return
        if target != self.drag_hover_index:
            self.drag_hover_index = target
            self._update_list_highlight()
            self._set_status(f"拖拽目标位置: {target + 1}", throttle_ms=80)

    def _on_list_release(self, _event: tk.Event) -> None:
        if self.list_press_index is None:
            return
        target = self._list_index_from_pointer()
        if target is None:
            target = self.list_press_index
        source = self.list_press_index

        if self.list_dragging:
            self._reorder_by_indices(source, target)
        else:
            self.selected_index = source
            self._update_list_highlight()

        self.list_press_index = None
        self.list_press_pos = None
        self.list_dragging = False
        self.drag_hover_index = None
        self._update_list_highlight()

    def _list_index_from_pointer(self) -> int | None:
        pointer_widget = self.root.winfo_containing(
            self.root.winfo_pointerx(), self.root.winfo_pointery()
        )
        return self._list_index_from_widget(pointer_widget)

    def _list_index_from_widget(self, widget: tk.Widget | None) -> int | None:
        current = widget
        while current is not None and current is not self.list_inner:
            if hasattr(current, "_list_index"):
                return getattr(current, "_list_index")
            current = current.master
        return None

    def _on_grid_press(self, event: tk.Event) -> None:
        index = self._grid_index_from_widget(event.widget)
        if index is None:
            return
        self.grid_press_index = index
        self.grid_press_pos = (event.x_root, event.y_root)
        self.grid_dragging = False
        self.drag_hover_index = index
        self.selected_index = index
        self._update_grid_highlight()

    def _on_grid_motion(self, event: tk.Event) -> None:
        if self.grid_press_index is None or self.grid_press_pos is None:
            return
        dx = event.x_root - self.grid_press_pos[0]
        dy = event.y_root - self.grid_press_pos[1]
        distance = math.hypot(dx, dy)
        if not self.grid_dragging and distance >= self.drag_threshold:
            self.grid_dragging = True
            self._set_status("开始拖拽（图片模式）")
        if not self.grid_dragging:
            return

        target = self._grid_index_from_pointer()
        if target is not None and target != self.drag_hover_index:
            self.drag_hover_index = target
            self._update_grid_highlight()
            self._set_status(f"拖拽目标位置: {target + 1}", throttle_ms=80)

    def _on_grid_release(self, _event: tk.Event) -> None:
        if self.grid_press_index is None:
            return
        source = self.grid_press_index
        target = self._grid_index_from_pointer()
        if target is None:
            target = source

        if self.grid_dragging:
            self._reorder_by_indices(source, target)
        else:
            self.selected_index = source
            self._update_grid_highlight()

        self.grid_press_index = None
        self.grid_press_pos = None
        self.grid_dragging = False
        self.drag_hover_index = None
        self._update_grid_highlight()

    def _grid_index_from_pointer(self) -> int | None:
        pointer_widget = self.root.winfo_containing(
            self.root.winfo_pointerx(), self.root.winfo_pointery()
        )
        return self._grid_index_from_widget(pointer_widget)

    def _grid_index_from_widget(self, widget: tk.Widget | None) -> int | None:
        current = widget
        while current is not None and current is not self.grid_inner:
            if hasattr(current, "_grid_index"):
                return getattr(current, "_grid_index")
            current = current.master
        return None

    def _is_dragging(self) -> bool:
        return self.list_dragging or self.grid_dragging

    def _reorder_list_widgets_inplace(self, source: int, target: int) -> bool:
        if len(self.list_rows) != len(self.items):
            return False
        ordered_rows = [self.list_rows[i] for i in sorted(self.list_rows.keys())]
        moved = ordered_rows.pop(source)
        ordered_rows.insert(target, moved)

        self.list_rows.clear()
        for idx, widgets in enumerate(ordered_rows):
            row, text, separator = widgets
            row.pack_forget()
            row.pack(fill=tk.X, expand=True)

            source_name = "目录" if self.items[idx].source == "directory" else "手动"
            text.configure(text=f"{idx + 1:03d}. [{source_name}] {self.items[idx].path}")
            for widget in (row, text, separator):
                setattr(widget, "_list_index", idx)
            self.list_rows[idx] = widgets

        self._update_list_highlight()
        return True

    def _reorder_grid_widgets_inplace(self, source: int, target: int) -> bool:
        if len(self.grid_cells) != len(self.items):
            return False
        ordered_cells = [self.grid_cells[i] for i in sorted(self.grid_cells.keys())]
        moved = ordered_cells.pop(source)
        ordered_cells.insert(target, moved)

        self.grid_cells.clear()
        for idx, widgets in enumerate(ordered_cells):
            cell, image_label, text_label = widgets
            row = idx // self.grid_columns
            col = idx % self.grid_columns
            cell.grid_configure(row=row, column=col)
            for widget in (cell, image_label, text_label):
                setattr(widget, "_grid_index", idx)
            name = Path(self.items[idx].path).name
            short_name = name if len(name) <= 24 else f"{name[:21]}..."
            text_label.configure(text=short_name)
            self.grid_cells[idx] = widgets

        self._update_grid_highlight()
        return True

    def _reorder_by_indices(self, source: int, target: int) -> None:
        if source < 0 or target < 0 or source >= len(self.items) or target >= len(self.items):
            return
        if source == target:
            self.selected_index = target
            self._refresh_current_view()
            return

        moved_item = self.items.pop(source)
        self.items.insert(target, moved_item)
        self.selected_index = target
        current_view = self.view_mode.get()
        if current_view == "list":
            updated = self._reorder_list_widgets_inplace(source, target)
            self.grid_dirty = True
            if not updated:
                self.list_dirty = True
                self._refresh_current_view()
        else:
            updated = self._reorder_grid_widgets_inplace(source, target)
            self.list_dirty = True
            if not updated:
                self.grid_dirty = True
                self._refresh_current_view()

    def on_import_dir(self) -> None:
        dir_path = filedialog.askdirectory(title="选择图片目录")
        if not dir_path:
            return
        try:
            self.items = scan_images_from_dir(dir_path)
        except Image2PDFError as exc:
            messagebox.showerror("导入失败", str(exc))
            return
        self.selected_index = 0 if self.items else None
        self._mark_dirty(all_views=True)
        self._refresh_current_view()
        self._set_status(f"目录导入完成，共 {len(self.items)} 张。")

    def on_add_files(self) -> None:
        paths = filedialog.askopenfilenames(
            title="选择图片", filetypes=[("Image files", "*.webp *.jpg *.jpeg *.png")]
        )
        if paths:
            self._append_paths_with_filter(list(paths))

    def _current_selected_index(self) -> int | None:
        return self.selected_index

    def on_remove_selected(self) -> None:
        idx = self._current_selected_index()
        if idx is None:
            return
        del self.items[idx]
        if not self.items:
            self.selected_index = None
        else:
            self.selected_index = min(idx, len(self.items) - 1)
        self._mark_dirty(all_views=True)
        self._refresh_current_view()

    def on_move(self, direction: str) -> None:
        idx = self._current_selected_index()
        if idx is None:
            return
        if direction == "up":
            target = idx - 1
        elif direction == "down":
            target = idx + 1
        else:
            return
        if target < 0 or target >= len(self.items):
            return
        self._reorder_by_indices(idx, target)

    def on_clear(self) -> None:
        self.items = []
        self.selected_index = None
        self.thumb_cache.clear()
        self._mark_dirty(all_views=True)
        self._refresh_current_view()

    def on_pick_cover_image(self) -> None:
        path = filedialog.askopenfilename(
            title="选择封面图片", filetypes=[("Image files", "*.webp *.jpg *.jpeg *.png")]
        )
        if path:
            self.cover_image_path.set(path)

    def on_pick_output(self) -> None:
        path = filedialog.asksaveasfilename(
            title="保存 PDF",
            defaultextension=".pdf",
            filetypes=[("PDF files", "*.pdf")],
            initialfile=Path(self.output_path.get()).name or "output.pdf",
        )
        if path:
            self.output_path.set(path)

    def _read_cover_config(self) -> CoverConfig:
        return CoverConfig(
            mode=self.cover_mode.get(),  # type: ignore[arg-type]
            image_path=self.cover_image_path.get().strip() or None,
            title=self.cover_title.get(),
            author=self.cover_author.get(),
            note=self.note_entry.get("1.0", tk.END).strip(),
        )

    def on_export(self) -> None:
        output = self.output_path.get().strip()
        if not output:
            messagebox.showerror("导出失败", "请先设置输出路径")
            return
        cover_config = self._read_cover_config()
        try:
            cover, filtered_items = apply_cover_mode(self.items, cover_config)
            pages = compose_pages(cover, filtered_items)
            out_path = Path(output)
            conflict_strategy = self._choose_conflict_strategy(out_path)
            if conflict_strategy is None:
                return
            options = ExportOptions(
                pdf_name=out_path.name,
                output_dir=str(out_path.parent),
                page_size="A4",
                conflict_strategy=conflict_strategy,
            )
            result = export_pdf(pages, options)
            messagebox.showinfo("导出成功", f"PDF 已生成:\n{result}")
            self._set_status(f"导出成功: {result}")
        except Image2PDFError as exc:
            messagebox.showerror("导出失败", str(exc))
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("导出失败", f"未知错误: {exc}")

    def _choose_conflict_strategy(self, out_path: Path) -> str | None:
        if not out_path.exists():
            return "rename"
        user_choice = messagebox.askyesnocancel(
            "文件已存在",
            (
                f"目标文件已存在:\n{out_path}\n\n"
                "选择“是”将直接覆盖；\n"
                "选择“否”将自动重命名为 xxx(1).pdf；\n"
                "选择“取消”终止导出。"
            ),
            icon=messagebox.WARNING,
        )
        if user_choice is None:
            return None
        return "overwrite" if user_choice else "rename"

    def _on_grid_inner_configure(self, _event: tk.Event) -> None:
        self.grid_canvas.configure(scrollregion=self.grid_canvas.bbox("all"))

    def _on_grid_canvas_configure(self, event: tk.Event) -> None:
        self.grid_canvas.itemconfigure(self.grid_window, width=event.width)
        new_columns = max(1, event.width // self.grid_cell_min_width)
        if new_columns != self.grid_columns:
            self.grid_columns = new_columns
            self.grid_dirty = True
            if self.view_mode.get() == "grid":
                self._refresh_current_view()

    def _on_list_inner_configure(self, _event: tk.Event) -> None:
        self.list_canvas.configure(scrollregion=self.list_canvas.bbox("all"))

    def _on_list_canvas_configure(self, event: tk.Event) -> None:
        self.list_canvas.itemconfigure(self.list_window, width=event.width)

    def _on_mousewheel(self, event: tk.Event) -> str | None:
        pointer_widget = self.root.winfo_containing(
            self.root.winfo_pointerx(), self.root.winfo_pointery()
        )
        target_canvas: tk.Canvas | None = None
        if self._is_descendant(pointer_widget, self.list_container):
            target_canvas = self.list_canvas
        elif self._is_descendant(pointer_widget, self.grid_container):
            target_canvas = self.grid_canvas
        else:
            return None

        if hasattr(event, "num") and event.num in (4, 5):
            step = -1 if event.num == 4 else 1
            target_canvas.yview_scroll(step, "units")
            return "break"

        delta = getattr(event, "delta", 0)
        if delta == 0:
            return None
        step = -int(delta / 120) if abs(delta) >= 120 else (-1 if delta > 0 else 1)
        target_canvas.yview_scroll(step, "units")
        return "break"

    def _is_descendant(self, widget: tk.Widget | None, ancestor: tk.Widget) -> bool:
        current = widget
        while current is not None:
            if current is ancestor:
                return True
            current = current.master
        return False


def _enable_windows_dpi_awareness() -> None:
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
        return
    except Exception:
        pass
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


def launch_gui() -> None:
    _enable_windows_dpi_awareness()
    if HAS_DND and TkinterDnD is not None:
        root = TkinterDnD.Tk()
    else:
        root = tk.Tk()
    Image2PDFApp(root)
    root.mainloop()

