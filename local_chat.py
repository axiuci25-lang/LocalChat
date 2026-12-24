#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
LocalChat — 轻量本地大模型对话客户端（Windows / Python 标准库 tkinter）

- 直接驱动 llama.cpp 的 llama-server（自动复用 LM Studio 自带的 Vulkan 后端）
- 不需要 Electron，不需要额外装依赖；可打包成单文件 exe
- 多会话历史 / Markdown 渲染 / 重新生成 / 复制 / 上下文用量 / 图片对话 / 本地 OpenAI 兼容 API
"""

import base64
import ctypes
import http.client
import json
import os
import queue
import re
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from collections import deque
from datetime import datetime
from pathlib import Path

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

APP_NAME = "LocalChat"
APP_VERSION = "1.3.0"

# ------------------------------------------------------------------ 路径
# 源码运行：所有数据放脚本旁边
# exe 运行（PyInstaller onefile）：数据放 exe 旁边，只读资源（templates/assets）在 _MEIPASS 里
FROZEN = getattr(sys, "frozen", False)
if FROZEN:
    APP_DIR = Path(sys.executable).resolve().parent
    BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", APP_DIR))
else:
    APP_DIR = Path(__file__).resolve().parent
    BUNDLE_DIR = APP_DIR

SETTINGS_PATH = APP_DIR / "settings.json"
CHATS_DIR = APP_DIR / "chats"
LOG_PATH = APP_DIR / "server.log"
USER_TEMPLATES_DIR = APP_DIR / "templates"          # 用户可放自己的模板（优先）
TEMPLATES_DIR = BUNDLE_DIR / "templates"            # 内置模板


def resource_path(rel: str) -> Path:
    return BUNDLE_DIR / rel


HOME = Path.home()
DEFAULT_MODEL_DIR = HOME / ".lmstudio" / "models"
LMSTUDIO_BACKENDS_DIR = HOME / ".lmstudio" / "extensions" / "backends"

FONT_UI = "Microsoft YaHei UI"
FONT_MONO = "Cascadia Mono"

# 深色配色
C = {
    "bg": "#15161b",
    "panel": "#1c1e25",
    "sess_bg": "#181a21",
    "panel2": "#232630",
    "input": "#242733",
    "border": "#333747",
    "fg": "#e7e9f0",
    "muted": "#8a90a2",
    "accent": "#5b8cff",
    "accent_dark": "#3d6fe0",
    "green": "#4cc38a",
    "red": "#ef6b6b",
    "yellow": "#e5c07b",
    "chat_bg": "#111217",
    "user": "#7cc4ff",
    "bot": "#86e0a8",
    "think": "#7d8398",
    "sys": "#c8a96b",
}

DEFAULTS = {
    "model": "",
    "model_path": "",
    "context": "8192",
    "port": "8080",
    "gpu_layers": "99",
    "threads": "0",
    "temp": "0.7",
    "top_p": "0.95",
    "max_tokens": "2048",
    "system_prompt": "",
    "thinking": False,
    "vision": True,
    "show_reasoning": True,
    "server_exe": "",
    "model_dirs": [str(DEFAULT_MODEL_DIR)],
    "stop_server_on_exit": True,
    "window": "",
    "host": "0.0.0.0",
    "kv_cache": "q8_0",
    "preset": "均衡",
    "api_key": "",
    "use_api_key": True,
}

CTX_CHOICES = ["2048", "4096", "8192", "16384", "32768"]

# 监听地址预设（下拉可编辑，可手填任意 IP / 逗号分隔多个）
HOST_CHOICES = ["0.0.0.0", "127.0.0.1"]

# KV 缓存精度：q8_0 省一半缓存（质量几乎无损），f16 最高质量
KV_CHOICES = ["q8_0", "f16"]

# 性能预设：切预设会同时改写「线程」输入框，其余参数重启后端后生效
PERF_PRESETS = {
    "极速": {"batch": 4096, "ubatch": 512, "threads": 8, "prio": 2, "poll": 100, "cache_reuse": 256},
    "均衡": {"batch": 2048, "ubatch": 512, "threads": 8, "prio": 1, "poll": 50, "cache_reuse": 256},
    "质量": {"batch": 2048, "ubatch": 512, "threads": 6, "prio": 0, "poll": 50, "cache_reuse": 0},
}


def get_lan_ips():
    """返回本机局域网 IPv4 地址列表（优先默认路由出口，其次 10.*，再其次 192.168.*）。"""
    ips = []

    def _add(ip):
        if ip and not ip.startswith("127.") and not ip.startswith("169.254.") and ip not in ips:
            ips.append(ip)

    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect(("10.255.255.255", 1))   # 不会真的发包，只用来取默认路由出口 IP
            _add(s.getsockname()[0])
        finally:
            s.close()
    except Exception:
        pass
    try:
        for ip in socket.gethostbyname_ex(socket.gethostname())[2]:
            _add(ip)
    except Exception:
        pass

    def _rank(ip):
        if ip.startswith("10."):
            return 0
        if ip.startswith("192.168."):
            return 1
        return 2

    ips.sort(key=_rank)
    return ips


def api_base_urls(host, port):
    """根据监听地址返回客户端应使用的 OpenAI 兼容 API 地址列表（首个为主地址）。"""
    hs = [h.strip() for h in str(host or "").split(",") if h.strip()]
    if not hs or "0.0.0.0" in hs or "::" in hs:
        cands = list(get_lan_ips()) + ["127.0.0.1"]
    else:
        cands = [("127.0.0.1" if h == "localhost" else h) for h in hs]
    seen = []
    for h in cands:
        if h not in seen:
            seen.append(h)
    return [f"http://{h}:{port}/v1" for h in seen]


def gen_api_key():
    """生成一个默认 API Key（sk-lc- + 24 位十六进制）。"""
    return "sk-lc-" + secrets.token_hex(12)


RE_LOG_LINE = re.compile(r"^\d+(?:\.\d+){2,3}\s+([IWE])\s+(.*)$")


def brief_log_line(line):
    """把 llama-server 的一行原始日志压缩成一句人话；返回 None 表示这行不重要、跳过。"""
    s = (line or "").strip()
    if not s:
        return None
    m = RE_LOG_LINE.match(s)
    level, msg = (m.group(1), m.group(2).strip()) if m else ("I", s)

    def _short(text):
        return text if len(text) <= 150 else text[:147] + "…"

    low = msg.lower()
    if "llama_server: initializing" in low:
        return "🚀 正在启动 llama-server…"
    if "loading model" in low:
        mm = re.search(r"loading model '([^']+)'", msg)
        if mm:
            return _short(f"📦 加载模型: {Path(mm.group(1)).name}")
        return _short(msg)
    if "threadpool init" in low:
        mm = re.search(r"n_threads = (\d+)", msg)
        return f"🧵 CPU 线程数: {mm.group(1)}" if mm else _short(msg)
    if "cache_reuse is not supported" in low:
        return "⚠ cache-reuse 不被当前上下文支持，已自动禁用（不影响使用）"
    if "n_slots =" in low and "n_ctx_slot" in low:
        mm = re.search(r"n_slots = (\d+), n_ctx_slot = (\d+)", msg)
        if mm:
            return f"⚙ 槽位 {mm.group(1)} 个 · 每槽上下文 {mm.group(2)}"
        return _short(msg)
    if "model loaded" in low:
        return "✅ 模型加载完成"
    if "listening on" in low:
        mm = re.search(r"listening on (\S+)", msg)
        return f"✅ 服务已监听 {mm.group(1)}" if mm else _short(msg)
    if "print_timing" in low:
        mm = re.search(r"(prompt eval|eval|total) time\s*=\s*([\d.]+) ms\s*/\s*(\d+) tokens", msg)
        if mm:
            kind, ms, ntok = mm.group(1), float(mm.group(2)), mm.group(3)
            sp = re.search(r"([\d.]+) tokens per second", msg)
            spd = f" · {float(sp.group(1)):.1f} tok/s" if sp else ""
            if kind == "prompt eval":
                return f"⏱ 读提示 {ntok} tok · {ms:.0f} ms{spd}"
            if kind == "eval":
                return f"⚡ 生成 {ntok} tok · {ms:.0f} ms{spd}"
            return None
        return None
    if "stop processing" in low:
        mm = re.search(r"n_tokens = (\d+)", msg)
        if mm:
            return f"■ 本次回复结束（对话共 {mm.group(1)} tok）"
        return None
    if "unauthorized" in low or "invalid api key" in low:
        return "⚠ 401 未授权：请求里的 API Key 不对"
    if "selected slot by lru" in low or "processing task" in low:
        return None
    if "graph" in low and ("reused" in low or "realloc" in low):
        return None
    if "load_hparams" in low:
        return None   # Qwen-VL 等模型的一堆 image token 提示，太啰嗦，折叠掉（完整日志里能看）
    if level == "W":
        return _short(f"⚠ {msg}")
    if level == "E" or "error" in low or "failed" in low:
        return _short(f"✖ {msg}")
    return None

# ------------------------------------------------------------------ 工具函数


def load_settings():
    s = dict(DEFAULTS)
    try:
        if SETTINGS_PATH.exists():
            data = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                s.update(data)
    except Exception:
        pass
    # 首次运行 / 旧版没有 Key：自动发一个默认 API Key
    if not str(s.get("api_key", "") or "").strip():
        s["api_key"] = gen_api_key()
    return s


def save_settings(s):
    try:
        SETTINGS_PATH.write_text(
            json.dumps(s, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    except Exception:
        pass


def find_llama_server():
    """自动寻找 llama-server.exe：优先 LM Studio 的 Vulkan 后端，取版本号最高者。"""
    cands = []
    if LMSTUDIO_BACKENDS_DIR.exists():
        for d in LMSTUDIO_BACKENDS_DIR.iterdir():
            if not d.is_dir() or not d.name.startswith("llama.cpp-"):
                continue
            exe = d / "llama-server.exe"
            if not exe.exists():
                continue
            m = re.search(r"-(\d+(?:\.\d+)+)$", d.name)
            ver = tuple(int(x) for x in m.group(1).split(".")) if m else (0,)
            is_vulkan = "vulkan" in d.name.lower()
            cands.append((is_vulkan, ver, exe))
    if cands:
        cands.sort(key=lambda x: (x[0], x[1]), reverse=True)
        return cands[0][2]
    w = shutil.which("llama-server")
    return Path(w) if w else None


def scan_models(dirs):
    """扫描模型目录下的 GGUF 模型（跳过 mmproj 视觉投影器文件）。"""
    models, seen = [], set()
    for d in dirs:
        try:
            d = Path(str(d)).expanduser()
        except Exception:
            continue
        if not d.exists():
            continue
        for p in d.rglob("*.gguf"):
            if "mmproj" in p.name.lower():
                continue
            key = str(p.resolve()).lower()
            if key in seen:
                continue
            seen.add(key)
            models.append(p)
    models.sort(key=lambda p: (p.name.lower(), str(p).lower()))
    return models


def find_mmproj(model_path: Path):
    """找同目录下的视觉投影器（mmproj*.gguf）。"""
    try:
        for q in sorted(model_path.parent.glob("*.gguf")):
            if "mmproj" in q.name.lower():
                return q
    except Exception:
        pass
    return None


def find_chat_template(model_path: Path):
    """按模型名匹配模板（补丁）：用户 templates/ 优先，其次内置 templates/。"""
    name = model_path.name.lower()
    if not ("huihui" in name and "qwen3.5" in name):
        return None
    seen = set()
    for base in (USER_TEMPLATES_DIR, TEMPLATES_DIR):
        try:
            if not base.is_dir():
                continue
            for t in sorted(base.glob("*.jinja")):
                key = str(t.resolve()).lower()
                if key in seen:
                    continue
                seen.add(key)
                return t
        except Exception:
            continue
    return None


def model_label(p: Path):
    try:
        size_gb = p.stat().st_size / (1024 ** 3)
    except Exception:
        size_gb = 0
    label = f"{p.stem}  ·  {size_gb:.1f} GB"
    if find_mmproj(p):
        label += "  ·  👁"
    return label


def port_in_use(port: int) -> bool:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(0.4)
    try:
        return s.connect_ex(("127.0.0.1", port)) == 0
    except Exception:
        return False
    finally:
        s.close()


def image_to_data_url(path: Path) -> str:
    """把本地图片编码为 OpenAI 兼容的 data URL（base64）。"""
    mime = {
        ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
        ".webp": "image/webp", ".bmp": "image/bmp", ".gif": "image/gif",
    }.get(path.suffix.lower(), "image/png")
    b64 = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{b64}"


def http_health(port: int) -> bool:
    try:
        with urllib.request.urlopen(
            f"http://127.0.0.1:{port}/health", timeout=1.5
        ) as r:
            return r.status == 200
    except Exception:
        return False


def enable_dpi_awareness():
    """让 Windows 不要对窗口做位图拉伸（高分屏下文字更清晰）。"""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)  # PROCESS_SYSTEM_DPI_AWARE
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


# ------------------------------------------------------------------ 组件


class ThinScrollbar(tk.Canvas):
    """极简深色滚动条（圆角滑块，支持拖拽、点击轨道跳转）。"""

    def __init__(self, master, command, trough, thumb, width=9):
        super().__init__(
            master, width=width, highlightthickness=0, bd=0, bg=trough,
            cursor="arrow", takefocus=0,
        )
        self.command = command
        self.trough = trough
        self.thumb = thumb
        self._first = 0.0
        self._last = 1.0
        self._drag_offset = None
        self.bind("<Configure>", lambda e: self._redraw())
        self.bind("<Button-1>", self._on_press)
        self.bind("<B1-Motion>", self._on_drag)
        self.bind("<ButtonRelease-1>", self._on_release)

    def set(self, first, last):
        try:
            self._first = float(first)
            self._last = float(last)
        except Exception:
            self._first, self._last = 0.0, 1.0
        self._redraw()

    def _geom(self):
        w = max(1, self.winfo_width())
        h = max(1, self.winfo_height())
        pad = 3
        top = int(self._first * h) + pad
        bottom = int(self._last * h) - pad
        min_h = max(26, w * 3)
        if bottom - top < min_h:
            bottom = top + min_h
        if bottom > h - pad:
            bottom = h - pad
            top = max(pad, bottom - min_h)
        return w, h, top, bottom

    def _redraw(self):
        self.delete("all")
        if self._last - self._first >= 0.999:
            return
        w, h, top, bottom = self._geom()
        r = max(2, min(w, bottom - top) // 2)
        self.create_oval(0, top, w, top + 2 * r, fill=self.thumb, outline=self.thumb)
        self.create_oval(0, bottom - 2 * r, w, bottom, fill=self.thumb, outline=self.thumb)
        self.create_rectangle(0, top + r, w, bottom - r, fill=self.thumb, outline=self.thumb)

    def _on_press(self, e):
        w, h, top, bottom = self._geom()
        if top <= e.y <= bottom:
            self._drag_offset = e.y - top
        else:
            span = max(0.02, self._last - self._first)
            self.command("moveto", max(0.0, min(1.0, e.y / h - span / 2)))
            self._drag_offset = int(span * h / 2)

    def _on_drag(self, e):
        if self._drag_offset is None:
            return
        h = max(1, self.winfo_height())
        frac = (e.y - self._drag_offset) / h
        self.command("moveto", max(0.0, min(1.0, frac)))

    def _on_release(self, e):
        self._drag_offset = None


class TextPromptDialog(tk.Toplevel):
    """深色风格的单行文本输入弹窗（重命名等）。"""

    def __init__(self, parent, title, prompt, initial=""):
        super().__init__(parent)
        self.title(title)
        self.configure(bg=C["panel"])
        self.resizable(False, False)
        self.transient(parent)
        self.result = None

        wrap = tk.Frame(self, bg=C["panel"])
        wrap.pack(fill="both", expand=True, padx=18, pady=14)
        tk.Label(
            wrap, text=prompt, bg=C["panel"], fg=C["fg"],
            font=(FONT_UI, 10), anchor="w"
        ).pack(fill="x")
        self.var = tk.StringVar(value=initial)
        self.entry = tk.Entry(
            wrap, textvariable=self.var, bg=C["input"], fg=C["fg"],
            insertbackground=C["fg"], relief="flat", highlightthickness=1,
            highlightbackground=C["border"], highlightcolor=C["accent"],
            font=(FONT_UI, 11), width=34,
        )
        self.entry.pack(fill="x", pady=(8, 12))
        btns = tk.Frame(wrap, bg=C["panel"])
        btns.pack(fill="x")
        tk.Button(
            btns, text="确定", command=self._ok, bg=C["accent"], fg="#ffffff",
            activebackground=C["accent_dark"], activeforeground="#ffffff",
            relief="flat", bd=0, padx=16, pady=4, cursor="hand2", font=(FONT_UI, 9),
        ).pack(side="right")
        tk.Button(
            btns, text="取消", command=self._cancel, bg=C["panel2"], fg=C["fg"],
            activebackground=C["border"], activeforeground=C["fg"],
            relief="flat", bd=0, padx=16, pady=4, cursor="hand2", font=(FONT_UI, 9),
        ).pack(side="right", padx=(0, 8))

        self.bind("<Return>", lambda e: self._ok())
        self.bind("<Escape>", lambda e: self._cancel())
        self.update_idletasks()
        try:
            x = parent.winfo_rootx() + (parent.winfo_width() - self.winfo_width()) // 2
            y = parent.winfo_rooty() + (parent.winfo_height() - self.winfo_height()) // 3
            self.geometry(f"+{max(0, x)}+{max(0, y)}")
        except Exception:
            pass
        self.entry.focus_set()
        self.entry.select_range(0, "end")
        try:
            self.grab_set()
        except Exception:
            pass
        self.wait_window(self)

    def _ok(self):
        self.result = self.var.get().strip()
        self.destroy()

    def _cancel(self):
        self.result = None
        self.destroy()


# ------------------------------------------------------------------ 主程序


class ServerPanel(tk.Toplevel):
    """服务面板：接入信息（Base URL / API Key / 模型名）+ 后端控制 + 简要 llama.cpp 日志。"""

    def __init__(self, app):
        super().__init__(app.root)
        self.app = app
        self._show_key = False
        self._seen = 0
        self._job = None
        self._note_job = None
        self.title("LocalChat · 服务面板")
        self.configure(bg=C["bg"])
        S = app.S
        w, h = int(580 * S), int(700 * S)
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        w = min(w, sw - 40)
        h = min(h, sh - 80)
        self.geometry(f"{w}x{h}+{max(20, (sw - w) // 2)}+{max(20, (sh - h) // 2 - 20)}")
        self.minsize(int(500 * S), int(520 * S))
        try:
            ico = resource_path("assets/localchat.ico")
            if ico.exists():
                self.iconbitmap(default=str(ico))
        except Exception:
            pass
        self.protocol("WM_DELETE_WINDOW", self._close)
        self._build()
        self._refresh()

    # ---------- 小工具
    def _btn(self, parent, text, cmd, accent=False):
        bg = C["accent"] if accent else C["panel2"]
        abg = C["accent_dark"] if accent else C["border"]
        fg = "#ffffff" if accent else C["fg"]
        return tk.Button(
            parent, text=text, command=cmd, bg=bg, fg=fg,
            activebackground=abg, activeforeground=fg, disabledforeground=C["muted"],
            relief="flat", bd=0, highlightthickness=0, padx=8, pady=3, cursor="hand2",
            font=(FONT_UI, 9),
        )

    def _note(self, text, color=None):
        try:
            self.lbl_note.configure(text=text, fg=color or C["green"])
        except Exception:
            pass
        if self._note_job:
            try:
                self.after_cancel(self._note_job)
            except Exception:
                pass
        self._note_job = self.after(3000, lambda: self.lbl_note.configure(text=""))

    def _copy(self, text, note="已复制"):
        if not text:
            return
        try:
            self.clipboard_clear()
            self.clipboard_append(text)
        except Exception:
            pass
        self._note(f"✔ {note}")

    def _real_key(self):
        return self.app.var_apikey.get().strip()

    # ---------- 构建界面
    def _build(self):
        S = self.app.S
        pad = tk.Frame(self, bg=C["bg"])
        pad.pack(fill="both", expand=True, padx=int(16 * S), pady=int(12 * S))

        tk.Label(pad, text="🌐 服务器面板", bg=C["bg"], fg=C["fg"],
                 font=(FONT_UI, 13, "bold"), anchor="w").pack(fill="x")
        tk.Label(pad, text="其他应用 / 手机 / 脚本用下面的 Base URL + API Key 接入（OpenAI 兼容）",
                 bg=C["bg"], fg=C["muted"], font=(FONT_UI, 8), anchor="w").pack(fill="x", pady=(0, 8))

        # ---- 后端控制
        row = tk.Frame(pad, bg=C["bg"])
        row.pack(fill="x")
        self.btn_start = self._btn(row, "▶ 启动后端", self._on_start, accent=True)
        self.btn_start.pack(side="left")
        self.btn_stop = self._btn(row, "■ 停止", self._on_stop)
        self.btn_stop.pack(side="left", padx=(6, 0))
        self.lbl_status = tk.Label(row, text="○ 未启动", bg=C["bg"], fg=C["muted"],
                                   font=(FONT_UI, 9), anchor="e")
        self.lbl_status.pack(side="right")

        # ---- 接入信息卡片
        card = tk.Frame(pad, bg=C["panel"], highlightthickness=1, highlightbackground=C["border"])
        card.pack(fill="x", pady=(8, 4))
        inner = tk.Frame(card, bg=C["panel"])
        inner.pack(fill="x", padx=10, pady=8)
        inner.columnconfigure(1, weight=1)

        def ro_entry(var, mono=True):
            e = tk.Entry(
                inner, textvariable=var, state="readonly",
                readonlybackground=C["input"], fg=C["fg"], relief="flat",
                highlightthickness=1, highlightbackground=C["border"],
                highlightcolor=C["accent"], font=((FONT_MONO, 9) if mono else (FONT_UI, 9)),
            )
            return e

        def lbl(r, text):
            tk.Label(inner, text=text, bg=C["panel"], fg=C["muted"],
                     font=(FONT_UI, 9), anchor="w", width=8).grid(row=r, column=0, sticky="w", pady=3)

        lbl(0, "Base URL")
        self.var_url = tk.StringVar()
        self.ent_url = ro_entry(self.var_url)
        self.ent_url.grid(row=0, column=1, sticky="ew", pady=3, padx=(4, 6))
        self._btn(inner, "复制", lambda: self._copy(self.var_url.get(), "已复制 Base URL")).grid(
            row=0, column=2, sticky="e", pady=3)

        lbl(1, "API Key")
        self.var_key = tk.StringVar()
        self.ent_key = ro_entry(self.var_key)
        self.ent_key.grid(row=1, column=1, sticky="ew", pady=3, padx=(4, 6))
        kbox = tk.Frame(inner, bg=C["panel"])
        kbox.grid(row=1, column=2, sticky="e", pady=3)
        self.btn_key_eye = self._btn(kbox, "👁 显示", self._toggle_key)
        self.btn_key_eye.pack(side="left")
        self._btn(kbox, "复制", lambda: self._copy(self._real_key(), "已复制 API Key")).pack(
            side="left", padx=(4, 0))
        self._btn(kbox, "换 Key", self._on_regen).pack(side="left", padx=(4, 0))

        lbl(2, "Model")
        self.var_model = tk.StringVar()
        self.ent_model = ro_entry(self.var_model)
        self.ent_model.grid(row=2, column=1, sticky="ew", pady=3, padx=(4, 6))
        self._btn(inner, "复制", lambda: self._copy(self.var_model.get(), "已复制模型名")).grid(
            row=2, column=2, sticky="e", pady=3)

        # ---- 接入辅助按钮
        row2 = tk.Frame(pad, bg=C["bg"])
        row2.pack(fill="x", pady=(2, 2))
        self._btn(row2, "📋 复制接入配置", self._copy_config).pack(side="left")
        self._btn(row2, "🧪 复制 cURL 示例", self._copy_curl).pack(side="left", padx=(6, 0))
        self.lbl_cfg = tk.Label(row2, text="", bg=C["bg"], fg=C["muted"], font=(FONT_UI, 8), anchor="e")
        self.lbl_cfg.pack(side="right")

        self.lbl_note = tk.Label(pad, text="", bg=C["bg"], fg=C["green"], font=(FONT_UI, 8), anchor="w")
        self.lbl_note.pack(fill="x")

        # ---- 简要日志
        row3 = tk.Frame(pad, bg=C["bg"])
        row3.pack(fill="x", pady=(6, 3))
        tk.Label(row3, text="📜 llama.cpp 日志（简要）", bg=C["bg"], fg=C["fg"],
                 font=(FONT_UI, 10, "bold")).pack(side="left")
        self._btn(row3, "📄 完整日志", self.app._open_log).pack(side="right")
        self._btn(row3, "复制", self._copy_log).pack(side="right", padx=(0, 6))
        self._btn(row3, "清空", self._clear_log).pack(side="right", padx=(0, 6))

        wrap = tk.Frame(pad, bg=C["input"])
        wrap.pack(fill="both", expand=True)
        wrap.rowconfigure(0, weight=1)
        wrap.columnconfigure(0, weight=1)
        self.txt_log = tk.Text(
            wrap, bg=C["input"], fg=C["fg"], relief="flat", highlightthickness=0,
            font=(FONT_MONO, 9), wrap="word", state="disabled",
            padx=8, pady=6, spacing1=2, spacing3=2, insertbackground=C["fg"],
        )
        self.txt_log.grid(row=0, column=0, sticky="nsew")
        sb = ThinScrollbar(wrap, command=self.txt_log.yview,
                           trough=C["input"], thumb="#3c4257", width=9)
        sb.grid(row=0, column=1, sticky="ns")
        self.txt_log.configure(yscrollcommand=sb.set)
        self.txt_log.tag_configure("ok", foreground=C["green"])
        self.txt_log.tag_configure("warn", foreground=C["yellow"])
        self.txt_log.tag_configure("err", foreground=C["red"])

    # ---------- 动作
    def _on_start(self):
        self.app._on_start_clicked()

    def _on_stop(self):
        self.app._on_stop_clicked()

    def _toggle_key(self):
        self._show_key = not self._show_key
        self._refresh_once()

    def _on_regen(self):
        newk = gen_api_key()
        app = self.app
        app.var_apikey.set(newk)
        app.var_use_key.set(True)
        try:
            app._collect_settings()
            save_settings(app.settings)
        except Exception:
            pass
        if app._server_ready and not app._generating:
            app._stop_server()
            app._start_server()
            self._note("✔ 已换新 API Key 并重启后端，立即生效")
        else:
            self._note("✔ 已换新 API Key，重启后端后生效", C["yellow"])
        self._refresh_once()

    def _copy_config(self):
        key = self._real_key() if self.app.var_use_key.get() else ""
        lines = [
            f"Base URL: {self.var_url.get()}",
            f"API Key: {key or '（未启用鉴权，随便填个非空值）'}",
            f"Model: {self.var_model.get()}",
        ]
        self._copy("\n".join(lines), "已复制接入配置（Base URL / API Key / Model）")

    def _copy_curl(self):
        url = self.var_url.get()
        key = self._real_key() if self.app.var_use_key.get() else ""
        model = self.var_model.get()
        body = json.dumps({"model": model, "messages": [{"role": "user", "content": "你好"}]},
                          ensure_ascii=False)
        cmd = f'curl.exe "{url}/chat/completions" -H "Content-Type: application/json"'
        if key:
            cmd += f' -H "Authorization: Bearer {key}"'
        cmd += f" -d '{body}'"
        self._copy(cmd, "已复制 cURL 示例（PowerShell / cmd 可直接运行）")

    # ---------- 日志
    def _append_log(self, text, tag=""):
        try:
            at_end = self.txt_log.yview()[1] >= 0.999
            self.txt_log.configure(state="normal")
            if tag:
                self.txt_log.insert("end", text + "\n", tag)
            else:
                self.txt_log.insert("end", text + "\n")
            try:
                n = int(self.txt_log.index("end-1c").split(".")[0])
                if n > 800:
                    self.txt_log.delete("1.0", "200.0")
            except Exception:
                pass
            self.txt_log.configure(state="disabled")
            if at_end:
                self.txt_log.see("end")
        except Exception:
            pass

    def _clear_log(self):
        try:
            self.txt_log.configure(state="normal")
            self.txt_log.delete("1.0", "end")
            self.txt_log.configure(state="disabled")
        except Exception:
            pass
        try:
            self.app._brief_log.clear()
            self.app._brief_total = 0
            self._seen = 0
        except Exception:
            pass

    def _copy_log(self):
        try:
            text = self.txt_log.get("1.0", "end-1c").strip()
        except Exception:
            text = ""
        if text:
            self._copy(text, "已复制简要日志")
        else:
            self._note("日志还是空的", C["yellow"])

    # ---------- 刷新
    def _refresh_once(self):
        app = self.app
        try:
            ready, starting = app._server_ready, app._server_starting
            if ready:
                self.lbl_status.configure(text=f"● 已就绪 · 端口 {app.var_port.get().strip()}", fg=C["green"])
            elif starting:
                self.lbl_status.configure(text="◐ 正在启动…", fg=C["yellow"])
            else:
                self.lbl_status.configure(text="○ 未启动", fg=C["muted"])
            busy = ready or starting
            self.btn_start.configure(state="disabled" if busy else "normal",
                                     bg=C["panel2"] if busy else C["accent"])
            self.btn_stop.configure(state="normal" if busy else "disabled")

            urls = app._api_urls()
            self.var_url.set(urls[0] if urls else "")
            model = app._selected_model_path()
            self.var_model.set(model.stem if model else "")
            self.lbl_cfg.configure(
                text=f"{app.var_preset.get()} · KV {app.var_kv.get()} · 监听 {app.var_host.get()} · ctx {app.var_ctx.get().strip()}")

            use = bool(app.var_use_key.get())
            key = app.var_apikey.get().strip()
            if not use:
                self.var_key.set("（未启用鉴权）")
            elif self._show_key:
                self.var_key.set(key)
            else:
                self.var_key.set((key[:6] + "•" * 10 + key[-4:]) if len(key) > 12 else "•" * len(key))
            self.btn_key_eye.configure(text="🙈 隐藏" if self._show_key else "👁 显示")

            total = getattr(app, "_brief_total", 0)
            new = total - self._seen
            if new > 0:
                items = list(app._brief_log)[-new:]
                self._seen = total
                for brief in items:
                    if not brief:
                        continue
                    if brief.startswith("✅"):
                        tag = "ok"
                    elif brief.startswith("⚠"):
                        tag = "warn"
                    elif brief.startswith("✖"):
                        tag = "err"
                    else:
                        tag = ""
                    self._append_log(brief, tag)
        except Exception:
            pass

    def _refresh(self):
        try:
            if not self.winfo_exists():
                return
        except Exception:
            return
        self._refresh_once()
        try:
            self._job = self.after(350, self._refresh)
        except Exception:
            pass

    def _close(self):
        try:
            if self._job:
                self.after_cancel(self._job)
        except Exception:
            pass
        try:
            if self._note_job:
                self.after_cancel(self._note_job)
        except Exception:
            pass
        try:
            self.app._server_panel = None
        except Exception:
            pass
        try:
            self.destroy()
        except Exception:
            pass


class LocalChatApp:
    def __init__(self, root: tk.Tk):
        self.root = root

        # DPI 缩放系数（96 DPI = 1.0，150% 缩放 = 1.5）
        try:
            self.dpi = float(root.winfo_fpixels("1i"))
        except Exception:
            self.dpi = 96.0
        self.S = max(1.0, self.dpi / 96.0)
        try:
            root.tk.call("tk", "scaling", self.dpi / 72.0)
        except Exception:
            pass

        self.settings = load_settings()
        self._ui_queue = queue.Queue()
        self._model_map = {}

        # 后端状态
        self._server_proc = None
        self._server_ready = False
        self._server_starting = False
        self._server_lines = deque(maxlen=300)
        self._brief_log = deque(maxlen=400)   # 服务面板用的“简要日志”历史
        self._brief_total = 0
        self._running_model_path = None
        self._running_api_key = ""   # 当前运行中的后端实际生效的 Key（没开鉴权时为空）
        self._server_panel = None

        # 生成状态
        self._generating = False
        self._stop_event = threading.Event()
        self._active_conn = None
        self._cur_content = []
        self._cur_reasoning = []
        self._reasoning_shown = False
        self._content_started = False
        self._chunk_count = 0
        self._first_tok_time = None
        self._req_start = None
        self._pending_autostart = False
        self._assistant_time = ""
        self._assistant_header_start = None
        self._assistant_body_start = None
        self._speed_text = ""

        # 会话状态
        self.sessions = []
        self.session = None
        self._history = []
        self._session_ids = []
        self._suppress_select = False
        self._ctx_used = 0

        self._placeholder_active = False
        self._pending_image = None
        self._ui_ready = False

        self._build_style()
        self._build_ui()
        self._apply_settings_to_ui()
        self._refresh_models(initial=True)
        self._load_sessions()
        if self.sessions:
            self._activate_session(self.sessions[0], save_old=False)
        else:
            self._new_session()
        self._ui_ready = True

        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.after(50, self._poll_queue)

    # -------------------------------------------------------------- 样式

    def _build_style(self):
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure(
            "Dark.TCombobox",
            fieldbackground=C["input"],
            background=C["input"],
            foreground=C["fg"],
            arrowcolor=C["fg"],
            bordercolor=C["border"],
            lightcolor=C["input"],
            darkcolor=C["input"],
            selectbackground=C["input"],
            selectforeground=C["fg"],
            padding=2,
        )
        style.map(
            "Dark.TCombobox",
            fieldbackground=[("readonly", C["input"]), ("disabled", C["panel"])],
            foreground=[("readonly", C["fg"]), ("disabled", C["muted"])],
            selectbackground=[("readonly", C["input"])],
            selectforeground=[("readonly", C["fg"])],
            arrowcolor=[("disabled", C["muted"])],
        )
        self.root.option_add("*TCombobox*Listbox.background", C["input"])
        self.root.option_add("*TCombobox*Listbox.foreground", C["fg"])
        self.root.option_add("*TCombobox*Listbox.selectBackground", C["accent"])
        self.root.option_add("*TCombobox*Listbox.selectForeground", "#ffffff")
        self.root.option_add("*TCombobox*Listbox.font", (FONT_UI, 9))

    # -------------------------------------------------------------- 小部件工厂

    def _mk_entry(self, parent, textvariable=None, width=8):
        return tk.Entry(
            parent,
            textvariable=textvariable,
            width=width,
            bg=C["input"],
            fg=C["fg"],
            disabledbackground=C["panel2"],
            disabledforeground=C["muted"],
            insertbackground=C["fg"],
            relief="flat",
            highlightthickness=1,
            highlightbackground=C["border"],
            highlightcolor=C["accent"],
            font=(FONT_UI, 9),
        )

    def _mk_btn(self, parent, text, command, kind="normal", width=None):
        bg = C["panel2"] if kind == "normal" else C["accent"]
        fg = C["fg"] if kind == "normal" else "#ffffff"
        abg = C["border"] if kind == "normal" else C["accent_dark"]
        return tk.Button(
            parent,
            text=text,
            command=command,
            bg=bg,
            fg=fg,
            activebackground=abg,
            activeforeground=fg,
            disabledforeground=C["muted"],
            relief="flat",
            bd=0,
            highlightthickness=0,
            padx=8,
            pady=3,
            cursor="hand2",
            font=(FONT_UI, 9),
            width=width,
        )

    def _section_title(self, parent, text):
        tk.Label(
            parent, text=text, bg=C["panel"], fg=C["muted"],
            font=(FONT_UI, 9, "bold"), anchor="w"
        ).pack(fill="x", pady=(5, 2))

    def _on_mousewheel(self, event):
        """鼠标在设置栏上时滚动设置面板（会话列表 / 聊天框 / 输入框各自原生滚动）。"""
        try:
            w = self.root.winfo_containing(event.x_root, event.y_root)
        except Exception:
            return None
        while w is not None:
            if w is self.side_wrap:
                delta = -1 if event.delta > 0 else 1
                if abs(event.delta) >= 120:
                    delta = -int(event.delta / 120)
                self.side_canvas.yview_scroll(delta, "units")
                return "break"
            w = getattr(w, "master", None)
        return None

    # -------------------------------------------------------------- UI 组装

    def _build_ui(self):
        self.root.title(f"{APP_NAME} · 本地对话")
        self.root.configure(bg=C["bg"])
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        S = self.S

        def _s(v):
            return int(round(v * S))

        geo = str(self.settings.get("window", ""))
        m = re.match(r"(\d+)x(\d+)", geo)
        max_w, max_h = sw - _s(16), sh - _s(120)
        min_w, min_h = min(_s(1120), max_w), min(_s(620), max_h)
        if m:
            w = max(min_w, min(int(m.group(1)), max_w))
            h = max(min_h, min(int(m.group(2)), max_h))
        else:
            w, h = min(_s(1380), max_w), min(_s(720), max_h)
        self.root.geometry(f"{w}x{h}+{_s(4)}+{_s(16)}")
        self.root.minsize(min_w, min_h)
        self.root.bind_all("<MouseWheel>", self._on_mousewheel)

        # 三列：会话列表 | 设置 | 聊天
        self.root.columnconfigure(0, weight=0, minsize=_s(214))
        self.root.columnconfigure(1, weight=0, minsize=_s(352))
        self.root.columnconfigure(2, weight=1)
        self.root.rowconfigure(0, weight=1)

        # ================= 第 0 列：会话列表 =================
        self.sess_wrap = tk.Frame(self.root, bg=C["sess_bg"], width=_s(214))
        self.sess_wrap.grid(row=0, column=0, sticky="nsew")
        self.sess_wrap.grid_propagate(False)
        self.sess_wrap.pack_propagate(False)
        self.sess_wrap.rowconfigure(1, weight=1)
        self.sess_wrap.columnconfigure(0, weight=1)

        top0 = tk.Frame(self.sess_wrap, bg=C["sess_bg"])
        top0.grid(row=0, column=0, sticky="ew", padx=_s(10), pady=(_s(10), _s(6)))
        tk.Label(
            top0, text="💬 会话", bg=C["sess_bg"], fg=C["fg"],
            font=(FONT_UI, 12, "bold"), anchor="w"
        ).pack(fill="x")
        tk.Label(
            top0, text="历史对话自动保存，可随时切换", bg=C["sess_bg"], fg=C["muted"],
            font=(FONT_UI, 8), anchor="w"
        ).pack(fill="x", pady=(0, _s(5)))
        self.btn_new_chat = self._mk_btn(top0, "＋ 新对话", self._on_new_chat, kind="accent")
        self.btn_new_chat.pack(fill="x")

        mid = tk.Frame(self.sess_wrap, bg=C["sess_bg"])
        mid.grid(row=1, column=0, sticky="nsew", padx=(_s(6), 0))
        mid.rowconfigure(0, weight=1)
        mid.columnconfigure(0, weight=1)
        self.lst_sessions = tk.Listbox(
            mid, bg=C["sess_bg"], fg=C["fg"],
            selectbackground=C["accent"], selectforeground="#ffffff",
            activestyle="none", highlightthickness=0, bd=0,
            font=(FONT_UI, 10), exportselection=False, selectmode="browse",
        )
        self.lst_sessions.grid(row=0, column=0, sticky="nsew")
        self.lst_sessions.bind("<<ListboxSelect>>", self._on_session_select)
        sess_sb = ThinScrollbar(
            mid, command=self.lst_sessions.yview,
            trough=C["sess_bg"], thumb="#39415a", width=_s(8),
        )
        sess_sb.grid(row=0, column=1, sticky="ns")
        self.lst_sessions.configure(yscrollcommand=sess_sb.set)

        bot0 = tk.Frame(self.sess_wrap, bg=C["sess_bg"])
        bot0.grid(row=2, column=0, sticky="ew", padx=_s(10), pady=_s(8))
        self._mk_btn(bot0, "✏ 重命名", self._on_rename_session).pack(
            side="left", fill="x", expand=True)
        self._mk_btn(bot0, "🗑 删除", self._on_delete_session).pack(
            side="left", fill="x", expand=True, padx=(_s(4), 0))

        # ================= 第 1 列：设置栏（可滚动） =================
        self.side_wrap = tk.Frame(self.root, bg=C["panel"], width=_s(352))
        self.side_wrap.grid(row=0, column=1, sticky="nsew")
        self.side_wrap.grid_propagate(False)
        self.side_wrap.pack_propagate(False)
        self.side_wrap.rowconfigure(0, weight=1)
        self.side_wrap.columnconfigure(0, weight=1)

        self.side_canvas = tk.Canvas(
            self.side_wrap, bg=C["panel"], highlightthickness=0, bd=0, width=_s(330)
        )
        self.side_canvas.grid(row=0, column=0, sticky="nsew")
        side_sb = ThinScrollbar(
            self.side_wrap, command=self.side_canvas.yview,
            trough=C["panel"], thumb="#3c4257", width=_s(9),
        )
        side_sb.grid(row=0, column=1, sticky="ns")
        self.side_canvas.configure(yscrollcommand=side_sb.set)

        pad = tk.Frame(self.side_canvas, bg=C["panel"])
        self._side_win = self.side_canvas.create_window((0, 0), window=pad, anchor="nw")
        pad.bind(
            "<Configure>",
            lambda e: self.side_canvas.configure(scrollregion=self.side_canvas.bbox("all")),
        )
        self.side_canvas.bind(
            "<Configure>",
            lambda e: self.side_canvas.itemconfigure(self._side_win, width=e.width),
        )

        content = tk.Frame(pad, bg=C["panel"])
        content.pack(fill="both", expand=True, padx=_s(14), pady=_s(10))
        pad = content

        tk.Label(
            pad, text="🧠  LocalChat", bg=C["panel"], fg=C["fg"],
            font=(FONT_UI, 14, "bold"), anchor="w"
        ).pack(fill="x")
        tk.Label(
            pad, text=f"llama.cpp 轻量前端 · 无 Electron · v{APP_VERSION}", bg=C["panel"],
            fg=C["muted"], font=(FONT_UI, 8), anchor="w"
        ).pack(fill="x", pady=(0, 4))

        # ---- 模型
        self._section_title(pad, "模型（GGUF）")
        self.var_model = tk.StringVar()
        self.cb_model = ttk.Combobox(
            pad, textvariable=self.var_model, style="Dark.TCombobox",
            state="readonly", font=(FONT_UI, 9)
        )
        self.cb_model.pack(fill="x")
        self.cb_model.bind("<<ComboboxSelected>>", lambda e: self._on_model_changed())

        self.lbl_model_info = tk.Label(
            pad, text="", bg=C["panel"], fg=C["muted"],
            font=(FONT_UI, 8), anchor="w"
        )
        self.lbl_model_info.pack(fill="x", pady=(2, 3))

        row = tk.Frame(pad, bg=C["panel"])
        row.pack(fill="x", pady=(0, 6))
        self._mk_btn(row, "🔄 刷新", self._refresh_models).pack(side="left")
        self._mk_btn(row, "📂 模型目录", self._open_models_dir).pack(side="left", padx=6)
        self._mk_btn(row, "📋 日志", self._open_log).pack(side="left")

        # ---- 后端
        self._section_title(pad, "后端（llama-server）")
        row = tk.Frame(pad, bg=C["panel"])
        row.pack(fill="x")
        self.btn_start = self._mk_btn(row, "▶ 启动后端", self._on_start_clicked, kind="accent")
        self.btn_start.pack(side="left")
        self.btn_stop = self._mk_btn(row, "■ 停止", self._on_stop_clicked)
        self.btn_stop.pack(side="left", padx=6)
        self.btn_panel = self._mk_btn(row, "🌐 服务面板", self._open_server_panel)
        self.btn_panel.pack(side="left")
        self.lbl_status = tk.Label(
            pad, text="○ 未启动", bg=C["panel"], fg=C["muted"],
            font=(FONT_UI, 9), anchor="w"
        )
        self.lbl_status.pack(fill="x", pady=(4, 2))

        # OpenAPI 兼容地址（LM Studio 的 Local Server 等价物）
        row_api = tk.Frame(pad, bg=C["panel"])
        row_api.pack(fill="x", pady=(0, 6))
        self.lbl_api = tk.Label(
            row_api, text="API：启动后端后可用（OpenAI 兼容）", bg=C["panel"],
            fg=C["muted"], font=(FONT_UI, 8), anchor="w"
        )
        self.lbl_api.pack(side="left", fill="x", expand=True)
        self.btn_copy_api = self._mk_btn(row_api, "复制", self._copy_api_url)
        self.btn_copy_api.configure(padx=6, pady=1, font=(FONT_UI, 8))
        self.btn_copy_api.pack(side="right")

        # ---- 参数
        self._section_title(pad, "加载参数")
        grid = tk.Frame(pad, bg=C["panel"])
        grid.pack(fill="x")
        for i in (1, 3):
            grid.columnconfigure(i, weight=1)

        def field(r, c, label, var, widget=None):
            tk.Label(
                grid, text=label, bg=C["panel"], fg=C["muted"],
                font=(FONT_UI, 9), anchor="w"
            ).grid(row=r, column=c, sticky="w", padx=(0, 4), pady=1)
            if widget is not None:
                widget.grid(row=r, column=c + 1, sticky="ew", padx=(0, 8), pady=1)
                return None
            e = self._mk_entry(grid, var, width=8)
            e.grid(row=r, column=c + 1, sticky="ew", padx=(0, 8), pady=1)
            return e

        self.var_ctx = tk.StringVar()
        self.cb_ctx = ttk.Combobox(
            grid, textvariable=self.var_ctx, values=CTX_CHOICES,
            style="Dark.TCombobox", font=(FONT_UI, 9), width=8
        )
        self.cb_ctx.bind("<<ComboboxSelected>>", lambda e: self._update_ctx_label())
        field(0, 0, "上下文", self.var_ctx, self.cb_ctx)

        self.var_port = tk.StringVar()
        self.ent_port = field(0, 2, "端口", self.var_port)

        self.var_ngl = tk.StringVar()
        self.ent_ngl = field(1, 0, "GPU 层数", self.var_ngl)

        self.var_threads = tk.StringVar()
        self.ent_threads = field(1, 2, "线程(0自动)", self.var_threads)

        self.var_temp = tk.StringVar()
        self.ent_temp = field(2, 0, "温度", self.var_temp)

        self.var_maxtok = tk.StringVar()
        self.ent_maxtok = field(2, 2, "最大回复", self.var_maxtok)

        # 监听地址 + 性能预设 + KV 缓存精度
        self.var_host = tk.StringVar()
        tk.Label(
            grid, text="监听地址", bg=C["panel"], fg=C["muted"],
            font=(FONT_UI, 9), anchor="w"
        ).grid(row=3, column=0, sticky="w", padx=(0, 4), pady=1)
        self.cb_host = ttk.Combobox(
            grid, textvariable=self.var_host, values=HOST_CHOICES,
            style="Dark.TCombobox", state="normal", font=(FONT_UI, 9)
        )
        self.cb_host.grid(row=3, column=1, columnspan=3, sticky="ew", padx=(0, 8), pady=1)

        self.var_preset = tk.StringVar()
        self.var_kv = tk.StringVar()
        tk.Label(
            grid, text="性能预设", bg=C["panel"], fg=C["muted"],
            font=(FONT_UI, 9), anchor="w"
        ).grid(row=4, column=0, sticky="w", padx=(0, 4), pady=1)
        self.cb_preset = ttk.Combobox(
            grid, textvariable=self.var_preset, values=list(PERF_PRESETS.keys()),
            style="Dark.TCombobox", state="readonly", font=(FONT_UI, 9), width=8
        )
        self.cb_preset.grid(row=4, column=1, sticky="ew", padx=(0, 8), pady=1)
        self.cb_preset.bind("<<ComboboxSelected>>", self._on_preset_changed)
        tk.Label(
            grid, text="KV 缓存", bg=C["panel"], fg=C["muted"],
            font=(FONT_UI, 9), anchor="w"
        ).grid(row=4, column=2, sticky="w", padx=(0, 4), pady=1)
        self.cb_kv = ttk.Combobox(
            grid, textvariable=self.var_kv, values=KV_CHOICES,
            style="Dark.TCombobox", state="readonly", font=(FONT_UI, 9), width=8
        )
        self.cb_kv.grid(row=4, column=3, sticky="ew", padx=(0, 8), pady=1)

        tk.Label(
            grid, text="API Key", bg=C["panel"], fg=C["muted"],
            font=(FONT_UI, 9), anchor="w"
        ).grid(row=5, column=0, sticky="w", padx=(0, 4), pady=1)
        self.var_apikey = tk.StringVar()
        self.ent_apikey = self._mk_entry(grid, self.var_apikey, width=8)
        self.ent_apikey.grid(row=5, column=1, columnspan=3, sticky="ew", padx=(0, 8), pady=1)

        self.lbl_preset_hint = tk.Label(
            pad, text="", bg=C["panel"], fg=C["muted"],
            font=(FONT_UI, 8), anchor="w", justify="left", wraplength=_s(316)
        )
        self.lbl_preset_hint.pack(fill="x", pady=(2, 0))
        tk.Label(
            pad, text="监听 0.0.0.0 = 局域网可通过 10.x 地址访问 · 127.0.0.1 = 仅本机",
            bg=C["panel"], fg=C["muted"], font=(FONT_UI, 8), anchor="w",
            justify="left", wraplength=_s(316)
        ).pack(fill="x")
        tk.Label(
            pad, text="API Key 留空 = 不校验（客户端里随便填个非空值即可）；填写后请求需带 Authorization: Bearer <key>",
            bg=C["panel"], fg=C["muted"], font=(FONT_UI, 8), anchor="w",
            justify="left", wraplength=_s(316)
        ).pack(fill="x")

        self.var_think = tk.BooleanVar()
        self.var_vision = tk.BooleanVar()
        self.var_show_think = tk.BooleanVar()
        self.var_stop_on_exit = tk.BooleanVar()
        self.var_use_key = tk.BooleanVar()

        def chk(parent, text, var):
            return tk.Checkbutton(
                parent, text=text, variable=var, bg=C["panel"], fg=C["fg"],
                activebackground=C["panel"], activeforeground=C["fg"],
                selectcolor=C["input"], highlightthickness=0, bd=0,
                font=(FONT_UI, 9), anchor="w"
            )

        chk(pad, "思考模式（慢，部分模型支持开关）", self.var_think).pack(fill="x", pady=(2, 0))
        self.chk_vision = chk(pad, "启用视觉投影器（模型目录有 mmproj 时）", self.var_vision)
        self.chk_vision.pack(fill="x")
        chk(pad, "显示思考过程", self.var_show_think).pack(fill="x")
        self.chk_auth = chk(pad, "要求 API Key 鉴权（推荐；关闭 = 局域网任何人可直连）", self.var_use_key)
        self.chk_auth.pack(fill="x", pady=(0, 4))

        # ---- 系统提示
        self._section_title(pad, "系统提示词（对所有会话生效）")
        self.txt_sys = tk.Text(
            pad, height=3, bg=C["input"], fg=C["fg"], insertbackground=C["fg"],
            relief="flat", highlightthickness=1, highlightbackground=C["border"],
            highlightcolor=C["accent"], font=(FONT_UI, 9), wrap="word",
            padx=6, pady=4
        )
        self.txt_sys.pack(fill="x", pady=(0, 6))

        # ---- 后端路径
        self._section_title(pad, "llama-server.exe")
        row = tk.Frame(pad, bg=C["panel"])
        row.pack(fill="x")
        self.var_exe = tk.StringVar()
        self.ent_exe = self._mk_entry(row, self.var_exe, width=26)
        self.ent_exe.configure(font=(FONT_UI, 8))
        self.ent_exe.pack(side="left", fill="x", expand=True)
        self._mk_btn(row, "浏览…", self._browse_exe).pack(side="left", padx=(4, 0))
        tk.Label(
            pad, text="留空 = 自动查找 LM Studio 自带的 Vulkan 版 llama-server",
            bg=C["panel"], fg=C["muted"], font=(FONT_UI, 8), anchor="w"
        ).pack(fill="x", pady=(2, 4))

        chk(pad, "退出时关闭后端", self.var_stop_on_exit).pack(fill="x")

        # ================= 第 2 列：聊天区 =================
        right = tk.Frame(self.root, bg=C["chat_bg"])
        right.grid(row=0, column=2, sticky="nsew")
        right.columnconfigure(0, weight=1)
        right.rowconfigure(1, weight=1)

        # 顶部条
        top = tk.Frame(right, bg=C["bg"])
        top.grid(row=0, column=0, sticky="ew")
        self.lbl_chat_title = tk.Label(
            top, text="新对话", bg=C["bg"], fg=C["fg"],
            font=(FONT_UI, 11, "bold"), anchor="w"
        )
        self.lbl_chat_title.pack(side="left", padx=_s(16), pady=_s(8))
        self.lbl_speed = tk.Label(
            top, text="", bg=C["bg"], fg=C["muted"], font=(FONT_UI, 9), anchor="e"
        )
        self.lbl_speed.pack(side="right", padx=(_s(6), _s(16)), pady=_s(8))
        self.lbl_ctx = tk.Label(
            top, text="上下文 0/8192", bg=C["bg"], fg=C["muted"],
            font=(FONT_UI, 9), anchor="e"
        )
        self.lbl_ctx.pack(side="right", padx=_s(6), pady=_s(8))

        # 聊天记录
        chat_wrap = tk.Frame(right, bg=C["chat_bg"])
        chat_wrap.grid(row=1, column=0, sticky="nsew")
        chat_wrap.columnconfigure(0, weight=1)
        chat_wrap.rowconfigure(0, weight=1)

        self.chat = tk.Text(
            chat_wrap, bg=C["chat_bg"], fg=C["fg"], insertbackground=C["fg"],
            relief="flat", wrap="word", state="disabled",
            font=(FONT_UI, 11), padx=_s(22), pady=_s(16), spacing1=2, spacing3=2,
            highlightthickness=0, cursor="arrow"
        )
        self.chat.grid(row=0, column=0, sticky="nsew")
        sb = ThinScrollbar(
            chat_wrap, command=self.chat.yview,
            trough=C["chat_bg"], thumb="#39415a", width=_s(10),
        )
        sb.grid(row=0, column=1, sticky="ns")
        self.chat.configure(yscrollcommand=sb.set)
        self.chat.bind("<Control-c>", self._on_chat_ctrl_c)
        self.chat.bind("<Control-C>", self._on_chat_ctrl_c)
        self.chat.bind("<Button-3>", self._show_chat_menu)

        # 文本标签（含 Markdown 渲染）
        self.chat.tag_configure("role_user", font=(FONT_UI, 9, "bold"), foreground=C["user"], spacing1=14)
        self.chat.tag_configure("role_bot", font=(FONT_UI, 9, "bold"), foreground=C["bot"], spacing1=14)
        self.chat.tag_configure("body", font=(FONT_UI, 11), foreground=C["fg"], lmargin1=2, lmargin2=2)
        self.chat.tag_configure("md_bold", font=(FONT_UI, 11, "bold"), foreground=C["fg"])
        self.chat.tag_configure("md_h1", font=(FONT_UI, 15, "bold"), foreground=C["fg"], spacing1=8, spacing3=3)
        self.chat.tag_configure("md_h2", font=(FONT_UI, 13, "bold"), foreground=C["fg"], spacing1=6, spacing3=2)
        self.chat.tag_configure("md_h3", font=(FONT_UI, 12, "bold"), foreground=C["fg"], spacing1=4, spacing3=2)
        self.chat.tag_configure("md_code", font=(FONT_MONO, 10), foreground="#ffd9a0", background="#252a3a")
        self.chat.tag_configure(
            "md_codeblock", font=(FONT_MONO, 10), foreground="#dfe6f5",
            background="#1b1f2c", lmargin1=14, lmargin2=14, rmargin=14,
            spacing1=4, spacing3=4,
        )
        self.chat.tag_configure("md_code_lang", font=(FONT_UI, 8), foreground=C["muted"], lmargin1=14)
        self.chat.tag_configure("think_hdr", font=(FONT_UI, 9), foreground=C["think"], spacing1=4)
        self.chat.tag_configure("think", font=(FONT_UI, 9, "italic"), foreground=C["think"], lmargin1=2, lmargin2=2)
        self.chat.tag_configure("err", font=(FONT_UI, 10), foreground=C["red"], spacing1=6)
        self.chat.tag_configure("system_note", font=(FONT_UI, 9), foreground=C["muted"], spacing1=8)

        # 右键菜单
        self._chat_menu = tk.Menu(
            self.root, tearoff=0, bg=C["panel2"], fg=C["fg"],
            activebackground=C["accent"], activeforeground="#ffffff",
            bd=0, font=(FONT_UI, 9),
        )
        self._chat_menu.add_command(label="复制选中内容", command=self._on_copy_selection)
        self._chat_menu.add_command(label="复制最后一条回复", command=self._on_copy_last)
        self._chat_menu.add_separator()
        self._chat_menu.add_command(label="重新生成", command=self._on_regenerate)
        self._chat_menu.add_command(label="清空当前对话", command=self._on_clear_chat)

        # 输入区
        bottom = tk.Frame(right, bg=C["bg"])
        bottom.grid(row=2, column=0, sticky="ew")
        bottom.columnconfigure(0, weight=1)

        in_frame = tk.Frame(
            bottom, bg=C["input"], highlightthickness=1,
            highlightbackground=C["border"], highlightcolor=C["accent"]
        )
        in_frame.grid(row=0, column=0, sticky="ew", padx=(_s(16), _s(8)), pady=(_s(10), _s(6)))
        in_frame.columnconfigure(0, weight=1)
        self.input_text = tk.Text(
            in_frame, height=4, bg=C["input"], fg=C["fg"], insertbackground=C["fg"],
            relief="flat", highlightthickness=0, font=(FONT_UI, 11), wrap="word",
            padx=8, pady=6
        )
        self.input_text.grid(row=0, column=0, sticky="ew")
        self.input_text.bind("<Return>", self._on_input_return)
        self.input_text.bind("<FocusIn>", self._on_input_focus_in)
        self.input_text.bind("<FocusOut>", self._on_input_focus_out)

        btns = tk.Frame(bottom, bg=C["bg"])
        btns.grid(row=0, column=1, sticky="se", padx=(0, _s(16)), pady=(_s(10), _s(6)))
        self.btn_send = self._mk_btn(btns, "发送", self._on_send, kind="accent", width=7)
        self.btn_send.pack(side="top", fill="x")
        self.btn_gen_stop = self._mk_btn(btns, "■ 停止生成", self._on_stop_generation)
        self.btn_gen_stop.pack(side="top", fill="x", pady=(4, 0))

        rowb = tk.Frame(bottom, bg=C["bg"])
        rowb.grid(row=1, column=0, columnspan=2, sticky="ew", padx=_s(16), pady=(0, _s(8)))
        self.btn_img = self._mk_btn(rowb, "🖼 附加图片", self._on_image_btn)
        self.btn_img.pack(side="left")
        self.btn_regen = self._mk_btn(rowb, "🔁 重新生成", self._on_regenerate)
        self.btn_regen.pack(side="left", padx=(_s(4), 0))
        self.btn_copy = self._mk_btn(rowb, "📋 复制回复", self._on_copy_last)
        self.btn_copy.pack(side="left", padx=(_s(4), 0))
        self._mk_btn(rowb, "💾 导出对话", self._on_export).pack(side="left", padx=(_s(4), 0))
        self.lbl_footer = tk.Label(
            rowb, text="", bg=C["bg"], fg=C["muted"], font=(FONT_UI, 9), anchor="e"
        )
        self.lbl_footer.pack(side="right")

        self._update_controls()
        self._set_placeholder()

    # -------------------------------------------------------------- 设置读写

    def _on_preset_changed(self, _e=None):
        p = PERF_PRESETS.get(self.var_preset.get())
        if p:
            self.var_threads.set(str(p["threads"]))
        self._update_preset_hint()

    def _update_preset_hint(self):
        p = PERF_PRESETS.get(self.var_preset.get())
        if not p:
            return
        txt = (f"batch {p['batch']} / ubatch {p['ubatch']} · 线程 {p['threads']} · "
               f"优先级 {p['prio']} · poll {p['poll']} · reuse {p['cache_reuse']}")
        try:
            self.lbl_preset_hint.configure(text=txt)
        except Exception:
            pass

    def _apply_settings_to_ui(self):
        s = self.settings
        self.var_ctx.set(str(s.get("context", "8192")))
        self.var_port.set(str(s.get("port", "8080")))
        self.var_ngl.set(str(s.get("gpu_layers", "99")))
        self.var_threads.set(str(s.get("threads", "0")))
        self.var_temp.set(str(s.get("temp", "0.7")))
        self.var_maxtok.set(str(s.get("max_tokens", "2048")))
        self.var_think.set(bool(s.get("thinking", False)))
        self.var_vision.set(bool(s.get("vision", True)))
        self.var_show_think.set(bool(s.get("show_reasoning", True)))
        self.var_stop_on_exit.set(bool(s.get("stop_server_on_exit", True)))
        self.var_host.set(str(s.get("host", "0.0.0.0") or "0.0.0.0"))
        kv = str(s.get("kv_cache", "q8_0") or "q8_0")
        self.var_kv.set(kv if kv in KV_CHOICES else "q8_0")
        pn = str(s.get("preset", "均衡") or "均衡")
        self.var_preset.set(pn if pn in PERF_PRESETS else "均衡")
        self.var_apikey.set(str(s.get("api_key", "") or ""))
        self.var_use_key.set(bool(s.get("use_api_key", True)))
        self._update_preset_hint()
        if s.get("system_prompt"):
            self.txt_sys.insert("1.0", s["system_prompt"])
        self.var_exe.set(s.get("server_exe", ""))

    def _collect_settings(self):
        s = dict(self.settings)
        s["model"] = self.var_model.get()
        p = self._selected_model_path()
        s["model_path"] = str(p) if p else ""
        s["context"] = self.var_ctx.get().strip()
        s["port"] = self.var_port.get().strip()
        s["gpu_layers"] = self.var_ngl.get().strip()
        s["threads"] = self.var_threads.get().strip()
        s["temp"] = self.var_temp.get().strip()
        s["max_tokens"] = self.var_maxtok.get().strip()
        s["thinking"] = bool(self.var_think.get())
        s["vision"] = bool(self.var_vision.get())
        s["show_reasoning"] = bool(self.var_show_think.get())
        s["server_exe"] = self.var_exe.get().strip()
        s["stop_server_on_exit"] = bool(self.var_stop_on_exit.get())
        s["host"] = self.var_host.get().strip() or "0.0.0.0"
        s["kv_cache"] = self.var_kv.get().strip() or "q8_0"
        s["preset"] = self.var_preset.get().strip() or "均衡"
        s["api_key"] = self.var_apikey.get().strip()
        s["use_api_key"] = bool(self.var_use_key.get())
        try:
            s["system_prompt"] = self.txt_sys.get("1.0", "end-1c")
        except Exception:
            pass
        try:
            s["window"] = self.root.geometry()
        except Exception:
            pass
        self.settings = s
        return s

    # -------------------------------------------------------------- 模型列表

    def _model_dirs(self):
        dirs = self.settings.get("model_dirs") or [str(DEFAULT_MODEL_DIR)]
        out = []
        for d in dirs:
            p = Path(d).expanduser()
            if p.exists():
                out.append(p)
        if DEFAULT_MODEL_DIR.exists() and DEFAULT_MODEL_DIR not in out:
            out.append(DEFAULT_MODEL_DIR)
        return out

    def _refresh_models(self, initial=False, _event=None):
        if self._server_starting or self._server_ready:
            if not initial:
                messagebox.showinfo("提示", "请先停止后端再刷新模型。")
            return
        models = scan_models(self._model_dirs())
        self._model_map = {}
        labels = []
        for p in models:
            lb = model_label(p)
            if lb in self._model_map:
                lb = f"{lb}  [{p.parent.name}]"
            self._model_map[lb] = p
            labels.append(lb)
        self.cb_model["values"] = labels
        saved_path = str(self.settings.get("model_path", "") or "").lower()
        cur = self.settings.get("model", "")
        chosen = ""
        for lb, p in self._model_map.items():
            if (saved_path and str(p).lower() == saved_path) or lb == cur:
                chosen = lb
                break
        if not chosen and labels:
            chosen = labels[0]
        self.var_model.set(chosen)
        self._on_model_changed()

    def _selected_model_path(self):
        return self._model_map.get(self.var_model.get())

    def _on_model_changed(self):
        p = self._selected_model_path()
        if not p:
            self.lbl_model_info.configure(text="未找到 GGUF 模型（~/.lmstudio/models）")
            return
        parts = []
        try:
            parts.append(f"{p.stat().st_size / (1024 ** 3):.2f} GB")
        except Exception:
            pass
        mm = find_mmproj(p)
        if mm:
            parts.append(f"👁 视觉投影器 {mm.stat().st_size / (1024 * 1024):.0f} MB")
        if find_chat_template(p):
            parts.append("已套用补丁模板")
        self.lbl_model_info.configure(text=" · ".join(parts))

        # 后端运行期间切换到别的模型：自动停旧启新
        if self._ui_ready and (self._server_ready or self._server_starting):
            running = self._running_model_path
            if running and str(p) != running:
                if self._generating:
                    self._on_stop_generation()
                self._stop_server()
                self._set_status("◐ 正在切换模型…", C["yellow"])
                self._start_server()

    # -------------------------------------------------------------- 后端启动 / 停止

    def _resolved_exe(self):
        v = self.var_exe.get().strip()
        if v:
            p = Path(v)
            if p.exists():
                return p
        return find_llama_server()

    def _start_server(self):
        if self._server_starting or self._server_ready:
            return True
        model = self._selected_model_path()
        if not model or not model.exists():
            messagebox.showerror("没有模型", "没有找到可用的 GGUF 模型，请检查模型目录。")
            return False
        exe = self._resolved_exe()
        if not exe or not exe.exists():
            messagebox.showerror(
                "找不到 llama-server",
                "没有找到 llama-server.exe。\n请在左下方填写路径（可用 LM Studio 自带的 Vulkan 后端目录）。",
            )
            return False

        try:
            port = int(self.var_port.get().strip())
            ctx = int(self.var_ctx.get().strip())
            ngl = int(self.var_ngl.get().strip())
            threads = int(self.var_threads.get().strip())
            if not (1024 <= port <= 65535):
                raise ValueError("端口范围 1024-65535")
            if ctx < 512:
                raise ValueError("上下文至少 512")
        except Exception as e:
            messagebox.showerror("参数错误", f"请检查端口 / 上下文 / GPU 层数 / 线程数：\n{e}")
            return False

        if port_in_use(port):
            messagebox.showerror(
                "端口被占用",
                f"端口 {port} 已被占用。\n请把端口改成别的（如 8081），或先停止占用它的程序。",
            )
            return False

        host = self.var_host.get().strip() or "0.0.0.0"
        kv = self.var_kv.get().strip() or "q8_0"
        api_key = self.var_apikey.get().strip()
        use_key = bool(self.var_use_key.get())
        if use_key and not api_key:
            api_key = gen_api_key()
            try:
                self.var_apikey.set(api_key)
            except Exception:
                pass
        pp = PERF_PRESETS.get(self.var_preset.get().strip()) or PERF_PRESETS["均衡"]

        alias = model.stem
        cmd = [
            str(exe), "-m", str(model),
            "--host", host, "--port", str(port),
            "-c", str(ctx), "-ngl", str(ngl), "-fa", "on",
            "-b", str(pp["batch"]), "-ub", str(pp["ubatch"]),
            "--parallel", "1", "--jinja", "--no-webui",
            "--alias", alias,
            "--prio", str(pp["prio"]), "--poll", str(pp["poll"]),
        ]
        if pp["cache_reuse"] > 0:
            cmd += ["--cache-reuse", str(pp["cache_reuse"])]
        if kv == "q8_0":
            cmd += ["-ctk", "q8_0", "-ctv", "q8_0"]
        if use_key and api_key:
            cmd += ["--api-key", api_key]
        if threads > 0:
            cmd += ["-t", str(threads)]
        if self.var_vision.get():
            mm = find_mmproj(model)
            if mm:
                cmd += ["--mmproj", str(mm)]
        tpl = find_chat_template(model)
        if tpl:
            cmd += ["--chat-template-file", str(tpl)]

        try:
            log_f = open(LOG_PATH, "w", encoding="utf-8", errors="replace")
            cmd_text = " ".join(f'"{c}"' if " " in c else c for c in cmd)
            if api_key:
                cmd_text = cmd_text.replace(api_key, "***")   # 日志里不落明文 Key
            log_f.write(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] CMD: {cmd_text}\n")
            log_f.flush()
        except Exception as e:
            messagebox.showerror("日志错误", f"无法写日志文件：\n{e}")
            return False

        self._server_lines.clear()
        self._brief_log.append("──────── 启动后端 ────────")
        self._brief_total += 1
        try:
            proc = subprocess.Popen(
                cmd,
                cwd=str(exe.parent),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except Exception as e:
            log_f.close()
            messagebox.showerror("启动失败", f"无法启动 llama-server：\n{e}")
            return False

        self._server_proc = proc
        self._server_starting = True
        self._server_ready = False
        self._running_model_path = str(model)
        self._running_api_key = api_key if (use_key and api_key) else ""
        self._set_status("◐ 正在启动后端…", C["yellow"])
        self._update_controls()

        threading.Thread(target=self._server_reader, args=(proc, log_f), daemon=True).start()
        threading.Thread(target=self._server_waiter, args=(proc, port), daemon=True).start()
        return True

    def _server_reader(self, proc, log_f):
        try:
            for line in iter(proc.stdout.readline, ""):
                self._server_lines.append(line.rstrip("\n"))
                try:
                    b = brief_log_line(line)
                    if b:
                        self._brief_log.append(b)
                        self._brief_total += 1
                except Exception:
                    pass
                try:
                    log_f.write(line)
                    log_f.flush()
                except Exception:
                    pass
        except Exception:
            pass
        finally:
            try:
                log_f.close()
            except Exception:
                pass

    def _server_waiter(self, proc, port):
        t0 = time.time()
        while time.time() - t0 < 240:
            if proc.poll() is not None:
                tail = "\n".join(list(self._server_lines)[-12:])
                self._ui_queue.put(("server_failed", f"llama-server 提前退出（代码 {proc.returncode}）：\n{tail}"))
                return
            if http_health(port):
                self._ui_queue.put(("server_ready", None))
                return
            time.sleep(0.4)
        self._ui_queue.put(("server_failed", "启动超时（240 秒）。\n请查看日志。"))

    def _on_start_clicked(self):
        if self._server_ready or self._server_starting:
            return
        self._pending_autostart = False
        self._start_server()

    def _on_stop_clicked(self):
        if self._generating:
            self._on_stop_generation()
        self._stop_server()

    def _stop_server(self):
        proc = self._server_proc
        self._server_proc = None
        self._server_ready = False
        self._server_starting = False
        self._running_model_path = None
        self._running_api_key = ""
        if proc is not None:
            try:
                proc.terminate()
                try:
                    proc.wait(timeout=4)
                except Exception:
                    proc.kill()
            except Exception:
                pass
        self._pending_autostart = False
        self._set_status("○ 未启动", C["muted"])
        self._update_controls()

    def _on_server_ready(self):
        self._server_starting = False
        self._server_ready = True
        port = self.var_port.get().strip()
        self._set_status(f"● 已就绪 · 端口 {port}", C["green"])
        self._update_controls()
        if self._pending_autostart:
            self._pending_autostart = False
            self._launch_stream()

    def _on_server_failed(self, msg):
        self._server_starting = False
        self._server_ready = False
        self._stop_server()
        self._set_status("○ 启动失败", C["red"])
        self._append_chat(f"⚠ 后端启动失败：{msg}\n", "err")
        self._pending_autostart = False
        messagebox.showerror("后端启动失败", msg[:1200])

    # -------------------------------------------------------------- 会话管理

    def _load_sessions(self):
        self.sessions = []
        try:
            if not CHATS_DIR.exists():
                return
            for f in CHATS_DIR.glob("session_*.json"):
                try:
                    data = json.loads(f.read_text(encoding="utf-8"))
                except Exception:
                    continue
                if not isinstance(data, dict) or not isinstance(data.get("messages"), list):
                    continue
                data.setdefault("id", f.stem.replace("session_", "", 1))
                data.setdefault("title", "新对话")
                data.setdefault("created", "")
                data.setdefault("updated", data.get("created") or "")
                if data["messages"]:
                    self.sessions.append(data)
            self.sessions.sort(key=lambda s: s.get("updated") or "", reverse=True)
        except Exception:
            self.sessions = []

    def _session_path(self, sid):
        return CHATS_DIR / f"session_{sid}.json"

    def _save_session(self, s=None):
        s = s if s is not None else self.session
        if not s:
            return
        try:
            CHATS_DIR.mkdir(exist_ok=True)
            p = self._session_path(s["id"])
            if not s.get("messages"):
                if p.exists():
                    p.unlink()
                return
            s["updated"] = datetime.now().isoformat(timespec="seconds")
            p.write_text(json.dumps(s, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

    def _new_session(self):
        old = self.session
        if old is not None:
            if old.get("messages"):
                self._save_session(old)
            else:
                try:
                    self.sessions.remove(old)
                except ValueError:
                    pass
        now = datetime.now()
        s = {
            "id": now.strftime("%Y%m%d_%H%M%S_%f"),
            "title": "新对话",
            "created": now.isoformat(timespec="seconds"),
            "updated": now.isoformat(timespec="seconds"),
            "messages": [],
        }
        self.sessions.insert(0, s)
        self._activate_session(s, save_old=False)

    def _activate_session(self, s, save_old=True):
        old = self.session
        if save_old and old is not None and old is not s:
            if old.get("messages"):
                self._save_session(old)
            else:
                try:
                    self.sessions.remove(old)
                except ValueError:
                    pass
        self.session = s
        self._history = s.setdefault("messages", [])
        self._cur_content = []
        self._cur_reasoning = []
        self._reasoning_shown = False
        self._content_started = False
        self._assistant_header_start = None
        self._assistant_body_start = None
        self._clear_pending_image()
        self._rebuild_chat_view()
        self._refresh_session_list(select_id=s.get("id"))
        self._update_chat_title()

    def _refresh_session_list(self, select_id=None):
        if not hasattr(self, "lst_sessions"):
            return
        self._suppress_select = True
        try:
            self.lst_sessions.delete(0, "end")
            self._session_ids = []
            cur_id = self.session.get("id") if self.session else None
            for s in self.sessions:
                if not s.get("messages") and s.get("id") != cur_id:
                    continue
                self._session_ids.append(s.get("id"))
                t = s.get("title") or "新对话"
                t = re.sub(r"\s+", " ", t).strip() or "新对话"
                short = t if len(t) <= 15 else t[:14] + "…"
                self.lst_sessions.insert("end", "  " + short)
            target = select_id if select_id is not None else cur_id
            if target in self._session_ids:
                idx = self._session_ids.index(target)
                self.lst_sessions.selection_clear(0, "end")
                self.lst_sessions.selection_set(idx)
                self.lst_sessions.see(idx)
        finally:
            self._suppress_select = False

    def _on_session_select(self, _e=None):
        if self._suppress_select:
            return
        sel = self.lst_sessions.curselection()
        if not sel:
            return
        idx = sel[0]
        if idx >= len(self._session_ids):
            return
        sid = self._session_ids[idx]
        if self.session and sid == self.session.get("id"):
            return
        if self._generating:
            messagebox.showinfo("提示", "正在生成中，请先点“停止生成”再切换会话。")
            self._refresh_session_list(select_id=self.session.get("id") if self.session else None)
            return
        s = next((x for x in self.sessions if x.get("id") == sid), None)
        if s:
            self._activate_session(s)

    def _on_new_chat(self):
        if self._generating:
            messagebox.showinfo("提示", "正在生成中，请先点“停止生成”。")
            return
        self._new_session()

    def _on_rename_session(self):
        if not self.session:
            return
        dlg = TextPromptDialog(
            self.root, "重命名会话", "新的会话标题：", self.session.get("title", "")
        )
        if dlg.result:
            self.session["title"] = dlg.result[:48]
            self._save_session()
            self._refresh_session_list(select_id=self.session.get("id"))
            self._update_chat_title()

    def _on_delete_session(self):
        if not self.session:
            return
        if self._generating:
            messagebox.showinfo("提示", "正在生成中，请先点“停止生成”。")
            return
        cur = self.session
        if not cur.get("messages"):
            messagebox.showinfo("提示", "当前是个空会话，没有可删除的内容。")
            return
        name = cur.get("title") or "新对话"
        if not messagebox.askyesno("删除会话", f"确定删除会话「{name}」吗？\n此操作不可恢复。"):
            return
        try:
            self._session_path(cur["id"]).unlink(missing_ok=True)
        except Exception:
            pass
        try:
            self.sessions.remove(cur)
        except ValueError:
            pass
        self.session = None
        self._history = []
        if self.sessions:
            self._activate_session(self.sessions[0], save_old=False)
        else:
            self._new_session()

    def _on_clear_chat(self):
        if self._generating:
            messagebox.showinfo("提示", "正在生成中，请先点“停止生成”。")
            return
        if not self.session or not self._history:
            return
        if not messagebox.askyesno("清空对话", "确定清空当前会话的所有消息吗？\n此操作不可恢复。"):
            return
        self._history.clear()
        self.session["title"] = "新对话"
        self._save_session()
        self._rebuild_chat_view()
        self._refresh_session_list(select_id=self.session.get("id"))
        self._update_chat_title()

    def _ensure_session_title(self):
        if not self.session:
            return
        if (self.session.get("title") or "新对话") != "新对话":
            return
        for m in self._history:
            if m.get("role") == "user":
                t = re.sub(r"\s+", " ", self._extract_text(m.get("content"))).strip()
                if t:
                    self.session["title"] = (t[:22] + "…") if len(t) > 22 else t
                break
        self._update_chat_title()

    def _update_chat_title(self):
        try:
            t = (self.session or {}).get("title") or "新对话"
            self.lbl_chat_title.configure(text=t)
        except Exception:
            pass

    def _on_export(self):
        if not self.session or not self._history:
            messagebox.showinfo("提示", "当前没有可导出的对话。")
            return
        try:
            CHATS_DIR.mkdir(exist_ok=True)
            fn = CHATS_DIR / f"export_{datetime.now():%Y%m%d_%H%M%S}.json"
            data = {
                "exported_at": datetime.now().isoformat(timespec="seconds"),
                "model": self.var_model.get(),
                "system_prompt": self.txt_sys.get("1.0", "end-1c"),
                "title": self.session.get("title", ""),
                "messages": self._history,
            }
            fn.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            messagebox.showinfo("已导出", f"对话已保存到：\n{fn}")
        except Exception as e:
            messagebox.showerror("导出失败", str(e))

    # -------------------------------------------------------------- 聊天渲染

    @staticmethod
    def _extract_text(content):
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            parts = []
            for p in content:
                if isinstance(p, dict) and p.get("type") == "text":
                    parts.append(str(p.get("text", "")))
            return "\n".join(parts)
        return str(content or "")

    def _chat_ends_with_newline(self):
        try:
            return self.chat.get("end-2c", "end-1c") == "\n"
        except Exception:
            return True

    def _show_welcome(self):
        self._append_chat(
            "👋 欢迎使用 LocalChat（llama.cpp 轻量前端）\n"
            "1. 左侧「会话」管理历史对话；「＋ 新对话」开新会话\n"
            "2. 选好模型后点「▶ 启动后端」，或直接输入消息回车（会自动启动后端）\n"
            "3. Enter 发送 · Shift+Enter 换行 · Ctrl+C 复制选中 · 右键更多操作（重新生成 / 复制回复）\n"
            "4. 「🖼 附加图片」可发图（需带 mmproj 的模型并勾选视觉投影器）；开启后端后还会暴露 OpenAI 兼容 API\n",
            "system_note",
        )

    def _append_chat(self, text, tag):
        self.chat.configure(state="normal")
        self.chat.insert("end", text, tag)
        self.chat.configure(state="disabled")
        self.chat.see("end")

    def _insert_inline(self, text, base_tag="body"):
        """行内 Markdown：**粗体** 与 `行内代码`。"""
        parts = re.split(r"(\*\*[^*\n]+\*\*|`[^`\n]+`)", text)
        for p in parts:
            if not p:
                continue
            if len(p) > 4 and p.startswith("**") and p.endswith("**"):
                self._append_chat(p[2:-2], "md_bold")
            elif len(p) > 2 and p.startswith("`") and p.endswith("`"):
                self._append_chat(p[1:-1], "md_code")
            else:
                self._append_chat(p, base_tag)

    def _insert_markdown(self, text):
        """轻量 Markdown 渲染：标题、列表、粗体、行内代码、围栏代码块。"""
        if not text:
            return
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        lines = text.split("\n")
        if lines and lines[-1] == "":
            lines = lines[:-1]
        i, n = 0, len(lines)
        while i < n:
            line = lines[i]
            stripped = line.lstrip()
            if stripped.startswith("```"):
                lang = stripped[3:].strip()
                i += 1
                code_lines = []
                while i < n and not lines[i].strip().startswith("```"):
                    code_lines.append(lines[i])
                    i += 1
                i += 1  # 跳过结尾围栏
                if not self._chat_ends_with_newline():
                    self._append_chat("\n", "body")
                if lang:
                    self._append_chat(lang + "\n", "md_code_lang")
                self._append_chat("\n".join(code_lines) + "\n", "md_codeblock")
                self._append_chat("\n", "body")
                continue
            if stripped.startswith("### "):
                self._insert_inline(stripped[4:], "md_h3")
                self._append_chat("\n", "body")
            elif stripped.startswith("## "):
                self._insert_inline(stripped[3:], "md_h2")
                self._append_chat("\n", "body")
            elif stripped.startswith("# "):
                self._insert_inline(stripped[2:], "md_h1")
                self._append_chat("\n", "body")
            elif stripped.startswith("- ") or stripped.startswith("* "):
                prefix = line[: len(line) - len(stripped)]
                self._append_chat(prefix + "•  ", "body")
                self._insert_inline(stripped[2:], "body")
                self._append_chat("\n", "body")
            else:
                self._insert_inline(line, "body")
                self._append_chat("\n", "body")
            i += 1

    def _append_user_message(self, text, image_path=None, ts=""):
        self._append_chat(f"你  ·  {ts}\n" if ts else "你\n", "role_user")
        if text:
            self._append_chat(f"{text}\n", "body")
        if image_path is not None:
            self._append_chat(f"🖼 已附加图片：{image_path.name}\n", "system_note")

    def _begin_assistant_message(self):
        ts = datetime.now().strftime("%H:%M:%S")
        try:
            self._assistant_header_start = self.chat.index("end-1c")
        except Exception:
            self._assistant_header_start = None
        self._append_chat(f"助手  ·  {ts}\n", "role_bot")
        try:
            self._assistant_body_start = self.chat.index("end-1c")
        except Exception:
            self._assistant_body_start = None
        return ts

    def _render_assistant_body(self, reasoning, content):
        if reasoning and self.var_show_think.get():
            self._append_chat("💭 思考\n", "think_hdr")
            self._append_chat(reasoning.rstrip("\n") + "\n", "think")
        if content:
            self._insert_markdown(content)
        if not content.endswith("\n"):
            self._append_chat("\n", "body")

    def _render_message(self, msg):
        role = msg.get("role")
        ts = msg.get("time", "")
        if role == "user":
            self._append_chat(f"你  ·  {ts}\n" if ts else "你\n", "role_user")
            text = self._extract_text(msg.get("content"))
            if text:
                self._append_chat(text.rstrip("\n") + "\n", "body")
            if msg.get("image_name"):
                self._append_chat(f"🖼 已附加图片：{msg['image_name']}\n", "system_note")
        elif role == "assistant":
            self._append_chat(f"助手  ·  {ts}\n" if ts else "助手\n", "role_bot")
            self._render_assistant_body(
                msg.get("reasoning") or "", self._extract_text(msg.get("content"))
            )

    def _rebuild_chat_view(self):
        self.chat.configure(state="normal")
        self.chat.delete("1.0", "end")
        self.chat.configure(state="disabled")
        self._assistant_header_start = None
        self._assistant_body_start = None
        self._set_speed("")
        if not self._history:
            self._ctx_used = 0
            self._show_welcome()
        else:
            for m in self._history:
                self._render_message(m)
            last_usage = None
            for m in reversed(self._history):
                if m.get("role") == "assistant" and isinstance(m.get("usage"), dict):
                    last_usage = m["usage"]
                    break
            try:
                self._ctx_used = int((last_usage or {}).get("total_tokens") or 0)
            except Exception:
                self._ctx_used = 0
        self._update_ctx_label()

    # -------------------------------------------------------------- 输入框

    def _set_placeholder(self):
        self._placeholder_active = True
        self.input_text.delete("1.0", "end")
        self.input_text.insert("1.0", "输入消息…  Enter 发送，Shift+Enter 换行")
        self.input_text.configure(fg=C["muted"])

    def _on_input_focus_in(self, _e):
        if self._placeholder_active:
            self.input_text.delete("1.0", "end")
            self.input_text.configure(fg=C["fg"])
            self._placeholder_active = False

    def _on_input_focus_out(self, _e):
        if not self._placeholder_active and not self.input_text.get("1.0", "end").strip():
            self._set_placeholder()

    def _get_input_text(self):
        if self._placeholder_active:
            return ""
        return self.input_text.get("1.0", "end-1c")

    def _on_input_return(self, event):
        if event.state & 0x0001:  # Shift
            return None
        self._on_send()
        return "break"

    # -------------------------------------------------------------- 图片附件

    def _on_image_btn(self):
        if self._generating:
            return
        if self._pending_image is not None:
            self._clear_pending_image()
            return
        f = filedialog.askopenfilename(
            title="选择要附加的图片",
            filetypes=[
                ("图片文件", "*.png *.jpg *.jpeg *.webp *.bmp *.gif"),
                ("所有文件", "*.*"),
            ],
        )
        if not f:
            return
        self._pending_image = Path(f)
        name = self._pending_image.name
        if len(name) > 16:
            name = name[:7] + "…" + name[-7:]
        self.btn_img.configure(text=f"🖼 {name} ✕", bg=C["border"])

    def _clear_pending_image(self):
        self._pending_image = None
        try:
            self.btn_img.configure(text="🖼 附加图片", bg=C["panel2"])
        except Exception:
            pass

    def _build_user_message(self, text, img, ts):
        msg = {"role": "user", "content": text, "time": ts}
        if img is None:
            return msg
        msg["image_name"] = img.name
        try:
            data_url = image_to_data_url(img)
        except Exception as e:
            messagebox.showerror("读取图片失败", str(e))
            return msg
        parts = []
        if text:
            parts.append({"type": "text", "text": text})
        parts.append({"type": "image_url", "image_url": {"url": data_url}})
        msg["content"] = parts
        return msg

    # -------------------------------------------------------------- 发送 / 生成

    def _on_send(self):
        if self._generating:
            return
        text = self._get_input_text().strip()
        img = self._pending_image
        if img is not None and not img.exists():
            img = None
            self._clear_pending_image()
        if not text and img is None:
            return

        if img is not None:
            model = self._selected_model_path()
            has_mm = bool(model and find_mmproj(model))
            if not has_mm or not self.var_vision.get():
                messagebox.showwarning(
                    "视觉未启用",
                    "发送图片需要视觉能力：\n"
                    "1) 该模型目录里要有 mmproj 文件；\n"
                    "2) 勾选左侧「启用视觉投影器」；\n"
                    "3) 如果后端已在运行，请先「停止」再重新启动。",
                )
                return

        if not text and img is not None:
            text = "请描述这张图片。"

        if self._placeholder_active:
            self._placeholder_active = False
        self.input_text.delete("1.0", "end")
        self.input_text.configure(fg=C["fg"])
        self._set_placeholder()
        self.root.focus_set()

        ts = datetime.now().strftime("%H:%M:%S")
        self._append_user_message(text, img, ts)
        self._history.append(self._build_user_message(text, img, ts))
        self._clear_pending_image()

        self._ensure_session_title()
        self._refresh_session_list(select_id=self.session.get("id") if self.session else None)
        self._save_session()

        if not self._server_ready:
            self._pending_autostart = True
            if not self._start_server():
                self._pending_autostart = False
                self._history.pop()
            return
        self._launch_stream()

    def _read_request_params(self):
        return {
            "temperature": float(self.var_temp.get().strip() or 0.7),
            "top_p": 0.95,
            "max_tokens": int(self.var_maxtok.get().strip() or 2048),
            "thinking": bool(self.var_think.get()),
            "model": (self._selected_model_path().stem if self._selected_model_path() else "local"),
        }

    def _launch_stream(self):
        if not self._server_ready:
            return
        try:
            params = self._read_request_params()
        except Exception as e:
            messagebox.showerror("参数错误", f"温度/最大回复参数无效：\n{e}")
            return

        sys_txt = self.txt_sys.get("1.0", "end-1c").strip()
        api_messages = []
        if sys_txt:
            api_messages.append({"role": "system", "content": sys_txt})
        for m in self._history:
            if m.get("role") in ("user", "assistant"):
                api_messages.append({"role": m["role"], "content": m["content"]})

        self._cur_content = []
        self._cur_reasoning = []
        self._reasoning_shown = False
        self._content_started = False
        self._chunk_count = 0
        self._first_tok_time = None
        self._req_start = time.time()
        self._stop_event.clear()
        self._generating = True
        self._assistant_time = self._begin_assistant_message()
        self._update_controls()
        self._set_speed("生成中…")

        port = int(self.var_port.get().strip())
        token = self._running_api_key or ""
        threading.Thread(
            target=self._stream_worker,
            args=(api_messages, params, port, token),
            daemon=True,
        ).start()

    def _stream_worker(self, messages, params, port, token=""):
        q = self._ui_queue
        conn = None
        try:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=900)
            self._active_conn = conn
            body = {
                "model": params["model"],
                "messages": messages,
                "stream": True,
                "temperature": params["temperature"],
                "top_p": params["top_p"],
                "max_tokens": params["max_tokens"],
                "stream_options": {"include_usage": True},
                "chat_template_kwargs": {"enable_thinking": bool(params["thinking"])},
            }
            payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
            hdrs = {"Content-Type": "application/json", "Accept": "text/event-stream"}
            if token:
                hdrs["Authorization"] = f"Bearer {token}"
            conn.request(
                "POST", "/v1/chat/completions", body=payload, headers=hdrs,
            )
            resp = conn.getresponse()
            if resp.status != 200:
                raw = resp.read().decode("utf-8", "replace")
                try:
                    j = json.loads(raw)
                    err = j.get("error", {}).get("message", raw) if isinstance(j.get("error"), dict) else raw
                except Exception:
                    err = raw
                q.put(("error", f"HTTP {resp.status}: {err[:600]}"))
                return

            usage = None
            while not self._stop_event.is_set():
                raw_line = resp.readline()
                if not raw_line:
                    break
                line = raw_line.decode("utf-8", "replace").strip()
                if not line or not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                try:
                    obj = json.loads(data)
                except Exception:
                    continue
                if obj.get("usage"):
                    usage = obj["usage"]
                choices = obj.get("choices") or []
                if not choices:
                    continue
                delta = choices[0].get("delta") or {}
                rc = delta.get("reasoning_content")
                if rc:
                    q.put(("delta_reasoning", rc))
                c = delta.get("content")
                if c:
                    q.put(("delta_content", c))

            if self._stop_event.is_set():
                q.put(("done", {"stopped": True, "usage": usage}))
            else:
                q.put(("done", {"stopped": False, "usage": usage}))
        except Exception as e:
            if self._stop_event.is_set():
                q.put(("done", {"stopped": True, "usage": None}))
            else:
                q.put(("error", str(e)))
        finally:
            try:
                conn.close()
            except Exception:
                pass
            self._active_conn = None

    def _on_delta_content(self, text):
        self._cur_content.append(text)
        self._chunk_count += 1
        if self._first_tok_time is None:
            self._first_tok_time = time.time()
        if self._reasoning_shown and not self._content_started:
            self._content_started = True
            self._append_chat("\n", "body")
        self._append_chat(text, "body")

    def _on_delta_reasoning(self, text):
        self._cur_reasoning.append(text)
        self._chunk_count += 1
        if self._first_tok_time is None:
            self._first_tok_time = time.time()
        if not self.var_show_think.get():
            return
        if not self._reasoning_shown:
            self._reasoning_shown = True
            self._append_chat("💭 思考\n", "think_hdr")
        self._append_chat(text, "think")

    def _on_done(self, info):
        self._generating = False
        self._stop_event.clear()
        self._active_conn = None

        content = "".join(self._cur_content)
        reasoning = "".join(self._cur_reasoning)
        usage = info.get("usage") if isinstance(info, dict) else None
        stopped = bool(isinstance(info, dict) and info.get("stopped"))

        # 把流式阶段的纯文本替换成 Markdown 渲染结果
        if self._assistant_body_start is not None:
            self.chat.configure(state="normal")
            try:
                self.chat.delete(self._assistant_body_start, "end-1c")
            except Exception:
                pass
            self.chat.configure(state="disabled")
        self._render_assistant_body(reasoning, content)

        if content.strip() or reasoning.strip():
            msg = {
                "role": "assistant",
                "content": content,
                "reasoning": reasoning,
                "time": self._assistant_time,
            }
            if isinstance(usage, dict):
                msg["usage"] = usage
                try:
                    tot = usage.get("total_tokens")
                    if not tot:
                        tot = int(usage.get("prompt_tokens", 0)) + int(usage.get("completion_tokens", 0))
                    self._ctx_used = int(tot or 0)
                except Exception:
                    pass
            self._history.append(msg)
            self._save_session()
        else:
            self._append_chat("（没有生成任何内容）\n", "system_note")

        elapsed = (time.time() - self._req_start) if self._req_start else 0
        if self._first_tok_time:
            gen_time = max(0.001, time.time() - self._first_tok_time)
            speed = self._chunk_count / gen_time
            extra = ""
            if isinstance(usage, dict) and usage.get("completion_tokens"):
                extra = f" · {usage['completion_tokens']} tokens"
            self._set_speed(f"⚡ {speed:.1f} tok/s · {elapsed:.1f}s{extra}" + (" · 已停止" if stopped else ""))
        else:
            self._set_speed("")

        self._cur_content = []
        self._cur_reasoning = []
        self._reasoning_shown = False
        self._content_started = False
        self._assistant_body_start = None
        self._update_ctx_label()
        self._update_controls()
        self._update_footer()

    def _on_error(self, msg):
        self._generating = False
        self._stop_event.clear()
        self._active_conn = None
        self._append_chat(f"⚠ 请求失败：{msg}\n", "err")
        self._cur_content = []
        self._cur_reasoning = []
        self._reasoning_shown = False
        self._content_started = False
        self._assistant_body_start = None
        self._set_speed("")
        self._update_controls()
        self._update_footer()

    def _on_stop_generation(self):
        if not self._generating:
            return
        self._stop_event.set()
        conn = self._active_conn
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass

    # -------------------------------------------------------------- 重新生成 / 复制

    def _on_regenerate(self):
        if self._generating:
            return
        if not self._history:
            messagebox.showinfo("提示", "当前会话还没有消息可以重新生成。")
            return
        if self._history[-1].get("role") == "assistant":
            self._history.pop()
        if not any(m.get("role") == "user" for m in self._history):
            messagebox.showinfo("提示", "没有可重新生成的提问。")
            return
        self._rebuild_chat_view()
        self._save_session()
        self._refresh_session_list(select_id=self.session.get("id") if self.session else None)
        if not self._server_ready:
            self._pending_autostart = True
            if not self._start_server():
                self._pending_autostart = False
            return
        self._launch_stream()

    def _copy_to_clipboard(self, text, note="已复制到剪贴板"):
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
            self.root.update()
        except Exception:
            pass
        self._flash_speed(note)

    def _on_copy_last(self):
        msg = next((m for m in reversed(self._history) if m.get("role") == "assistant"), None)
        content = self._extract_text(msg.get("content")) if msg else ""
        if not content.strip():
            messagebox.showinfo("提示", "还没有可复制的回复。")
            return
        self._copy_to_clipboard(content)

    def _on_copy_selection(self):
        try:
            sel = self.chat.get("sel.first", "sel.last")
        except tk.TclError:
            sel = ""
        if sel:
            self._copy_to_clipboard(sel)

    def _on_chat_ctrl_c(self, _event=None):
        try:
            sel = self.chat.get("sel.first", "sel.last")
        except tk.TclError:
            sel = ""
        if sel:
            self._copy_to_clipboard(sel)
            return "break"
        return None

    def _show_chat_menu(self, event):
        try:
            self._chat_menu.tk_popup(event.x_root, event.y_root)
        finally:
            try:
                self._chat_menu.grab_release()
            except Exception:
                pass

    # -------------------------------------------------------------- 其他 UI

    def _browse_exe(self):
        f = filedialog.askopenfilename(
            title="选择 llama-server.exe",
            filetypes=[("llama-server", "llama-server.exe"), ("可执行文件", "*.exe"), ("所有文件", "*.*")],
        )
        if f:
            self.var_exe.set(f)

    def _open_models_dir(self):
        dirs = self._model_dirs()
        d = dirs[0] if dirs else DEFAULT_MODEL_DIR
        try:
            os.startfile(str(d))
        except Exception:
            pass

    def _open_server_panel(self):
        try:
            p = self._server_panel
            if p is not None and p.winfo_exists():
                p.deiconify()
                p.lift()
                p.focus_set()
                return
        except Exception:
            pass
        try:
            self._server_panel = ServerPanel(self)
        except Exception as e:
            messagebox.showerror("服务面板", f"打开服务面板失败：{e}")

    def _open_log(self):
        try:
            if LOG_PATH.exists():
                os.startfile(str(LOG_PATH))
            else:
                messagebox.showinfo("日志", "还没有日志，先启动一次后端。")
        except Exception:
            pass

    def _set_status(self, text, color):
        self.lbl_status.configure(text=text, fg=color)

    def _set_speed(self, text):
        self._speed_text = text or ""
        try:
            self.lbl_speed.configure(text=self._speed_text, fg=C["muted"])
        except Exception:
            pass

    def _flash_speed(self, text):
        try:
            self.lbl_speed.configure(text=text, fg=C["green"])
        except Exception:
            pass
        self.root.after(1600, lambda: self._set_speed(self._speed_text))

    def _update_ctx_label(self):
        try:
            ctx = int(str(self.var_ctx.get()).strip())
        except Exception:
            ctx = 8192
        used = int(getattr(self, "_ctx_used", 0) or 0)
        ratio = used / ctx if ctx > 0 else 0
        color = C["muted"]
        if ratio >= 0.9:
            color = C["red"]
        elif ratio >= 0.75:
            color = C["yellow"]
        try:
            self.lbl_ctx.configure(text=f"上下文 {used}/{ctx}", fg=color)
        except Exception:
            pass

    def _api_urls(self):
        port = self.var_port.get().strip() or "8080"
        host = self.var_host.get().strip() or "0.0.0.0"
        return api_base_urls(host, port)

    def _update_api_label(self):
        try:
            if self._server_ready:
                url = self._api_urls()[0]
                self.lbl_api.configure(text=f"API: {url}", fg=C["green"])
                self.btn_copy_api.configure(state="normal")
            else:
                self.lbl_api.configure(text="API：启动后端后可用（OpenAI 兼容）", fg=C["muted"])
                self.btn_copy_api.configure(state="disabled")
        except Exception:
            pass

    def _copy_api_url(self):
        if not self._server_ready:
            return
        self._copy_to_clipboard(self._api_urls()[0], "已复制 API 地址")

    def _update_controls(self):
        busy = self._server_starting or self._server_ready
        self.btn_start.configure(
            state="disabled" if busy else "normal",
            bg=C["panel2"] if busy else C["accent"],
        )
        self.btn_stop.configure(state="normal" if busy else "disabled")
        st = "disabled" if busy else "normal"
        self.cb_model.configure(state="readonly")   # 运行中也可切模型（会自动重启后端）
        self.ent_exe.configure(state=st)
        self.cb_ctx.configure(state=st)
        for w in (self.ent_port, self.ent_ngl, self.ent_threads):
            w.configure(state=st)
        self.cb_host.configure(state=st)
        self.ent_apikey.configure(state=st)
        self.chk_auth.configure(state=st)
        self.cb_preset.configure(state="disabled" if busy else "readonly")
        self.cb_kv.configure(state="disabled" if busy else "readonly")
        self.chk_vision.configure(state=st)
        gen_state = "disabled" if self._generating else "normal"
        self.btn_img.configure(state=gen_state)
        self.btn_regen.configure(state=gen_state)
        self.btn_copy.configure(state=gen_state)
        self.btn_new_chat.configure(state=gen_state)
        self.btn_send.configure(state=gen_state)
        self.btn_gen_stop.configure(state="normal" if self._generating else "disabled")
        self._update_api_label()
        if self._server_ready:
            model_stem = self._selected_model_path().stem if self._selected_model_path() else ""
            self.lbl_footer.configure(text=f"端口 {self.var_port.get()} · {model_stem}")
        elif self._server_starting:
            self.lbl_footer.configure(text="后端启动中…")
        else:
            self.lbl_footer.configure(text="后端未启动 · 发送消息会自动启动")

    def _update_footer(self):
        if self._server_ready:
            model_stem = self._selected_model_path().stem if self._selected_model_path() else ""
            self.lbl_footer.configure(text=f"端口 {self.var_port.get()} · {model_stem}")

    # -------------------------------------------------------------- 消息队列

    def _poll_queue(self):
        try:
            for _ in range(100):
                kind, payload = self._ui_queue.get_nowait()
                if kind == "server_ready":
                    self._on_server_ready()
                elif kind == "server_failed":
                    self._on_server_failed(payload)
                elif kind == "delta_content":
                    self._on_delta_content(payload)
                elif kind == "delta_reasoning":
                    self._on_delta_reasoning(payload)
                elif kind == "done":
                    self._on_done(payload)
                elif kind == "error":
                    self._on_error(payload)
        except queue.Empty:
            pass
        self.root.after(40, self._poll_queue)

    # -------------------------------------------------------------- 关闭

    def _on_close(self):
        try:
            if self._generating:
                self._on_stop_generation()
            if self.session and self.session.get("messages"):
                self._save_session()
            self._collect_settings()
            save_settings(self.settings)
            if (self._server_ready or self._server_starting) and self.var_stop_on_exit.get():
                self._stop_server()
        except Exception:
            pass
        try:
            self.root.destroy()
        except Exception:
            pass


def main():
    enable_dpi_awareness()
    root = tk.Tk()
    try:
        ico = resource_path("assets/localchat.ico")
        if ico.exists():
            root.iconbitmap(default=str(ico))
    except Exception:
        pass
    app = LocalChatApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()