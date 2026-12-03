<#
    whisperx-gpu 日常缓存清理

    一次性的大件清理（cuda\、wheels\、测试目录）已经在搭建时做完了。
    这个脚本用于以后长期使用时的缓存维护：
      - pip 下载缓存
      - 本工具产生的临时文件
      - HF 缓存里用不到的模型（比如你换了别的模型，旧的可以清）

    所有删除都走 Windows 回收站（SendToRecycleBin），误删了可以在回收站还原。

    用法（PowerShell 7）：
        cd <本仓库根目录>
        .\cleanup.ps1

    不会动到的东西：
      - asr\.venv\        ASR 环境本体（含 torch CUDA 版）
      - asr\.venv\nltk_data\  词级对齐用的 punkt_tab
      - asr\models\       large-v3-turbo + 各语言 wav2vec2 对齐模型 + silero-vad
      - tools\            硬字幕检测 / 翻译 / 拼装工具链
      - HF 缓存里的 faster-whisper-large-v3-turbo（SE 的 CPU 版 WhisperX 也能用同一份）
      - %USERPROFILE%\.cache\torch\hub\snakers4_silero-vad_master  Silero VAD
#>

$ErrorActionPreference = 'SilentlyContinue'
$root = $PSScriptRoot
$hfHub = Join-Path $env:USERPROFILE '.cache\huggingface\hub'
$python = Join-Path $root 'asr\.venv\Scripts\python.exe'

# 放进回收站而不是直接抹掉
function Send-ToRecycleBin {
    param([string]$Path)
    if (-not (Test-Path -LiteralPath $Path)) { return $false }
    try {
        Add-Type -AssemblyName Microsoft.VisualBasic
        if ((Get-Item -LiteralPath $Path -Force).PSIsContainer) {
            [Microsoft.VisualBasic.FileIO.FileSystem]::DeleteDirectory(
                $Path, 'OnlyErrorDialogs', 'SendToRecycleBin')
        } else {
            [Microsoft.VisualBasic.FileIO.FileSystem]::DeleteFile(
                $Path, 'OnlyErrorDialogs', 'SendToRecycleBin')
        }
        return $true
    } catch {
        Write-Host ("  回收站失败: {0} ({1})" -f $Path, $_.Exception.Message) -ForegroundColor Red
        return $false
    }
}

# 必须保留的 HF 模型（项目在用）
$keepHF = @(
    'models--mobiuslabsgmbh--faster-whisper-large-v3-turbo'
)

$targets = @()

# 1) 本工具的临时产物
foreach ($t in @('wx_out', 'wx_gpu_test.wav', 'punkt_tab.zip', 'chunk.bin')) {
    $p = Join-Path $env:TEMP $t
    if (Test-Path -LiteralPath $p) {
        $targets += @{ Path = $p; Why = '转录过程的临时文件' }
    }
}

# 2) HF 缓存里用不到的模型
if (Test-Path $hfHub) {
    Get-ChildItem $hfHub -Directory -Force | Where-Object { $_.Name -like 'models--*' } | ForEach-Object {
        if ($keepHF -notcontains $_.Name) {
            $mb = [math]::Round(((Get-ChildItem $_.FullName -Recurse -File -Force | Measure-Object Length -Sum).Sum / 1MB), 1)
            $targets += @{ Path = $_.FullName; Why = "HF 缓存里没在用的模型（$mb MB）" }
        }
    }
}

Write-Host ''
if ($targets.Count -eq 0) {
    Write-Host '没有需要清理的内容。' -ForegroundColor Green
} else {
    Write-Host '准备清理以下内容：' -ForegroundColor Cyan
    foreach ($t in $targets) {
        Write-Host ("  {0,-62} {1}" -f $t.Path, $t.Why)
    }
    $answer = Read-Host "`n确认删除? (y/N)"
    if ($answer -ne 'y') {
        Write-Host '已取消，未做任何删除。' -ForegroundColor Yellow
        return
    }
    foreach ($t in $targets) {
        if (Send-ToRecycleBin -Path $t.Path) {
            Write-Host ("  已移入回收站: {0}" -f $t.Path) -ForegroundColor Green
        }
    }
}

# 3) pip 下载缓存（走 pip 自己的清理接口）
if (Test-Path $python) {
    Write-Host ''
    Write-Host '清理 pip 下载缓存...' -ForegroundColor Cyan
    & $python -m pip cache purge
}

Write-Host ''
Write-Host '完成。环境本身未受影响，可以直接继续用：' -ForegroundColor Green
Write-Host '    .\asr\sub.ps1 "D:\你的视频.mp4"'
