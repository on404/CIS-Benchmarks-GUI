# Started by the app on Windows: audit another Windows computer over PowerShell remoting, with the account you are signed in
# with. It copies one benchmark script there, runs it with -Audit, brings the report back and removes the copy.
#   remote_audit.ps1 -Computer NAME -Detect                     print the name of its Windows version
#   remote_audit.ps1 -Computer NAME -Script FILE -Report FILE   audit it and write the report here
# -Ssh connects over SSH instead of WinRM (PowerShell 7).
param(
    [Parameter(Mandatory)][string]$Computer,
    [string]$Script,
    [string]$Report,
    [switch]$Detect,
    [switch]$Ssh
)
$ErrorActionPreference = 'Stop'
try { [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false } catch { Write-Verbose 'No console' }
$ProgressPreference = 'SilentlyContinue'
$session = $null; $place = $null; $code = 3
try {
    $session = $(if ($Ssh) { New-PSSession -HostName $Computer } else { New-PSSession -ComputerName $Computer })
    if ($Detect) {
        $name = Invoke-Command -Session $session -ScriptBlock { (Get-CimInstance Win32_OperatingSystem).Caption }
        [Console]::Out.WriteLine('SYSTEM: ' + $name)
        $code = 0
    }
    else {
        $place = Invoke-Command -Session $session -ScriptBlock {
            $folder = Join-Path ([IO.Path]::GetTempPath()) ('cis-audit-' + [guid]::NewGuid())
            New-Item -ItemType Directory -Path $folder | Out-Null
            $folder
        }
        $name = Split-Path -Leaf $Script
        Copy-Item -LiteralPath $Script -Destination $place -ToSession $session
        Invoke-Command -Session $session -ArgumentList $place, $name -ScriptBlock {
            param($Folder, $Name)
            Set-Location -LiteralPath $Folder
            try { Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass -Force } catch { Write-Verbose 'Set by a policy' }
            & (Join-Path $Folder $Name) -Audit 6>&1 3>&1 | ForEach-Object { [string]$_ }
        } | ForEach-Object { [Console]::Out.WriteLine($_) }
        $found = Invoke-Command -Session $session -ArgumentList $place -ScriptBlock {
            param($Folder)
            Get-ChildItem -LiteralPath $Folder -Filter '*-audit-*.csv' | Select-Object -Last 1 -ExpandProperty FullName
        }
        if (-not $found) { throw 'The audit gave no report.' }
        Copy-Item -Path $found -Destination $Report -FromSession $session
        [Console]::Out.WriteLine('REPORT: ' + $Report)
        $code = 0
    }
}
catch { [Console]::Out.WriteLine('ERROR: ' + $_.Exception.Message) }
finally {
    if ($session) {
        if ($place) { Invoke-Command -Session $session -ArgumentList $place -ScriptBlock { param($Folder) Set-Location -LiteralPath ([IO.Path]::GetTempPath()); Remove-Item -LiteralPath $Folder -Recurse -Force -ErrorAction SilentlyContinue } }
        Remove-PSSession $session
    }
}
# Not inside the block above: exit there would leave before the folder is removed
exit $code
