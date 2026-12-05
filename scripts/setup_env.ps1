<#
.SYNOPSIS
    一键装环境：建虚拟环境、装依赖、下识别模型。

.DESCRIPTION
    用户端的 AI 助手只需要跑这一条：

        powershell -ExecutionPolicy Bypass -File scripts\setup_env.ps1

    它自己会做的事（以前这些都写在 WORKFLOW.md 里，文档一长助手就会漏）：

      * 找一个 Python 3.13（先找 py -3.13，再找 python3.13，最后找 python）；
        版本不对就停下来说清楚，而不是装出一个跑不起来的 venv。
      * 预检：没有 NVIDIA 显卡、磁盘空闲不足 25GB，就停下来报告，不硬装。
      * 装依赖：默认先走国内镜像，镜像失败自动换官方源（反过来也可以）。
        requirements-torch.txt 里那行 --index-url 会覆盖命令行的 --index-url 和
        PIP_INDEX_URL，所以这里先把那行去掉再用命令行传 —— 换源不用改仓库文件。
      * 装完检查 torch 能不能看到 CUDA，看不到就停下来说清楚。
      * 下模型：默认只下识别模型（约 1.5 GB）；对齐模型等识别出语种再补那一份。
      * 最后打印实际占用和耗时，方便直接写进给用户的汇报。

.PARAMETER Python
    指定用哪个 Python（默认自己找 3.13）。

.PARAMETER Lang
    预装哪些语种的对齐模型（逗号分隔，如 ja,en）。默认空 = 只装识别模型。

.PARAMETER Official
    官方源优先（默认是镜像优先、官方源兜底）。
    官方源在国内通常只有几十 KB/s，镜像实测约 6–11 MB/s。

.PARAMETER TorchIndex
    指定 PyTorch wheel 的源。只给一个源，不再自动兜底。

.PARAMETER PypiIndex
    指定 PyPI 的源。只给一个源，不再自动兜底。

.PARAMETER SkipModels
    只装环境，不下模型。

.PARAMETER Force
    删掉已有的虚拟环境重建。

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\setup_env.ps1

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\setup_env.ps1 -Lang ja,ko
#>
[CmdletBinding()]
param(
    [string]$Python = '',
    [string]$Lang = '',
    [switch]$Official,
    [string]$TorchIndex = '',
    [string]$PypiIndex = '',
    [switch]$SkipModels,
    [switch]$Force
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$venv = Join-Path $root 'asr\.venv'
$py = Join-Path $venv 'Scripts\python.exe'
$reqTorch = Join-Path $root 'requirements-torch.txt'
$reqMain = Join-Path $root 'requirements.txt'

# 空间预检：环境约 8.0GB + 识别模型约 1.5GB + 一份对齐模型约 0.35–1.2GB
$MinFreeGB = 25

function Write-Step([string]$msg) { Write-Host "[step] $msg" }
function Write-Note([string]$msg) { Write-Host "[note] $msg" }
function Write-Stop([string]$msg) {
    Write-Host "[stop] $msg"
    exit 2
}

function Get-DirSize([string]$path) {
    # 自己递归，不靠 Get-ChildItem -Recurse：那个不跟进目录联接（Junction），
    # 模型目录被联接过来时会算成 0 字节。
    if (-not (Test-Path -LiteralPath $path)) { return 0 }
    $sum = [int64]0
    $stack = New-Object System.Collections.Stack
    $stack.Push(@($path, 0))
    $seen = New-Object System.Collections.Generic.HashSet[string]
    while ($stack.Count -gt 0) {
        $item = $stack.Pop()
        $dir = $item[0]
        $depth = [int]$item[1]
        if ($depth -gt 12) { continue }
        $key = ''
        try { $key = (Get-Item -LiteralPath $dir -Force -ErrorAction Stop).FullName } catch { continue }
        if (-not $seen.Add($key)) { continue }
        $children = @(Get-ChildItem -LiteralPath $dir -Force -ErrorAction SilentlyContinue)
        foreach ($c in $children) {
            if ($c.PSIsContainer) {
                $stack.Push(@($c.FullName, $depth + 1))
            } else {
                $sum += [int64]$c.Length
            }
        }
    }
    return $sum
}

# ---------------------------------------------------------------- Python 3.13

function Find-Python313 {
    param([string]$Preferred)

    $candidates = @()
    if ($Preferred) {
        $candidates += , @{ Exe = $Preferred; Pre = @() }
    } else {
        $candidates += , @{ Exe = 'py'; Pre = @('-3.13') }
        $candidates += , @{ Exe = 'python3.13'; Pre = @() }
        $candidates += , @{ Exe = 'python'; Pre = @() }
    }

    $seen = @()
    foreach ($c in $candidates) {
        $exe = $c.Exe
        if ($seen -contains $exe) { continue }
        $seen += $exe
        $cmd = Get-Command $exe -ErrorAction SilentlyContinue
        if ($null -eq $cmd) { continue }
        $ver = $null
        try {
            $ver = (& $exe @($c.Pre) -c "import sys;print('%d.%d' % sys.version_info[:2])" 2>$null |
                Select-Object -First 1)
        } catch { $ver = $null }
        if (-not $ver) { continue }
        $ver = "$ver".Trim()
        if ($ver -eq '3.13') {
            return @{ Exe = $exe; Pre = @($c.Pre) }
        }
        Write-Note "跳过 $exe（版本 $ver，不是 3.13）"
    }
    return $null
}

# ---------------------------------------------------------------- 预检

Write-Step "预检"
$pyInfo = Find-Python313 -Preferred $Python
if ($null -eq $pyInfo) {
    if ($Python) {
        Write-Stop "指定的 Python（$Python）不是 3.13。这个工具要 Python 3.13。"
    }
    Write-Stop "找不到 Python 3.13。请先装 Python 3.13（python.org 下载时勾选 Add Python to PATH），再跑一次。"
}
Write-Step "Python 3.13：$($pyInfo.Exe) $($pyInfo.Pre -join ' ')"

$gpuInfo = $null
try {
    $gpuInfo = & nvidia-smi --query-gpu=memory.total --format=csv,noheader,nounits 2>$null |
        Select-Object -First 1
} catch { $gpuInfo = $null }
if (-not $gpuInfo) {
    Write-Stop "没有检测到 NVIDIA 显卡。这个工具需要 NVIDIA 显卡（显存 8GB 及以上）才能跑词级对齐。"
}
Write-Step "显卡显存：$([math]::Round([double]$gpuInfo / 1024, 1)) GB"

$driveName = (Split-Path -Qualifier $root).TrimEnd(':')
if (-not $driveName) { $driveName = 'C' }
$free = (Get-PSDrive -Name $driveName -ErrorAction SilentlyContinue).Free
if ($free) {
    $freeGB = [math]::Round($free / 1GB, 1)
    if ($freeGB -lt $MinFreeGB) {
        Write-Stop "磁盘 $driveName`: 空闲只有 $freeGB GB，不够 $MinFreeGB GB。请先清出空间（不要自己删用户的文件，报告缺多少就行）。"
    }
    Write-Step "磁盘 $driveName`: 空闲 $freeGB GB（需要 ≥ $MinFreeGB GB）"
}

# ---------------------------------------------------------------- 下载源
# 默认：镜像优先、官方源兜底（实测官方 PyPI 在国内只有约 21 KB/s，镜像约 9–11 MB/s；
# 官方 huggingface.co 在很多网络下直接 502）。
# -Official：官方源优先、镜像兜底。给了 -TorchIndex / -PypiIndex 就只用那一个源。

$TorchMirror = 'https://mirror.nju.edu.cn/pytorch/whl/cu128'
$TorchOfficial = 'https://download.pytorch.org/whl/cu128'
$PypiMirror = 'https://mirrors.aliyun.com/pypi/simple'
$PypiOfficial = 'https://pypi.org/simple'

if ($TorchIndex) {
    $torchIndexes = @($TorchIndex)
} elseif ($Official) {
    $torchIndexes = @($TorchOfficial, $TorchMirror)
} else {
    $torchIndexes = @($TorchMirror, $TorchOfficial)
}
if ($PypiIndex) {
    $pypiIndexes = @($PypiIndex)
} elseif ($Official) {
    $pypiIndexes = @($PypiOfficial, $PypiMirror)
} else {
    $pypiIndexes = @($PypiMirror, $PypiOfficial)
}

# ---------------------------------------------------------------- 虚拟环境

if (Test-Path -LiteralPath $venv) {
    if ($Force) {
        Write-Step "删除旧虚拟环境（-Force）"
        Remove-Item -LiteralPath $venv -Recurse -Force
    } elseif (-not (Test-Path -LiteralPath $py)) {
        Write-Stop "asr\.venv 已存在但里面没有 python.exe。请删掉 asr\.venv 目录后重跑。"
    } else {
        Write-Step "虚拟环境已存在，跳过创建"
    }
}

if (-not (Test-Path -LiteralPath $py)) {
    Write-Step "创建虚拟环境（venv + pip，约 5 秒）"
    & $pyInfo.Exe @($pyInfo.Pre) -m venv $venv
    if ($LASTEXITCODE -ne 0) { Write-Stop "创建虚拟环境失败（退出码 $LASTEXITCODE）。" }
}

# ---------------------------------------------------------------- 装依赖

$pipLog = Join-Path $venv 'install.log'
$startAll = Get-Date

function Show-PipLogSummary {
    $logLines = Get-Content -LiteralPath $pipLog -ErrorAction SilentlyContinue
    $ok = $logLines | Where-Object { $_ -match 'Successfully installed' } | Select-Object -Last 1
    if ($ok) {
        $names = ($ok -replace '^Successfully installed\s+', '') -replace '\s+', ' '
        if ($names.Length -gt 160) { $names = $names.Substring(0, 160) + ' …' }
        Write-Step "已安装：$names"
    }
    $warnLines = @($logLines | Where-Object { $_ -match 'WARNING' } | Select-Object -First 5)
    if ($warnLines.Count -gt 0) {
        Write-Note "pip 报了 WARNING，已知无害的两条是：av 18.1.0 被 yank（原因见 PyPI）、transformers 的 gradient_checkpointing 弃用提示。"
        foreach ($w in $warnLines) { Write-Host "    $w" }
    }
}

# 依次尝试各个源；第一个装成功就停。
function Invoke-Pip {
    param([string[]]$BaseArgs, [string[]]$Indexes, [string]$What)

    $lastRc = 0
    for ($i = 0; $i -lt $Indexes.Count; $i++) {
        $idx = $Indexes[$i]
        Write-Step "$What（源：$idx）"
        & $py -m pip install @BaseArgs --index-url $idx *> $pipLog
        $lastRc = $LASTEXITCODE
        if ($lastRc -eq 0) {
            Show-PipLogSummary
            return $true
        }
        if ($i -lt $Indexes.Count - 1) {
            Write-Note "从 $idx 装失败（退出码 $lastRc），换下一个源再试。"
        }
    }
    Write-Host "[stop] $What 失败（退出码 $lastRc）。原始输出最后 30 行："
    Get-Content -LiteralPath $pipLog -Tail 30 -ErrorAction SilentlyContinue | ForEach-Object { Write-Host "    $_" }
    Write-Stop "装依赖失败。"
    return $false
}

Write-Step "升级 pip"
Invoke-Pip -BaseArgs @('--no-cache-dir', '--upgrade', 'pip') -Indexes $pypiIndexes -What "升级 pip" | Out-Null

# torch：requirements-torch.txt 里那行 --index-url 会覆盖命令行的 --index-url 和
# PIP_INDEX_URL / PIP_EXTRA_INDEX_URL，所以先把它去掉，改用命令行传源。
# 这样换镜像不用复制文件、不用改仓库里的文件。
# --no-cache-dir：不往全机共享的 pip 缓存里写 wheel（torch 的 wheel 约 3.5 GB），
# 装完就释放，也省得 `pip cache purge` 误伤用户其它项目的缓存。
[string[]]$torchLines = @()
if (Test-Path -LiteralPath $reqTorch) {
    $torchLines = @(Get-Content -LiteralPath $reqTorch | ForEach-Object {
        $_.TrimStart([char]0xFEFF)
    } | Where-Object { $_ -notmatch '^\s*--(index|extra-index)-url' })
}
$tmpReq = Join-Path ([System.IO.Path]::GetTempPath()) ("req-torch-{0}.txt" -f (Get-Random))
[System.IO.File]::WriteAllLines($tmpReq, $torchLines, (New-Object System.Text.UTF8Encoding $false))
Invoke-Pip -BaseArgs @('--no-cache-dir', '-r', $tmpReq) -Indexes $torchIndexes -What "安装 torch" | Out-Null

Invoke-Pip -BaseArgs @('--no-cache-dir', '-r', $reqMain) -Indexes $pypiIndexes -What "安装其余依赖" | Out-Null

$pipSeconds = [math]::Round(((Get-Date) - $startAll).TotalSeconds, 1)
Write-Step "依赖装完，用时 $pipSeconds 秒"

# ---------------------------------------------------------------- 检查 torch

Write-Step "检查 torch 能不能用"
$torchInfo = & $py -c "import torch;print(torch.__version__);print(torch.cuda.is_available())" 2>&1
if ($LASTEXITCODE -ne 0) {
    Write-Host "[stop] torch 装上了但 import 失败。原始输出："
    $torchInfo | ForEach-Object { Write-Host "    $_" }
    Write-Stop "环境不可用。"
}
$torchVersion = "$($torchInfo[0])".Trim()
$cudaOk = "$($torchInfo[1])".Trim()
Write-Step "torch $torchVersion，CUDA 可用：$cudaOk"
if ($cudaOk -ne 'True') {
    Write-Stop "torch 装上了但看不到 CUDA。请检查 NVIDIA 驱动（nvidia-smi 能跑吗）和显卡是否被占用。"
}

# ---------------------------------------------------------------- 模型

if ($SkipModels) {
    Write-Note "按要求跳过模型下载。"
} else {
    $fetch = Join-Path $root 'scripts\fetch_models.py'
    $modelLog = Join-Path $venv 'fetch_models.log'
    $fetchArgs = @()
    if ($Lang) {
        $fetchArgs += @('--lang', $Lang)
    } else {
        $fetchArgs += @('--asr-only')
    }
    Write-Step "下载模型（$($fetchArgs -join ' ')）"
    # 镜像直连比绕本机代理快很多（实测约 11 MB/s vs 几 KB/s），
    # 所以把模型站加进 NO_PROXY。
    $noProxy = @($env:NO_PROXY, 'hf-mirror.com', 'cas-bridge.xethub.hf.co') |
        Where-Object { $_ } | ForEach-Object { $_.Split(',') } |
        Where-Object { $_ } | Select-Object -Unique
    $env:NO_PROXY = $noProxy -join ','
    $env:no_proxy = $env:NO_PROXY
    $ok = $false
    foreach ($ep in @('https://hf-mirror.com', '')) {
        $full = @($fetch) + $fetchArgs
        if ($ep) { $full += @('--endpoint', $ep) }
        & $py @full *> $modelLog
        if ($LASTEXITCODE -eq 0) { $ok = $true; break }
        if ($ep) { Write-Note "从 $ep 下载失败，换官方源再试。" }
    }
    if (-not $ok) {
        Write-Host "[stop] 模型下载失败。原始输出最后 30 行："
        Get-Content -LiteralPath $modelLog -Tail 30 -ErrorAction SilentlyContinue | ForEach-Object { Write-Host "    $_" }
        Write-Stop "模型下载失败。"
    }
    Get-Content -LiteralPath $modelLog -ErrorAction SilentlyContinue |
        Where-Object { $_ -match '^\[(get |skip|ok |warn)' } | ForEach-Object { Write-Host "    $_" }
}

# ---------------------------------------------------------------- 收尾

$venvSize = Get-DirSize $venv
$modelSize = Get-DirSize (Join-Path $root 'asr\models')
$total = [math]::Round(($venvSize + $modelSize) / 1GB, 2)
Write-Step "装完了"
Write-Host "[ok] 虚拟环境 $([math]::Round($venvSize / 1GB, 2)) GB；模型 $([math]::Round($modelSize / 1GB, 2)) GB；合计 $total GB"
$modelsDir = Join-Path $root 'asr\models'
$hasAlign = $false
if (Test-Path -LiteralPath $modelsDir) {
    # 对齐模型目录里有 config.json；识别模型（large-v3-turbo）和 VAD（silero-vad）不算
    $hasAlign = @(Get-ChildItem -LiteralPath $modelsDir -Directory -Force -ErrorAction SilentlyContinue |
        Where-Object {
            $_.Name -ne 'large-v3-turbo' -and $_.Name -ne 'silero-vad' -and
            (Test-Path -LiteralPath (Join-Path $_.FullName 'config.json'))
        }).Count -gt 0
}
if ($hasAlign) {
    Write-Note "本地已经有对齐模型 —— 处理视频时会检查是不是那一份语种的，不对就再补。"
} elseif (-not $Lang) {
    Write-Note "对齐模型还没下 —— 识别出语种之后会自动只补那一份（约 0.35–1.2 GB）。"
}
Write-Host "[ok] 下一步：powershell -ExecutionPolicy Bypass -File scripts\run.ps1 `"<视频路径>`""
Write-Note "如果这条命令报「找不到 powershell」，说明机器上只有 PowerShell 7，换成：pwsh -File scripts\run.ps1 `"<视频路径>`""
