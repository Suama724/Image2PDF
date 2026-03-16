# Warning: This project is fully AI-developed.


# Image2PDF Studio

一个基于 Python 的图片合并 PDF 工具，支持 **图形界面（GUI）** 与 **命令行（CLI）**。

可将扫描件、漫画页、学习资料截图、产品图集等图片快速整理为单个 PDF 文件。

## 环境要求

- Python 3.10+
- Windows / macOS / Linux

## 安装

```bash
python -m pip install -r requirements.txt
```

## 快速开始

### 启动 GUI

```bash
python main.py --gui
```

> 如果外部拖拽导入不可用，请确认 `tkinterdnd2` 安装成功。

### 命令行使用

#### 从目录导入并导出

```bash
python main.py --from-dir "D:/images" --cover-mode first --output "D:/out/book.pdf"
```

#### 手动添加文件 + 文字封面

```bash
python main.py --add "D:/a.png" "D:/b.jpg" --cover-mode text --cover-title "样例" --cover-author "Alice" --cover-note "备注" --on-conflict rename --output "D:/out/book.pdf"
```

#### 使用指定图片作为封面

```bash
python main.py --from-dir "D:/images" --cover-mode image --cover-image "D:/cover.png" --output "D:/out/book.pdf"
```

## CLI 参数速览

| 参数 | 说明 |
|---|---|
| `--from-dir` | 从目录导入图片（按文件名排序） |
| `--add` | 手动添加图片路径，可重复使用 |
| `--cover-mode` | 封面模式：`first` / `image` / `text` |
| `--cover-image` | 封面图片路径（`cover-mode=image` 时使用） |
| `--cover-title` | 文字封面标题 |
| `--cover-author` | 文字封面作者 |
| `--cover-note` | 文字封面备注 |
| `--font-path` | 文字封面字体文件路径（可选） |
| `--output` | 输出 PDF 路径 |
| `--on-conflict` | 冲突策略：`rename` / `overwrite` / `error` |
| `--gui` | 启动 GUI（忽略其他业务参数） |

## 常见问题

### 1. 拖拽导入不生效

- 检查是否安装 `tkinterdnd2`
- 若是系统权限差异（管理员/非管理员）导致，尽量保持同级权限运行

### 2. 中文文字封面显示异常

- 通过 `--font-path` 指定可用中文字体（如 `msyh.ttc`）
- 或在 GUI 中使用系统自带 CJK 字体环境

### 3. 导出失败提示文件冲突

- 使用 `--on-conflict rename` 自动重命名，避免覆盖旧文件

## License

MIT
