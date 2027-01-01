import flet as ft
import platform
import os
import socket
import subprocess
import requests
import inspect
import time
import asyncio
from datetime import datetime

DEFAULT_SERVER = "http://192.168.0.5:8000"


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


def main(page: ft.Page):
    page.title = "设备检测与按需图像回传"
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

    file_picker = ft.FilePicker()
    if hasattr(page, "services"):
        page.services.append(file_picker)
    else:
        page.overlay.append(file_picker)

    last_sig = {"val": None, "ts": 0.0}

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

    def send_test_frame(e=None):
        base = get_base_url()
        if not base.startswith("http"):
            status.value = "地址格式不对，需要以 http:// 或 https:// 开头"
            page.update()
            return

        try:
            files = {"file": ("test.txt", b"hello frame test", "text/plain")}
            r = requests.post(f"{base}/frame", files=files, timeout=10)
            status.value = f"文件回传成功: HTTP {r.status_code} {r.text}"
        except Exception as ex:
            status.value = f"文件回传失败: {ex}"
        page.update()

    def handle_picked_files(files):
        if not files:
            status.value = "已取消选择图片"
            page.update()
            return

        f = files[0]
        fname = getattr(f, "name", None) or "image.jpg"
        data = getattr(f, "bytes", None)

        if data is None:
            path = getattr(f, "path", None)
            if path and os.path.isfile(path):
                with open(path, "rb") as fp:
                    data = fp.read()

        if not data:
            status.value = "没有读取到图片内容，请重试"
            page.update()
            return

        sig = (fname, len(data))
        now = time.time()
        if last_sig["val"] == sig and now - last_sig["ts"] < 3:
            return
        last_sig["val"] = sig
        last_sig["ts"] = now

        base = get_base_url()
        if not base.startswith("http"):
            status.value = "地址格式不对，需要以 http:// 或 https:// 开头"
            page.update()
            return

        low = fname.lower()
        if low.endswith(".png"):
            mime = "image/png"
        elif low.endswith(".webp"):
            mime = "image/webp"
        elif low.endswith(".gif"):
            mime = "image/gif"
        else:
            mime = "image/jpeg"

        try:
            status.value = f"正在上传图片 {fname} ({len(data) // 1024} KB)..."
            page.update()
            files_payload = {"file": (fname, data, mime)}
            r = requests.post(f"{base}/frame", files=files_payload, timeout=30)
            status.value = (
                f"图片回传成功({len(data) // 1024} KB): "
                f"HTTP {r.status_code} {r.text}"
            )
        except Exception as ex:
            status.value = f"图片回传失败: {ex}"
        page.update()

    def on_file_result(e):
        files = getattr(e, "files", None)
        if files:
            handle_picked_files(files)

    try:
        file_picker.on_result = on_file_result
    except Exception:
        pass

    async def pick_and_upload_image(e=None):
        status.value = "正在打开系统图片/相机选择器..."
        page.update()
        try:
            res = file_picker.pick_files(
                allow_multiple=False,
                file_type=ft.FilePickerFileType.IMAGE,
                with_data=True,
            )
            if inspect.isawaitable(res):
                files = await res
            else:
                files = res
            if files is not None:
                handle_picked_files(files)
        except Exception as ex:
            status.value = f"打开图片选择器失败: {ex}"
            page.update()

    async def listen_loop():
        while listen_state["on"]:
            base = get_base_url()
            if base.startswith("http"):
                try:
                    r = await asyncio.to_thread(
                        requests.get, f"{base}/command", timeout=2
                    )
                    if r.status_code == 200 and r.json().get("capture"):
                        status.value = "收到电脑采集请求（显式授权）：正在唤起系统选择器..."
                        page.update()
                        await pick_and_upload_image()
                except Exception:
                    pass
            await asyncio.sleep(2)

    def on_listen_change(e):
        listen_state["on"] = bool(e.control.value)
        if listen_state["on"]:
            status.value = "已开启按需监听（显式授权）：等待电脑端请求，不会持续上传。"
            page.update()
            page.run_task(listen_loop)
        else:
            status.value = "已关闭按需监听，不再轮询电脑请求。"
            page.update()

    page.add(
        ft.Text("设备检测与按需图像回传", size=24, weight=ft.FontWeight.BOLD),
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
            ft.Button("测试传文件", icon=ft.Icons.FILE_UPLOAD, on_click=send_test_frame),
            ft.Button("选择图片并回传", icon=ft.Icons.IMAGE, on_click=pick_and_upload_image),
        ], spacing=8),
        status,
        ft.Divider(),
        info_list,
    )
    refresh()


if __name__ == "__main__":
    ft.run(main)
