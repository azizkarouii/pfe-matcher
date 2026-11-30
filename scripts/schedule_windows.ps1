# Planifie la collecte (lundi et jeudi à 08:00) via le Planificateur de tâches Windows.
# Usage :  powershell -ExecutionPolicy Bypass -File scripts\schedule_windows.ps1
# Suppression : Unregister-ScheduledTask -TaskName "PFE-Matcher-Watch" -Confirm:$false
$root = Split-Path -Parent $PSScriptRoot
# pythonw.exe : pas de fenêtre de console (une fenêtre fermée par erreur tuerait la collecte)
$pythonw = Join-Path $root ".venv\Scripts\pythonw.exe"
$script = Join-Path $root "scripts\watch_task.py"
$action = New-ScheduledTaskAction -Execute $pythonw -Argument "`"$script`"" -WorkingDirectory $root
$trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday, Thursday -At 8am
# - StartWhenAvailable : rattrapage si le PC était éteint à l'heure prévue
# - AllowStartIfOnBatteries / DontStopIfGoingOnBatteries : sur portable, Windows refuse sinon
#   de lancer (ou arrête) une tâche quand le PC est sur batterie
# - RestartCount / RestartInterval : nouvelle tentative si la collecte échoue
# (la mise en veille pendant la collecte est empêchée par scripts\watch_task.py)
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 30) `
    -ExecutionTimeLimit (New-TimeSpan -Hours 4)
Register-ScheduledTask -TaskName "PFE-Matcher-Watch" -Action $action -Trigger $trigger -Settings $settings `
    -Description "Collecte des sujets PFE (lundi et jeudi), ingestion et notifications" -Force | Out-Null
Write-Host "Tache planifiee : PFE-Matcher-Watch (lundi et jeudi a 08:00, log : data\notifications\watch.log)"
