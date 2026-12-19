# Theme Specification (`themes/*.html`)

Any standalone `.html` file placed inside `themes/` is automatically discovered by **Gemini App Quota HUD** and can be cycled live with the `⇄` button—no Python edits required.

## 1. Visual Rules (Windows DWM Transparency)
- Keep `html, body` set to `background: transparent !important; overflow: hidden;`
- Leave `10–14px` transparent padding around your widget container so soft CSS `box-shadow` and anti-aliased `border-radius` never clip.
- Add class `pywebview-drag-region` to whichever area should drag the window.
- Avoid native HTML `title="..."` attributes so Windows tooltips don't overlap your HUD.

## 2. JavaScript Contract

### Callbacks invoked by Python (`app.py` → Theme)
```js
// Called whenever fresh quota arrives (or after switching skins)
window.updateQuota = function (data) {
  // data = {
  //   need_login?: boolean,
  //   short_pct?: number,      // 0..100 (5-hour usage)
  //   short_reset?: string,    // e.g. "19:01"
  //   weekly_pct?: number,     // 0..100 (7-day usage)
  //   weekly_reset?: string,   // e.g. "12月20日 19:01"
  //   updated_at?: string      // e.g. "18:25"
  // }
};

// Called while syncing starts / finishes
window.setSyncing = function (isSyncing) {};

// Called on startup and mode toggle: "follow_app" | "always_on"
window.setDisplayMode = function (mode) {};
```

### APIs exposed to your Theme (`Theme → app.py`)
```js
window.pywebview.api.set_window_size(width, height); // Resize transparent stage (px)
window.pywebview.api.request_initial_state();        // Call inside 'pywebviewready'
window.pywebview.api.refresh_now();                  // Trigger immediate sync
window.pywebview.api.toggle_display_mode();          // Switch Follow-App / Always-On
window.pywebview.api.next_skin();                    // Cycle to next file in themes/
window.pywebview.api.set_theme('night' | 'day');     // Persist light/dark preference
window.pywebview.api.toggle_portal();                // Open/close Gemini login page
window.pywebview.api.show_portal();                  // Open Gemini login page
window.pywebview.api.quit_app();                     // Cleanly exit HUD
```

## 3. One-Prompt AI Skin Generator
Copy and paste this prompt into Gemini or Claude along with this file:

> Using `THEME_SPEC.md`, create a single self-contained HTML skin file for `themes/<name>.html` for **Gemini App Quota HUD**.
> Style: `<describe your aesthetic, e.g. frosted ink-wash dial / Leica aperture ring / retro Nixie tube>`.
> Requirements: transparent background (`12px` stage padding), draggable core (`pywebview-drag-region`), hover-to-expand and mouse-leave-to-collapse calling `set_window_size(w, h)`, display 5H % + reset time, 7D % + reset date/time, last sync time, and buttons for refresh, mode (`◎`/`◉`), next skin (`⇄`), portal (`▢`), day/night (`◐`), and close (`×`). No `title` tooltips.
