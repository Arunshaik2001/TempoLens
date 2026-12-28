# TempoLens white theme handoff

The macOS light theme uses neutral white surfaces with a cool, low-contrast structural layer. These values are sRGB hex values:

| Role | Color |
| --- | --- |
| Window and content background | `#FFFFFF` |
| Sidebar and control wells | `#F7F8FA` |
| Cards and raised surfaces | `#FFFFFF` |
| Separators and card borders | `#D8DDE6` |
| Primary text | `#18202B` |
| Secondary text | `#596579` |
| Accent / active indicator | `#5B3CC4` |
| Selected control fill | `#E7E1FF` |
| Website accent | `#1458A6` |
| Positive/status accent | `#087A5B` |
| Light tooltip surface | `#FFFFFF` |

Component rules:

- Keep large light surfaces white. Use `#F7F8FA` only for the sidebar, control wells, and other secondary regions; do not use lavender or gray gradients for page-sized areas.
- Use `#D8DDE6` for quiet separators and one-pixel panel borders. Cards remain white and may use a subtle border rather than a heavy shadow.
- Use `#5B3CC4` for selection indicators, links, chart bars, and focus affordances. Selected fills use `#E7E1FF`; selected text remains `#18202B`.
- Use `#1458A6` for website data and `#087A5B` for positive status or peak annotations. Keep these accents distinct from the purple selection color.
- Tooltips must use a solid surface with readable text and remain inside the window. Do not rely on translucency for contrast.
- Preserve the existing dark palette, system/light/dark appearance override, increased-contrast behavior, reduced-motion guards, and tracking behavior.

Acceptance checks:

1. In Light, System-light, and Increased Contrast, every page has a bright white primary canvas; sidebar and cards are visibly separated without lavender backgrounds.
2. Today, Weekly insights, History, Applications, Browsers, and Settings retain readable primary/secondary text, selected navigation, segmented controls, empty states, and chart labels.
3. Hovering chart bars and report info shows a legible tooltip; active, selected, website, and positive accents remain distinguishable.
4. Dark mode is visually unchanged, and reduced motion disables selection/chart animation as before.
5. Build with `./apps/macos/scripts/build.sh`; run the focused Swift checks applicable to the change and confirm no tracker is launched.
