# TempoLens for Windows

Build from the repository root with 64-bit Python 3.12 and PowerShell. Use Stop Tracker in the tray before replacing a running copy. You can build first with -BuildOnly and then use -InstallBuilt after stopping the old tracker. Git for Windows supplies OpenSSL for hosting.

    py -3 -m pip install psutil PySide6-Essentials pyinstaller
    ./apps/windows/install.ps1

Launch TempoLens from Start. The installer places the executable and bridge under %LOCALAPPDATA%\Programs\TempoLens and registers native messaging for the current user. Install the companion from Browsers in each profile. Closing the dashboard leaves the tray active. Choose Quit TempoLens to stop. Login startup is opt-in.

## Dashboard

The light and dark backgrounds follow the Windows animation setting and pause when the dashboard is inactive. The Firefox card uses [Mozilla's Firefox icon](https://github.com/mozilla-firefox/firefox/blob/main/browser/branding/official/default128.png) for identification when the local executable is unavailable.

- Today and History show hourly app time and separate application and website rankings. Hover over a bar for exact times. History has its own date picker.
- Weekly insights compares Monday through Sunday with the previous week. Each report remembers its own foreground, background or combined selection. Report totals exclude system apps and never add website time. Background totals can overlap.
- Applications lists observed executables and registered Windows App Paths. Search, change timing preferences or mark system apps here. Show hidden system apps to undo a classification. Changing a merged row applies to its constituent identifiers. Excluded rows remain available here.
- Browsers shows companion activity per browser. Profiles expire after 150 seconds without a report. Website rankings can be split by browser.
- Device sync is a separate sidebar page for pairing, hosting and viewing synced devices.
- Settings includes appearance, weekly notifications, login startup, pause, idle time and local history. Weekly notifications use the previous week's local foreground totals. Delete history affects local activity totals and requires confirmation. Separate backups remain intact.

Focus changes trigger a check. Routine checks run every 5 seconds on external power or 15 seconds on battery. Windows samples top-level windows, so background services without windows may be absent. Lock and idle detection use the input desktop and last-input timestamp. Windows animation preferences control switches, segmented controls and chart reveals.

Device sync uses the same pinned TLS protocol as Ubuntu. Select a trusted network, check the host address and select Enable sync server and then Copy pairing code. The clipboard now contains a secret. Enter it on the other device and clear the clipboard. Hosting must be restarted after quitting. Stop hosting before switching roles. Revoke the code to invalidate access. Disconnect preserves history. Local history, tokens and keys are files under %LOCALAPPDATA%\TempoLens protected by the Windows profile permissions. Keep these private.

Run Python unittest discovery with Git's usr\bin on PATH for TLS tests. Browser tests use Node. Before release, test real browser profiles, suspend, lock, and pairing with actual Mac and Ubuntu devices.
