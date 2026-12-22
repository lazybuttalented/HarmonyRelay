<#
.SYNOPSIS
    Add Private-profile Windows Firewall inbound rules for HarmonyRelay (TCP 19876 + UDP 19877).
#>
[CmdletBinding()]
param(
    [int]$Port = 19876,
    [int]$DiscoveryPort = 19877
)

$isAdmin = ([Security.Principal.WindowsPrincipal] [Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator
)
if (-not $isAdmin) {
    Start-Process powershell.exe -Verb RunAs -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`" -Port $Port -DiscoveryPort $DiscoveryPort"
    exit 0
}

$tcpRule = "HarmonyRelay LAN TCP $Port"
$udpRule = "HarmonyRelay LAN UDP $DiscoveryPort"

netsh advfirewall firewall delete rule name="$tcpRule" | Out-Null
netsh advfirewall firewall add rule name="$tcpRule" dir=in action=allow protocol=TCP localport=$Port profile=private | Out-Null

netsh advfirewall firewall delete rule name="$udpRule" | Out-Null
netsh advfirewall firewall add rule name="$udpRule" dir=in action=allow protocol=UDP localport=$DiscoveryPort profile=private | Out-Null

Write-Host "已为专用网络放行 HarmonyRelay 端口：TCP $Port / UDP $DiscoveryPort" -ForegroundColor Green
