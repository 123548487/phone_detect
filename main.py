import flet as ft
import platform
import socket
import shutil
import os


def get_device_info():
    info = []
    info.append(("系统平台", f"{platform.system()} {platform.release()}"))
    info.append(("处理器架构", platform.machine()))
    info.append(("Python 版本", platform.python_version()))

    # 存储空间
    try:
        total, used, free = shutil.disk_usage("/")
        info.append((
            "存储空间",
            f"总计 {total // (1024**3)} GB / 可用 {free // (1024**3)} GB"
        ))
    except Exception:
        info.append(("存储空间", "获取失败"))

    # 局域网 IP
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        info.append(("本机 IP", ip))
    except Exception:
        info.append(("本机 IP", "未获取到"))

    # 手机端原生信息（在安卓上通过 jnius 调用）
    is_android = "ANDROID_ARGUMENT" in os.environ or platform.system() == "Linux"
    try:
        from jnius import autoclass
        Build = autoclass("android.os.Build")
        info.append(("手机型号", Build.MODEL))
        info.append(("手机厂商", Build.MANUFACTURER))
        info.append(("Android 版本", Build.VERSION.RELEASE))
    except Exception:
        if is_android:
            info.append(("Android 原生接口", "当前环境未启用 jnius"))
        else:
            info.append(("Android 原生接口", "电脑端预览，打包到手机后生效"))

    return info


def main(page: ft.Page):
    page.title = "设备检测 Demo"
    page.scroll = ft.ScrollMode.AUTO

    list_view = ft.Column(spacing=10)

    def refresh(e=None):
        list_view.controls.clear()
        for k, v in get_device_info():
            list_view.controls.append(
                ft.Card(
                    content=ft.Container(
                        padding=12,
                        content=ft.Column([
                            ft.Text(k, size=12, color=ft.Colors.GREY_700),
                            ft.Text(str(v), size=16, weight=ft.FontWeight.BOLD),
                        ])
                    )
                )
            )
        page.update()

    page.add(
        ft.Text("设备信息检测", size=26, weight=ft.FontWeight.BOLD),
        ft.Button("重新检测", icon=ft.Icons.REFRESH, on_click=refresh),
        list_view,
    )
    refresh()


if __name__ == "__main__":
    ft.run(main)