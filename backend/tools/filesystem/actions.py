from __future__ import annotations
import os
import shutil
from pathlib import Path
from typing import Any, Dict, List
from ..common import _ok, _err

_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".tiff"}

def _read_file(a: Dict[str, Any]) -> Dict[str, Any]:
    path = a.get("path")
    if not path:
        return _err("read: 'path' required")
    p = Path(path).expanduser()
    if not p.exists():
        return _err(f"not found: {p}")
    if p.is_dir():
        return _err(f"is a directory: {p}")
    text = p.read_text(errors="replace")
    maxc = int(a.get("max_chars") or 20000)
    truncated = len(text) > maxc
    return _ok(path=str(p), content=text[:maxc], truncated=truncated)

def _write_file(a: Dict[str, Any]) -> Dict[str, Any]:
    path = a.get("path")
    if not path:
        return _err("write: 'path' required")
    p = Path(path).expanduser()
    p.parent.mkdir(parents=True, exist_ok=True)
    mode = "a" if a.get("append") else "w"
    p.write_text(a.get("content", ""))
    return _ok(path=str(p), bytes=p.stat().st_size, mode=mode)

def _list_dir(a: Dict[str, Any]) -> Dict[str, Any]:
    path = a.get("path") or "."
    p = Path(path).expanduser()
    if not p.exists():
        return _err(f"not found: {p}")
    items: List[Dict[str, Any]] = []
    for child in sorted(p.iterdir(), key=lambda x: x.name.lower()):
        try:
            items.append(
                {
                    "name": child.name,
                    "dir": child.is_dir(),
                    "size": child.stat().st_size if child.is_file() else None,
                }
            )
        except Exception:
            items.append({"name": child.name, "dir": child.is_dir(), "size": None})
    return _ok(path=str(p), items=items)

def _search(a: Dict[str, Any]) -> Dict[str, Any]:
    root = Path(a.get("path") or "~").expanduser()
    pattern = (a.get("pattern") or "").lower()
    limit = int(a.get("limit") or 100)
    results: List[str] = []
    for dirpath, _dirs, files in os.walk(root):
        for f in files:
            if pattern in f.lower():
                results.append(os.path.join(dirpath, f))
                if len(results) >= limit:
                    return _ok(path=str(root), matches=results, truncated=True)
    return _ok(path=str(root), matches=results)

def _move(a: Dict[str, Any]) -> Dict[str, Any]:
    src, dst = a.get("src"), a.get("dst")
    if not src or not dst:
        return _err("move: 'src' and 'dst' required")
    s, d = Path(src).expanduser(), Path(dst).expanduser()
    if not s.exists():
        return _err(f"not found: {s}")
    d.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(s), str(d))
    return _ok(src=str(s), dst=str(d))

def _image_read(a: Dict[str, Any]) -> Dict[str, Any]:
    """Decode an image file and report its metadata (size, mode, format,
    dominant colours). No vision model required - purely structural info."""
    path = a.get("path")
    if not path:
        return _err("image_read: 'path' required")
    p = Path(path).expanduser()
    if not p.exists():
        return _err(f"not found: {p}")
    if p.suffix.lower() not in _IMAGE_EXTS:
        return _err(f"not an image: {p.suffix}")
    try:
        from PIL import Image, ImageStat

        with Image.open(p) as im:
            im.load()
            info = {
                "path": str(p),
                "format": im.format,
                "mode": im.mode,
                "size": {"width": im.width, "height": im.height},
                "size_bytes": p.stat().st_size,
            }
            # Dominant colours from a downscaled quantized copy.
            try:
                small = im.convert("RGB").resize((40, 40))
                quant = small.quantize(colors=8, method=Image.MEDIANCUT)
                palette = quant.getpalette()
                counts = quant.getcolors(1600)
                counts.sort(reverse=True)
                top = []
                for cnt, idx in counts[:5]:
                    base = idx * 3
                    top.append({
                        "count": int(cnt),
                        "color": [palette[base], palette[base + 1], palette[base + 2]],
                    })
                info["top_colors"] = top
            except Exception:
                pass
            return _ok(**info)
    except Exception as e:
        return _err(f"image_read: {e}")

def _pdf_read(a: Dict[str, Any]) -> Dict[str, Any]:
    """Extract text from a PDF file (page by page). Returns text per page
    plus a combined preview. No OCR - only embedded text is extracted."""
    path = a.get("path")
    if not path:
        return _err("pdf_read: 'path' required")
    p = Path(path).expanduser()
    if not p.exists():
        return _err(f"not found: {p}")
    if p.suffix.lower() != ".pdf":
        return _err(f"not a PDF: {p.suffix}")
    try:
        import pypdf

        reader = pypdf.PdfReader(str(p))
        pages = []
        for i, page in enumerate(reader.pages):
            try:
                txt = page.extract_text() or ""
            except Exception:
                txt = ""
            pages.append({"page": i + 1, "chars": len(txt), "text": txt[:4000]})
        combined = "\n".join(pg["text"] for pg in pages)
        maxc = int(a.get("max_chars") or 8000)
        truncated = len(combined) > maxc
        return _ok(path=str(p), pages=len(pages),
                   preview=combined[:maxc], truncated=truncated,
                   total_chars=len(combined))
    except Exception as e:
        return _err(f"pdf_read: {e}")
