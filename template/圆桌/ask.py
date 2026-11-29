"""让 Claude 在对话里叫队友干活。

反重力（桌面版，经接线员）：
    py -3.12 圆桌\\ask.py gemini 提示.md [输出.md]        # 发出并等回信，打印回答

Codex 桌面版（Claude 用桥接工具 send_to_codex 发信）：
    py -3.12 圆桌\\ask.py 写信 codex 提示.md               # 打印「信的全文」和回信文件路径
    （Claude 用 send_to_codex 把信的全文发进 Codex 桌面版对话）
    py -3.12 圆桌\\ask.py 等回信 回信文件路径 [输出.md]    # 等 Codex 写好回信，打印回答

Codex 后台版（不进桌面，备用）：
    py -3.12 圆桌\\ask.py codex 提示.md [输出.md]

检查：
    py -3.12 圆桌\\ask.py 检查
"""
import sys
import time
import uuid
import datetime as dt
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import roundtable as rt  # noqa: E402

REPLIES = rt.RELAY_BOX / "回信"
CODEX_THREAD = rt.RELAY_BOX / "codex对话.txt"


def team_prefix(who: str) -> str:
    return (f"你是 {rt.DISPLAY[who]}，正在和 Claude、另一位 AI 组成三人小组完成用户的项目。"
            f"工作文件夹是 {rt.ROOT}，规则见 AGENTS.md。\n\n{rt.CULTURE}\n\n")


def make_letter(who: str, prompt: str) -> tuple[str, Path]:
    mid = dt.datetime.now().strftime("%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
    REPLIES.mkdir(parents=True, exist_ok=True)
    reply = REPLIES / f"{mid}.md"
    letter = (f"[来自三方协作，任务编号 {mid}]\n\n{team_prefix(who)}{prompt}\n\n"
              f"---\n完成后，把你的**完整回答**写入文件 {reply}（Markdown），"
              "文件最后一行单独写「【完】」。写好文件就算交差，在对话里回一句「已交」即可。")
    return letter, reply


def wait_reply(reply: Path, timeout: int = rt.CALL_TIMEOUT) -> str:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if reply.exists():
            text = reply.read_text(encoding="utf-8", errors="replace").rstrip()
            if text.endswith("【完】"):
                return text[: -len("【完】")].rstrip()
        time.sleep(3)
    raise SystemExit(f"等了 {timeout // 60} 分钟还没收到回信：{reply}")


def save(answer: str, out: str | None):
    if out:
        p = Path(out); p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(answer + "\n", encoding="utf-8")
    print(answer)


def main():
    if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
        sys.stdout.reconfigure(encoding="utf-8")
    a = sys.argv[1:]
    if not a:
        raise SystemExit(__doc__)
    if a[0] in ("检查", "check"):
        _, err = rt.ping("gemini")
        print(f"{'✗' if err else '✓'} 反重力（桌面版）：{err or '接线员在岗'}")
        tid = CODEX_THREAD.read_text(encoding="utf-8").strip() if CODEX_THREAD.exists() else ""
        hint = f"由 Claude 用 list_codex_threads 自动选 {rt.ROOT} 里最近用的对话"
        print(f"✓ Codex（桌面版）：{('固定用对话 ' + tid) if tid else hint}")
        return
    if a[0] == "登记" and len(a) >= 2:
        CODEX_THREAD.parent.mkdir(parents=True, exist_ok=True)
        CODEX_THREAD.write_text(a[1].strip(), encoding="utf-8")
        print(f"已登记 Codex 桌面版对话：{a[1]}")
        return
    if a[0] == "写信" and len(a) >= 3:
        who = rt.norm(a[1]) or a[1]
        letter, reply = make_letter(who, Path(a[2]).read_text(encoding="utf-8"))
        letter_file = reply.with_suffix(".信.md")
        letter_file.write_text(letter, encoding="utf-8")
        print(f"回信文件：{reply}\n信的全文已存到：{letter_file}\n===== 信的全文 =====\n{letter}")
        return
    if a[0] == "等回信" and len(a) >= 2:
        save(wait_reply(Path(a[1])), a[2] if len(a) >= 3 else None)
        return
    who = rt.norm(a[0])
    if who not in ("codex", "gemini") or len(a) < 2:
        raise SystemExit(__doc__)
    prompt = Path(a[1]).read_text(encoding="utf-8")
    try:
        answer = rt.call_agent(who, team_prefix(who) + prompt)
    except Exception as e:  # noqa: BLE001
        raise SystemExit(f"{rt.DISPLAY[who]} 调用失败：{e}")
    save(answer, a[2] if len(a) >= 3 else None)


if __name__ == "__main__":
    main()
