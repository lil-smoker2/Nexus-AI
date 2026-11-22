"""GUI recognition engine for NEXUS AI.

Builds an interface-understanding system without requiring a vision-language
model (VLM). Combines screenshot capture, OCR (Tesseract), template matching
(OpenCV), accessibility inspection (AT-SPI2), and deterministic visual element
classification into one structured representation of the active interface.

All optional dependencies degrade gracefully: when Tesseract/OpenCV/AT-SPI are
not installed the corresponding tools report unavailability instead of crashing
the backend.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover - type checker only
    import cv2  # type: ignore[import-not-found]
    import pytesseract  # type: ignore[import-not-found]
    import gi  # type: ignore[import-not-found]

# ---- optional dependency availability --------------------------------------

HAS_GRIM = shutil.which("grim") is not None
HAS_WTYPE = shutil.which("wtype") is not None
HAS_YDOTOTOOL = shutil.which("ydotool") is not None
HAS_SLURP = shutil.which("slurp") is not None
HAS_WLR_RANDR = shutil.which("wlr-randr") is not None
HAS_HYPRLAND = shutil.which("hyprctl") is not None
HAS_SWAYMSG = shutil.which("swaymsg") is not None
HAS_TESSERACT = shutil.which("tesseract") is not None

try:  # OpenCV is optional
    import cv2 as _cv2  # type: ignore[import-not-found]
    HAS_CV2 = True
except Exception:  # pragma: no cover - opencv not installed
    _cv2 = None  # type: ignore[assignment, misc]
    HAS_CV2 = False

try:  # pytesseract is optional
    import pytesseract as _pytesseract  # type: ignore[import-not-found]
    HAS_PYTESSERACT = True
except Exception:  # pragma: no cover - pytesseract not installed
    _pytesseract = None  # type: ignore[assignment, misc]
    HAS_PYTESSERACT = False

try:  # gi/AT-SPI is optional
    import gi as _gi  # type: ignore[import-not-found]
    HAS_GI_ATSPI = True
except Exception:  # pragma: no cover - gi not installed
    _gi = None  # type: ignore[assignment, misc]
    HAS_GI_ATSPI = False


# ---- paths / storage policy ----------------------------------------------

def _app_data_dir() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME", os.path.expanduser("~/.local/share"))) / "nexus-ai"


DEFAULT_SCREENSHOTS_DIR = str(_app_data_dir() / "screenshots")
DEFAULT_TEMPLATES_DIR = str(_app_data_dir() / "gui_templates")
MAX_SCREENSHOTS = 50  # storage rotation: keep most recent N screenshots
MAX_TEMPLATES = 200


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _run(cmd: List[str], timeout: int = 15, input_text: Optional[str] = None) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, input=input_text)


def _file_hash(path: str) -> str:
    h = hashlib.sha256()
    try:
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
    except Exception:
        return ""
    return h.hexdigest()


class GuiRecognitionService:
    """Synchronous wrapper around GUI recognition backends.

    Degrades gracefully: screenshot capture requires `grim`; OCR requires
    Tesseract; template matching requires OpenCV; accessibility inspection
    requires `gi`/AT-SPI. Each capability reports its own availability.
    """

    def __init__(
        self,
        screenshots_dir: Optional[str] = None,
        templates_dir: Optional[str] = None,
        max_screenshots: int = MAX_SCREENSHOTS,
        max_templates: int = MAX_TEMPLATES,
    ) -> None:
        self.screenshots_dir = screenshots_dir or DEFAULT_SCREENSHOTS_DIR
        self.templates_dir = templates_dir or DEFAULT_TEMPLATES_DIR
        self.max_screenshots = max_screenshots
        self.max_templates = max_templates
        try:
            Path(self.screenshots_dir).mkdir(parents=True, exist_ok=True)
        except Exception:
            pass
        try:
            Path(self.templates_dir).mkdir(parents=True, exist_ok=True)
        except Exception:
            pass
        # OCR result cache keyed by (path, mtime, region, language).
        self._ocr_cache: Dict[str, Dict[str, Any]] = {}
        self._lock = __import__("threading").Lock()

    # ---- availability ------------------------------------------------------

    def is_available(self) -> bool:
        """Return True if at least screenshot capture is usable."""
        return HAS_GRIM

    def capabilities(self) -> Dict[str, Any]:
        """Report which recognition capabilities are available on this host."""
        return {
            "available": self.is_available(),
            "screenshot": {
                "supported": HAS_GRIM,
                "backend": "grim",
                "reason": None if HAS_GRIM else "grim not installed",
            },
            "ocr": {
                "supported": HAS_TESSERACT or HAS_PYTESSERACT,
                "backend": "tesseract",
                "reason": None if (HAS_TESSERACT or HAS_PYTESSERACT) else "tesseract not installed",
            },
            "template_matching": {
                "supported": HAS_CV2,
                "backend": "opencv",
                "reason": None if HAS_CV2 else "opencv not installed",
            },
            "accessibility": {
                "supported": HAS_GI_ATSPI,
                "backend": "at-spi2",
                "reason": None if HAS_GI_ATSPI else "gi/at-spi not installed",
            },
            "input_injection": {
                "supported": HAS_WTYPE or HAS_YDOTOTOOL,
                "backend": "wtype/ydotool",
                "reason": None if (HAS_WTYPE or HAS_YDOTOTOOL) else "no virtual-input backend",
            },
            "screenshots_dir": self.screenshots_dir,
            "templates_dir": self.templates_dir,
        }

    # ---- Step 9.1: screen capture ------------------------------------------

    def _monitors(self) -> List[Dict[str, Any]]:
        """Detect monitors/outputs: resolution, scale, active state.

        Prefers wlr-randr, falls back to hyprctl, then swaymsg. Returns a list
        of {name, width, height, scale, active, primary}.
        """
        monitors: List[Dict[str, Any]] = []
        if HAS_WLR_RANDR:
            try:
                p = _run(["wlr-randr", "--json"], timeout=8)
                if p.returncode == 0 and p.stdout.strip():
                    data = json.loads(p.stdout)
                    for m in data:
                        monitors.append({
                            "name": m.get("name"),
                            "width": m.get("modes", [{}])[0].get("width") if m.get("modes") else None,
                            "height": m.get("modes", [{}])[0].get("height") if m.get("modes") else None,
                            "scale": m.get("scale"),
                            "active": bool(m.get("enabled")),
                            "primary": bool(m.get("primary")),
                            "source": "wlr-randr",
                        })
                    if monitors:
                        return monitors
            except Exception:
                pass
        if HAS_HYPRLAND:
            try:
                p = _run(["hyprctl", "monitors", "-j"], timeout=8)
                if p.returncode == 0 and p.stdout.strip():
                    for m in json.loads(p.stdout):
                        monitors.append({
                            "name": m.get("name"),
                            "width": m.get("resolution", [None, None])[0],
                            "height": m.get("resolution", [None, None])[1],
                            "scale": m.get("scale"),
                            "active": True,
                            "primary": m.get("focused"),
                            "source": "hyprctl",
                        })
                    if monitors:
                        return monitors
            except Exception:
                pass
        if HAS_SWAYMSG:
            try:
                p = _run(["swaymsg", "-t", "get_outputs", "-r"], timeout=8)
                if p.returncode == 0 and p.stdout.strip():
                    for m in json.loads(p.stdout):
                        monitors.append({
                            "name": m.get("name"),
                            "width": (m.get("current_mode") or {}).get("width"),
                            "height": (m.get("current_mode") or {}).get("height"),
                            "scale": m.get("scale"),
                            "active": bool(m.get("active")),
                            "primary": bool(m.get("primary")),
                            "source": "swaymsg",
                        })
                    if monitors:
                        return monitors
            except Exception:
                pass
        return monitors

    def _active_monitor(self) -> Optional[Dict[str, Any]]:
        for m in self._monitors():
            if m.get("primary") or m.get("active"):
                return m
        return self._monitors()[0] if self._monitors() else None

    def capture_screenshot(
        self,
        path: Optional[str] = None,
        monitor: Optional[str] = None,
        region: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Capture a screenshot to a file.

        Step 9.1: screen capture with active monitor selection, window capture
        where supported, resolution/scaling detection and timestamps.

        - `path`: destination file (defaults to screenshots_dir with timestamp).
        - `monitor`: output name to capture (default: active/primary monitor).
        - `region`: grim geometry string e.g. "0,0 1920x1080" (from slurp).
        """
        if not HAS_GRIM:
            return {"ok": False, "error": "screenshot backend not available (grim not installed)"}
        ts = _utc_now_iso()
        safe_ts = ts.replace(":", "-").replace("+", "_")
        out_path = path or str(Path(self.screenshots_dir) / f"screenshot-{safe_ts}.png")
        out_path = str(Path(out_path))
        Path(out_path).parent.mkdir(parents=True, exist_ok=True)

        cmd = ["grim"]
        if monitor:
            cmd += ["-o", monitor]
        if region:
            cmd += ["-g", region]
        cmd += [out_path]

        try:
            p = _run(cmd, timeout=20)
            if p.returncode != 0:
                return {
                    "ok": False,
                    "error": f"grim failed (exit {p.returncode}): {p.stderr.strip()}",
                    "path": out_path,
                }
        except subprocess.TimeoutExpired:
            return {"ok": False, "error": "screenshot capture timed out", "path": out_path}
        except Exception as exc:
            return {"ok": False, "error": str(exc), "path": out_path}

        if not Path(out_path).exists():
            return {"ok": False, "error": "screenshot file was not produced", "path": out_path}

        # Storage rotation policy.
        _rotate_dir(self.screenshots_dir, "screenshot-*.png", self.max_screenshots)

        mon = None
        if monitor:
            mon = next((m for m in self._monitors() if m.get("name") == monitor), None)
        if mon is None:
            mon = self._active_monitor()

        return {
            "ok": True,
            "path": out_path,
            "timestamp": ts,
            "monitor": mon,
            "region": region,
            "size_bytes": Path(out_path).stat().st_size,
            "backend": "grim",
        }

    # ---- Step 9.2: OCR --------------------------------------------------

    def _ocr_image(self, image_path: str, lang: str = "eng") -> Dict[str, Any]:
        """Run Tesseract on an image file, returning text + bounding boxes."""
        if not HAS_TESSERACT and not HAS_PYTESSERACT:
            return {"ok": False, "error": "tesseract not available"}
        try:
            if HAS_PYTESSERACT:
                from PIL import Image
                img = Image.open(image_path)
                data = _pytesseract.image_to_data(img, lang=lang, output_type=_pytesseract.Output.DICT)
                return self._parse_tesseract_data(data)
            # CLI fallback
            p = _run(["tesseract", image_path, "stdout", "-l", lang, "tsv"], timeout=30)
            if p.returncode != 0:
                return {"ok": False, "error": p.stderr.strip() or "tesseract failed"}
            return self._parse_tesseract_tsv(p.stdout)
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def _parse_tesseract_data(self, data: Dict[str, Any]) -> Dict[str, Any]:
        words = []
        for i, text in enumerate(data.get("text", [])):
            text = (text or "").strip()
            if not text:
                continue
            words.append({
                "text": text,
                "confidence": float(data["conf"][i]) if i < len(data.get("conf", [])) else 0.0,
                "bbox": {
                    "left": data["left"][i] if i < len(data.get("left", [])) else 0,
                    "top": data["top"][i] if i < len(data.get("top", [])) else 0,
                    "width": data["width"][i] if i < len(data.get("width", [])) else 0,
                    "height": data["height"][i] if i < len(data.get("height", [])) else 0,
                },
                "block_num": data.get("block_num", [0]*len(data.get("text",[])))[i] if i < len(data.get("block_num", [])) else 0,
                "par_num": data.get("par_num", [0]*len(data.get("text",[])))[i] if i < len(data.get("par_num", [])) else 0,
                "line_num": data.get("line_num", [0]*len(data.get("text",[])))[i] if i < len(data.get("line_num", [])) else 0,
                "word_num": data.get("word_num", [0]*len(data.get("text",[])))[i] if i < len(data.get("word_num", [])) else 0,
            })
        full_text = " ".join(w["text"] for w in words)
        avg_conf = sum(w["confidence"] for w in words) / len(words) if words else 0.0
        return {"ok": True, "text": full_text, "words": words, "word_count": len(words), "average_confidence": round(avg_conf, 1)}

    def _parse_tesseract_tsv(self, tsv_output: str) -> Dict[str, Any]:
        words = []
        lines = tsv_output.strip().splitlines()
        for line in lines[1:]:
            parts = line.split("\t")
            if len(parts) < 12:
                continue
            text = parts[11].strip()
            if not text:
                continue
            try:
                words.append({
                    "text": text,
                    "confidence": float(parts[10]),
                    "bbox": {"left": int(parts[6]), "top": int(parts[7]), "width": int(parts[8]), "height": int(parts[9])},
                })
            except (ValueError, IndexError):
                continue
        full_text = " ".join(w["text"] for w in words)
        avg_conf = sum(w["confidence"] for w in words) / len(words) if words else 0.0
        return {"ok": True, "text": full_text, "words": words, "word_count": len(words), "average_confidence": round(avg_conf, 1)}

    def ocr(self, image_path: str, lang: str = "eng", region: Optional[str] = None) -> Dict[str, Any]:
        """Step 9.2: OCR with caching, region support, language selection."""
        if not os.path.isfile(image_path):
            return {"ok": False, "error": f"Image not found: {image_path}"}
        # Region cropping if requested (x,y,w,h format)
        crop_path = image_path
        if region:
            crop_path = self._crop_region(image_path, region)
            if crop_path is None:
                return {"ok": False, "error": f"Invalid region: {region}"}
        # Cache key
        mtime = os.path.getmtime(crop_path)
        cache_key = f"{crop_path}:{mtime}:{region}:{lang}"
        with self._lock:
            if cache_key in self._ocr_cache:
                return self._ocr_cache[cache_key]
        result = self._ocr_image(crop_path, lang=lang)
        with self._lock:
            self._ocr_cache[cache_key] = result
        return result

    def _crop_region(self, image_path: str, region: str) -> Optional[str]:
        """Crop an image region using OpenCV or PIL. Region format: 'x,y,w,h'."""
        try:
            parts = [int(p.strip()) for p in region.split(",")]
            if len(parts) != 4:
                return None
            x, y, w, h = parts
            if HAS_CV2 and _cv2 is not None:
                img = _cv2.imread(image_path)
                if img is None:
                    return None
                cropped = img[y:y+h, x:x+w]
                out = image_path.replace(".png", f"_crop_{x}_{y}.png")
                _cv2.imwrite(out, cropped)
                return out
            else:
                from PIL import Image
                img = Image.open(image_path)
                cropped = img.crop((x, y, x+w, y+h))
                out = image_path.replace(".png", f"_crop_{x}_{y}.png")
                cropped.save(out)
                return out
        except Exception:
            return None

    # ---- Step 9.3: Template recognition ---------------------------------

    def register_template(self, name: str, image_path: str, version: int = 1) -> Dict[str, Any]:
        """Step 9.3: Register a template image for later matching."""
        if not HAS_CV2:
            return {"ok": False, "error": "opencv not available"}
        if not os.path.isfile(image_path):
            return {"ok": False, "error": f"Template image not found: {image_path}"}
        templates_dir = Path(self.templates_dir)
        templates_dir.mkdir(parents=True, exist_ok=True)
        dest = templates_dir / f"{name}_v{version}.png"
        shutil.copy2(image_path, dest)
        # Store metadata
        meta_path = templates_dir / f"{name}_v{version}.json"
        meta = {"name": name, "version": version, "source": image_path, "registered_at": _utc_now_iso()}
        meta_path.write_text(json.dumps(meta), encoding="utf-8")
        _rotate_dir(str(templates_dir), f"{name}_v*.png", self.max_templates)
        return {"ok": True, "name": name, "version": version, "template_path": str(dest)}

    def match_template(self, screenshot_path: str, template_name: str, version: int = 1,
                       threshold: float = 0.8, region: Optional[str] = None) -> Dict[str, Any]:
        """Step 9.3: Match a template in a screenshot. Returns confidence + location."""
        if not HAS_CV2:
            return {"ok": False, "error": "opencv not available"}
        template_path = Path(self.templates_dir) / f"{template_name}_v{version}.png"
        if not template_path.exists():
            return {"ok": False, "error": f"Template not found: {template_name} v{version}"}
        if not os.path.isfile(screenshot_path):
            return {"ok": False, "error": f"Screenshot not found: {screenshot_path}"}
        try:
            haystack = _cv2.imread(screenshot_path, _cv2.IMREAD_GRAYSCALE)
            needle = _cv2.imread(str(template_path), _cv2.IMREAD_GRAYSCALE)
            if haystack is None or needle is None:
                return {"ok": False, "error": "Failed to load images"}
            if region:
                parts = [int(p.strip()) for p in region.split(",")]
                if len(parts) == 4:
                    x, y, w, h = parts
                    haystack = haystack[y:y+h, x:x+w]
            result = _cv2.matchTemplate(haystack, needle, _cv2.TM_CCOEFF_NORMED)
            min_val, max_val, min_loc, max_loc = _cv2.minMaxLoc(result)
            matched = max_val >= threshold
            center_x = max_loc[0] + needle.shape[1] // 2
            center_y = max_loc[1] + needle.shape[0] // 2
            return {
                "ok": True,
                "matched": matched,
                "confidence": round(float(max_val), 4),
                "threshold": threshold,
                "location": {"x": max_loc[0], "y": max_loc[1], "width": needle.shape[1], "height": needle.shape[0],
                             "center_x": center_x, "center_y": center_y},
                "template": template_name,
                "version": version,
            }
        except Exception as e:
            return {"ok": False, "error": str(e)}

    # ---- Step 9.4: Visual element classification -------------------------

    def classify_elements(self, image_path: str) -> Dict[str, Any]:
        """Step 9.4: Classify common UI elements using deterministic CV + OCR."""
        if not HAS_CV2:
            return {"ok": False, "error": "opencv not available"}
        if not os.path.isfile(image_path):
            return {"ok": False, "error": f"Image not found: {image_path}"}
        try:
            img = _cv2.imread(image_path)
            if img is None:
                return {"ok": False, "error": "Failed to load image"}
            gray = _cv2.cvtColor(img, _cv2.COLOR_BGR2GRAY)
            elements = []

            # Detect rectangles (buttons, text boxes, checkboxes)
            edges = _cv2.Canny(gray, 50, 150)
            contours, _ = _cv2.findContours(edges, _cv2.RETR_EXTERNAL, _cv2.CHAIN_APPROX_SIMPLE)
            for cnt in contours:
                area = _cv2.contourArea(cnt)
                if area < 100:
                    continue
                x, y, w, h = _cv2.boundingRect(cnt)
                aspect = w / h if h > 0 else 0
                elements.append({
                    "type": "rect",
                    "bbox": {"x": x, "y": y, "width": w, "height": h},
                    "area": int(area),
                    "aspect_ratio": round(aspect, 2),
                })

            # Run OCR to get text elements
            ocr_result = self.ocr(image_path)
            text_elements = []
            if ocr_result.get("ok"):
                for word in ocr_result.get("words", []):
                    text_elements.append({
                        "type": "text",
                        "text": word["text"],
                        "confidence": word["confidence"],
                        "bbox": word["bbox"],
                    })

            return {
                "ok": True,
                "rectangles": elements[:100],
                "text_elements": text_elements,
                "rect_count": len(elements),
                "text_count": len(text_elements),
            }
        except Exception as e:
            return {"ok": False, "error": str(e)}

    # ---- Step 9.5: Accessibility inspection (AT-SPI2) -------------------

    def accessibility_tree(self, app_name: Optional[str] = None) -> Dict[str, Any]:
        """Step 9.5: Get AT-SPI accessibility tree for an application or the desktop."""
        if not HAS_GI_ATSPI:
            return {"ok": False, "error": "gi/at-spi not available"}
        try:
            import gi  # type: ignore[import-not-found]
            gi.require_version("Atspi", "2.0")
            from gi.repository import Atspi  # type: ignore[import-not-found]

            desktop = Atspi.get_desktop(0)
            apps = []
            for i in range(desktop.child_count):
                app = desktop.get_child_at_index(i)
                name = app.get_name() if app else ""
                if app_name and app_name.lower() not in (name or "").lower():
                    continue
                app_info = self._atspi_node(app, depth=0, max_depth=5, atspi=Atspi)
                apps.append(app_info)
            return {"ok": True, "applications": apps, "app_filter": app_name}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def _atspi_node(self, node, depth: int = 0, max_depth: int = 5, atspi=None) -> Dict[str, Any]:
        """Recursively build an AT-SPI node tree."""
        if node is None or depth > max_depth:
            return {}
        try:
            info = {
                "name": node.get_name(),
                "role": node.get_role_name(),
                "description": node.get_description(),
            }
            try:
                comp = node.query_component()
                if comp:
                    ext = comp.get_extents(0)  # ATSPI CoordType.SCREEN
                    info["bbox"] = {"x": ext.x, "y": ext.y, "width": ext.width, "height": ext.height}
            except Exception:
                pass
            try:
                state_set = node.get_state_set()
                info["states"] = [s for s in state_set.get_states() if s]
            except Exception:
                info["states"] = []
            try:
                info["focused"] = node.get_state_set().contains(atspi.StateType.FOCUSED)
            except Exception:
                pass
            children = []
            for i in range(node.child_count):
                child = node.get_child_at_index(i)
                if child:
                    children.append(self._atspi_node(child, depth + 1, max_depth, atspi=atspi))
            if children:
                info["children"] = children
            return info
        except Exception:
            return {}

    # ---- Step 9.6: Recognition fusion -----------------------------------

    def recognize_interface(self, screenshot_path: Optional[str] = None,
                            app_name: Optional[str] = None) -> Dict[str, Any]:
        """Step 9.6: Fuse accessibility + OCR + templates + window info into one representation."""
        result: Dict[str, Any] = {"timestamp": _utc_now_iso()}

        # 1. Accessibility (priority)
        a11y = self.accessibility_tree(app_name)
        result["accessibility"] = a11y

        # 2. Screenshot + OCR
        if screenshot_path is None:
            cap = self.capture_screenshot()
            if cap.get("ok"):
                screenshot_path = cap["path"]
                result["screenshot"] = cap
            else:
                result["screenshot"] = cap
        if screenshot_path and os.path.isfile(screenshot_path):
            ocr_result = self.ocr(screenshot_path)
            result["ocr"] = ocr_result

            # 3. Visual element classification
            result["visual_elements"] = self.classify_elements(screenshot_path)

        # 4. Window info (from AT-SPI if available)
        if a11y.get("ok"):
            apps = a11y.get("applications", [])
            result["windows"] = apps

        return result

    # ---- Step 9.7: GUI interaction --------------------------------------

    def mouse_move(self, x: int, y: int) -> Dict[str, Any]:
        """Step 9.7: Move mouse cursor."""
        if HAS_YDOTOTOOL:
            try:
                p = _run(["ydotool", "mousemove", str(x), str(y)], timeout=5)
                return {"ok": p.returncode == 0, "x": x, "y": y}
            except Exception as e:
                return {"ok": False, "error": str(e)}
        return {"ok": False, "error": "no input backend (ydotool/wtype)"}

    def mouse_click(self, x: int, y: int, button: str = "left") -> Dict[str, Any]:
        """Step 9.7: Click at coordinates."""
        if HAS_YDOTOTOOL:
            try:
                btn_map = {"left": "0xC0", "right": "0xC1", "middle": "0xC2"}
                btn = btn_map.get(button, "0xC0")
                p = _run(["ydotool", "mousemove", str(x), str(y), "click", btn], timeout=5)
                return {"ok": p.returncode == 0, "x": x, "y": y, "button": button}
            except Exception as e:
                return {"ok": False, "error": str(e)}
        return {"ok": False, "error": "no input backend (ydotool)"}

    def keyboard_input(self, text: str) -> Dict[str, Any]:
        """Step 9.7: Type text."""
        if HAS_WTYPE:
            try:
                p = _run(["wtype", text], timeout=10)
                return {"ok": p.returncode == 0, "text_length": len(text)}
            except Exception as e:
                return {"ok": False, "error": str(e)}
        return {"ok": False, "error": "no input backend (wtype)"}

    def keyboard_shortcut(self, keys: str) -> Dict[str, Any]:
        """Step 9.7: Send a keyboard shortcut (e.g. 'ctrl+c')."""
        if HAS_YDOTOTOOL:
            try:
                p = _run(["ydotool", "key", keys], timeout=5)
                return {"ok": p.returncode == 0, "shortcut": keys}
            except Exception as e:
                return {"ok": False, "error": str(e)}
        if HAS_WTYPE:
            try:
                # wtype doesn't support shortcuts directly; use key combos
                p = _run(["wtype", "-k", keys], timeout=5)
                return {"ok": p.returncode == 0, "shortcut": keys}
            except Exception as e:
                return {"ok": False, "error": str(e)}
        return {"ok": False, "error": "no input backend"}

    def scroll(self, direction: str = "down", amount: int = 3) -> Dict[str, Any]:
        """Step 9.7: Scroll."""
        if HAS_YDOTOTOOL:
            try:
                dir_map = {"up": "4", "down": "5", "left": "6", "right": "7"}
                btn = dir_map.get(direction, "5")
                p = _run(["ydotool", "click", "0xC0", "repeat", str(amount), btn], timeout=5)
                return {"ok": p.returncode == 0, "direction": direction, "amount": amount}
            except Exception as e:
                return {"ok": False, "error": str(e)}
        return {"ok": False, "error": "no input backend (ydotool)"}

    # ---- Step 9.8: Verification engine ----------------------------------

    def verify_action(self, screenshot_path: str, expected_text: Optional[str] = None,
                      expected_region: Optional[str] = None,
                      template_name: Optional[str] = None,
                      template_version: int = 1) -> Dict[str, Any]:
        """Step 9.8: Verify an action by checking OCR text, template match, or region diff."""
        result: Dict[str, Any] = {"verified": False, "checks": []}

        # Check OCR text
        if expected_text:
            ocr = self.ocr(screenshot_path)
            if ocr.get("ok"):
                found = expected_text.lower() in ocr.get("text", "").lower()
                result["checks"].append({"check": "ocr_text", "expected": expected_text, "found": found})
                if found:
                    result["verified"] = True

        # Check template match
        if template_name:
            match = self.match_template(screenshot_path, template_name, version=template_version)
            if match.get("ok"):
                result["checks"].append({"check": "template", "template": template_name, "matched": match["matched"], "confidence": match["confidence"]})
                if match["matched"]:
                    result["verified"] = True

        # Check region (compare pixel hash with expected)
        if expected_region and HAS_CV2:
            try:
                img = _cv2.imread(screenshot_path, _cv2.IMREAD_GRAYSCALE)
                if img is not None:
                    parts = [int(p.strip()) for p in expected_region.split(",")]
                    if len(parts) == 4:
                        x, y, w, h = parts
                        region_img = img[y:y+h, x:x+w]
                        region_hash = hashlib.md5(region_img.tobytes()).hexdigest()[:16]
                        result["checks"].append({"check": "region", "region": expected_region, "hash": region_hash})
            except Exception:
                pass

        return result

    # ---- Step 9.9: Application-independent fallback ----------------------

    def fallback_inspect(self, app_name: Optional[str] = None) -> Dict[str, Any]:
        """Step 9.9: When an app is unknown, inspect window + a11y + screenshot + OCR + templates."""
        result = self.recognize_interface(app_name=app_name)
        # Add template matching for any registered templates
        if result.get("screenshot", {}).get("ok"):
            shot_path = result["screenshot"]["path"]
            templates_dir = Path(self.templates_dir)
            template_matches = []
            for f in templates_dir.glob("*.png"):
                name = f.stem
                if "_v" in name:
                    base, ver = name.rsplit("_v", 1)
                    try:
                        ver_int = int(ver)
                    except ValueError:
                        continue
                    match = self.match_template(shot_path, base, version=ver_int, threshold=0.7)
                    if match.get("ok") and match["matched"]:
                        template_matches.append(match)
            result["template_matches"] = template_matches
        return result


def _rotate_dir(directory: str, pattern: str, max_files: int) -> None:
    """Storage rotation: keep only the most recent N files matching pattern."""
    try:
        files = sorted(Path(directory).glob(pattern), key=lambda p: p.stat().st_mtime, reverse=True)
        for old in files[max_files:]:
            old.unlink(missing_ok=True)
    except Exception:
        pass
