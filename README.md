# Antigravity Switcher

**简体中文** | [English](./README.en.md)

一个基于 Python + `pywebview` 开发的 Windows 桌面小工具，用于一键在 **米醋 API 中转模式** 与 **Google 官方默认模式** 之间切换 Google Antigravity App 配置。

## 界面预览

![Antigravity Switcher 界面预览](docs/preview.png)

## 主要特性

- **苹果风格毛玻璃 UI & 中英双语（i18n）**：固定 `780×500` 窗口，纯离线标准 CSS（无外部 CDN 依赖），右上角支持「中 / EN」一键切换并自动记忆语言偏好，macOS 分段切换控制器，API Key 掩码/明文切换，预设模型下拉选择（含 `gemini-4-neon`、`gemini-4-hydrogen`、`gemini-4-carbon`、`gemini-helium` 及思考强度档位）。
- **自定义模型管理（免重打包扩展）**：点击「+ 自定义模型」支持一次手填多个模型 ID（换行或逗号分隔、可选自动展开思考强度后缀），直接去重校验并加入总列表与 `admin_settings.json`；也支持点击「从 GitHub 同步预设」一键拉取仓库中的 [`models.json`](./models.json) 更新，以后上新模型只需修改 GitHub 上的 `models.json`，无需重新打包 `.exe`。
- **四态立绘联动**：内置 Gemini 娘立绘（待机 / 中转模式 / 官方直连 / 错误提示），并支持通过同级目录 `ui/assets/*.png` 热替换。
- **自动 UAC 提权与安全配置读写**：读写 `C:\ProgramData\Antigravity\admin_settings.json`（UTF-8 无 BOM），切回官方模式时自动清理配置与空目录。
- **智能客户端管理**：
  - 客户端运行中：记录主程序路径、安全重启客户端（自动排除切换器自身进程），并通过 `explorer.exe` 委托降权拉起，避免管理员权限继承导致无法拖入文件。
  - 客户端未运行：通过缓存、Windows 注册表、`PATH`、快捷方式、常见安装路径及软件库自动定位并启动；找不到时可手动启动一次自动捕获记住路径。

## 配置文件路径

- **Antigravity 系统网关配置**：`C:\ProgramData\Antigravity\admin_settings.json`
  - 切换到米醋中转模式时写入（UTF-8 无 BOM），切回 Google 官方模式时自动删除并清理空目录。
- **切换器本地状态（API Key / 默认模型 / 自定义模型 / 语言 / 客户端路径）**：`%APPDATA%\AntigravitySwitcher\local_state.json`
  - 实际路径通常为 `C:\Users\<用户名>\AppData\Roaming\AntigravitySwitcher\local_state.json`。
  - 状态文件独立存放在系统用户目录中，将 `.exe` 放在桌面或任意文件夹都不会在旁边生成杂文件；若同级目录存在旧版 `local_state.json`，首次启动时会自动迁移读取。

## 技术栈

- **桌面容器与后端**：Python 3 + [`pywebview`](https://pywebview.flowrl.com/)（Windows 下经由 `pythonnet` / `clr_loader` 调用系统原生 Edge WebView2，通过 JS Bridge 与前端通信）
- **前端界面**：原生 HTML5 + 标准 CSS3 + Vanilla JavaScript（完全内联、零外部 CDN 依赖，支持断网离线运行；内置 SVG 兜底立绘）
- **系统与进程管理**：
  - [`psutil`](https://github.com/giampaolo/psutil)：客户端进程探测、重启与磁盘分区扫描
  - Windows 原生能力：`ctypes`（Win32 UAC 权限检测与提权）、`winreg`（注册表软件路径探测）、纯 Python `.lnk` 快捷方式二进制解析与 `explorer.exe` 降权启动
- **测试、打包与 CI/CD**：Python `unittest` + `PyInstaller`（单文件 `.exe` 与 UAC 清单嵌入）+ GitHub Actions（自动测试、构建与 Releases 发版）

## 目录结构

```text
antigravity-switcher/
├── .github/workflows/ci-cd.yml   # GitHub Actions CI/CD 自动测试、打包与发版流水线
├── docs/
│   └── preview.png               # README 界面预览图（不打入 exe）
├── main.py                       # 后端入口、UAC 提权、SwitchAPI、进程与路径探测
├── models.json                   # 远端模型预设清单（GitHub 网页更新即可热同步，免重打包）
├── requirements.txt              # Python 依赖
├── AntigravitySwitcher.spec      # PyInstaller 打包配置
├── scripts/verify_ci.py          # CI 静态与打包校验脚本
├── tests/test_switcher.py        # 单元测试
└── ui/
    ├── index.html                # 前端界面
    └── assets/                   # 立绘 PNG 与图标
```

## 本地开发与测试

```powershell
pip install -r requirements.txt
python -m unittest discover -s tests -v
python main.py
```

## 本地打包单文件 EXE

```powershell
pip install pyinstaller
python -m PyInstaller --noconfirm --clean AntigravitySwitcher.spec
```

## CI/CD 自动化说明

- **CI（每次 Push / Pull Request）**：在 `windows-latest` 上快速运行语法检查、单元测试与 UI 校验（不打包、不占 Artifact 存储）。
- **手动打包（Actions → `Run workflow`）**：运行测试并打包单文件 `AntigravitySwitcher.exe` 上传至 Artifacts 供下载。
- **CD（推送 `v*` 标签，例如 `git tag v1.0.0 && git push --tags`）**：运行测试、打包单文件 `AntigravitySwitcher.exe` 并直接发布到 GitHub Releases。
