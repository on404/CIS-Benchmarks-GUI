# Started by the app (runner.py) on Windows. Runs one benchmark script in the results folder and prints its
# progress as lines, because a progress bar cannot be read by another program.
#   powershell -ExecutionPolicy Bypass -File run_script.ps1 -Script FILE -Folder DIR -Action audit|preview|apply|undo|undo-list
# Exit code 3: the script stopped with an error. Other results are in its last line.
param(
    [Parameter(Mandatory)][string]$Script,
    [Parameter(Mandatory)][string]$Folder,
    [Parameter(Mandatory)][ValidateSet('audit', 'preview', 'apply', 'undo', 'undo-list')][string]$Action,
    [string]$Only,
    [string]$Backup,
    [switch]$Force,
    [switch]$NoBackup,
    [switch]$App        # a script with -Show and -Apply, for Exchange, IIS and others
)
try { [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false } catch { Write-Verbose 'No console' }
Set-Location -LiteralPath $Folder

# A function comes before a cmdlet with the same name, so the script calls these
function global:Write-Progress {
    param([string]$Activity, [string]$Status, [int]$PercentComplete = -1, [int]$Id, [switch]$Completed)
    if (-not $Completed) { [Console]::Out.WriteLine('@@ ' + $PercentComplete + ' ' + $Status) }
}
function global:Write-Warning {
    param([Parameter(Position = 0, ValueFromPipeline)][string]$Message)
    process { [Console]::Out.WriteLine('WARNING: ' + $Message) }
}

$options = @{ }
if ($App) { $options['Apply'] = $true }
elseif ($Action -eq 'audit') { $options['Audit'] = $true }
elseif ($Action -like 'undo*') { $options['Undo'] = $Backup }
if ($Action -eq 'preview' -or $Action -eq 'undo-list') {
    $options['WhatIf'] = $true
    # The script uses this module. When PowerShell loads it during -WhatIf, it lists each short name in it as a change
    Import-Module CimCmdlets -ErrorAction SilentlyContinue
}
if ($Only) { $options['Only'] = $Only }
if ($Force) { $options['Force'] = $true }
if ($NoBackup) { $options['NoBackup'] = $true }

try { & $Script @options }
catch {
    [Console]::Out.WriteLine('ERROR: ' + $_.Exception.Message)
    exit 3
}
exit 0
