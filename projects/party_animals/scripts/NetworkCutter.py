# -*- coding: utf-8 -*-
"""等到次日凌晨 2:30:00 关闭 Wi-Fi，保持断网直到第二天手动开启。"""

import ctypes
import os
import subprocess
import sys
import time
from ctypes import wintypes
from datetime import datetime, timedelta

# Windows WLAN API 常量
WLAN_INTF_OPCODE_RADIO_STATE = 4
DOT11_RADIO_STATE_UNKNOWN = 0
DOT11_RADIO_STATE_ON = 1
DOT11_RADIO_STATE_OFF = 2
WLAN_MAX_PHY_INDEX = 64

DWORD = wintypes.DWORD


class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", wintypes.BYTE * 8),
    ]


class WLAN_INTERFACE_INFO(ctypes.Structure):
    _fields_ = [
        ("InterfaceGuid", GUID),
        ("strInterfaceDescription", wintypes.WCHAR * 256),
        ("isState", DWORD),
    ]


class WLAN_INTERFACE_INFO_LIST(ctypes.Structure):
    _fields_ = [
        ("dwNumberOfItems", DWORD),
        ("dwIndex", DWORD),
        ("InterfaceInfo", WLAN_INTERFACE_INFO * 1),
    ]


class WLAN_PHY_RADIO_STATE(ctypes.Structure):
    _fields_ = [
        ("dwPhyIndex", DWORD),
        ("dot11SoftwareRadioState", DWORD),
        ("dot11HardwareRadioState", DWORD),
    ]


class WLAN_RADIO_STATE(ctypes.Structure):
    _fields_ = [
        ("dwNumberOfPhys", DWORD),
        ("PhyRadioState", WLAN_PHY_RADIO_STATE * WLAN_MAX_PHY_INDEX),
    ]


# 绑定 Windows WLAN API
wlanapi = ctypes.WinDLL("wlanapi.dll", use_last_error=True)

wlanapi.WlanOpenHandle.argtypes = [
    DWORD, ctypes.c_void_p, ctypes.POINTER(DWORD),
    ctypes.POINTER(wintypes.HANDLE)
]
wlanapi.WlanOpenHandle.restype = DWORD

wlanapi.WlanEnumInterfaces.argtypes = [
    wintypes.HANDLE, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)
]
wlanapi.WlanEnumInterfaces.restype = DWORD

wlanapi.WlanQueryInterface.argtypes = [
    wintypes.HANDLE,
    ctypes.POINTER(GUID),
    DWORD,
    ctypes.c_void_p,
    ctypes.POINTER(DWORD),
    ctypes.POINTER(ctypes.c_void_p),
    ctypes.c_void_p,
]
wlanapi.WlanQueryInterface.restype = DWORD

wlanapi.WlanSetInterface.argtypes = [
    wintypes.HANDLE,
    ctypes.POINTER(GUID),
    DWORD,
    DWORD,
    ctypes.c_void_p,
    ctypes.c_void_p,
]
wlanapi.WlanSetInterface.restype = DWORD

wlanapi.WlanFreeMemory.argtypes = [ctypes.c_void_p]
wlanapi.WlanFreeMemory.restype = None

wlanapi.WlanCloseHandle.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
wlanapi.WlanCloseHandle.restype = DWORD


def check_wlan_result(result, action):
    """检查 WLAN API 返回值，并给出 Windows 错误信息。"""
    if result != 0:
        message = ctypes.FormatError(result).strip()
        raise OSError(f"{action}失败：{message}（错误码 {result}）")


def open_wlan_handle():
    """打开 WLAN 客户端会话。"""
    negotiated_version = DWORD()
    handle = wintypes.HANDLE()

    result = wlanapi.WlanOpenHandle(
        2, None, ctypes.byref(negotiated_version), ctypes.byref(handle)
    )
    check_wlan_result(result, "打开 WLAN API")
    return handle


def get_wlan_radio_states(handle):
    """读取所有 WLAN 接口的 PHY 软件无线电状态。"""
    interface_list_ptr = ctypes.c_void_p()

    result = wlanapi.WlanEnumInterfaces(
        handle, None, ctypes.byref(interface_list_ptr)
    )
    check_wlan_result(result, "枚举 WLAN 接口")

    try:
        interface_list = ctypes.cast(
            interface_list_ptr, ctypes.POINTER(WLAN_INTERFACE_INFO_LIST)
        ).contents

        count = int(interface_list.dwNumberOfItems)
        if count == 0:
            return []

        # WLAN_INTERFACE_INFO_LIST 使用变长数组，这里按实际接口数量读取。
        item_array_type = WLAN_INTERFACE_INFO * count
        item_array_ptr = ctypes.cast(
            ctypes.addressof(interface_list)
            + WLAN_INTERFACE_INFO_LIST.InterfaceInfo.offset,
            ctypes.POINTER(item_array_type),
        )

        radios = []

        for interface in item_array_ptr.contents:
            # 复制 GUID，避免接口列表释放后仍引用原内存。
            interface_guid = GUID.from_buffer_copy(
                bytes(interface.InterfaceGuid)
            )
            description = interface.strInterfaceDescription

            data_size = DWORD()
            radio_state_ptr = ctypes.c_void_p()

            result = wlanapi.WlanQueryInterface(
                handle,
                ctypes.byref(interface_guid),
                WLAN_INTF_OPCODE_RADIO_STATE,
                None,
                ctypes.byref(data_size),
                ctypes.byref(radio_state_ptr),
                None,
            )
            check_wlan_result(result, f"读取无线电状态：{description}")

            try:
                if not radio_state_ptr.value:
                    raise RuntimeError(
                        f"读取无线电状态失败：{description} 返回空数据"
                    )

                radio_state = ctypes.cast(
                    radio_state_ptr, ctypes.POINTER(WLAN_RADIO_STATE)
                ).contents

                phy_count = int(radio_state.dwNumberOfPhys)
                if phy_count > WLAN_MAX_PHY_INDEX:
                    raise RuntimeError(
                        f"接口 {description} 返回了异常的 PHY 数量：{phy_count}"
                    )

                for index in range(phy_count):
                    phy = radio_state.PhyRadioState[index]
                    radios.append(
                        (
                            description,
                            interface_guid,
                            int(phy.dwPhyIndex),
                            int(phy.dot11SoftwareRadioState),
                        )
                    )
            finally:
                if radio_state_ptr.value:
                    wlanapi.WlanFreeMemory(radio_state_ptr)

        return radios
    finally:
        if interface_list_ptr.value:
            wlanapi.WlanFreeMemory(interface_list_ptr)


def set_software_radio_state(handle, interface_guid, phy_index, state):
    """设置指定 PHY 的软件无线电状态，返回 Windows 错误码。"""
    radio_state = WLAN_PHY_RADIO_STATE()
    radio_state.dwPhyIndex = phy_index
    radio_state.dot11SoftwareRadioState = state

    # WlanSetInterface 修改软件无线电状态时会忽略硬件无线电字段。
    radio_state.dot11HardwareRadioState = DOT11_RADIO_STATE_UNKNOWN

    return int(
        wlanapi.WlanSetInterface(
            handle,
            ctypes.byref(interface_guid),
            WLAN_INTF_OPCODE_RADIO_STATE,
            ctypes.sizeof(radio_state),
            ctypes.cast(ctypes.byref(radio_state), ctypes.c_void_p),
            None,
        )
    )


def restore_radios(handle, changed_radios):
    """把本次关闭的无线电恢复到原状态。"""
    print("正在恢复 Wi-Fi 无线电……")
    failed = []

    for description, interface_guid, phy_index, old_state in changed_radios:
        result = set_software_radio_state(
            handle, interface_guid, phy_index, old_state
        )

        if result != 0:
            failed.append((description, phy_index, result))

    if failed:
        for description, phy_index, code in failed:
            message = ctypes.FormatError(code).strip()
            print(
                f"!! 恢复失败：{description} / PHY {phy_index}："
                f"{message}（错误码 {code}）"
            )
        print("请到 Windows 设置的 Wi-Fi 页面手动打开 Wi-Fi。")
    else:
        print("== Wi-Fi 无线电已恢复 ==")


def main(duration=None):
    handle = open_wlan_handle()
    changed_radios = []

    try:
        radios = get_wlan_radio_states(handle)
        if not radios:
            raise RuntimeError("没有找到可控制的 WLAN 无线接口或 PHY。")

        print("准备关闭 Wi-Fi 无线电……")

        # 先读取全部状态，再逐个关闭。
        # 只记录本次成功修改的项目。
        for description, interface_guid, phy_index, old_state in radios:
            if old_state == DOT11_RADIO_STATE_ON:
                result = set_software_radio_state(
                    handle,
                    interface_guid,
                    phy_index,
                    DOT11_RADIO_STATE_OFF,
                )
                check_wlan_result(
                    result, f"关闭无线电：{description} / PHY {phy_index}"
                )

                changed_radios.append(
                    (description, interface_guid, phy_index, old_state)
                )
                print(f"  已关闭：{description} / PHY {phy_index}")

            elif old_state == DOT11_RADIO_STATE_OFF:
                print(f"  原本已关闭，跳过：{description} / PHY {phy_index}")

            else:
                print(f"  状态未知，跳过：{description} / PHY {phy_index}")

        if changed_radios:
            print("== Wi-Fi 无线电已关闭 ==")
        else:
            print("所有无线电原本就是关闭状态，无需处理。")

        if duration:
            try:
                for remaining in range(duration, 0, -1):
                    print(f"  {remaining} 秒后恢复", end="\r", flush=True)
                    time.sleep(1)

                print("\n断网时间结束。")
            finally:
                # 临时断网模式：正常结束、异常或 Ctrl+C 都尝试恢复原始状态。
                restore_radios(handle, changed_radios)
        else:
            print("按计划保持断网，第二天在任务栏或设置的 Wi-Fi 开关手动开启。")

    finally:
        wlanapi.WlanCloseHandle(handle, None)


def is_admin():
    return bool(ctypes.windll.shell32.IsUserAnAdmin())


def relaunch_as_admin():
    """以管理员身份重启脚本，并完整保留原始命令行参数。"""
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    shell32.ShellExecuteW.argtypes = [
        wintypes.HWND,
        wintypes.LPCWSTR,
        wintypes.LPCWSTR,
        wintypes.LPCWSTR,
        wintypes.LPCWSTR,
        ctypes.c_int,
    ]
    shell32.ShellExecuteW.restype = ctypes.c_void_p

    script_path = os.path.abspath(__file__)
    parameters = subprocess.list2cmdline(
        [script_path, *sys.argv[1:]]
    )

    result = shell32.ShellExecuteW(
        None,
        "runas",
        sys.executable,
        parameters,
        os.path.dirname(script_path),
        1,
    )

    return result is not None and result > 32


def is_time_reached(target_time, time_format="%Y-%m-%d %H:%M:%S"):
    """判断目标时间是否已经到达。"""
    target_datetime = datetime.strptime(target_time, time_format)
    return datetime.now() >= target_datetime


def wait_until_start():
    """等待到次日凌晨 2:30:00 再开始断网。"""
    target = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d 2:30:00")
    print(f"将于 {target} 开始断网！")
    while not is_time_reached(target):
        time.sleep(1)
        print("\r时间未到", end="", flush=True)
    print()


if __name__ == "__main__":
    if not is_admin():
        print("需要管理员权限，正在请求 UAC 提权……")

        if relaunch_as_admin():
            sys.exit(0)

        input("未获得管理员权限，按回车退出……")
        sys.exit(1)

    wait_until_start()

    try:
        main(None)
    except KeyboardInterrupt:
        print("\n收到 Ctrl+C，退出。")
    except Exception as exc:
        print(f"\n执行失败：{exc}")

    input("回车退出……")