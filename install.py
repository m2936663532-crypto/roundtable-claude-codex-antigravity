"""安装三方圆桌到一个协作文件夹（Windows）。

用法：
    py -3.12 install.py D:\\我的协作文件夹
    py -3.12 install.py D:\\我的协作文件夹 --不装钩子     # 不改反重力的钩子配置

会做三件事：
1. 把 template\\ 里的文件复制到协作文件夹，并把其中的 {{PROJECT}} 换成这个文件夹的路径；
2. 在反重力的 ~/.gemini/config/hooks.json 里加一组名为 "roundtable" 的钩子（先备份原文件），
   用来记住你在这个文件夹里最近用的反重力对话；
3. 打印接下来需要你亲手做的几步。
"""
import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
TEMPLATE = HERE / "template"


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not args:
        raise SystemExit(__doc__)
    project = Path(args[0]).expanduser().resolve()
    project.mkdir(parents=True, exist_ok=True)
    subs = {"{{PROJECT}}": str(project), "{{PROJECT_SLASH}}": project.as_posix(), "{{NAME}}": project.name}

    for src in TEMPLATE.rglob("*"):
        if src.is_dir():
            continue
        dst = project / src.relative_to(TEMPLATE)
        if dst.exists():
            print(f"跳过（已存在）：{dst}")
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        text = src.read_text(encoding="utf-8")
        if src.suffix != ".py":          # Python 文件自己计算路径，不做替换
            for k, v in subs.items():
                text = text.replace(k, v)
        dst.write_text(text, encoding="utf-8")
        print(f"已写入：{dst}")
    for d in ("产出/过程", "圆桌/信箱"):
        (project / d).mkdir(parents=True, exist_ok=True)

    if "--不装钩子" not in sys.argv:
        hooks = Path.home() / ".gemini" / "config" / "hooks.json"
        hooks.parent.mkdir(parents=True, exist_ok=True)
        data = {}
        if hooks.exists() and hooks.read_text(encoding="utf-8").strip():
            shutil.copy(hooks, hooks.with_suffix(".json.bak-roundtable"))
            data = json.loads(hooks.read_text(encoding="utf-8"))
        cmd = f"py -3.12 {(project / '圆桌' / 'agy_relay.py').as_posix()} --hook "
        data["roundtable"] = {ev: [{"type": "command", "command": cmd + ev, "timeout": 15}]
                              for ev in ("SessionStart", "PreInvocation")}
        hooks.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"已在 {hooks} 加入钩子 roundtable（原文件已备份）")

    print(f"""
安装完成。接下来请你亲手做（详见 README）：
  1. 在 Claude Code 里装好桥接插件 claude-codex-bridge（Claude → Codex 桌面版送信用）。
  2. 用 Claude、Codex、反重力分别把 {project} 加为项目。
  3. 用记事本打开 {project / 'AGENTS.md'}，在开头按 README「第 4 步」写上你本人的授权说明。
  4. 每次打开反重力后，在这个项目的任意对话里说一句「启动接线员」。
  5. 在 Claude 里用这个文件夹新开对话，说任务和分工。
""")


if __name__ == "__main__":
    main()
