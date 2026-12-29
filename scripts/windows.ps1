# Le do Windows o que ./exp verificar confere, e responde em JSON. So leitura.
# So aspas simples: o texto vai inteiro como argumento de powershell.exe.
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms

function Ler-Cpus { Get-CimInstance Win32_PerfRawData_PerfOS_Processor | Where-Object Name -ne '_Total' }
$antes = Ler-Cpus
Start-Sleep -Seconds 10
$depois = Ler-Cpus
$ocioso = ($depois | Measure-Object PercentIdleTime -Sum).Sum - ($antes | Measure-Object PercentIdleTime -Sum).Sum
$total = ($depois | Measure-Object Timestamp_Sys100NS -Sum).Sum - ($antes | Measure-Object Timestamp_Sys100NS -Sum).Sum

$chaves = 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired',
          'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending'
@{
    tomada           = [string][System.Windows.Forms.SystemInformation]::PowerStatus.PowerLineStatus
    reinicioPendente = @($chaves | Where-Object { Test-Path $_ }).Count -gt 0
    memoriaLivreKb   = (Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory
    cpuOciosaPct     = 100 * $ocioso / $total
} | ConvertTo-Json -Compress
