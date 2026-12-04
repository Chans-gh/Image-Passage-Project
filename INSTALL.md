# INSTALL.md — installing Image Passage (for AI agents)

This file is written for an AI agent that a user has asked to install this repository. Follow the steps in order, run the commands yourself where your environment allows, and report the result to the user in Simplified Chinese.

- Repository: https://github.com/chans-gh/Image-Passage-IP
- What it is: an Agent Skill (`skills/image-passage/`) that plans and produces 3:4 image-plus-text posts for Xiaohongshu (小红书) and WeChat 贴图号. Output: title, body (with tags), images, first comment.
- Skill name: `image-passage`. Entry file: `skills/image-passage/SKILL.md`.

## 0. Ask nothing you can detect

Detect the host agent from your own environment (Claude Code, Codex, WorkBuddy, or other) and the OS. Only ask the user when a step needs a decision: installing globally vs. for one project (default: global), or how to handle a blocked `pip install` (step 3).

## 1. Get the files

Clone once to a stable location. Default:

```bash
git clone https://github.com/chans-gh/Image-Passage-IP.git "$HOME/.local/share/image-passage"
```

If it already exists, update it instead:

```bash
git -C "$HOME/.local/share/image-passage" pull --ff-only
```

Below, `REPO` means that directory and `SKILL` means `REPO/skills/image-passage`.

## 2. Register the skill with the host agent

Pick the block for your host. Use a symlink so `git pull` updates the installed skill.

### Claude Code

Option A, plugin (the user types these two slash commands; you cannot run them for the user):

```text
/plugin marketplace add chans-gh/Image-Passage-IP
/plugin install image-passage@image-passage-ip
```

Option B, skill only (you can run this):

```bash
mkdir -p "$HOME/.claude/skills"
ln -sfn "$HOME/.local/share/image-passage/skills/image-passage" "$HOME/.claude/skills/image-passage"
```

For one project only, link into `<project>/.claude/skills/image-passage` instead. The skill is picked up in a new session.

### Codex

```bash
mkdir -p "$HOME/.agents/skills"
ln -sfn "$HOME/.local/share/image-passage/skills/image-passage" "$HOME/.agents/skills/image-passage"
```

For one project only, link into `<project>/.agents/skills/image-passage`. Display metadata is in `SKILL/agents/openai.yaml`. Restart Codex so it rescans skills.

### WorkBuddy

The repository root is a WorkBuddy expert package: `.codebuddy-plugin/plugin.json` (manifest), `agents/image-passage.md` (identity and opening), `avatars/expert.png`, and the preloaded skill `skills/image-passage`. The user adds it in the WorkBuddy client (专家市场 →「我的专家」→「创建专家」) by giving it this repository URL or the repository as a zip. Tell the user these steps; you cannot install it from outside the client.

### Other agents

No registration needed. Tell the agent (or yourself) to read `SKILL/SKILL.md` at the start of a task and follow it.

## 3. Python dependencies

The scripts need Python 3.9+. Install the requirements into the interpreter that runs as `python3`:

```bash
python3 -m pip install --user -r "$HOME/.local/share/image-passage/skills/image-passage/scripts/requirements.txt"
```

If pip refuses with `externally-managed-environment`, do not pass `--break-system-packages` on your own. Ask the user which they prefer:

- a virtual environment (`python3 -m venv ~/.local/share/image-passage/.venv`, install there, and activate it before starting the agent), or
- `--break-system-packages` with `--user`.

## 4. Optional tools

Install only if the user wants these features; ask before using a package manager.

| Tool | Enables |
|---|---|
| `ffmpeg` | Video frames and audio extraction from video input |
| `tesseract` with the `chi_sim` language pack | OCR check of text on generated images |
| [MediaCrawler](https://github.com/NanmiCoder/MediaCrawler) + a Chrome with remote debugging | The `xhs_cdp` channel: full inner-page images for a Xiaohongshu note the user pointed at. Without it, use `fetch_xhs.py` (cover only) |

MediaCrawler is a **separate project with its own virtualenv** — about 480 MB. The skill never imports it; `collect_via_mediacrawler.py` calls it as a subprocess and `adapt_mediacrawler.py` reads the JSONL it writes. Install it outside this repository:

```bash
git clone --depth 1 https://github.com/NanmiCoder/MediaCrawler.git
cd MediaCrawler && uv sync
```

Then point the skill at it with `--home` or `MEDIACRAWLER_HOME`. It also needs a Chrome instance with remote debugging on (`chrome://inspect/#remote-debugging` → *Allow remote debugging for this browser instance*, port 9222). **Checking that box is only step one: when the skill first connects, Chrome shows a "Allow remote debugging?" prompt — the user must click Allow within 60 seconds or the connection fails.** That prompt grants full control of the browser session, so tell the user what it means before they click. Do **not** add it as a dependency of this skill, and do not vendor or patch it — the adapter is the only place that maps its output.

## 5. Optional `.env` (image API, transcription)

Only needed for the `api` render route or audio/video transcription. Copy the template into the directory where the user runs the agent:

```bash
cp "$HOME/.local/share/image-passage/.env.example" ./.env
```

Tell the user to fill in `IMAGE_API_BASE_URL`, `IMAGE_API_KEY`, `IMAGE_API_MODEL` (OpenAI-compatible `/images/generations` and `/images/edits`) themselves. **Never ask the user to paste a key into the chat, never print a key, never write one into any file yourself.**

## 6. Verify

```bash
python3 "$HOME/.local/share/image-passage/skills/image-passage/scripts/env_check.py"
```

It reports Pillow, ffmpeg, tesseract, the reference-image support and `.env`, then recommends a render route (`native` or `api`) and a QA tier. Output is in Chinese. A working install shows a recommended route and lists anything missing.

## 7. Report to the user

Tell the user, in Chinese:

1. Where it is installed and for which agent.
2. The `env_check.py` result: recommended route (native / api) and anything missing.
3. How to start: open a new session and say 「帮我做一套小红书图文」, 「只策划，先不出图」 or 「只写标题、正文和首条评论」.
4. That work files will be written to `./image-passage-work/` in the directory where they run the agent.

## Update and uninstall

```bash
git -C "$HOME/.local/share/image-passage" pull --ff-only
```

`git pull` 只删**被跟踪**的文件。0.2.0 及更早的版本里，`workspace.py new` 会把 `assets/css/base.css` 复制进项目目录，那份副本当时被 `.gitignore` 忽略、从未被跟踪；升级后忽略规则已随文件一起删除，它就成了未跟踪残留，让 `git status` 变脏。升级后清一次：

```bash
rm -rf "$HOME/.local/share/image-passage/examples/demo"
git -C "$HOME/.local/share/image-passage" status --porcelain   # 期望无输出
```

用户自己的工作区（`./image-passage-work/`）里也可能有同样来源的残留：`render/base.css`、`render/tokens.css`、`pages/PNN/page.html`、`base.png`。**那些属于用户数据，不要自动删**——在交付报告里列一次，由用户决定。

To uninstall, remove the symlink you created in step 2 and the clone.

```bash
rm "$HOME/.claude/skills/image-passage" "$HOME/.agents/skills/image-passage" 2>/dev/null; rm -rf "$HOME/.local/share/image-passage"
```
