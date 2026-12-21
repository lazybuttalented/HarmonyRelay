<p align="center">
  <img src="docs/assets/logo.png" width="88" height="88" alt="HarmonyRelay Logo">
</p>

<h1 align="center">HarmonyRelay</h1>

<p align="center">
  <strong>纯血鸿蒙（HarmonyOS NEXT）↔ Windows 家庭局域网验证码毛玻璃胶囊 &amp; 双向超级中转站</strong>
</p>

<p align="center">
  <a href="https://github.com/lazybuttalented/HarmonyRelay/actions/workflows/build-windows.yml"><img src="https://github.com/lazybuttalented/HarmonyRelay/actions/workflows/build-windows.yml/badge.svg" alt="Build Windows EXE"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-D97757.svg" alt="License: MIT"></a>
  <img src="https://img.shields.io/badge/Windows-10%20%7C%2011-0078D6" alt="Windows 10/11">
  <img src="https://img.shields.io/badge/HarmonyOS-NEXT%20(ArkTS)-141413" alt="HarmonyOS NEXT">
</p>

<p align="center">
  <a href="README.md">English</a> | <strong>简体中文</strong>
</p>

---

**HarmonyRelay** 是一款面向 **纯血鸿蒙（HarmonyOS NEXT API 12+）** 与 **任意品牌 Windows 10/11 电脑** 的家庭局域网协同工具——**零云端服务器、无需华为电脑管家、不依赖第三方中转账号**。

当手机收到验证码或传回图片/文件时，电脑端会在**鼠标当前所在的显示器底部**弹出极简的 **Windows Acrylic 毛玻璃胶囊**，点一下即复制，传文件即达即用。

![HarmonyRelay 毛玻璃胶囊展示](docs/screenshots/win-capsules.png)

![HarmonyRelay Windows 中转站浅色界面](docs/screenshots/win-hub-light.png)

<table>
  <tr>
    <td><img src="docs/screenshots/win-otp-dark.png" alt="深色模式验证码记录"></td>
    <td><img src="docs/screenshots/win-pair-light.png" alt="局域网扫码配对与无线 HDC"></td>
  </tr>
  <tr>
    <td align="center">深色模式 · 验证码历史记录</td>
    <td align="center">扫码配对 &amp; 可选无线调试 HDC</td>
  </tr>
</table>

---

## 核心特性

### Windows 桌面端（`PySide6` + `FastAPI`）
- **验证码毛玻璃胶囊**：仅展示 `发送方 | 验证码数字`，自动跟随**鼠标当前所在的屏幕**底部弹出；点击即复制到剪贴板并在 **1.5 秒后自动收起**。普通非验证码短信留在手机端，超过 1 分钟的历史旧短信和 24 小时内重复验证码自动过滤。
- **图片 / 文件毛玻璃胶囊**：
  - **单击图片文件名**：全屏快速预览（点击图片或空白处 / 按 `Esc`、`空格` 立即收起）。
  - **双击任意文件名**（视频、PDF、图片、压缩包等）：直接调用 **Windows 默认程序**打开，无需再进文件夹翻找。
  - **极简圆形图标按钮**（带同色系悬停提示）：**复制为真实 Windows 文件对象（`CF_HDROP`）**（可直接粘贴进微信、资源管理器、浏览器上传框，而不是位图或路径文本）、**另存为**、**打开所在目录并选中**。
- **双向超级中转站**：电脑端拖拽或粘贴文本/图片/文件即可同步到手机；接收的文件保存目录可在「设置」中自定义。
- **暖色调极简设计 & 静默驻留**：内置浅色羊皮纸（`#FAF9F5`）与深色暖炭灰（`#191917`）双主题，支持开机静默启动到系统托盘（`--minimized`）与单实例防重复打开。
- **家庭局域网安全隔离**：服务端强制校验 RFC1918 私网 IP（公网请求直接 `403`），所有接口均需通过本地随机生成的 `X-Relay-Token` 鉴权。

### 鸿蒙原生 App（`ArkTS` / `ArkUI`）
- **原生 4 标签沉浸式界面**：底部提供 **验证码 / 中转站 / 配对 / 设置** 四个独立标签页，完整适配状态栏与底部导航条避让区。
- **零开发者模式即可使用的全部常规功能**：
  - 系统级安全控件 **`PasteButton`** 一键识别并转发验证码（自动过滤普通剪贴板文本）。
  - 支持与鸿蒙 **超级中转站** 双向拖拽（`onDrop` 拖入 / 长按卡片 `onDragStart` 拖出 / `DATA_HUB` 写入），并注册系统 **分享菜单**（`ohos.want.action.sendData`）。
  - 图片内联缩略图预览、点击全屏放大，支持 **`SaveButton`** 一键无弹窗直存系统相册。
  - 电脑传来的视频或文档在手机端**点击文件名即可调用其他已安装 App 打开**（`ohos.want.action.viewData`）。
  - 集成 **`ScanKit`** 扫码配对，一扫即连电脑。
- **免安装手机网页桥**：如果暂时不想编译安装 `.hap`，直接用手机浏览器扫电脑端「配对」二维码，即可通过内置局域网网页使用中转站与验证码推送。

### 可选进阶模式：Wi-Fi HDC 后台全自动捕获验证码
由于纯血鸿蒙正式版的安全沙箱限制，普通第三方 App 无法在后台静默读取短信或划掉后台后常驻。如果你希望**即使清空手机后台，新验证码仍能全自动弹出 Windows 胶囊**：
- 在手机「开发者选项」开启 **无线调试**，将 `IP:端口` 填入电脑端「配对」页连接 Wi-Fi HDC；
- Windows 端将通过极轻量的局域网 `hdc hilog` 事件流监听新短信事件，自动提取并弹出最新验证码。

---

## 系统架构

```mermaid
flowchart LR
    subgraph Phone["HarmonyOS NEXT 手机端"]
        APP["原生 ArkTS App\n(PasteButton / 中转站拖拽 / 系统分享 / ScanKit)"]
        SMS["系统短信与横幅\n(可选 Wi-Fi HDC 事件流)"]
    end

    subgraph LAN["家庭 Wi-Fi 局域网（仅私网 IP + Token 鉴权）"]
        API["FastAPI 本地服务 :19876"]
        HDC["事件驱动 HDC 监听器"]
    end

    subgraph PC["Windows 10 / 11 电脑端"]
        HUB["主窗口 & 系统托盘\n(PySide6 · 浅色/深色主题)"]
        OTP_CAP["验证码毛玻璃胶囊\n(跟随鼠标所在屏 · 点击 1.5s 收起)"]
        FILE_CAP["文件/图片毛玻璃胶囊\n(单击预览 / 双击打开 / 文件对象复制)"]
    end

    APP -- "HTTP + Token" --> API
    SMS -. "可选局域网 HDC" .-> HDC
    API --> HUB
    API --> OTP_CAP
    API --> FILE_CAP
    HDC --> OTP_CAP
```

---

## 快速开始

### 1. Windows 端

#### 方式一：一键打包单文件 `HarmonyRelay.exe`（推荐）

在装有 Python 3.11+ 的电脑上执行一次打包脚本，生成的 `HarmonyRelay.exe` 可直接拷贝到任意 Windows 10/11 64 位电脑运行（无需安装 Python）：

```powershell
cd windows
powershell -ExecutionPolicy Bypass -File .\scripts\build_exe.ps1 -Bootstrap -PyPiMirror "https://mirrors.aliyun.com/pypi/simple/"
```

若已建好 `.venv`，也可以直接双击 `windows\scripts\build_exe.bat`。  
构建产物位于 `windows\dist\HarmonyRelay.exe` 及 `windows\dist\SHA256SUMS.txt`。

#### 方式二：源码直接运行

```powershell
cd windows
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\python.exe app\main.py
```

### 2. 鸿蒙原生 App（HarmonyOS NEXT）

1. 使用 **DevEco Studio 5.1 / 6.x** 打开 `harmonyos/` 目录。
2. 点击顶部菜单 **File → Project Structure → Signing Configs**，登录华为账号并勾选 **Automatically generate signature** 自动生成调试签名（开源仓库已清空个人签名配置、默认 IP 与 Token）。
3. 连接鸿蒙手机后点击 **Run (`entry`)** 编译安装到手机。
4. 打开手机端 **配对** 标签页，点击 **扫码配对**，扫描 Windows 端「配对」页面的二维码即可完成绑定。

> 提示：请确保手机与电脑连接在同一个家庭 Wi-Fi 局域网下；首次启动如弹出 Windows 防火墙提示，请允许在「专用网络」中放行 `19876` 端口。

---

## 目录结构

```text
HarmonyRelay/
├── windows/
│   ├── app/
│   │   ├── main.py              # 入口、单实例锁与信号桥接
│   │   ├── config.py            # %APPDATA%\HarmonyRelay 持久化配置与 hdc 自动探测
│   │   ├── lan_server.py        # 局域网私网校验 + Token 鉴权 FastAPI 服务
│   │   ├── hdc_watcher.py       # 可选 Wi-Fi HDC 事件驱动验证码监听
│   │   ├── otp_parser.py        # 中英文验证码提取与过期短信过滤
│   │   ├── storage.py           # 验证码与中转站本地持久化存储
│   │   ├── autostart.py         # HKCU\Run 开机静默自启
│   │   ├── ui/                  # 主窗口、验证码胶囊、文件胶囊、托盘、主题系统
│   │   ├── web/index.html       # 手机免安装局域网网页桥
│   │   └── assets/              # 应用图标 (.ico / .png)
│   ├── packaging/
│   │   └── HarmonyRelay.spec    # PyInstaller 单文件打包配置
│   ├── scripts/
│   │   ├── build_exe.ps1        # Windows 单文件一键打包脚本 + SHA-256 校验
│   │   └── build_exe.bat
│   ├── tests/
│   │   └── test_otp_and_api.py  # 验证码解析、旧短信过滤与局域网安全单测
│   └── pyproject.toml
├── harmonyos/
│   ├── AppScope/                # 应用包名、版本与图标
│   ├── entry/src/main/
│   │   ├── module.json5         # 网络权限与系统分享菜单声明
│   │   └── ets/
│   │       ├── entryability/    # 全屏沉浸式窗口与系统分享接收
│   │       ├── model/           # OtpParser 与 RelayClient
│   │       └── pages/Index.ets  # 4 标签原生 ArkUI 主界面
│   └── build-profile.json5      # 脱敏构建配置（不含个人证书与密钥）
├── docs/
│   ├── assets/logo.png
│   └── screenshots/
├── .github/workflows/
│   └── build-windows.yml        # GitHub Actions 自动单测与 Windows 单文件构建
├── README.md
├── README_ZH.md
└── LICENSE
```

---

## 运行单元测试

```powershell
cd windows
$env:PYTHONPATH = (Get-Location).Path
.\.venv\Scripts\python.exe tests\test_otp_and_api.py
```

---

## 隐私与安全说明

- **100% 本地局域网直连**：所有验证码、文本、图片和文件均只在家庭局域网内传输，无任何云端中转或埋点统计。
- **私网 + 口令双重校验**：非局域网私网 IP 直接拒绝（`403`），所有读写接口强制校验 `X-Relay-Token`（`401`）。
- **配置与数据分离**：Windows 运行时配置、历史记录及默认下载目录保存在 `%APPDATA%\HarmonyRelay`，不会污染源码目录。

---

## 开源协议

本项目基于 [MIT License](LICENSE) 开源。
