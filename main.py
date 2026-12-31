import flet as ft
import platform
import os
import socket
import subprocess
import requests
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
    page.title = "设备检测与回传"
    page.scroll = ft.ScrollMode.AUTO

    server_input = ft.TextField(
        label="电脑服务地址",
        value=DEFAULT_SERVER,
        hint_text="例如 http://192.168.0.5:8000",
        dense=True,
    )
    status = ft.Text("准备就绪", size=13, color=ft.Colors.BLUE_700)
    info_list = ft.Column(spacing=8)

    def get_base_url():
        return server_input.value.strip().rstrip("/")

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

    page.add(
        ft.Text("设备检测与回传", size=26, weight=ft.FontWeight.BOLD),
        server_input,
        ft.Row([
            ft.Button("重新检测", icon=ft.Icons.REFRESH, on_click=refresh),
            ft.Button("回传报告", icon=ft.Icons.UPLOAD, on_click=send_report),
        ], spacing=8),
        ft.Row([
            ft.Button("测试传文件", icon=ft.Icons.FILE_UPLOAD, on_click=send_test_frame),
        ], spacing=8),
        status,
        ft.Divider(),
        info_list,
    )
    refresh()


if __name__ == "__main__":
    ft.run(main)
