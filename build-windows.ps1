# Prerequisites: Windows x64, Python 3.14.3, pip install -r requirements-windows-build.txt
# No actual customer databases are collected. Build only current source/brand assets.
$ErrorActionPreference='Stop'
Set-Location -LiteralPath $PSScriptRoot
python make_desktop_assets.py
if($LASTEXITCODE -ne 0){exit $LASTEXITCODE}
python -m PyInstaller --noconfirm --clean --onefile --console --noupx --name Visit-Relay-v0.1.0-local-Windows-x64 --icon "$PSScriptRoot\desktop_assets\VisitRelay.ico" --version-file "$PSScriptRoot\desktop_version.txt" --add-data "$PSScriptRoot\desktop_assets\web;web" --distpath "$PSScriptRoot\dist" --workpath "$PSScriptRoot\work" --specpath "$PSScriptRoot" "$PSScriptRoot\desktop_launcher.py"
if($LASTEXITCODE -ne 0){exit $LASTEXITCODE}
python test-packaged-exe.py
if($LASTEXITCODE -ne 0){exit $LASTEXITCODE}
$exe='Visit-Relay-v0.1.0-local-Windows-x64.exe'
"$((Get-FileHash -LiteralPath "$PSScriptRoot\dist\$exe" -Algorithm SHA256).Hash.ToLower())  $exe" | Set-Content -LiteralPath "$PSScriptRoot\dist\SHA256SUMS.txt" -Encoding ascii
