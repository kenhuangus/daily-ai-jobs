$ErrorActionPreference = 'Stop'

$taskName = 'DailyAIJobsBriefing'
$action = New-ScheduledTaskAction `
    -Execute 'cmd.exe' `
    -Argument '/c "C:\Users\kenhu\research\daily-jobs-automation\daily-run.bat"' `
    -WorkingDirectory 'C:\Users\kenhu\research\daily-jobs-automation'

$trigger = New-ScheduledTaskTrigger `
    -Daily `
    -At 5:00am
# Floating local wall-clock time (no offset suffix) so it stays 5:00 AM ET across EST/EDT
$trigger.StartBoundary = (Get-Date -Hour 5 -Minute 0 -Second 0).AddDays(1).ToString('yyyy-MM-ddTHH:mm:ss')

$settings = New-ScheduledTaskSettingsSet `
    -WakeToRun `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 30) `
    -MultipleInstances IgnoreNew

Register-ScheduledTask `
    -TaskName $taskName `
    -Action $action `
    -Trigger $trigger `
    -Settings $settings `
    -Description 'Daily Agentic AI Jobs Board - runs every day at 5:00 AM ET (before 6:00 AM ET AI News) and publishes to GitHub Pages' `
    -Force | Out-Null

$t = Get-ScheduledTask -TaskName $taskName
$info = Get-ScheduledTaskInfo -TaskName $taskName
Write-Output ("TaskName: " + $t.TaskName)
Write-Output ("State: " + $t.State)
Write-Output ("StartBoundary: " + $t.Triggers[0].StartBoundary)
Write-Output ("NextRunTime: " + $info.NextRunTime)
Write-Output ("WakeToRun: " + $t.Settings.WakeToRun)
