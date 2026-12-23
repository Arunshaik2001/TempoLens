param([switch]$BuildOnly, [switch]$InstallBuilt)
$ErrorActionPreference = 'Stop'
$previousPath = $env:Path
Push-Location $PSScriptRoot
try {
    $dest = Join-Path $env:LOCALAPPDATA 'Programs\TempoLens'
    $store = (Get-Content ../../shared/store-extension-id.txt).Trim()
    if ($store -notmatch '^[a-p]{32}$') { throw 'Invalid store ID' }
    $env:Path = "$env:SystemRoot\System32;$env:SystemRoot;$(Split-Path (Get-Command py).Source)"
    foreach ($name in 'Bridge','TempoLens') {
        if ($InstallBuilt) { break }
        $options = if ($name -eq 'Bridge') { @('--console','--onefile','native-host.py') }
        else { @('--windowed','--onedir','--paths',"$PSScriptRoot/../ubuntu",'--add-data',"$PSScriptRoot/firefox.png:.",'--add-data',"$PSScriptRoot/../../shared/browser-extension/icon.png:.",'--add-data',"$PSScriptRoot/../../shared/store-extension-id.txt:.",'app.py') }
        py -3 build_icon.py
        if ($LASTEXITCODE) { throw 'Icon build failed' }
        py -3 -m PyInstaller --noconfirm --log-level ERROR --icon "$PSScriptRoot/build/TempoLens.ico" --specpath build --distpath build/out --workpath build/work --name $name @options
        if ($LASTEXITCODE) { throw 'Build failed' }
    }
    if ($BuildOnly) { return }
    if (Get-Process TempoLens -ErrorAction SilentlyContinue | Where-Object Path -eq "$dest\TempoLens.exe") {
        throw 'Choose Stop Tracker from the TempoLens tray menu before installing.'
    }
    New-Item -ItemType Directory -Force $dest | Out-Null
    Copy-Item build/out/TempoLens/* $dest -Force -Recurse
    Copy-Item build/out/Bridge.exe $dest -Force
    Copy-Item build/TempoLens.ico $dest -Force
    foreach ($vendor in 'Google\Chrome','BraveSoftware\Brave-Browser','Mozilla') {
        $manifest = @{name='com.tempolens.host'; description='TempoLens'; type='stdio'; path="$dest\Bridge.exe"}
        $file = "$dest\chromium.json"
        if ($vendor -eq 'Mozilla') {
            $manifest.allowed_extensions = @('tempolens@tempolens.local')
            $file = "$dest\firefox.json"
        } else {
            $manifest.allowed_origins = @("chrome-extension://$store/",'chrome-extension://ilmlaehcdoebbjnoebdehhcbfckbhjpb/')
        }
        [IO.File]::WriteAllText($file, ($manifest | ConvertTo-Json))
        $key = "HKCU:\Software\$vendor\NativeMessagingHosts\com.tempolens.host"
        New-Item $key -Force | Out-Null
        Set-Item $key -Value $file
    }
    $shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut(([Environment]::GetFolderPath('Programs') + '\TempoLens.lnk'))
    $shortcut.TargetPath = "$dest\TempoLens.exe"
    $shortcut.IconLocation = "$dest\TempoLens.ico,0"
    $shortcut.Save()
} finally {
    $env:Path = $previousPath
    Pop-Location
}
