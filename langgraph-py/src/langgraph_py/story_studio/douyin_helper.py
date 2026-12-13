"""`story_studio.douyin_helper` — 抖音 4 件套发布包管理与本机 Chrome CDP 半自动草稿填表助手（A4）。

安全与防风控设计原则：
1. **双模式并存**：
   - 模式 1（最稳）：整理标准化 4 件套目录 `publish/<story_id>_<aspect>/`（`video.mp4`、`cover.jpg`、
     `douyin_post.txt`、`subtitles.srt`、`qa_report.json`），一键在 Finder 打开拖进抖音/剪映；
   - 模式 2（省 95% 体力）：通过本机 Chrome CDP（`9222`）打开抖音创作者中心上传页，自动上传视频、
     填入标题/简介/话题标签、尝试勾选「内容由 AI 生成」声明，**严格停在发布按钮前（绝不自动点发布）**，
     由你人工预览封面、可选叠加背景音乐后手动点击发布或定时发布，兼顾效率与账号合规安全。
"""

from __future__ import annotations

import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from typing import Any

from pydantic import BaseModel, Field

from .pipeline import DEFAULT_PUBLISH_ROOT_DIR
from .video_providers import DEFAULT_CHROME_CDP_URL, check_chrome_cdp_ready, get_shared_chrome_session

DOUYIN_CREATOR_UPLOAD_URL = "https://creator.douyin.com/creator-micro/content/upload"


class DouyinDraftPayload(BaseModel):
    """从 `douyin_post.txt` 与发布目录解析出的结构化抖音草稿信息。"""

    bundle_dir: str
    video_mp4: str
    cover_jpg: str = ""
    subtitles_srt: str = ""
    title: str = ""
    description: str = ""
    hashtags: list[str] = Field(default_factory=list)
    cover_headline: str = ""
    cover_subheadline: str = ""
    ai_disclosure: str = ""
    qa_passed: bool = True


class DouyinPrefillResult(BaseModel):
    """抖音创作者后台半自动填表执行结果（始终停在发布前，不自动点发布）。"""

    ok: bool = True
    status: str = Field(description="dry_run | prefilled_waiting_human_publish | error")
    stopped_before_publish: bool = True
    creator_url: str = DOUYIN_CREATOR_UPLOAD_URL
    video_uploaded: bool = False
    title_filled: bool = False
    ai_disclosure_checked: bool = False
    payload: DouyinDraftPayload | None = None
    message: str = ""
    error: str = ""


def parse_douyin_post_txt(txt_path: str | Path) -> dict[str, Any]:
    """解析 `format_douyin_post_text()` 生成的标准发布文案文本。"""
    p = Path(txt_path)
    if not p.exists():
        return {}
    raw = p.read_text(encoding="utf-8")
    sections: dict[str, str] = {}
    current_key = ""
    buf: list[str] = []

    for line in raw.splitlines():
        m = re.match(r"^【(.+?)】\s*$", line.strip())
        if m:
            if current_key:
                sections[current_key] = "\n".join(buf).strip()
            current_key = m.group(1).strip()
            buf = []
        else:
            buf.append(line)
    if current_key:
        sections[current_key] = "\n".join(buf).strip()

    tags_raw = sections.get("话题标签", "")
    hashtags = [t if t.startswith("#") else f"#{t}" for t in re.findall(r"#?[^\s#]+", tags_raw) if t.strip()]

    cover_raw = sections.get("封面主副标题", "")
    cov_h, cov_sub = "", ""
    for ln in cover_raw.splitlines():
        if ln.startswith("主标题："):
            cov_h = ln.split("：", 1)[1].strip()
        elif ln.startswith("副标题："):
            cov_sub = ln.split("：", 1)[1].strip()

    return {
        "title": sections.get("视频标题", "").strip(),
        "description": sections.get("正文简介", "").strip(),
        "hashtags": hashtags,
        "cover_headline": cov_h,
        "cover_subheadline": cov_sub,
        "ai_disclosure": sections.get("合规提醒", "").strip(),
    }


def load_douyin_draft_payload(bundle_dir: str | Path) -> DouyinDraftPayload:
    """读取指定 4 件套发布目录并组装 `DouyinDraftPayload`。"""
    bdir = Path(bundle_dir)
    if not bdir.exists() or not bdir.is_dir():
        raise FileNotFoundError(f"发布包目录不存在：{bdir}")

    mp4 = bdir / "video.mp4"
    if not mp4.exists():
        raise FileNotFoundError(f"发布包缺少 video.mp4：{mp4}")

    cover = bdir / "cover.jpg"
    srt = bdir / "subtitles.srt"
    txt = bdir / "douyin_post.txt"
    qa_json = bdir / "qa_report.json"

    parsed = parse_douyin_post_txt(txt)
    qa_passed = True
    if qa_json.exists():
        try:
            qa_data = json.loads(qa_json.read_text(encoding="utf-8"))
            qa_passed = bool(qa_data.get("passed", True))
        except Exception:
            pass

    return DouyinDraftPayload(
        bundle_dir=str(bdir),
        video_mp4=str(mp4),
        cover_jpg=str(cover) if cover.exists() else "",
        subtitles_srt=str(srt) if srt.exists() else "",
        title=parsed.get("title") or bdir.name,
        description=parsed.get("description") or "",
        hashtags=list(parsed.get("hashtags") or []),
        cover_headline=parsed.get("cover_headline") or "",
        cover_subheadline=parsed.get("cover_subheadline") or "",
        ai_disclosure=parsed.get("ai_disclosure") or "",
        qa_passed=qa_passed,
    )


def list_publish_bundles(publish_root: str | Path = DEFAULT_PUBLISH_ROOT_DIR) -> list[dict[str, Any]]:
    """列出本地已产出的全部 4 件套发布包（按最新修改时间倒序）。"""
    root = Path(publish_root)
    if not root.exists():
        return []

    rows: list[tuple[float, dict[str, Any]]] = []
    for child in root.iterdir():
        if not child.is_dir():
            continue
        mp4 = child / "video.mp4"
        if not mp4.exists():
            continue
        try:
            payload = load_douyin_draft_payload(child)
            mtime = mp4.stat().st_mtime
            aspect = "9:16" if child.name.endswith("_9x16") else ("16:9" if child.name.endswith("_16x9") else "")
            rows.append(
                (
                    mtime,
                    {
                        "bundle_id": child.name,
                        "bundle_dir": str(child),
                        "title": payload.title,
                        "aspect_ratio": aspect,
                        "size_mb": round(mp4.stat().st_size / 1024 / 1024, 2),
                        "has_cover": bool(payload.cover_jpg),
                        "has_srt": bool(payload.subtitles_srt),
                        "qa_passed": payload.qa_passed,
                        "hashtags": payload.hashtags,
                        "updated_at": datetime.fromtimestamp(mtime).strftime("%Y-%m-%d %H:%M:%S"),
                    },
                )
            )
        except Exception:
            continue

    rows.sort(key=lambda item: item[0], reverse=True)
    return [r for _, r in rows]


def open_bundle_in_finder(bundle_dir: str | Path) -> bool:
    """在 macOS Finder 中打开发布包目录（方便直接拖入抖音创作者后台或剪映）。"""
    p = Path(bundle_dir)
    if not p.exists():
        return False
    try:
        if sys.platform == "darwin":
            subprocess.Popen(["open", str(p)])
            return True
    except Exception:
        return False
    return False


def prefill_douyin_creator_draft(
    bundle_dir: str | Path,
    *,
    cdp_url: str | None = None,
    creator_url: str = DOUYIN_CREATOR_UPLOAD_URL,
    dry_run: bool = False,
) -> DouyinPrefillResult:
    """通过本机 Chrome CDP 半自动填充抖音创作者中心草稿，并严格停在发布按钮前由人工确认。"""
    payload = load_douyin_draft_payload(bundle_dir)
    if dry_run:
        return DouyinPrefillResult(
            ok=True,
            status="dry_run",
            stopped_before_publish=True,
            creator_url=creator_url,
            payload=payload,
            message=(
                f"演练就绪：将上传 {Path(payload.video_mp4).name}，"
                f"标题「{payload.title[:30]}」，标签 {' '.join(payload.hashtags[:5])}，并严格停在发布前等待人工确认。"
            ),
        )

    active_cdp = (cdp_url or os.getenv("FLOW_CHROME_CDP_URL") or DEFAULT_CHROME_CDP_URL).strip()
    cdp_info = check_chrome_cdp_ready(active_cdp, probe_tabs=False)
    if not cdp_info.get("ready"):
        return DouyinPrefillResult(
            ok=False,
            status="error",
            stopped_before_publish=True,
            creator_url=creator_url,
            payload=payload,
            error=(
                f"未检测到本机 Chrome 远程调试连接（{active_cdp}）：{cdp_info.get('error', '')}"
                + (f" {cdp_info.get('launch_hint', '')}" if cdp_info.get("launch_hint") else "")
            ),
        )

    full_caption = "\n".join(
        part
        for part in (
            payload.description.strip(),
            " ".join(payload.hashtags[:8]).strip(),
        )
        if part
    )

    def _prefill_on_browser(browser: Any) -> dict[str, Any]:
        v_up = False
        t_fill = False
        a_chk = False
        notes: list[str] = []
        context = browser.contexts[0] if browser.contexts else browser.new_context()
        page = None
        for pg in context.pages:
            if "creator.douyin.com" in (pg.url or ""):
                page = pg
                break
        if page is None:
            page = context.new_page()

        cur_url = page.url or ""
        if "/creator-micro/content/upload" not in cur_url:
            page.goto(creator_url, wait_until="domcontentloaded", timeout=30000)
        page.bring_to_front()

        # 等待抖音 React SPA 渲染出文件上传框（最多 15 秒）
        file_sel = 'input[type="file"][accept*="video"], input[type="file"]'
        try:
            page.locator(file_sel).first.wait_for(state="attached", timeout=15000)
        except Exception as exc:
            body_txt = ""
            try:
                body_txt = str(page.evaluate("() => (document.body ? document.body.innerText : '').slice(0, 500)") or "")
            except Exception:
                pass
            if any(k in body_txt for k in ("扫码登录", "验证码登录", "立即登录", "请先登录")):
                return {
                    "v_up": False,
                    "t_fill": False,
                    "a_chk": False,
                    "error": "抖音创作者中心尚未登录，请先在刚打开的 Chrome 抖音标签页扫码登录，然后再点一次「📱 填好抖音草稿」。",
                }
            notes.append(f"未等到上传框({exc})")

        # 1) 自动上传成品 video.mp4（优先走原生 CDP DOM.setFileInputFiles，彻底突破 Playwright CDP 50MB 文件体积限制！）
        abs_video = str(Path(payload.video_mp4).resolve())
        cdp_err = ""
        try:
            cdp = page.context.new_cdp_session(page)
            try:
                doc = cdp.send("DOM.getDocument", {"depth": -1})
                root_id = (doc.get("root") or {}).get("nodeId")
                node_id = 0
                if root_id:
                    for sel in ('input[type="file"][accept*="video"]', 'input[type="file"]'):
                        q = cdp.send("DOM.querySelector", {"nodeId": root_id, "selector": sel})
                        nid = int(q.get("nodeId") or 0)
                        if nid > 0:
                            node_id = nid
                            break
                if node_id > 0:
                    cdp.send("DOM.setFileInputFiles", {"files": [abs_video], "nodeId": node_id})
                    v_up = True
                else:
                    cdp_err = "DOM 未找到 file input"
            finally:
                try:
                    cdp.detach()
                except Exception:
                    pass
        except Exception as exc_cdp:
            cdp_err = str(exc_cdp)

        if not v_up:
            try:
                file_in = page.locator(file_sel).first
                file_in.set_input_files(abs_video, timeout=15000)
                v_up = True
            except Exception as exc1:
                notes.append(f"上传失败（CDP: {cdp_err} / Playwright: {exc1}）")

        if v_up:
            # 上传 20~100MB 视频后，抖音会在 3~15 秒内切换到发布编辑页（标题框与简介框出现）
            editor_ready = False
            deadline = time.monotonic() + 25.0
            while time.monotonic() < deadline:
                try:
                    t_loc = page.locator(
                        'input[placeholder*="标题"]:visible, input[placeholder*="作品标题"]:visible, input[maxlength="30"]:visible'
                    ).first
                    d_loc = page.locator(
                        '[contenteditable="true"]:visible, .zone-container[contenteditable="true"]:visible, textarea:visible'
                    ).first
                    if t_loc.is_visible(timeout=400) or d_loc.is_visible(timeout=400):
                        editor_ready = True
                        break
                except Exception:
                    pass
                page.wait_for_timeout(800)
            if not editor_ready:
                notes.append("视频已开始上传，但发布编辑页仍在加载，请切到 Chrome 抖音标签页查看并粘贴文案。")

        # 2) 自动填写标题与简介/话题标签（使用 insert_text 兼容抖音 Slate/Draft.js 富文本编辑器）
        try:
            title_box = page.locator(
                'input[placeholder*="标题"]:visible, input[placeholder*="作品标题"]:visible, input[maxlength="30"]:visible'
            ).first
            if title_box.is_visible(timeout=3000):
                title_box.click()
                title_box.fill(payload.title[:30])
                t_fill = True
        except Exception as exc:
            notes.append(f"标题填写跳过({exc})")

        try:
            desc_box = page.locator(
                '[contenteditable="true"]:visible, .zone-container[contenteditable="true"]:visible, textarea:visible'
            ).first
            if desc_box.is_visible(timeout=3000) and full_caption:
                desc_box.click()
                page.wait_for_timeout(150)
                page.keyboard.press("Meta+A")
                page.keyboard.press("Backspace")
                try:
                    page.keyboard.insert_text(full_caption[:800])
                except Exception:
                    desc_box.fill(full_caption[:800])
                t_fill = True
        except Exception as exc:
            notes.append(f"简介填写跳过({exc})")

        # 3) 尽力自动勾选「AI 生成声明」（不同版本页面文案略有差异）
        for label_pat in (r"内容由\s*AI\s*生成", r"AI\s*生成", r"自主声明"):
            try:
                loc = page.get_by_text(re.compile(label_pat, re.IGNORECASE)).first
                if loc.is_visible(timeout=1200):
                    loc.click()
                    a_chk = True
                    break
            except Exception:
                continue

        # 严格禁止点击最终「发布」按钮！停在这里交由人工审核封面/BGM/定时发布。
        return {
            "v_up": v_up,
            "t_fill": t_fill,
            "a_chk": a_chk,
            "error": "" if (v_up or t_fill) else ("；".join(notes) or "未能自动触发上传，请检查 Chrome 抖音标签页是否已登录。"),
            "notes": notes,
        }

    try:
        res_map = get_shared_chrome_session().run(
            active_cdp, _prefill_on_browser, timeout_sec=30.0
        )
    except Exception as exc:
        return DouyinPrefillResult(
            ok=False,
            status="error",
            stopped_before_publish=True,
            creator_url=creator_url,
            payload=payload,
            error=f"连接 Chrome 执行抖音填表失败：{exc}（若 Chrome 顶部弹出「允许远程调试」，请点一下「允许」后重试）",
        )

    video_uploaded = bool(res_map.get("v_up"))
    title_filled = bool(res_map.get("t_fill"))
    ai_checked = bool(res_map.get("a_chk"))
    err_msg = str(res_map.get("error") or "")
    ok_flag = video_uploaded or title_filled

    summary_parts = []
    if video_uploaded:
        summary_parts.append(f"视频 {Path(payload.video_mp4).name} 已自动上传")
    if title_filled:
        summary_parts.append("标题与话题已自动填入")
    if ai_checked:
        summary_parts.append("已尝试勾选 AI 声明")

    return DouyinPrefillResult(
        ok=ok_flag,
        status="prefilled_waiting_human_publish" if ok_flag else "error",
        stopped_before_publish=True,
        creator_url=creator_url,
        video_uploaded=video_uploaded,
        title_filled=title_filled,
        ai_disclosure_checked=ai_checked,
        payload=payload,
        error=err_msg,
        message=(
            f"✅ {'，'.join(summary_parts)}！已严格停在发布按钮前，请切到 Chrome 抖音标签页核对封面与 AI 声明后手动点发布。"
            if ok_flag
            else f"⚠️ {err_msg}"
        ),
    )


def _cli() -> None:
    parser = argparse.ArgumentParser(description="Story Studio A4：抖音 4 件套发布包管理与半自动草稿填表助手")
    parser.add_argument("--list", action="store_true", help="列出全部已生成的 4 件套发布包")
    parser.add_argument("--bundle", default="", help="指定发布包目录路径")
    parser.add_argument("--dry-run", action="store_true", help="仅解析演练，不操作浏览器")
    parser.add_argument("--open-finder", action="store_true", help="在 macOS Finder 中打开发布包目录")
    args = parser.parse_args()

    if args.list:
        print(json.dumps(list_publish_bundles(), ensure_ascii=False, indent=2))
        return
    if not args.bundle:
        bundles = list_publish_bundles()
        if not bundles:
            raise SystemExit("暂无已生成的发布包，请先运行 pipeline 导出至少一部故事。")
        args.bundle = bundles[0]["bundle_dir"]
    if args.open_finder:
        ok = open_bundle_in_finder(args.bundle)
        print(json.dumps({"opened": ok, "bundle_dir": args.bundle}, ensure_ascii=False))
        return

    res = prefill_douyin_creator_draft(args.bundle, dry_run=args.dry_run)
    print(json.dumps(res.model_dump(mode="json"), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    _cli()
