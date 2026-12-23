param([switch]$UseBuilt)
$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    if (-not $UseBuilt) { ./install.ps1 -BuildOnly }
    Copy-Item build/out/Bridge.exe build/out/TempoLens/Bridge.exe -Force
    Copy-Item build/TempoLens.ico build/out/TempoLens/TempoLens.ico -Force
    $payload = Join-Path $PSScriptRoot 'build/payload.zip'
    if (Test-Path $payload) { Remove-Item -LiteralPath $payload }
    [IO.Compression.ZipFile]::CreateFromDirectory("$PSScriptRoot/build/out/TempoLens",$payload)
    py -3 -m PyInstaller --noconfirm --log-level ERROR --onefile --windowed --name TempoLens-Setup --specpath build --distpath build/release --workpath build/work --paths "$PSScriptRoot/../ubuntu" --icon "$PSScriptRoot/build/TempoLens.ico" --add-data "${payload}:." setup.py
    if ($LASTEXITCODE) { throw 'Packaging failed' }
    $exe = Get-Item build/release/TempoLens-Setup.exe
    "$((Get-FileHash $exe.FullName).Hash.ToLower())  $($exe.Name)" | Set-Content "$($exe.FullName).sha256" -Encoding ascii
} finally { Pop-Location }
