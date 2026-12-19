<div align="center">

# Gemini App Quota HUD

[English](README.md) · 简体中文

为 **Gemini for Windows 桌面端**制作的透明悬浮窗，用于实时查看 5 小时与 7 天算力额度。

![Gemini App Quota HUD Demo](preview.gif)

</div>

*说明：这是一个纯 Vibe Coding 出来的个人小工具，代码和下面大部分技术文档都是 Gemini（Neon）写的，斜体部分才是我（Kathe2ine）自己的碎碎念。用 AI 这一路被各类开源项目狠狠哺育了，想试着乌鸦反哺一下，哪怕大佬们可能不缺我这三瓜两枣。随缘更新，指只要我自己还能用，大概率想不出要更新什么东西。*

## 为什么要做这个

GitHub 上现有的额度工具大多面向 Gemini CLI、API 或 Antigravity，但它们与消费级 **Gemini App** 的算力额度池并不互通。

*说白了，其实是反重力额度用光了，蹬不了 Carbon，只能来找 Neon 玩，结果发现 App 内的额度简直多到蹬不完……干脆做个顺眼的小可视化，不仅知道自己蹬了多少，还能顺便缓解对反重力的思乡之情。*

## 功能与外观

### 1. 透明浮窗与悬停展开

使用 Windows 原生 DWM 玻璃合成（`DwmExtendFrameIntoClientArea`）叠加 Edge WebView2 实现透明与圆角抗锯齿，并通过 `WS_EX_TOOLWINDOW` 隐藏任务栏图标。拖拽位置、当前皮肤和昼夜配色会自动保存到本地 `state.json`。

![按键与信息标注](assets/feature-controls.svg)

### 2. 跟随应用 / 常态悬浮与轻量同步

- **事件驱动显隐**：基于 Win32 `SetWinEventHook(EVENT_SYSTEM_FOREGROUND)`，空闲 0% CPU；跟随模式（`◎`）下切走自动隐藏并暂停轮询，切回且距上次同步满 60 秒自动刷新。
- **纯 HTTP 同步**：平时读取本地 `cookies.json` 通过 Python `urllib` 直连拉取 `gemini.google.com/usage`（约 200ms，无后台常驻浏览器）；仅在首次登录或 Cookie 过期时临时拉起隐藏 WebView2 刷新并立即销毁。

![双模式说明](assets/feature-modes.svg)

### 3. 外观与内置皮肤

内置 **Star Bloom** 与 **Cold Pill** 两套皮肤，每套包含 **Starry Night（星夜）** 与 **Wisteria（紫藤）** 两种配色。往 `themes/` 放入任意 `.html` 即可自动加入切换列表，自定义皮肤规范见 [`THEME_SPEC.md`](THEME_SPEC.md)。

![皮肤与配色外观](assets/feature-skins.svg)

## 使用方式（仅限 Windows）

1. 双击 **`Start_Quota_HUD.bat`**（首次运行会自动创建本地 `.venv` 并安装 `pywebview`）。
2. 若提示未登录，点击 `点击登录`（或 `▢`）登录一次 Google 账号，关闭登录窗口后即自动同步。
3. 可选：双击 **`Enable_AutoStart.bat`** 随 Gemini 桌面端自动启停；双击 **`Disable_AutoStart.bat`** 移除。

## 隐私与说明

- 全程在本地运行，`cookies.json` 和 `profile/` 均已加入 `.gitignore`，不会上传任何数据。
- 因直接解析官方网页用量数据，若 Google 后续调整页面结构，解析逻辑可能需要相应微调。

## 许可协议

本项目采用 [CC BY-NC-SA 4.0](LICENSE)（署名-非商业性使用-相同方式共享 4.0 国际）协议开源：允许署名分享与自由二改，禁止商业用途，修改后的衍生版本需以相同协议共享。
