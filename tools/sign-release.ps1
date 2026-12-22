param(
    [string]$Thumbprint,
    [string]$PfxPath,
    [string]$PfxPassword,
    [string]$DistDir = (Join-Path $PSScriptRoot '..\dist-dir\UU自定义屏保'),
    [string]$OutExe = (Join-Path $PSScriptRoot '..\dist\UU自定义屏保-安装程序.exe'),
    [string]$TimestampUrl = 'http://timestamp.digicert.com'
)

$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..')
$root = (Get-Location).Path

# 1. 取代码签名证书
$cert = $null
if ($Thumbprint) {
    $cert = Get-ChildItem Cert:\CurrentUser\My -CodeSigningCert -ErrorAction SilentlyContinue |
        Where-Object { $_.Thumbprint -eq $Thumbprint }
    if (-not $cert) { $cert = Get-ChildItem Cert:\LocalMachine\My -CodeSigningCert -ErrorAction SilentlyContinue | Where-Object { $_.Thumbprint -eq $Thumbprint } }
    if (-not $cert) { throw "找不到指纹为 $Thumbprint 的代码签名证书" }
} elseif ($PfxPath) {
    $secure = ConvertTo-SecureString -String $PfxPassword -AsPlainText -Force
    $cert = Get-PfxCertificate -FilePath $PfxPath
    if (-not $cert) { throw '无法读取 pfx 证书' }
} else {
    throw '请用 -Thumbprint 或 -PfxPath 指定代码签名证书（Open Existing 可查 Cert:\CurrentUser\My）'
}

$signtool = $null
$candidates = @()
$cmd = Get-Command signtool.exe -ErrorAction SilentlyContinue
if ($cmd) { $candidates += $cmd.Source }
foreach ($p in 'C:\Program Files (x86)\Windows Kits\10\bin', 'C:\Program Files\Windows Kits\10\bin') {
    if (Test-Path $p) { $candidates += Get-ChildItem $p -Recurse -Filter 'signtool.exe' -ErrorAction SilentlyContinue | Select-Object -ExpandProperty FullName }
}
if ($candidates.Count) { $signtool = $candidates[0] }

function Sign-One([string]$file) {
    if (-not (Test-Path -LiteralPath $file)) { throw "文件不存在：$file" }
    Write-Host "签名 $file"
    if ($signtool) {
        if ($Thumbprint) {
            & $signtool sign /fd SHA256 /td SHA256 /tr $TimestampUrl /sha1 $Thumbprint /d 'UU自定义屏保' $file | Out-Host
        } else {
            & $signtool sign /fd SHA256 /td SHA256 /tr $TimestampUrl /f $PfxPath /p $PfxPassword /d 'UU自定义屏保' $file | Out-Host
        }
        if ($LASTEXITCODE -ne 0) { throw "signtool 失败（$LASTEXITCODE）：$file" }
    } else {
        # 没有 Windows SDK 时用 PowerShell 自带命令，同样会带时间戳
        $r = Set-AuthenticodeSignature -FilePath $file -Certificate $cert -HashAlgorithm SHA256 -TimestampServer $TimestampUrl
        if ($r.Status -ne 'Valid') { throw "签名失败（$($r.Status)）：$($r.StatusMessage)" }
    }
}

# 2. 先签程序本体，再打包
$appExe = Join-Path $DistDir 'UU自定义屏保.exe'
Sign-One $appExe

# 3. 重新生成 payload.zip 和内嵌安装程序
Add-Type -AssemblyName System.IO.Compression.FileSystem
$bi = Join-Path $root 'build-installer'
if (-not (Test-Path $bi)) { New-Item -ItemType Directory -Path $bi | Out-Null }
$payload = Join-Path $bi 'payload.zip'
if (Test-Path $payload) { Remove-Item $payload -Force }
[System.IO.Compression.ZipFile]::CreateFromDirectory((Resolve-Path $DistDir).Path, $payload, [System.IO.Compression.CompressionLevel]::Optimal, $false)

$fw = 'C:\Windows\Microsoft.NET\Framework64\v4.0.30319'
$outDir = Split-Path -Parent $OutExe
if (-not (Test-Path $outDir)) { New-Item -ItemType Directory -Path $outDir | Out-Null }
& (Join-Path $fw 'csc.exe') /nologo /target:winexe /platform:x64 /optimize+ "/out:$OutExe" /win32icon:'assets\icon.ico' /win32manifest:'tools\installer.manifest' "/resource:$payload,payload.zip" /resource:'tools\install.ps1,install.ps1' /r:System.Windows.Forms.dll /r:System.Drawing.dll /r:System.IO.Compression.dll /r:System.IO.Compression.FileSystem.dll 'tools\installer.cs' | Out-Host
if ($LASTEXITCODE -ne 0) { throw "csc 编译失败（$LASTEXITCODE）" }

# 4. 再签安装程序
Sign-One $OutExe

# 5. 验证
foreach ($f in @($appExe, $OutExe)) {
    $s = Get-AuthenticodeSignature -FilePath $f
    Write-Host ("{0} => {1} {2}" -f (Split-Path $f -Leaf), $s.Status, $s.SignerCertificate.Subject)
}
Write-Host '完成。'
