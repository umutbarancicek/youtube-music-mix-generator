$ErrorActionPreference = "Stop"
$TaskName = "YouTubeMusic_3Gunluk_Akilli_Mix"
$ProjectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$PythonwPath = Join-Path $ProjectDir "venv\Scripts\pythonw.exe"
$ScriptPath = Join-Path $ProjectDir "mix_generator.py"

# 1. Bilgisayar her acildiginda arka planda sessizce kontrol eden Startup VBS betigi
$StartupDir = [Environment]::GetFolderPath('Startup')
$VbsPath = Join-Path $StartupDir "YouTubeMusic_3Gunluk_Mix.vbs"
$LocalVbsPath = Join-Path $ProjectDir "silent_runner.vbs"

$VbsContent = @"
Set WshShell = CreateObject("WScript.Shell")
WshShell.CurrentDirectory = "$ProjectDir"
WshShell.Run """$PythonwPath"" ""$ScriptPath""", 0, False
"@
Set-Content -Path $VbsPath -Value $VbsContent -Encoding Ascii
Set-Content -Path $LocalVbsPath -Value $VbsContent -Encoding Ascii

# 2. Her gun saat 12:00'de arka planda kontrol eden gorev (Yonetici izni gerektirmez)
$Action = New-ScheduledTaskAction -Execute "wscript.exe" -Argument "`"$LocalVbsPath`"" -WorkingDirectory $ProjectDir
$TriggerDaily = New-ScheduledTaskTrigger -Daily -At 12:00PM
$Settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Minutes 15)
Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $TriggerDaily -Settings $Settings -Description "Her 3 gunde bir YouTube Music 30 sarkilik kisisel kesif listesini arka planda sessizce gunceller." -Force | Out-Null

Write-Host "Arka plan zamanlayicisi (Gunluk + Bilgisayar Acilisinda) basariyla kuruldu!" -ForegroundColor Green
