#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""跑完一支视频：探语种 → 只补那一份对齐模型 → 处理 → 自检 → 打印汇报。

用法（用户端的 AI 助手只需要敲这一条）：

    python scripts/run.py "<视频路径>" [更多视频...] [--out 输出目录]

为什么有这一个脚本
----------------
以前这些判断全部写在 WORKFLOW.md 里：跑一趟还是两趟、参数能不能动、
验收的硬红线、汇报必须包含哪些数字。文档一长，助手就容易漏掉其中一条，
用户拿到的字幕也就没人验收了。

现在这些规则都收进代码里：

  * 跑法       —— 默认两趟（先 `--no-align` 识别，再 `--use-asr-dir` 对齐）。
                  对齐失败时不用重跑识别（识别才是大头）。
                  显存峰值约 3.1 GB（整卡口径）；`--one-pass` 也能跑通。
  * 语种       —— 第一趟自动识别，第二趟显式带上识别出来的语种。
  * 模型       —— 只下识别模型 + 识别出来的那一种对齐模型，不多下。
  * 参数       —— 固定参数写死在这里，助手不需要（也不应该）自己拼参数。
  * 验收       —— 跑完自动跑 test/check_output.py 和 test/measure_restart_lag.py，
                  踩红线就以非零退出码结束，并说明该查什么。
  * 汇报       —— 最后打印一段 [report]，助手把它原样转述给用户即可。

这个脚本只依赖标准库（任何 Python 3 都能跑），
真正的识别 / 对齐用仓库里的虚拟环境跑。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TRANSCRIBE = ROOT / "asr" / "transcribe.py"
FETCH_MODELS = ROOT / "scripts" / "fetch_models.py"
CHECK_OUTPUT = ROOT / "test" / "check_output.py"
MEASURE_LAG = ROOT / "test" / "measure_restart_lag.py"
ALIGNER = ROOT / "asr" / "aligner.py"

# 输出统一走 UTF-8：视频文件名经常是中文/日文，Windows 默认的 GBK 控制台编码
# 会把这种文件名变成乱码甚至直接报错。
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # pragma: no cover - 老解释器没有 reconfigure
        pass

# 国内镜像：官方 huggingface.co 在很多网络下连不上（实测 502 / Tunnel 失败）。
# 先试镜像，失败再退回官方。
HF_MIRROR = "https://hf-mirror.com"

# 只把这些前缀的行实时打出来，其余写进日志文件。
# "[gpu]" 不打：那一行带显卡型号，汇报里不该出现。
ECHO_PREFIXES = (
    "[asr]", "[align]", "[vad]", "[step]", "[ok]", "[fail]",
    "[error]", "[warn]", "[fix]", "[time]", "[dump]", "[mem]", "[limit]",
)


def log(msg: str = "") -> None:
    print(msg, flush=True)


def stop(msg: str) -> "NoReturn":  # type: ignore[name-defined]
    """停下并报告原因（助手该做的只是把这句话转述给用户）。"""
    log(f"[stop] {msg}")
    raise SystemExit(2)


# ---------------------------------------------------------------- 小工具


def dir_size(path: Path) -> int:
    total = 0
    for p in path.rglob("*"):
        try:
            if p.is_file():
                total += p.stat().st_size
        except OSError:
            pass
    return total


def human_size(num: float) -> str:
    return f"{num / 1024 ** 3:.2f} GB"


def find_venv_python(root: Path) -> Path | None:
    for rel in (
        ("asr", ".venv", "Scripts", "python.exe"),
        ("asr", ".venv", "Scripts", "python3.exe"),
        ("asr", ".venv", "bin", "python"),
    ):
        p = root.joinpath(*rel)
        if p.is_file():
            return p
    return None


def read_align_map() -> dict:
    """从 asr/aligner.py 里读出 DEFAULT_ALIGN_MODEL_NAMES（不 import 它）。"""
    import ast

    tree = ast.parse(ALIGNER.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "DEFAULT_ALIGN_MODEL_NAMES":
                    return ast.literal_eval(node.value)
    return {}


def child_env() -> dict:
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUNBUFFERED"] = "1"
    # 让镜像直连，不走本机的 http 代理（否则镜像反而更慢）。
    no_proxy = env.get("NO_PROXY", "")
    extra = ["hf-mirror.com", "cas-bridge.xethub.hf.co"]
    merged = ",".join([x for x in no_proxy.split(",") if x] + extra)
    env["NO_PROXY"] = merged
    env["no_proxy"] = merged
    return env


def run_child(cmd: list[str], log_path: Path, quiet: bool = False) -> tuple[int, str]:
    """跑一个子进程：完整输出写日志，符合前缀的行实时回显。"""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    env = child_env()
    lines: list[str] = []
    with log_path.open("w", encoding="utf-8", errors="replace") as fh:
        fh.write("# " + " ".join(cmd) + "\n")
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            env=env,
            cwd=str(ROOT),
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
        assert proc.stdout is not None
        for raw in proc.stdout:
            fh.write(raw)
            lines.append(raw)
            if not quiet and raw.startswith(ECHO_PREFIXES):
                log(raw.rstrip())
        rc = proc.wait()
    return rc, "".join(lines)


def vram_peak_mib() -> "VramSampler":
    return VramSampler()


class VramSampler(threading.Thread):
    """后台采样显存占用，只记录峰值（不记录显卡型号）。

    nvidia-smi 报的是**整卡**已用显存，包含系统桌面和其它程序的占用，
    所以这里同时记一个起点基线，报的时候给出「峰值」和「比起点多多少」，
    别让人把整卡占用当成这个工具自己吃的显存。
    """

    def __init__(self, interval: float = 0.5) -> None:
        super().__init__(daemon=True)
        self.interval = interval
        self.peak = 0
        self.base = 0
        self._stop = threading.Event()

    def run(self) -> None:
        first = True
        while not self._stop.is_set():
            used = self._query()
            if used:
                if first:
                    self.base = used
                    first = False
                self.peak = max(self.peak, used)
            self._stop.wait(self.interval)

    def _query(self) -> int:
        try:
            out = subprocess.run(
                ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits", "-i", "0"],
                capture_output=True, text=True, timeout=10,
            )
            return int(out.stdout.strip().splitlines()[0])
        except Exception:
            return 0

    def stop_sampling(self) -> int:
        self._stop.set()
        self.join(timeout=3)
        return self.peak

    def usage(self) -> tuple[int, int, int]:
        """返回 (整卡峰值 MiB, 起点基线 MiB, 峰值比起点多多少 MiB)。"""
        return self.peak, self.base, max(0, self.peak - self.base)


# ---------------------------------------------------------------- 模型


def asr_model_dir(root: Path) -> Path:
    return root / "asr" / "models" / "large-v3-turbo"


def align_model_dir(root: Path, lang: str) -> Path | None:
    """按 asr/aligner.py 的查找规则，算出该语言的对齐模型应该在哪。"""
    name = read_align_map().get(lang)
    if not name:
        return None
    base = name.split("/")[-1]
    for cand in (
        root / "asr" / "models" / "align" / lang,
        root / "asr" / "models" / base,
        root / "asr" / "models" / f"wav2vec2-large-xlsr-53-{lang}",
    ):
        if (cand / "config.json").is_file():
            return cand
    return None


def fetch_models(python: Path, args: list[str], log_path: Path) -> bool:
    """调用 scripts/fetch_models.py；先试镜像，失败再退回官方源。"""
    for endpoint in (HF_MIRROR, ""):
        cmd = [str(python), str(FETCH_MODELS), *args]
        if endpoint:
            cmd += ["--endpoint", endpoint]
        rc, out = run_child(cmd, log_path, quiet=True)
        if rc == 0:
            for line in out.splitlines():
                if line.startswith(("[get ]", "[skip]", "[ok]", "[warn]")):
                    log(line)
            return True
        log(f"[warn] 下载失败（{endpoint or '官方源'}），原始报错见 {log_path}")
    return False


def ensure_asr_model(python: Path, root: Path, log_dir: Path) -> None:
    if (asr_model_dir(root) / "model.bin").is_file():
        log("[model] 识别模型已在本地")
        return
    log("[model] 识别模型不在本地，开始下载（约 1.5 GB，几分钟）")
    if not fetch_models(python, ["--asr-only"], log_dir / "fetch_asr.log"):
        stop("识别模型下载失败，原始报错见上面的日志路径。")


def ensure_align_model(python: Path, root: Path, lang: str, log_dir: Path) -> Path | None:
    existing = align_model_dir(root, lang)
    if existing is not None:
        log(f"[model] {lang} 的对齐模型已在本地：{existing.name}")
        return existing
    if lang not in read_align_map():
        log(f"[model] {lang} 没有内置的对齐模型")
        return None
    log(f"[model] 下载 {lang} 的对齐模型（约 0.35–1.2 GB）")
    if not fetch_models(python, ["--lang", lang, "--align-only"], log_dir / "fetch_align.log"):
        log(f"[error] {lang} 的对齐模型下载失败，原始报错见 {log_dir / 'fetch_align.log'}")
        return None
    return align_model_dir(root, lang)


# ---------------------------------------------------------------- 处理


def detect_language(dump_path: Path, output: str) -> tuple[str | None, float]:
    """从识别结果里读语种。读不出来就返回 None —— 不猜。"""
    try:
        blob = json.loads(dump_path.read_text(encoding="utf-8"))
    except Exception:
        return None, 0.0
    lang = blob.get("language")
    if not lang:
        return None, 0.0
    m = re.search(r"自动识别语言：([a-z]{2,3})（([0-9.]+)）", output)
    conf = float(m.group(2)) if m else 0.0
    return lang, conf


def read_srt_cues(path: Path) -> list[tuple[str, str]]:
    text = path.read_text(encoding="utf-8", errors="replace").strip()
    cues = []
    for block in text.split("\n\n"):
        lines = [x for x in block.strip().splitlines() if x.strip()]
        if len(lines) >= 2:
            cues.append((lines[1], " ".join(lines[2:])))
    return cues


def git_status(root: Path) -> str:
    try:
        out = subprocess.run(
            ["git", "-C", str(root), "status", "--short"],
            capture_output=True, text=True, timeout=30,
        )
        return (out.stdout or "").strip() or "(干净)"
    except Exception:
        return "(拿不到)"


def process_one(
    media: Path,
    out_dir: Path,
    python: Path,
    root: Path,
    one_pass: bool,
    cpu_align: bool,
    verify: bool,
    log_dir: Path,
) -> dict:
    stem = media.stem
    out_dir.mkdir(parents=True, exist_ok=True)
    log_dir.mkdir(parents=True, exist_ok=True)

    common = [
        str(python), str(TRANSCRIBE), str(media),
        "--name-from-source",
        "--cpu-threads", "4",
        "--priority", "below",
    ]
    result: dict = {"media": str(media), "mode": "两趟", "ok": False}

    # ---------- 第一趟：识别（顺便探出语种）----------
    if one_pass:
        cmd = common + ["--lang", "auto", "--out", str(out_dir), "--dump-asr-dir", str(out_dir)]
        if cpu_align:
            cmd += ["--align-device", "cpu"]
        t0 = time.time()
        rc, out = run_child(cmd, log_dir / f"{stem}.pass1.log")
        t1 = time.time()
        if rc != 0:
            result["error"] = f"识别失败，退出码 {rc}"
            return result
        result["asr_time"] = t1 - t0
        result["align_time"] = 0.0
        result["mode"] = "一趟"
        result["srt"] = out_dir / f"{stem}.srt"
        lang, conf = detect_language(out_dir / f"{stem}.asr.json", out)
        if lang is None:
            result["error"] = "识别结果里没有语种信息，无法确定用哪份对齐模型"
            return result
        result["lang"] = lang
        result["conf"] = conf
        result["dump"] = out_dir / f"{stem}.asr.json"
    else:
        # 识别结果放 out/_asr（中间产物），dump 放 out/（第二趟要用）。
        cmd = common + [
            "--lang", "auto", "--no-align",
            "--out", str(out_dir / "_asr"),
            "--dump-asr-dir", str(out_dir),
        ]
        t0 = time.time()
        rc, out = run_child(cmd, log_dir / f"{stem}.pass1.log")
        t1 = time.time()
        if rc != 0:
            result["error"] = f"识别失败，退出码 {rc}"
            return result
        result["asr_time"] = t1 - t0
        lang, conf = detect_language(out_dir / f"{stem}.asr.json", out)
        if lang is None:
            result["error"] = "识别结果里没有语种信息，无法确定用哪份对齐模型"
            return result
        result["lang"] = lang
        result["conf"] = conf
        result["dump"] = out_dir / f"{stem}.asr.json"
        log(f"[run] 识别完成，用时 {t1 - t0:.1f}s，语种 {lang}")

        # ---------- 没有内置对齐模型的语种：出粗略字幕 ----------
        if align_model_dir(root, lang) is None and lang not in read_align_map():
            rough = out_dir / "_asr" / f"{stem}.srt"
            final = out_dir / f"{stem}.srt"
            if rough.is_file():
                rough.replace(final)
            result["srt"] = final
            result["rough"] = True
            result["align_time"] = 0.0
            result["mode"] = "一趟（该语种没有对齐模型，只出粗略字幕）"
            result["total_time"] = result["asr_time"]
            result["ok"] = True
            return result

        if ensure_align_model(python, root, lang, log_dir) is None:
            result["error"] = f"{lang} 的对齐模型没拿到"
            return result

        # ---------- 第二趟：只对齐 ----------
        cmd = common + [
            "--lang", lang,
            "--use-asr-dir", str(out_dir),
            "--out", str(out_dir),
        ]
        if cpu_align:
            cmd += ["--align-device", "cpu"]
        t0 = time.time()
        rc, out = run_child(cmd, log_dir / f"{stem}.pass2.log")
        t1 = time.time()
        if rc != 0:
            result["error"] = f"对齐失败，退出码 {rc}"
            return result
        result["align_time"] = t1 - t0
        result["srt"] = out_dir / f"{stem}.srt"

    # ---------- 自检 ----------
    if verify:
        res = verify_output(out_dir, f"{stem}.asr.json", f"{stem}.srt", python, log_dir, stem)
        result["verify"] = res
        result["ok"] = res["ok"]
    else:
        result["ok"] = True
    result["total_time"] = result.get("asr_time", 0.0) + result.get("align_time", 0.0)
    return result


def verify_output(
    out_dir: Path,
    asr_name: str,
    srt_name: str,
    python: Path,
    log_dir: Path,
    stem: str,
) -> dict:
    """跑两个体检脚本，按硬红线给出结论。"""
    res: dict = {"ok": True, "checks": [], "notes": []}
    log_path = log_dir / f"{stem}.verify.log"

    rc, out = run_child(
        [str(python), str(CHECK_OUTPUT), str(out_dir), asr_name, srt_name, "--json"],
        log_dir / f"{stem}.check_output.log",
    )
    data = parse_json_line(out)
    for line in out.splitlines():
        if line.startswith("[o]"):
            log(line)
    if rc == 2 or not data:
        # 体检脚本自己都跑不了 → 不能当成「通过」。
        res["ok"] = False
        res["checks"].append(
            f"字幕体检脚本没跑完（退出码 {rc}），读不到 {asr_name} / {srt_name}，"
            "原始报错见日志"
        )
    else:
        outside = int(data.get("outside", 0))
        pct = float(data.get("diff_pct", 0.0))
        res["checks"].append(f"字幕整条落在语音区间外的条数 {outside}（红线：必须为 0）")
        res["checks"].append(f"ASR 原文与字幕字数差 {pct:+.1f}%（红线：±1% 以内）")
        res["notes"].append(f"重新起句点 {data.get('holes', 0)} 处没有字幕盖住（只给 50 毫秒容差，真视频几十处正常）")
        if outside > 0 or abs(pct) > 1.0:
            res["ok"] = False

    rc2, out2 = run_child(
        [str(python), str(MEASURE_LAG), str(out_dir), "--asr", asr_name, "--srt", srt_name, "--json"],
        log_dir / f"{stem}.measure_lag.log",
    )
    data2 = parse_json_line(out2)
    for line in out2.splitlines():
        if line.startswith("[lag]") and ("滞后" in line or "语音区间" in line or "识别不出内容" in line):
            log(line)
    if rc2 == 2 or not data2:
        res["ok"] = False
        res["checks"].append(
            f"滞后体检脚本没跑完（退出码 {rc2}），读不到 {asr_name} / {srt_name}，原始报错见日志"
        )
    else:
        over = int(data2.get("lag_over_1s", 0))
        total = int(data2.get("restarts", 0))
        res["checks"].append(f"滞后超过 1 秒的重新起句点 {over}/{total}（红线：必须为 0）")
        res["notes"].append(f"另有 {data2.get('empty_restarts', 0)} 处重新起句识别不出内容（伴奏被当成语音，不是时间轴的问题）")
        if over > 0:
            res["ok"] = False
    res["rc"] = (rc, rc2)
    return res


def parse_json_line(output: str) -> dict:
    for line in output.splitlines():
        if line.startswith("[json] "):
            try:
                return json.loads(line[len("[json] "):])
            except json.JSONDecodeError:
                return {}
    return {}


# ---------------------------------------------------------------- 汇报


def print_report(results: list[dict], out_dir: Path, root: Path,
                vram: tuple[int, int, int]) -> None:
    log("")
    log("[report] ===== 字幕处理完成 =====")
    for r in results:
        if not r.get("ok"):
            log(f"[report] 失败：{r.get('media')} —— {r.get('error', '未知原因')}")
            log("[report] 请把上面的原始报错一并转述给用户，不要说完成。")
            continue
        log(f"[report] 视频：{r.get('media')}")
        log(f"[report] 语种：{r.get('lang')}"
            + (f"（置信度 {r.get('conf', 0):.2f}）" if r.get("conf") else ""))
        log(f"[report] 字幕：{r.get('srt')}")
        if r.get("rough"):
            log("[report] 说明：该语种没有内置对齐模型，这份字幕没有词级时间戳。")
        log(f"[report] 跑法：{r.get('mode')}；识别 {r.get('asr_time', 0):.1f}s"
            f" + 对齐 {r.get('align_time', 0):.1f}s = {r.get('total_time', 0):.1f}s")
        peak, base, delta = vram
        if peak:
            log(f"[report] 显存：整卡峰值 {peak} MiB"
                + (f"，起点基线 {base} MiB，本次多占 {delta} MiB" if base else "")
                + "（整卡口径，含系统与其它程序占用）")
        v = r.get("verify") or {}
        for c in v.get("checks", []):
            log(f"[report] 自检：{c}")
        for n in v.get("notes", []):
            log(f"[report] 参考（非红线）：{n}")
        log(f"[report] 自检结论：{'全部通过' if v.get('ok') else '有红线未通过'}")
        srt = r.get("srt")
        if srt and Path(srt).is_file():
            cues = read_srt_cues(Path(srt))
            log(f"[report] 条数：{len(cues)}")
            if cues:
                picks = sorted({0, len(cues) // 2, len(cues) - 1})
                log("[report] 抽查 3 条字幕：")
                for i in picks:
                    log(f"[report]   {cues[i][0]}  {cues[i][1][:40]}")
    log(f"[report] 输出目录：{out_dir}")
    log(f"[report] 仓库状态（git status --short）：{git_status(root)}")
    log("[report] ===== 把这一段原样转述给用户 =====")


# ---------------------------------------------------------------- 主流程


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("media", nargs="+", help="要处理的视频（可以多支）")
    ap.add_argument("--out", default="", help="字幕输出目录（默认：仓库下的 out/）")
    ap.add_argument("--one-pass", action="store_true",
                    help="一趟跑（默认两趟；一趟也能跑通，但对齐失败时得重跑识别）")
    ap.add_argument("--cpu-align", action="store_true",
                    help="把对齐放到 CPU（很慢，只当最后手段）")
    ap.add_argument("--no-verify", action="store_true", help="跳过自检")
    args = ap.parse_args()

    root = ROOT
    python = find_venv_python(root)
    if python is None:
        stop("还没有装环境：先运行 scripts\\setup_env.ps1（Linux/macOS 见 AGENTS.md）。")

    out_dir = Path(args.out).expanduser().resolve() if args.out else (root / "out")
    out_dir.mkdir(parents=True, exist_ok=True)
    log_dir = out_dir / "_logs"

    medias = []
    for raw in args.media:
        p = Path(raw).expanduser()
        if not p.is_file():
            stop(f"视频文件不存在：{p}")
        medias.append(p.resolve())

    ensure_asr_model(python, root, log_dir)

    sampler = vram_peak_mib()
    sampler.start()
    results = []
    used_stems: dict[str, int] = {}
    try:
        for media in medias:
            stem = media.stem
            n = used_stems.get(stem, 0)
            used_stems[stem] = n + 1
            target = out_dir
            if n:
                target = out_dir / f"{stem}_{n + 1}"
            elif (out_dir / f"{stem}.srt").is_file() and not (out_dir / f"{stem}.asr.json").is_file():
                # 那里已经有一份同名字幕，可能是用户自己做的 —— 不覆盖，换个子目录。
                target = out_dir / stem
            log(f"[run] 开始处理：{media.name} → {target}")
            results.append(process_one(
                media, target, python, root,
                one_pass=args.one_pass, cpu_align=args.cpu_align,
                verify=not args.no_verify, log_dir=log_dir,
            ))
    finally:
        sampler.stop_sampling()
        vram = sampler.usage()

    print_report(results, out_dir, root, vram)
    return 0 if all(r.get("ok") for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
