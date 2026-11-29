"""反重力「接线员」：在反重力桌面版的对话里启动，把信箱里的信推进这个对话。

只能由反重力自己在它的命令窗口里启动（钥匙只在那里）：
    py -3.12 <协作文件夹>\\圆桌\\agy_relay.py --后台

- 钥匙（ANTIGRAVITY_CSRF_TOKEN 等）只留在本进程的环境变量里，不写进任何文件。
- 信箱：<协作文件夹>\\圆桌\\信箱\\给反重力\\*.md，送达后移到 信箱\\已送达\\。
- 状态：<协作文件夹>\\圆桌\\信箱\\接线员状态.json（只有进程号和对话号，没有钥匙）。
"""
from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
import sys
import time
from pathlib import Path

BOX = Path(__file__).resolve().parent / "信箱"
INBOX = BOX / "给反重力"
DONE = BOX / "已送达"
STATE = BOX / "接线员状态.json"
LATEST = BOX / "最新对话.json"      # 钩子写：协作文件夹里最近用的反重力对话
SEEN = BOX / "钩子见过.json"        # 每个对话最后一条用户消息的指纹（只存指纹，不存内容）


def target_conversation(own: str) -> str:
    try:
        return json.loads(LATEST.read_text(encoding="utf-8"))["conversation_id"] or own
    except Exception:  # noqa: BLE001
        return own
LOG = BOX / "接线员日志.txt"
DEFAULT_LS = Path(os.path.expandvars(r"%LOCALAPPDATA%\Programs\Antigravity\resources\bin\language_server.exe"))
MAX_ARG = 6000   # 太长的信改成「请读文件」，避免命令行超长


def log(msg: str):
    BOX.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(f"[{dt.datetime.now():%m-%d %H:%M:%S}] {msg}\n")


def pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True)
    return str(pid) in out.stdout


def agentapi_exe() -> str:
    return os.environ.get("ANTIGRAVITY_AGENTAPI_EXE") or str(DEFAULT_LS)


def send(conv: str, content: str) -> tuple[bool, str]:
    p = subprocess.run([agentapi_exe(), "agentapi", "send-message", conv, content],
                       capture_output=True, timeout=120)
    out = (p.stdout + p.stderr).decode("utf-8", "replace").strip()
    return p.returncode == 0, out[-500:]


def serve():
    need = ["ANTIGRAVITY_LS_ADDRESS", "ANTIGRAVITY_CSRF_TOKEN", "ANTIGRAVITY_CONVERSATION_ID"]
    missing = [k for k in need if not os.environ.get(k)]
    if missing:
        log(f"启动失败：缺少 {missing}（必须在反重力自己的命令窗口里启动）")
        raise SystemExit(f"缺少 {missing}：请在反重力桌面版的对话里运行我。")
    conv = os.environ["ANTIGRAVITY_CONVERSATION_ID"]
    INBOX.mkdir(parents=True, exist_ok=True); DONE.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps({"pid": os.getpid(), "conversation_id": conv,
                                 "started": dt.datetime.now().isoformat(timespec="seconds")},
                                ensure_ascii=False), encoding="utf-8")
    log(f"接线员上岗：进程 {os.getpid()}，对话 {conv}")
    fails = 0
    while True:
        try:
            state = json.loads(STATE.read_text(encoding="utf-8"))
            if state.get("pid") != os.getpid():
                log("有新的接线员接班，本进程退出"); return
        except Exception:  # noqa: BLE001
            pass
        for f in sorted(INBOX.glob("*.md"), key=lambda p: p.stat().st_mtime):
            body = f.read_text(encoding="utf-8")
            content = body if len(body) <= MAX_ARG else (
                f"[来自三方协作] 有一封较长的信，请先完整阅读文件 {DONE / f.name}，然后按信里的要求去做。")
            target = target_conversation(conv)
            ok, out = send(target, content)
            if not ok and target != conv:
                log(f"送往最新对话 {target} 失败（{out}），改送接线员自己的对话")
                target = conv
                ok, out = send(conv, content)
            if ok:
                f.replace(DONE / f.name); fails = 0
                log(f"已送达：{f.name} → 对话 {target}")
            else:
                fails += 1
                log(f"送达失败（第 {fails} 次）：{f.name}：{out}")
                if fails >= 30:
                    log("连续失败太多次，接线员下班（可能反重力已关闭）"); return
                break
        time.sleep(2)


def spawn_detached():
    base = 0x00000008 | 0x00000200          # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    args = [sys.executable, str(Path(__file__).resolve())]
    kw = dict(close_fds=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        subprocess.Popen(args, creationflags=base | 0x01000000, **kw)   # 再加 BREAKAWAY_FROM_JOB
        return "脱离作业"
    except OSError as e:
        subprocess.Popen(args, creationflags=base, **kw)
        return f"普通后台（无法脱离作业：{e}）"


def hook():
    """反重力钩子：在协作文件夹里的对话开始/发消息时自动让接线员上岗，并绑定到当前对话。"""
    try:
        raw = sys.stdin.read() if not sys.stdin.isatty() else ""
    except Exception:  # noqa: BLE001
        raw = ""
    event = sys.argv[sys.argv.index("--hook") + 1] if len(sys.argv) > sys.argv.index("--hook") + 1 else "?"
    names = sorted(k for k in os.environ if k.startswith(("ANTIGRAVITY_", "AGY_")))
    proj = Path(__file__).resolve().parent.parent          # 协作文件夹（本脚本在它的「圆桌」子文件夹里）
    marks = {proj.name, json.dumps(proj.name)[1:-1], json.dumps(proj.name, ensure_ascii=False)[1:-1]}
    in_project = str(proj).lower() in os.getcwd().lower() or any(m and m in raw for m in marks)
    conv = os.environ.get("ANTIGRAVITY_CONVERSATION_ID", "")
    have_key = all(os.environ.get(k) for k in ("ANTIGRAVITY_LS_ADDRESS", "ANTIGRAVITY_CSRF_TOKEN")) and conv
    # 诊断：只记变量名，不记任何值
    keys = []
    try:
        keys = sorted(json.loads(raw).keys()) if raw.strip().startswith("{") else []
    except Exception:  # noqa: BLE001
        pass
    if in_project and conv:
        # 记下协作文件夹里最新用的对话，接线员会把信送到这里。
        # 只有「新对话开始」或「用户亲手发了新消息」才算；接线员送来的信、后台任务唤醒都不算。
        try:
            payload = json.loads(raw) if raw.strip().startswith("{") else {}
        except Exception:  # noqa: BLE001
            payload = {}
        text = str(payload.get("lastUserInput") or "")
        import hashlib
        h = hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]
        try:
            seen = json.loads(SEEN.read_text(encoding="utf-8")) if SEEN.exists() else {}
        except Exception:  # noqa: BLE001
            seen = {}
        user_spoke = (event == "SessionStart" or (text and seen.get(conv) not in (None, h))
                      or (text and conv not in seen))
        if text.lstrip().startswith("[来自三方协作"):
            user_spoke = False
        seen[conv] = h
        SEEN.write_text(json.dumps(seen), encoding="utf-8")
        try:
            old = json.loads(LATEST.read_text(encoding="utf-8")).get("conversation_id") if LATEST.exists() else None
        except Exception:  # noqa: BLE001
            old = None
        if user_spoke and old != conv:
            LATEST.write_text(json.dumps({"conversation_id": conv,
                                          "time": dt.datetime.now().isoformat(timespec="seconds")}),
                              encoding="utf-8")
            log(f"钩子 {event}：协作文件夹里最新的对话换成了 {conv}")
    if not (in_project and have_key):
        return
    try:
        st = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
    except Exception:  # noqa: BLE001
        st = {}
    if st.get("conversation_id") == conv and pid_alive(int(st.get("pid", 0))):
        return
    how = spawn_detached()
    log(f"钩子让接线员上岗（绑定对话 {conv}，方式：{how}）")


def main():
    if "--hook" in sys.argv:
        try:
            hook()
        except Exception as e:  # noqa: BLE001
            log(f"钩子出错：{e}")
        return
    if "--状态" in sys.argv:
        if STATE.exists():
            s = json.loads(STATE.read_text(encoding="utf-8"))
            print(f"{'在岗' if pid_alive(s['pid']) else '已下班'}：{s}")
        else:
            print("还没有接线员上过岗")
        return
    if "--后台" in sys.argv:
        # 从反重力的命令窗口里脱离出来，命令结束后继续运行；环境变量（钥匙）原样继承
        # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP | CREATE_BREAKAWAY_FROM_JOB：
        # 反重力会在命令结束时关掉整组进程，所以要脱离它的「作业」才能留下来
        base = 0x00000008 | 0x00000200
        args = [sys.executable, str(Path(__file__).resolve())]
        how = "脱离作业"
        try:
            subprocess.Popen(args, creationflags=base | 0x01000000, close_fds=True,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as e:
            how = f"无法脱离作业（{e}），普通后台"
            subprocess.Popen(args, creationflags=base, close_fds=True,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        log(f"启动方式：{how}")
        time.sleep(3)
        print(LOG.read_text(encoding="utf-8").splitlines()[-1] if LOG.exists() else "已启动")
        return
    serve()


if __name__ == "__main__":
    main()
