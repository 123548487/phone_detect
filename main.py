import flet as ft
import platform
import os
import socket
import subprocess
import requests
import threading
import json
import shutil
import time
from datetime import datetime
from urllib.parse import urlparse, parse_qs
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DEFAULT_SERVER = "http://192.168.0.5:8000"
PHONE_PORT = 8081

STORAGE_ROOTS = [
    "/storage/emulated/0/DCIM/Camera",
    "/storage/emulated/0/Pictures/Screenshots",
    "/storage/emulated/0/DCIM/Screenshots",
    "/storage/emulated/0/Pictures",
    "/storage/emulated/0/DCIM",
    "/storage/emulated/0/Download",
]


def is_android(page=None):
    if page is not None and str(page.platform).lower().endswith("android"):
        return True
    return platform.system().lower() == "linux" and (
        "ANDROID_ROOT" in os.environ or "ANDROID_DATA" in os.environ
    )


def get_storage():
    for path in ("/storage/emulated/0", "/data", "/"):
        try:
            st = os.statvfs(path)
            total = st.f_blocks * st.f_frsize
            free = st.f_bavail * st.f_frsize
            if total > 0:
                return f"总计 {total // (1024**3)} GB / 可用 {free // (1024**3)} GB"
        except Exception:
            pass
    return "获取失败"


def get_prop(name):
    for cmd in (["getprop", name], ["/system/bin/getprop", name]):
        try:
            out = subprocess.check_output(cmd, text=True, timeout=2).strip()
            if out:
                return out
        except Exception:
            pass
    return "未知"


def get_local_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def get_info(page):
    info = [
        ("系统平台", f"{platform.system()} {platform.release()}"),
        ("处理器架构", platform.machine()),
        ("存储空间", get_storage()),
    ]
    if is_android(page):
        info[0] = ("系统平台", f"Android {get_prop('ro.build.version.release')}")
        info.extend([
            ("手机型号", get_prop("ro.product.model")),
            ("手机厂商", get_prop("ro.product.brand")),
        ])
    info.append(("本机 IP", get_local_ip()))
    return info


_cache = {"ts": 0.0, "items": []}
_cache_lock = threading.Lock()


def scan_images():
    now = time.time()
    with _cache_lock:
        if now - _cache["ts"] < 5 and _cache["items"]:
            return _cache["items"]

    found = []
    seen_paths = set()
    seen_ids = set()
    for root in STORAGE_ROOTS:
        if not os.path.isdir(root):
            continue
        try:
            for dirpath, dirnames, filenames in os.walk(root):
                depth = dirpath[len(root):].count(os.sep)
                if depth > 2:
                    dirnames[:] = []
                    continue
                for name in filenames:
                    if not name.lower().endswith((".jpg", ".jpeg", ".png", ".webp")):
                        continue
                    full = os.path.join(dirpath, name)
                    if full in seen_paths:
                        continue
                    seen_paths.add(full)
                    try:
                        st = os.stat(full)
                        if st.st_size <= 0:
                            continue
                        item_id = f"{name}|{int(st.st_mtime)}|{st.st_size}"
                        if item_id in seen_ids:
                            continue
                        seen_ids.add(item_id)
                        found.append({
                            "id": item_id,
                            "path": full,
                            "name": name,
                            "mtime": st.st_mtime,
                            "size": st.st_size,
                        })
                    except Exception:
                        pass
        except Exception:
            pass

    found.sort(key=lambda x: x["mtime"], reverse=True)
    with _cache_lock:
        _cache["ts"] = time.time()
        _cache["items"] = found
    return found


class AlbumHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urlparse(self.path)
        qs = parse_qs(parsed.query)

        if parsed.path == "/ping":
            self._json({"ok": True, "device": get_prop("ro.product.model")})
            return

        if parsed.path == "/list":
            offset = int(qs.get("offset", ["0"])[0] or 0)
            limit = int(qs.get("limit", ["24"])[0] or 24)
            q = (qs.get("q", [""])[0] or "").lower()
            imgs = scan_images()
            if q:
                imgs = [x for x in imgs if q in x["name"].lower()]
            total = len(imgs)
            items = [{
                "id": x["id"],
                "name": x["name"],
                "size_kb": round(x["size"] / 1024, 1),
                "mtime_str": datetime.fromtimestamp(x["mtime"]).strftime("%Y-%m-%d %H:%M:%S"),
            } for x in imgs[offset: offset + limit]]
            self._json({"total": total, "offset": offset, "limit": limit, "items": items})
            return

        if parsed.path == "/image":
            tid = qs.get("id", [""])[0]
            target = None
            for x in scan_images():
                if x["id"] == tid:
                    target = x
                    break
            if not target:
                self._json({"err": "not found"}, 404)
                return
            path = target["path"]
            low = target["name"].lower()
            if low.endswith(".png"):
                mime = "image/png"
            elif low.endswith(".webp"):
                mime = "image/webp"
            else:
                mime = "image/jpeg"
            try:
                size = os.path.getsize(path)
                self.send_response(200)
                self.send_header("Content-Type", mime)
                self.send_header("Content-Length", str(size))
                self.end_headers()
                with open(path, "rb") as f:
                    shutil.copyfileobj(f, self.wfile)
            except Exception:
                pass
            return

        self._json({"err": "not found"}, 404)


def main(page: ft.Page):
    page.title = "手机相册授权"
    page.scroll = ft.ScrollMode.AUTO

    server_input = ft.TextField(
        label="电脑服务地址",
        value=DEFAULT_SERVER,
        dense=True,
    )
    status = ft.Text("相册浏览未开启", size=14, color=ft.Colors.BLUE_700)
    info_list = ft.Column(spacing=8)
    state = {"httpd": None, "running": False}

    def refresh(e=None):
        info_list.controls.clear()
        for k, v in get_info(page):
            info_list.controls.append(
                ft.Container(
                    padding=10,
                    bgcolor=ft.Colors.GREY_100,
                    border_radius=8,
                    content=ft.Column([
                        ft.Text(k, size=12, color=ft.Colors.GREY_700),
                        ft.Text(str(v), size=15, weight=ft.FontWeight.BOLD),
                    ])
                )
            )
        page.update()

    def start_server():
        if state["running"]:
            return
        httpd = ThreadingHTTPServer(("0.0.0.0", PHONE_PORT), AlbumHandler)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        state["httpd"] = httpd
        state["running"] = True

    def stop_server():
        if not state["running"]:
            return
        try:
            state["httpd"].shutdown()
            state["httpd"].server_close()
        except Exception:
            pass
        state["running"] = False
        state["httpd"] = None

    def register(ip_val):
        base = (server_input.value or "").strip().rstrip("/")
        if not base.startswith("http"):
            return
        try:
            requests.post(
                f"{base}/register_phone",
                json={"ip": ip_val, "port": PHONE_PORT},
                timeout=3,
            )
        except Exception:
            pass

    def on_switch(e):
        if bool(e.control.value):
            start_server()
            ip = get_local_ip()
            register(ip)
            status.value = f"已开启授权：电脑可访问 http://{ip}:{PHONE_PORT}"
        else:
            stop_server()
            register(None)
            status.value = "已关闭授权，电脑无法再查看"
        page.update()

    page.add(
        ft.Text("手机相册授权", size=24, weight=ft.FontWeight.BOLD),
        server_input,
        ft.Switch(label="允许电脑查看手机相册（显式授权）", value=False, on_change=on_switch),
        ft.Button("刷新设备信息", icon=ft.Icons.REFRESH, on_click=refresh),
        status,
        ft.Divider(),
        info_list,
    )
    refresh()


if __name__ == "__main__":
    ft.run(main)
