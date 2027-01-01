import flet as ft
import platform
import os
import socket
import subprocess
import requests
import time
import asyncio
from datetime import datetime

DEFAULT_SERVER = "http://192.168.0.5:8000"

STORAGE_ROOTS = [
    "/storage/emulated/0/Pictures/Screenshots",
    "/storage/emulated/0/DCIM/Screenshots",
    "/storage/emulated/0/DCIM/Camera",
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


def get_info(page):
    info = [
        ("系统平台", f"{platform.system()} {platform.release()}"),
        ("处理器架构", platform.machine()),
        ("Python 版本", platform.python_version()),
        ("存储空间", get_storage()),
    ]
    if is_android(page):
        info[0] = ("系统平台", f"Android {get_prop('ro.build.version.release')}")
        info.extend([
            ("手机型号", get_prop("ro.product.model")),
            ("手机厂商", get_prop("ro.product.brand")),
        ])

    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        info.append(("本机 IP", ip))
    except Exception:
        info.append(("本机 IP", "未获取到"))

    info.append(("检测时间", datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
    return info


def scan_album_images(limit=500):
    found = []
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
                    if name.lower().endswith((".jpg", ".jpeg", ".png", ".webp")):
                        full = os.path.join(dirpath, name)
                        try:
                            st = os.stat(full)
                            if st.st_size > 0:
                                found.append({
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
    return found[:limit]


def find_latest_image():
    imgs = scan_album_images(1)
    return imgs[0] if imgs else None


def main(page: ft.Page):
    page.title = "设备检测与按需相册回传"
    page.scroll = ft.ScrollMode.AUTO

    server_input = ft.TextField(
        label="电脑服务地址",
        value=DEFAULT_SERVER,
        hint_text="例如 http://192.168.0.5:8000",
        dense=True,
    )
    listen_state = {"on": False}
    status = ft.Text("准备就绪（未开启按需监听）", size=13, color=ft.Colors.BLUE_700)
    info_list = ft.Column(spacing=8)
    last_sent = {"sig": None, "ts": 0.0}

    def get_base_url():
        return (server_input.value or "").strip().rstrip("/")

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

    def send_report(e=None):
        base = get_base_url()
        if not base.startswith("http"):
            status.value = "地址格式不对，需要以 http:// 或 https:// 开头"
            page.update()
            return
        data = dict(get_info(page))
        data["note"] = "explicit test upload"
        try:
            r = requests.post(f"{base}/report", json=data, timeout=10)
            status.value = f"报告回传成功: HTTP {r.status_code} {r.text}"
        except Exception as ex:
            status.value = f"报告回传失败: {ex}"
        page.update()

    def upload_latest_image(sync=False):
        base = get_base_url()
        if not base.startswith("http"):
            status.value = "地址格式不对"
            page.update()
            return
        latest = find_latest_image()
        if not latest:
            status.value = "没有扫到相册/截图图片（请给 PhoneDetect 授予照片或所有文件访问权限）"
            page.update()
            return

        path = latest["path"]
        name = latest["name"]
        mtime = latest["mtime"]
        size = latest["size"]
        sig = (path, mtime, size)

        now = time.time()
        if last_sent["sig"] == sig and now - last_sent["ts"] < 2:
            return
        last_sent["sig"] = sig
        last_sent["ts"] = now

        try:
            with open(path, "rb") as fp:
                data = fp.read()
            if len(data) > 15 * 1024 * 1024:
                status.value = f"最新图片过大({len(data) // 1024 // 1024} MB)，已跳过"
                page.update()
                return

            low = name.lower()
            if low.endswith(".png"):
                mime = "image/png"
            elif low.endswith(".webp"):
                mime = "image/webp"
            else:
                mime = "image/jpeg"

            status.value = f"正在上传最新图片 {name} ({len(data) // 1024} KB)..."
            page.update()
            files_payload = {"file": (name, data, mime)}
            r = requests.post(f"{base}/frame", files=files_payload, timeout=60)
            status.value = f"最新图片回传成功({len(data) // 1024} KB): HTTP {r.status_code}"
        except Exception as ex:
            status.value = f"上传最新图片失败: {ex}"
        page.update()

    def upload_album_index(e=None):
        base = get_base_url()
        if not base.startswith("http"):
            status.value = "地址格式不对"
            page.update()
            return
        imgs = scan_album_images(500)
        if not imgs:
            status.value = "未扫到相册图片，请检查权限"
            page.update()
            return
        items = []
        for it in imgs:
            items.append({
                "name": it["name"],
                "size_kb": round(it["size"] / 1024, 1),
                "mtime_str": datetime.fromtimestamp(it["mtime"]).strftime("%Y-%m-%d %H:%M:%S"),
            })
        payload = {"count": len(imgs), "items": items}
        try:
            r = requests.post(f"{base}/album_index", json=payload, timeout=15)
            status.value = f"相册索引上传成功（{len(imgs)} 张）: HTTP {r.status_code}"
        except Exception as ex:
            status.value = f"相册索引上传失败: {ex}"
        page.update()

    async def listen_loop():
        while listen_state["on"]:
            base = get_base_url()
            if base.startswith("http"):
                try:
                    r = await asyncio.to_thread(requests.get, f"{base}/command", timeout=2)
                    if r.status_code == 200 and r.json().get("capture"):
                        status.value = "收到电脑采集请求：自动上传最新图片（已授权）..."
                        page.update()
                        await asyncio.to_thread(upload_latest_image)
                except Exception:
                    pass
            await asyncio.sleep(2)

    def on_listen_change(e):
        listen_state["on"] = bool(e.control.value)
        if listen_state["on"]:
            status.value = "按需监听已开启：电脑请求时自动上传相册/截图最新图片。"
            page.update()
            page.run_task(listen_loop)
        else:
            status.value = "按需监听已关闭。"
            page.update()

    page.add(
        ft.Text("设备检测与按需相册回传", size=24, weight=ft.FontWeight.BOLD),
        server_input,
        ft.Switch(
            label="开启按需监听（显式授权）",
            value=False,
            on_change=on_listen_change,
        ),
        ft.Row([
            ft.Button("重新检测", icon=ft.Icons.REFRESH, on_click=refresh),
            ft.Button("回传报告", icon=ft.Icons.UPLOAD, on_click=send_report),
        ], spacing=8),
        ft.Row([
            ft.Button("立即上传最新图片", icon=ft.Icons.IMAGE, on_click=lambda e: upload_latest_image()),
            ft.Button("上传相册索引", icon=ft.Icons.LIST, on_click=upload_album_index),
        ], spacing=8),
        status,
        ft.Divider(),
        info_list,
    )
    refresh()


if __name__ == "__main__":
    ft.run(main)
