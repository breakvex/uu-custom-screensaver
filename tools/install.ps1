param(
    [Parameter(Mandatory = $true)][string]$SrcDir,
    [string]$TargetDir = (Join-Path $env:ProgramFiles 'UU自定义屏保'),
    [switch]$SkipTask
)

$ErrorActionPreference = 'Continue'
$ProgressPreference = 'SilentlyContinue'
try { [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false) } catch { }

$logDir = Join-Path $env:ProgramData 'UUPrivacyScreensaver'
if (-not (Test-Path -LiteralPath $logDir)) { New-Item -ItemType Directory -Force -Path $logDir | Out-Null }
$log = Join-Path $logDir 'install.log'

function W([string]$m) {
    $line = (Get-Date).ToString('HH:mm:ss') + ' ' + $m
    try { Add-Content -LiteralPath $log -Value $line -Encoding UTF8 } catch { }
    Write-Output $line
}

Set-Content -LiteralPath $log -Value ('=== install ' + (Get-Date).ToString('yyyy-MM-dd HH:mm:ss')) -Encoding UTF8

# 自带脚本总是以管理员安装，这里兜底再确认一次
$identity = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
if (-not $identity.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    W '需要管理员权限'
    exit 1
}

$task = 'UU自定义屏保守护'
$dir = $TargetDir
$exe = Join-Path $dir 'UU自定义屏保.exe'
$runtime = Join-Path $dir 'runtime'
$stop = Join-Path $runtime 'stop.request'
$srcExe = Join-Path $SrcDir 'UU自定义屏保.exe'
$srcLib = Join-Path $SrcDir '_internal'
$backup = Join-Path $dir 'UU自定义屏保.exe.bak'

W "源目录 $SrcDir"
if (-not (Test-Path -LiteralPath $srcExe) -or -not (Test-Path -LiteralPath $srcLib)) {
    W '找不到安装文件（缺少 exe 或 _internal）'
    exit 1
}

# 让旧代理自己收尾（恢复被移走的 UU 窗口）；先写 stop.request
if (-not $SkipTask) {
    if (-not (Test-Path -LiteralPath $runtime)) { New-Item -ItemType Directory -Force -Path $runtime | Out-Null }
    New-Item -ItemType File -Path $stop -Force | Out-Null
    for ($i = 0; $i -lt 20; $i++) {
        $agents = @(Get-CimInstance Win32_Process -Filter "Name='UU自定义屏保.exe'" |
            Where-Object { $_.ExecutablePath -eq $exe -and $_.CommandLine -match '\s--agent\b' })
        $taskState = (Get-ScheduledTask -TaskName $task -ErrorAction SilentlyContinue).State
        if ($agents.Count -eq 0 -and $taskState -ne 'Running') { break }
        Start-Sleep -Milliseconds 800
    }
    W "等待旧代理退出：agents=$($agents.Count) task=$taskState"
    if (Get-ChildItem -LiteralPath $runtime -Filter 'restore-*.json' -File -ErrorAction Stop) {
        W '原生隐私屏保尚未恢复，取消升级并保留旧版'
        Remove-Item -LiteralPath $stop -ErrorAction SilentlyContinue
        Start-ScheduledTask -TaskName $task -ErrorAction SilentlyContinue
        exit 1
    }
    Stop-ScheduledTask -TaskName $task -ErrorAction SilentlyContinue
    Start-Sleep -Milliseconds 500
}

# 强制结束仍占用目标目录的进程
Get-CimInstance Win32_Process -Filter "Name='UU自定义屏保.exe'" |
  Where-Object { $_.ExecutablePath -eq $exe } |
  ForEach-Object { W "结束进程 pid=$($_.ProcessId)"; Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Start-Sleep -Milliseconds 1200

# 备份旧 exe，清掉旧库目录，整目录铺新文件
if (Test-Path -LiteralPath $exe) {
    Copy-Item -LiteralPath $exe -Destination $backup -Force
    W "已备份旧 exe $((Get-Item -LiteralPath $backup).Length) 字节"
}
if (-not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Force -Path $dir | Out-Null }
if (Test-Path -LiteralPath (Join-Path $dir '_internal')) {
    Remove-Item -LiteralPath (Join-Path $dir '_internal') -Recurse -Force -ErrorAction SilentlyContinue
}
$copyOk = $false
for ($i = 0; $i -lt 8; $i++) {
    try {
        Copy-Item -Path (Join-Path $SrcDir '*') -Destination $dir -Recurse -Force -ErrorAction Stop
        $copyOk = $true
        break
    } catch {
        W "复制失败（第 $($i + 1) 次）：$($_.Exception.Message)"
        Start-Sleep -Milliseconds 800
    }
}
$libFiles = (Get-ChildItem (Join-Path $dir '_internal') -Recurse -File -ErrorAction SilentlyContinue | Measure-Object).Count
W "替换结果 copyOk=$copyOk exe=$((Get-Item -LiteralPath $exe -ErrorAction SilentlyContinue).Length) 库文件数=$libFiles"

if (-not $copyOk) {
    W '复制失败，回滚'
    if (Test-Path -LiteralPath $backup) { Copy-Item -LiteralPath $backup -Destination $exe -Force }
    Remove-Item -LiteralPath (Join-Path $dir '_internal') -Recurse -Force -ErrorAction SilentlyContinue
    if (-not $SkipTask) { Start-ScheduledTask -TaskName $task -ErrorAction SilentlyContinue }
    exit 1
}

if ($SkipTask) {
    W '测试模式：跳过计划任务注册与启动'
    exit 0
}

# 重启守护并验证
if (-not (Test-Path -LiteralPath $runtime)) { New-Item -ItemType Directory -Force -Path $runtime | Out-Null }
foreach ($marker in 'version-2', 'version-3') {
    New-Item -ItemType File -Path (Join-Path $runtime $marker) -Force | Out-Null
}
Remove-Item -LiteralPath $stop -ErrorAction SilentlyContinue
$t = Get-ScheduledTask -TaskName $task -ErrorAction SilentlyContinue
if (-not $t) {
    W '注册计划任务'
    $action = New-ScheduledTaskAction -Execute $exe -Argument '--launcher'
    $trigger = New-ScheduledTaskTrigger -AtStartup
    $principal = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest
    $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Seconds 0) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -MultipleInstances IgnoreNew
    Register-ScheduledTask -TaskName $task -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force | Out-Null
}
Start-ScheduledTask -TaskName $task
W '已启动计划任务'
$startEpoch = [datetimeoffset]::UtcNow.ToUnixTimeMilliseconds() / 1000

$ok = $false
for ($i = 0; $i -lt 60; $i++) {
    Start-Sleep -Seconds 1
    try {
        $nowEpoch = [datetimeoffset]::UtcNow.ToUnixTimeMilliseconds() / 1000
        $statusFiles = @(Get-ChildItem -LiteralPath $runtime -Filter 'status-*.json' -File -ErrorAction SilentlyContinue)
        foreach ($sf in $statusFiles) {
            $j = Get-Content -LiteralPath $sf.FullName -Raw -Encoding UTF8 | ConvertFrom-Json
            $age = [math]::Round($nowEpoch - $j.updated, 1)
            if ($j.updated -gt $startEpoch -and $age -lt 15 -and $j.state -ne 'stopped') {
                W "守护状态（$($sf.Name)）：$($j.state) $($j.detail) (${age}s 前更新)"
                $ok = $true
                break
            }
        }
        if ($ok) { break }
    } catch { }
}
if (-not $ok) {
    W '新版 60 秒内没有新的状态更新，回滚'
    Stop-ScheduledTask -TaskName $task -ErrorAction SilentlyContinue
    Start-Sleep -Milliseconds 800
    if (Test-Path -LiteralPath $backup) {
        for ($i = 0; $i -lt 10; $i++) {
            try { Copy-Item -LiteralPath $backup -Destination $exe -Force -ErrorAction Stop; break }
            catch { Start-Sleep -Milliseconds 600 }
        }
    }
    Remove-Item -LiteralPath (Join-Path $dir '_internal') -Recurse -Force -ErrorAction SilentlyContinue
    Start-ScheduledTask -TaskName $task -ErrorAction SilentlyContinue
    W '已回滚到旧版'
    exit 1
}

# 打开面板
try {
    $panel = Get-Process -Name 'UU自定义屏保' -ErrorAction SilentlyContinue |
        Where-Object { $_.MainWindowTitle -eq 'UU 自定义屏保' }
    if (-not $panel) { Start-Process -FilePath $exe -WindowStyle Normal; W '已打开面板' }
} catch { W "打开面板失败：$($_.Exception.Message)" }

W '安装完成'
exit 0
