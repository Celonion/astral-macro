# Astral Macro - удаление
Add-Type -AssemblyName System.Windows.Forms
$dir = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$r = [System.Windows.Forms.MessageBox]::Show("Удалить Astral Macro?`n`nПапка будет удалена вместе с настройками и твоими записями:`n$dir", 'Astral Macro', 'YesNo', 'Question')
if ($r -ne 'Yes') { exit 0 }
Get-Process pythonw -ErrorAction SilentlyContinue | Where-Object { $_.Path -and $_.Path -like "$dir*" } | Stop-Process -Force -ErrorAction SilentlyContinue
$lnk = @(
    (Join-Path ([Environment]::GetFolderPath('Desktop')) 'Astral Macro.lnk'),
    (Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs\Astral Macro.lnk')
)
foreach ($l in $lnk) { Remove-Item -LiteralPath $l -Force -ErrorAction SilentlyContinue }
Remove-Item -Path 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\AstralMacro' -Recurse -Force -ErrorAction SilentlyContinue
Remove-Item -Path 'HKCU:\Software\Classes\.astral' -Recurse -Force -ErrorAction SilentlyContinue
Remove-Item -Path 'HKCU:\Software\Classes\AstralMacro.Config' -Recurse -Force -ErrorAction SilentlyContinue
Start-Process -FilePath cmd.exe -ArgumentList ('/c ping 127.0.0.1 -n 3 >nul & rmdir /s /q "' + $dir + '"') -WindowStyle Hidden
[System.Windows.Forms.MessageBox]::Show('Astral Macro удалён.', 'Astral Macro', 'OK', 'Information') | Out-Null
