<div align="center">

# Gemini App Quota HUD

English · [简体中文](README_zh.md)

A transparent floating Windows widget for the **Gemini desktop app** that displays your 5-hour and 7-day usage limits.

![Gemini App Quota HUD Demo](preview.gif)

</div>

*Note: This is a pure vibe-coded personal tool—most of the code and technical docs below were written by Gemini, while the italicized lines are my own (Kathe2ine's) rambling. Having benefited so much from open-source projects while playing with AI, I wanted to give a tiny something back, even if the community probably doesn't need my humble little widget. Updates are strictly "whenever I feel like it"—meaning as long as it works for me, I probably won't think of anything to add.*

## Why this exists

Most existing quota widgets on GitHub track Gemini CLI, API, or Antigravity pools, which do not share the same quota as the consumer **Gemini App**.

*Honestly, I ran out of Antigravity quota, hopped over to the Gemini desktop app, and realized the in-app quota felt practically endless—so I wanted a nice little visualizer to see how much I've used and cure a bit of homesickness for Antigravity.*

## Features & Look

### 1. Transparent Pill & Hover Controls

Built with native Windows DWM glass composition (`DwmExtendFrameIntoClientArea`) over Edge WebView2 for crisp anti-aliased edges, hidden from the taskbar via `WS_EX_TOOLWINDOW`. Window position, active skin, and theme persist locally in `state.json`.

![Controls overview](assets/feature-controls-en.svg)

### 2. Follow-App / Always-On & Lightweight Sync

- **Event-driven visibility**: Uses Win32 `SetWinEventHook(EVENT_SYSTEM_FOREGROUND)` (0% idle CPU). In Follow App mode (`◎`), polling pauses while hidden and silently refreshes upon returning after 60s+.
- **Pure HTTP sync**: Fetches `gemini.google.com/usage` directly via Python `urllib` using local `cookies.json` (~200ms, no persistent background browser). A temporary hidden WebView2 window only spawns when cookies need refreshing, then immediately destroys itself.

![Display modes](assets/feature-modes-en.svg)

### 3. Skins & Themes

Includes **Star Bloom** and **Cold Pill**, each with **Starry Night** (dark) and **Wisteria** (light) palettes. Drop any `.html` file into `themes/` to add it automatically (see [`THEME_SPEC.md`](THEME_SPEC.md)).

![Skins and themes](assets/feature-skins.svg)

## Usage (Windows only)

1. Double-click **`Start_Quota_HUD.bat`** (creates a local `.venv` and installs `pywebview` on first run).
2. If not signed in yet, click `点击登录` (or `▢`) to sign into Google once, then close the login window.
3. Optional: double-click **`Enable_AutoStart.bat`** to auto-launch with the Gemini app (`Disable_AutoStart.bat` removes it).

## Privacy & Caveats

- Runs **100% locally**. `cookies.json` and `profile/` are gitignored and never leave your machine.
- Since this parses the official web usage page, future layout changes by Google may require minor parser updates.

## License

Licensed under [CC BY-NC-SA 4.0](LICENSE) (Attribution-NonCommercial-ShareAlike 4.0 International) — free to share and adapt with attribution for non-commercial use; derivatives must be shared under the same license.
