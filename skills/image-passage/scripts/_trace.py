#!/usr/bin/env python3
"""开发期追踪：把输入、解析中间态、检查结果与最终产出落盘。

**默认关闭。** 满足任一条件才生效：

  - 环境变量 ``IMAGE_PASSAGE_DEBUG=1``（也认 ``true`` / ``yes`` / ``on``）
  - 命令行加 ``--trace``

关闭时返回 :class:`NullTrace`：不建目录、不写文件、不动 stdout/stderr，
对业务逻辑零影响。

开启时写入 ``<cwd>/_trace/<时间>-<阶段>-<pid>/``：

    inputs/     输入文件的原始副本 + _meta.json（路径、字节数、sha256）
    steps/      按序号排列的中间态 JSON：每一步解析了什么、判了什么
    report.json 最终报告
    log.txt     带相对时间的行日志
    manifest.json  本次追踪的索引

追踪提示一律走 **stderr**，不污染 ``--json`` 的 stdout。

本模块**只用于开发**。``scripts/strip_debug.py`` 生成的发布版不含本文件，
也不含任何调用点。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path

# 任何看起来像密钥的**字段名**都不入盘
_SECRET_KEY = re.compile(r"(api[_-]?key|secret|token|passwd|password|pass_ticket|^key$)", re.I)
# 只按已知密钥形态匹配，不误伤 sha256 / md5 这类纯十六进制摘要
_SECRET_VAL = re.compile(
    r"\b(sk-[A-Za-z0-9_\-]{8,}|AKIA[0-9A-Z]{12,}|ghp_[A-Za-z0-9]{20,}|xox[bap]-[A-Za-z0-9\-]{10,})\b"
)
# 这些字段名即使是长十六进制也不是密钥（校验和与计数）
_SAFE_KEY = re.compile(r"^(sha256|sha1|md5|hash|digest|bytes|lines|seq|count)$", re.I)


def enabled_by_env() -> bool:
    """只看环境变量。命令行开关由各脚本自己读，再与这里取或。"""
    v = os.environ.get("IMAGE_PASSAGE_DEBUG", "").strip().lower()
    return v in ("1", "true", "yes", "on")


def _redact(obj):
    """递归抹掉疑似密钥，避免调试产出把凭据带出去。

    sha256 / md5 这类校验和长得很像密钥，但它们是完整性校验的依据，必须原样保留。
    """
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if _SAFE_KEY.match(str(k)):
                out[k] = v
            elif _SECRET_KEY.search(str(k)):
                out[k] = "***redacted***"
            else:
                out[k] = _redact(v)
        return out
    if isinstance(obj, list):
        return [_redact(x) for x in obj]
    if isinstance(obj, str):
        return _SECRET_VAL.sub("***redacted***", obj)
    return obj


class NullTrace:
    """关闭态。所有方法都是空操作，属性固定为假值。"""

    enabled = False
    dir = None

    def __init__(self, *args, **kwargs) -> None:
        pass

    def snapshot(self, *args, **kwargs) -> dict:
        return {}

    def step(self, *args, **kwargs) -> None:
        pass

    def log(self, *args, **kwargs) -> None:
        pass

    def finish(self, *args, **kwargs) -> None:
        pass

    def say(self, *args, **kwargs) -> None:
        pass


class Trace:
    """开启态。写文件；提示写 stderr。"""

    enabled = True

    def __init__(self, stage: str, title: str = "", root: Path | None = None) -> None:
        base = root or Path(os.environ.get("IMAGE_PASSAGE_TRACE_DIR") or (Path.cwd() / "_trace"))
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        self.stage = stage
        self.title = title
        self.dir = base / f"{stamp}-{stage}-{os.getpid()}"
        (self.dir / "inputs").mkdir(parents=True, exist_ok=True)
        (self.dir / "steps").mkdir(parents=True, exist_ok=True)
        self._t0 = time.time()
        self._n = 0
        self._steps: list[dict] = []
        self._inputs: list[dict] = []
        self._log_path = self.dir / "log.txt"
        self.log(f"追踪开始 stage={stage} title={title}")
        self.say(f"追踪已开启：{self.dir}")

    # ── 对外 ──

    def say(self, msg: str) -> None:
        """给终端看的提示，走 stderr。"""
        print(f"[trace] {msg}", file=sys.stderr)

    def log(self, msg: str, **kv) -> None:
        rel = time.time() - self._t0
        extra = ""
        if kv:
            extra = " " + json.dumps(_redact(kv), ensure_ascii=False)
        line = f"+{rel:7.3f}s  {msg}{extra}"
        with self._log_path.open("a", encoding="utf-8") as f:
            f.write(line + "\n")

    def snapshot(self, path: Path, label: str) -> dict:
        """存一份输入原件，返回元信息。文件不存在时也记录，不抛异常。"""
        meta = {"label": label, "path": str(path), "exists": path.exists()}
        if path.exists() and path.is_file():
            data = path.read_bytes()
            meta.update({
                "bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
                "lines": data.count(b"\n") + 1,
            })
            dest = self.dir / "inputs" / f"{label}{path.suffix or '.txt'}"
            dest.write_bytes(data)
            meta["copy"] = str(dest.relative_to(self.dir))
        self._inputs.append(meta)
        self.log("snapshot", label=label, **{k: meta.get(k) for k in ("bytes", "sha256") if meta.get(k)})
        return meta

    def step(self, name: str, payload) -> None:
        """记一条中间态。序号自增，保证顺序可读。"""
        self._n += 1
        item = {
            "seq": self._n,
            "name": name,
            "at": round(time.time() - self._t0, 3),
            "payload": _redact(payload),
        }
        self._steps.append({"seq": self._n, "name": name})
        f = self.dir / "steps" / f"{self._n:02d}-{name}.json"
        f.write_text(json.dumps(item, ensure_ascii=False, indent=2), encoding="utf-8")
        self.log(f"step {self._n:02d} {name}")

    def finish(self, report) -> None:
        """写最终报告与索引。"""
        (self.dir / "report.json").write_text(
            json.dumps(_redact(report), ensure_ascii=False, indent=2), encoding="utf-8")
        manifest = {
            "stage": self.stage,
            "title": self.title,
            "elapsed_sec": round(time.time() - self._t0, 3),
            "inputs": self._inputs,
            "steps": self._steps,
            "files": sorted(
                str(p.relative_to(self.dir)).replace("\\", "/")
                for p in self.dir.rglob("*") if p.is_file()
            ),
        }
        (self.dir / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        self.log("追踪结束")
        self.say(f"追踪产物 {len(manifest['files'])} 个文件")


def make_trace(stage: str, title: str = "", cli_flag: bool = False):
    """开关解析：环境变量与命令行取或。关闭时给 NullTrace。"""
    if cli_flag or enabled_by_env():
        return Trace(stage, title)
    return NullTrace()
