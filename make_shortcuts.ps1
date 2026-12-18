# Creates BabelBuddy shortcuts on the Desktop and in the Start menu.
# They run BabelBuddy with pythonw.exe, so no black console window opens.
$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$pyw  = Join-Path $here ".venv\Scripts\pythonw.exe"
$app  = Join-Path $here "babelbuddy.py"
$icon = Join-Path $here "babelbuddy.ico"

if (-not (Test-Path $pyw)) {
    Write-Host ""
    Write-Host "  Setup hasn't finished in this folder. Run setup.bat first, then run this again." -ForegroundColor Yellow
    exit 1
}

$shell = New-Object -ComObject WScript.Shell
$places = @(
    [Environment]::GetFolderPath("Desktop"),
    [Environment]::GetFolderPath("Programs")
)
foreach ($dir in $places) {
    $lnk = $shell.CreateShortcut((Join-Path $dir "BabelBuddy.lnk"))
    $lnk.TargetPath       = $pyw
    $lnk.Arguments        = "`"$app`""
    $lnk.WorkingDirectory = $here
    $lnk.IconLocation     = "$icon,0"
    $lnk.Description      = "BabelBuddy - offline game voice translator"
    $lnk.Save()
    Write-Host "  Created: $(Join-Path $dir 'BabelBuddy.lnk')"
}
Write-Host ""
Write-Host "  Done! Open BabelBuddy from your Desktop or the Start menu." -ForegroundColor Green
Write-Host "  To pin it: right-click the Desktop icon > Show more options > Pin to taskbar."
