"""三方圆桌：按 任务板.md 自动调度 Claude / Codex / Gemini 干活、互审、反驳、汇总。

用法（在 <协作文件夹> 里）：
    py -3.12 圆桌\\roundtable.py            # 读 任务板.md 开始
    py -3.12 圆桌\\roundtable.py --检查     # 只检查三家能不能用，不干活
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import datetime as dt
import glob
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent          # <协作文件夹>
OUT = ROOT / "产出"
LOG_DIR = OUT / "讨论记录"
CALL_TIMEOUT = 30 * 60                                  # 单次调用最长 30 分钟

ALIASES = {
    "claude": "claude", "克劳德": "claude",
    "codex": "codex",
    "gemini": "gemini", "antigravity": "gemini", "反重力": "gemini", "谷歌": "gemini",
}
DISPLAY = {"claude": "Claude", "codex": "Codex", "gemini": "Gemini（反重力）"}

STRENGTHS = {
    "claude": "开放思路、出点子、拆解问题、推理和审稿、中文写作",
    "codex": "严密逻辑、写代码、数据处理、画图表、复算和校对",
    "gemini": "用 Google 搜资料、找数据和出处、写长文章",
}

CULTURE = """协作守则（必须遵守）：
- 允许并鼓励反驳。觉得别人（包括用户的分工设想）有错、有漏洞、有更好的做法，就直说，并给出证据或推理。
- 不要为了礼貌而同意，也不要为了显得有主见而反对。只就会改变结论的问题提意见。
- 任何一方提出意见后，其他人可以补充、附议或反对；被提意见的一方有理就改，自己有理就坚持并说明依据。
- 分歧在三人内部解决：以证据为准，证据不够时少数服从多数，不要把分歧推给用户。用户只要最终成果。
- 数据要有出处，计算要可复核；不确定的地方明确写「不确定」。
- 全程用中文。"""


# ---------------------------------------------------------------- 调用三家

def _newest(pattern: str) -> str | None:
    hits = glob.glob(pattern, recursive=True)
    return max(hits, key=os.path.getmtime) if hits else None


def find_exe(who: str) -> str | None:
    if who == "claude":
        return shutil.which("claude") or _newest(
            os.path.expandvars(r"%APPDATA%\Claude\claude-code\**\claude.exe"))
    if who == "codex":
        return shutil.which("codex") or _newest(
            os.path.expandvars(r"%LOCALAPPDATA%\OpenAI\Codex\bin\**\codex.exe"))
    if who == "gemini":
        return "反重力桌面版" if relay_alive() else None
    return None


# ---- 反重力：通过「接线员」把任务推进反重力桌面版的对话 ----
RELAY_BOX = Path(__file__).resolve().parent / "信箱"


def relay_alive() -> bool:
    import json
    st = RELAY_BOX / "接线员状态.json"
    if not st.exists():
        return False
    try:
        pid = json.loads(st.read_text(encoding="utf-8"))["pid"]
    except Exception:  # noqa: BLE001
        return False
    out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True)
    return str(pid) in out.stdout


def call_antigravity(prompt: str) -> str:
    import time
    import uuid
    mid = dt.datetime.now().strftime("%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
    inbox, replies = RELAY_BOX / "给反重力", RELAY_BOX / "回信"
    inbox.mkdir(parents=True, exist_ok=True); replies.mkdir(parents=True, exist_ok=True)
    reply = replies / f"{mid}.md"
    letter = (f"[来自三方协作，任务编号 {mid}]\n\n{prompt}\n\n"
              f"---\n完成后，把你的**完整回答**写入文件 {reply}（Markdown），"
              "文件最后一行单独写「【完】」。写好文件就算交差，不需要在这里重复全文，回复一句「已交」即可。")
    (inbox / f"{mid}.md").write_text(letter, encoding="utf-8")
    deadline = time.time() + CALL_TIMEOUT
    while time.time() < deadline:
        if reply.exists():
            text = reply.read_text(encoding="utf-8", errors="replace").rstrip()
            if text.endswith("【完】"):
                return text[: -len("【完】")].rstrip()
        if not relay_alive() and (inbox / f"{mid}.md").exists():
            raise RuntimeError("反重力的接线员下班了：请在反重力的对话里说「启动接线员」")
        time.sleep(3)
    raise RuntimeError("反重力超时没交（30 分钟）")


def call_agent(who: str, prompt: str) -> str:
    if who == "gemini":
        if not relay_alive():
            raise RuntimeError("反重力的接线员没在岗：请在反重力协作文件夹项目的对话里说「启动接线员」")
        return call_antigravity(prompt)
    exe = find_exe(who)
    if not exe:
        raise RuntimeError(f"找不到 {DISPLAY[who]} 的命令行程序")
    out_file = None
    if who == "claude":
        cmd = [exe, "-p", "--output-format", "text", "--permission-mode", "acceptEdits",
               "--allowedTools", "Read,Write,Edit,Glob,Grep,WebSearch,WebFetch"]
    elif who == "codex":
        fd, out_file = tempfile.mkstemp(suffix=".txt"); os.close(fd)
        cmd = [exe, "exec", "--skip-git-repo-check", "--sandbox", "workspace-write",
               "-C", str(ROOT), "-o", out_file, "-"]
    proc = subprocess.run(cmd, input=prompt.encode("utf-8"), cwd=ROOT,
                          capture_output=True, timeout=CALL_TIMEOUT)
    text = proc.stdout.decode("utf-8", "replace")
    if out_file:
        text = Path(out_file).read_text(encoding="utf-8", errors="replace")
        os.unlink(out_file)
    text = text.strip()
    if proc.returncode != 0 or not text:
        err = proc.stderr.decode("utf-8", "replace").strip()[-800:]
        raise RuntimeError(f"{DISPLAY[who]} 运行失败（退出码 {proc.returncode}）：{err or text[-800:]}")
    if "Not logged in" in text[:200]:
        raise RuntimeError("Claude 命令行还没登录：在终端运行一次 claude，然后输入 /login")
    return text


# ---------------------------------------------------------------- 任务板

@dataclass
class Stage:
    name: str
    jobs: list[tuple[str, str]] = field(default_factory=list)   # (谁, 做什么)


@dataclass
class Board:
    project: str = "未命名项目"
    goal: str = ""
    summarizer: str = "claude"
    rounds: int = 3
    reviewers: list[str] = field(default_factory=list)
    stages: list[Stage] = field(default_factory=list)


def norm(name: str) -> str | None:
    return ALIASES.get(name.strip().lower())


def parse_board(path: Path) -> Board:
    b = Board()
    stage = None
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith(">") or line.startswith("<!--"):
            continue
        m = re.match(r"^#\s*项目\s*[:：]\s*(.+)", line)
        if m: b.project = m.group(1).strip(); continue
        m = re.match(r"^目标\s*[:：]\s*(.+)", line)
        if m: b.goal = m.group(1).strip(); continue
        m = re.match(r"^汇总人?\s*[:：]\s*(\S+)", line)
        if m: b.summarizer = norm(m.group(1)) or "claude"; continue
        m = re.match(r"^(最多)?讨论轮数\s*[:：]\s*(\d+)", line)
        if m: b.rounds = max(0, int(m.group(2))); continue
        m = re.match(r"^审查人?\s*[:：]\s*(.+)", line)
        if m:
            b.reviewers = [n for n in (norm(x) for x in re.split(r"[,，、\s]+", m.group(1))) if n]
            continue
        m = re.match(r"^##\s*(.+)", line)
        if m:
            stage = Stage(re.sub(r"^阶段\s*\d+\s*[:：]\s*", "", m.group(1).strip()) or m.group(1).strip())
            b.stages.append(stage); continue
        m = re.match(r"^[-*]\s*([^:：]+)[:：]\s*(.+)", line)
        if m and stage is not None:
            who = norm(m.group(1))
            if who: stage.jobs.append((who, m.group(2).strip()))
    b.stages = [s for s in b.stages if s.jobs]
    return b


# ---------------------------------------------------------------- 记录

class Log:
    def __init__(self, project: str):
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        stamp = dt.datetime.now().strftime("%Y%m%d-%H%M")
        safe = re.sub(r'[\\/:*?"<>|]', "_", project)[:40]
        self.path = LOG_DIR / f"{stamp}-{safe}.md"
        self.path.write_text(f"# 讨论记录：{project}\n\n", encoding="utf-8")

    def say(self, msg: str):
        t = dt.datetime.now().strftime("%H:%M:%S")
        print(f"[{t}] {msg}", flush=True)

    def add(self, title: str, body: str):
        with self.path.open("a", encoding="utf-8") as f:
            f.write(f"\n## {title}\n\n{body}\n")


# ---------------------------------------------------------------- 流程

def header(b: Board, who: str) -> str:
    team = "\n".join(f"- {DISPLAY[k]}：{v}" for k, v in STRENGTHS.items())
    return (f"你是 {DISPLAY[who]}，正在和另外两个 AI 组成三方圆桌，一起完成用户的项目。\n"
            f"工作文件夹是 {ROOT}（规则见 AGENTS.md）。\n\n"
            f"项目：{b.project}\n目标：{b.goal or '（见任务）'}\n\n"
            f"三方各自的强项：\n{team}\n\n{CULTURE}\n")


def context_of(done: dict[str, str]) -> str:
    if not done:
        return "（这是第一个阶段，还没有前面的成果。）"
    return "\n\n".join(f"### {k}\n{v}" for k, v in done.items())


def verdict(text: str) -> bool:
    tail = text.strip().splitlines()[-3:]
    joined = " ".join(tail)
    if re.search(r"结论\s*[:：]\s*反对", joined):
        return False
    return bool(re.search(r"结论\s*[:：]\s*同意", joined))


def ping(who: str) -> tuple[str, str | None]:
    if who == "gemini":   # 不打扰反重力，只看接线员在不在岗
        return who, None if relay_alive() else "接线员没在岗（在反重力协作文件夹项目的对话里说「启动接线员」）"
    if not find_exe(who):
        return who, "没装命令行程序"
    try:
        call_agent(who, "只回复两个字：在的")
        return who, None
    except Exception as e:  # noqa: BLE001
        return who, str(e)


def available(names, log=None) -> list[str]:
    with cf.ThreadPoolExecutor(max_workers=3) as pool:
        res = list(pool.map(ping, names))
    for who, err in res:
        if err and log:
            log.say(f"✗ {DISPLAY[who]} 暂时不能用：{err[:200]}")
    return [w for w, err in res if not err]


def run(board: Board, log: Log) -> Path:
    OUT.mkdir(exist_ok=True)
    log.say("检查三家是否在线……")
    everyone = available(["claude", "codex", "gemini"], log)
    if not everyone:
        raise SystemExit("三家都找不到，无法开始。")
    log.say(f"可用成员：{'、'.join(DISPLAY[w] for w in everyone)}")

    def stand_in(who: str) -> str:
        if who in everyone:
            return who
        sub = "claude" if "claude" in everyone else everyone[0]
        log.say(f"⚠ {DISPLAY[who]} 不可用，由 {DISPLAY[sub]} 代做它的任务")
        return sub

    done: dict[str, str] = {}          # 标题 -> 最终版内容
    disputes: list[str] = []

    for si, stage in enumerate(board.stages, 1):
        log.say(f"== 阶段 {si}：{stage.name} ==")
        jobs = [(stand_in(w), task, w) for w, task in stage.jobs]

        def work(item):
            who, task, planned = item
            p = (header(board, who) + f"\n## 前面阶段已经定稿的成果\n{context_of(done)}\n\n"
                 f"## 你这次的任务（阶段「{stage.name}」）\n{task}\n\n"
                 "直接给出完整成果（Markdown）。如果你认为这个任务本身的设定有问题，可以先指出并说明你的调整。")
            log.say(f"{DISPLAY[who]} 开始：{task}")
            return who, task, call_agent(who, p)

        with cf.ThreadPoolExecutor(max_workers=len(jobs)) as pool:
            results = list(pool.map(work, jobs))

        for who, task, draft in results:
            title = f"阶段{si}「{stage.name}」- {DISPLAY[who]}：{task}"
            log.add(f"{title}（初稿）", draft)
            final = debate(board, log, who, task, draft, everyone, disputes, title)
            done[title] = final
            fname = OUT / f"阶段{si}-{who}.md"
            fname.write_text(f"# {title}\n\n{final}\n", encoding="utf-8")
            log.say(f"{DISPLAY[who]} 定稿 → 产出\\{fname.name}")

    # 汇总
    summ = stand_in(board.summarizer)
    log.say(f"== 汇总：{DISPLAY[summ]} ==")
    p = (header(board, summ) + f"\n## 所有阶段的定稿成果\n{context_of(done)}\n\n"
         f"## 仍有分歧、需要用户拍板的地方\n" + ("\n".join(disputes) or "（无）") +
         "\n\n## 你的任务\n把以上成果整合成交付给用户的最终结果（Markdown），"
         "开头先写结论，然后是主要内容；末尾单列「仍有分歧，请你拍板」一节（没有就写无），"
         "并写清每一方的立场和理由。")
    final = call_agent(summ, p)
    out = OUT / "最终结果.md"
    out.write_text(final + "\n", encoding="utf-8")
    log.add("最终结果", final)
    return out


def debate(board, log, author, task, draft, everyone, disputes, title) -> str:
    reviewers = [r for r in (board.reviewers or everyone) if r in everyone and r != author]
    if board.rounds == 0 or not reviewers:
        return draft
    current = draft
    for rnd in range(1, board.rounds + 1):
        def review(r):
            p = (header(board, r) + f"\n## 待审查成果（作者：{DISPLAY[author]}，任务：{task}）\n{current}\n\n"
                 "## 你的任务\n认真审查。能核对的就核对（查出处、复算、跑代码）。"
                 "列出会改变结论的问题，每条写：问题、依据、建议怎么改。没有实质问题就直说。\n"
                 "最后一行必须单独写「结论：同意」或「结论：反对」。")
            return r, call_agent(r, p)
        log.say(f"第 {rnd} 轮审查 {DISPLAY[author]} 的成果：{'、'.join(DISPLAY[r] for r in reviewers)}")
        with cf.ThreadPoolExecutor(max_workers=len(reviewers)) as pool:
            reviews = list(pool.map(review, reviewers))
        objections = []
        for r, text in reviews:
            ok = verdict(text)
            log.add(f"{title} · 第{rnd}轮 · {DISPLAY[r]} 审查（{'同意' if ok else '反对'}）", text)
            if not ok:
                objections.append(f"### {DISPLAY[r]} 的意见\n{text}")
        if not objections:
            log.say(f"全部同意 ✓")
            return current
        log.say(f"有 {len(objections)} 方反对，{DISPLAY[author]} 回应并修改")
        p = (header(board, author) + f"\n## 你的成果（任务：{task}）\n{current}\n\n"
             f"## 审查意见\n" + "\n\n".join(objections) +
             "\n\n## 你的任务\n逐条回应：接受的就改，不接受的就反驳并给出依据。"
             "先写「回应」一节（逐条），再写「修改后的完整成果」一节，给出完整新版本。")
        reply = call_agent(author, p)
        log.add(f"{title} · 第{rnd}轮 · {DISPLAY[author]} 回应", reply)
        m = re.split(r"#+\s*修改后的完整成果\s*\n", reply, maxsplit=1)
        current = m[1].strip() if len(m) == 2 else reply
    disputes.append(f"- {title}：讨论 {board.rounds} 轮后仍有反对意见，详见讨论记录。")
    log.say("达到讨论轮数上限，保留分歧交给用户")
    return current


# ---------------------------------------------------------------- 入口

def check():
    with cf.ThreadPoolExecutor(max_workers=3) as pool:
        for who, err in pool.map(ping, ["claude", "codex", "gemini"]):
            print(f"{'✗' if err else '✓'} {DISPLAY[who]}：{err or '可以用'}")


def main():
    ap = argparse.ArgumentParser(description="三方圆桌")
    ap.add_argument("--检查", dest="check", action="store_true", help="只检查三家能否调用")
    ap.add_argument("--任务板", dest="board", default=str(ROOT / "任务板.md"))
    a = ap.parse_args()
    if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
        sys.stdout.reconfigure(encoding="utf-8")
    if a.check:
        check(); return
    board = parse_board(Path(a.board))
    if not board.stages:
        raise SystemExit("任务板里没有找到任务。格式见 使用说明.md。")
    log = Log(board.project)
    log.say(f"项目：{board.project}；{len(board.stages)} 个阶段；最多讨论 {board.rounds} 轮；汇总人 {DISPLAY[board.summarizer]}")
    out = run(board, log)
    log.say(f"完成！最终结果：{out}")
    log.say(f"完整讨论记录：{log.path}")


if __name__ == "__main__":
    main()
