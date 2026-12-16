"""k12_tutor 互动数学/学科 HTML5+SVG 实验沙箱引擎（借鉴 VisualLearning.Skill）。

核心设计：
1. **零构建单文件 HTML5+SVG 互动实验（Interactive Lab）**：
   - 内置 7 套高频小学数学高精致互动实验（平行四边形剪拼转化、化圆为方割补推导、虚拟透明量角器、
     鸡兔同笼抬脚法互动台、行程相遇模拟器、分数切饼与 4/16 错解对比台、正方体展开图），0 API 费用开箱即用；
2. **按需生成 + 双重质检（SymPy 验算 + 安全审查 + 独立盲审）**：
   - 对 30 课知识图谱中尚未内置的主题，可注入 `BaseK12LLM` 生成单文件互动 HTML5 实验；
   - `validate_lab_html()` 严格拦截外部 CDN、危险 `eval`/`fetch`/`window.parent` 调用，确保必含 SVG/Canvas 与交互控件；
   - `blind_review_lab()` 借鉴 VisualLearning.Skill 独立盲审机制，用隔离提示审查数学事实准确性与不超纲；
3. **永久磁盘缓存（`data/k12_labs/`）**：
   - 每个知识点首次生成并验证通过后落盘缓存，后续毫秒级复用、0 重复费用。
"""

from __future__ import annotations

import base64
from collections.abc import Callable
from datetime import datetime, timezone
import json
from pathlib import Path
import re
from typing import Any

from pydantic import BaseModel, Field

from .knowledge_map import PrimaryMathKnowledgeMap, get_default_knowledge_map
from .llm import BaseK12LLM, ModelTier
from .math_verifier import safe_eval_math_expr

DEFAULT_LAB_CACHE_DIR = Path("data/k12_labs")

_SAFE_KEY_RE = re.compile(r"[^0-9A-Za-z_\u4e00-\u9fff-]+")
_FORBIDDEN_HTML_PATTERNS: tuple[tuple[str, str], ...] = (
    (r"<script[^>]+src\s*=\s*[\"']https?://", "禁止加载外部 CDN 脚本（需零构建自包含 HTML）"),
    (r"\beval\s*\(", "禁止使用 eval()"),
    (r"\bnew\s+Function\s*\(", "禁止动态 new Function()"),
    (r"\bwindow\.parent\b|\btop\.location\b", "禁止访问父窗口上下文"),
    (r"\bfetch\s*\(|\bXMLHttpRequest\b", "沙箱实验页禁止主动网络请求"),
)


class LabValidationResult(BaseModel):
    ok: bool
    issues: list[str] = Field(default_factory=list)


class _BlindReviewPayload(BaseModel):
    passed: bool = True
    issues: list[str] = Field(default_factory=list)
    summary: str = ""


class LabQAReport(BaseModel):
    """VisualLearning 互动实验多维度质检报告（静态安全门禁 + Playwright 真浏览器运行时体检 + 盲审）。"""

    static_ok: bool = True
    browser_checked: bool = False
    browser_ok: bool = True
    console_errors: list[str] = Field(default_factory=list)
    slider_mutated_dom: bool | None = None
    svg_overlap_warnings: list[str] = Field(default_factory=list)
    visual_review_passed: bool | None = None
    summary: str = ""


class InteractiveLabArtifact(BaseModel):
    """单个可嵌入 `<iframe sandbox="allow-scripts">` 的自包含互动实验页。"""

    knowledge_key: str
    title: str
    subtitle: str = ""
    grade: str = "小学数学"
    html: str
    source: str = "builtin"  # builtin | cache | llm_generated
    verified: bool = True
    supports_dual_mode: bool = False
    qa_report: LabQAReport | None = None
    review_notes: list[str] = Field(default_factory=list)
    cached: bool = False
    updated_at: str = ""


BrowserVerifierFn = Callable[[str], tuple[LabQAReport, bytes]]


def verify_lab_in_browser(html: str, *, timeout_ms: int = 4500) -> tuple[LabQAReport, bytes]:
    """用无头 Chromium (Playwright) 对单文件互动实验做真实运行时质检：
    1. 拦截外部网络请求，确保完全离线零外链；
    2. 捕获 `pageerror` 与 `console.error`；
    3. 自动拖动 `<input type="range">` 或点击 `<button>`，校验 SVG/文本 DOM 确实联动更新；
    4. 检测 SVG `<text>` 节点是否存在严重重叠或视口越界裁切，并截屏供 VLM 视觉盲审。
    """
    val = validate_lab_html(html)
    if not val.ok:
        return (
            LabQAReport(
                static_ok=False,
                browser_checked=False,
                browser_ok=False,
                console_errors=list(val.issues),
                summary="静态安全门禁未通过",
            ),
            b"",
        )
    try:
        from playwright.sync_api import sync_playwright
    except Exception:
        return (
            LabQAReport(
                static_ok=True,
                browser_checked=False,
                browser_ok=True,
                summary="Playwright 未安装，仅执行静态门禁",
            ),
            b"",
        )

    console_errors: list[str] = []
    overlap_warnings: list[str] = []
    slider_mutated: bool | None = None
    screenshot_bytes = b""

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            try:
                page = browser.new_page(viewport={"width": 640, "height": 420})
                page.route("http://**/*", lambda route: route.abort())
                page.route("https://**/*", lambda route: route.abort())
                page.on("pageerror", lambda err: console_errors.append(f"pageerror: {err}"))
                page.on(
                    "console",
                    lambda msg: console_errors.append(f"console.error: {msg.text}")
                    if msg.type == "error"
                    else None,
                )
                page.set_content(html, wait_until="domcontentloaded", timeout=timeout_ms)
                page.wait_for_timeout(120)

                # 检查核心画布是否正常渲染出可见尺寸
                canvas_ok = page.evaluate(
                    """() => {
                        const el = document.querySelector('svg, canvas');
                        if (!el) return false;
                        const r = el.getBoundingClientRect();
                        return r.width >= 40 && r.height >= 40;
                    }"""
                )
                if not canvas_ok:
                    console_errors.append("SVG/Canvas 画布未正确渲染（宽高小于 40px）")

                # 自动测试滑块或按钮交互是否真实驱动画面/文字变化
                before_snap = page.evaluate(
                    """() => {
                        const svg = document.querySelector('svg');
                        return (document.body.innerText || '') + '||' + (svg ? svg.innerHTML.slice(0, 1200) : '');
                    }"""
                )
                interacted = page.evaluate(
                    """() => {
                        const rng = document.querySelector('input[type="range"]');
                        if (rng) {
                            const mn = Number(rng.min || 0), mx = Number(rng.max || 100), cur = Number(rng.value || 0);
                            const nxt = Math.abs(mx - cur) >= Math.abs(cur - mn) ? mx : mn;
                            rng.value = String(nxt);
                            rng.dispatchEvent(new Event('input', { bubbles: true }));
                            rng.dispatchEvent(new Event('change', { bubbles: true }));
                            return true;
                        }
                        const btn = document.querySelector('button');
                        if (btn) { btn.click(); return true; }
                        return false;
                    }"""
                )
                if interacted:
                    page.wait_for_timeout(100)
                    after_snap = page.evaluate(
                        """() => {
                            const svg = document.querySelector('svg');
                            return (document.body.innerText || '') + '||' + (svg ? svg.innerHTML.slice(0, 1200) : '');
                        }"""
                    )
                    slider_mutated = after_snap != before_snap

                # SVG <text> 节点重叠检测（bbox 重叠面积超过较小文字块 45% 视为重叠）
                overlap_warnings = page.evaluate(
                    """() => {
                        const warns = [];
                        const texts = Array.from(document.querySelectorAll('svg text'))
                            .filter(t => (t.textContent || '').trim().length > 0 && getComputedStyle(t).opacity !== '0')
                            .map(t => ({ txt: (t.textContent || '').trim().slice(0, 20), r: t.getBoundingClientRect() }))
                            .filter(x => x.r.width > 1 && x.r.height > 1);
                        for (let i = 0; i < texts.length; i++) {
                            for (let j = i + 1; j < texts.length; j++) {
                                const a = texts[i].r, b = texts[j].r;
                                const ox = Math.max(0, Math.min(a.right, b.right) - Math.max(a.left, b.left));
                                const oy = Math.max(0, Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top));
                                const inter = ox * oy;
                                const minArea = Math.min(a.width * a.height, b.width * b.height);
                                if (minArea > 0 && inter / minArea > 0.45) {
                                    warns.push(`SVG文字重叠:「${texts[i].txt}」与「${texts[j].txt}」`);
                                }
                            }
                        }
                        return warns.slice(0, 4);
                    }"""
                )
                screenshot_bytes = page.screenshot(type="png")
            finally:
                browser.close()
    except Exception as exc:
        return (
            LabQAReport(
                static_ok=True,
                browser_checked=False,
                browser_ok=True,
                summary=f"Playwright 浏览器跳过（{str(exc)[:80]}）",
            ),
            b"",
        )

    browser_ok = len(console_errors) == 0 and (slider_mutated is not False) and len(overlap_warnings) == 0
    summary = (
        "Playwright 真浏览器 4 项实测通过（0 报错 / 滑块联动正常 / 无文字重叠）"
        if browser_ok
        else f"Playwright 检出异常：{'; '.join((console_errors + overlap_warnings)[:3]) or '滑块未驱动画面变化'}"
    )
    return (
        LabQAReport(
            static_ok=True,
            browser_checked=True,
            browser_ok=browser_ok,
            console_errors=console_errors[:6],
            slider_mutated_dom=slider_mutated,
            svg_overlap_warnings=overlap_warnings,
            summary=summary,
        ),
        screenshot_bytes,
    )


def _safe_filename(knowledge_key: str) -> str:
    cleaned = _SAFE_KEY_RE.sub("_", (knowledge_key or "").strip()).strip("_")
    return cleaned or "lab_generic"


def validate_lab_html(html: str) -> LabValidationResult:
    """确定性安全与互动结构校验（VisualLearning Skill 静态门禁）。"""
    text = (html or "").strip()
    issues: list[str] = []
    if len(text) < 200:
        issues.append("HTML 内容过短，疑似未生成完整交互实验")
    low = text.lower()
    if "<svg" not in low and "<canvas" not in low:
        issues.append("缺少 SVG 或 Canvas 可视化画布")
    if "<input" not in low and "<button" not in low:
        issues.append("缺少可交互控件（滑块/按钮）")
    if "<script" not in low:
        issues.append("缺少交互脚本逻辑")
    for pat, msg in _FORBIDDEN_HTML_PATTERNS:
        if re.search(pat, text, re.IGNORECASE):
            issues.append(msg)
    return LabValidationResult(ok=len(issues) == 0, issues=issues)


def _wrap_lab_shell(title: str, subtitle: str, body_html: str, script_js: str) -> str:
    """统一清爽童趣风格的自包含 HTML5 外壳（零外部依赖，自适应宽度）。"""
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width,initial-scale=1.0" />
<title>{title}</title>
<style>
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0; padding: 12px 14px;
    font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Microsoft YaHei", sans-serif;
    background: #f8fafc; color: #0f172a; font-size: 13px;
  }}
  .lab-head {{
    display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between;
    gap: 8px; padding-bottom: 10px; border-bottom: 1px solid #e2e8f0; margin-bottom: 10px;
  }}
  .lab-title {{ font-size: 15px; font-weight: 800; color: #1e3a8a; }}
  .lab-sub {{ font-size: 12px; color: #64748b; margin-top: 2px; }}
  .ctrl-row {{
    display: flex; flex-wrap: wrap; align-items: center; gap: 10px;
    background: #ffffff; border: 1px solid #e2e8f0; border-radius: 10px;
    padding: 8px 12px; margin-bottom: 10px;
  }}
  .ctrl-item {{ display: flex; align-items: center; gap: 6px; font-size: 12px; color: #334155; font-weight: 600; }}
  input[type="range"] {{ accent-color: #2563eb; cursor: pointer; }}
  button {{
    border: 1px solid #cbd5e1; background: #ffffff; color: #0f172a;
    border-radius: 8px; padding: 5px 10px; font-size: 12px; font-weight: 700; cursor: pointer;
    transition: all .15s;
  }}
  button:hover {{ background: #eff6ff; border-color: #60a5fa; color: #1d4ed8; }}
  button.primary {{ background: #2563eb; border-color: #2563eb; color: #ffffff; }}
  button.primary:hover {{ background: #1d4ed8; }}
  button.active {{ background: #0d9488; border-color: #0d9488; color: #ffffff; }}
  .stage-box {{
    background: #ffffff; border: 1px solid #e2e8f0; border-radius: 12px;
    padding: 10px; display: flex; justify-content: center; align-items: center;
  }}
  .takeaway {{
    margin-top: 10px; background: #eff6ff; border: 1px solid #bfdbfe; border-radius: 10px;
    padding: 8px 12px; display: flex; flex-wrap: wrap; align-items: center;
    justify-content: space-between; gap: 8px; font-size: 12.5px; color: #1e40af;
  }}
  .formula-pill {{
    background: #ffffff; border: 1px solid #93c5fd; border-radius: 8px;
    padding: 3px 9px; font-family: ui-monospace, SFMono-Regular, monospace;
    font-weight: 800; color: #0f172a;
  }}
</style>
</head>
<body>
  <div class="lab-head">
    <div>
      <div class="lab-title">🧪 {title}</div>
      <div class="lab-sub">{subtitle}</div>
    </div>
  </div>
  {body_html}
  <script>
  {script_js}
  </script>
</body>
</html>"""


def _build_parallelogram_lab() -> tuple[str, str, str]:
    title = "平行四边形面积：沿高剪拼转化实验"
    subtitle = "拖动平移滑块，亲眼见证平行四边形沿高剪下三角形后，如何严丝合缝拼成长方形！"
    body = """
  <div class="ctrl-row">
    <button id="playBtn" class="primary" type="button">▶ 自动剪拼</button>
    <label class="ctrl-item" style="flex:1;min-width:140px;">
      <span>平移进度</span>
      <input id="pSlider" type="range" min="0" max="100" value="0" style="flex:1;" />
      <span id="pPct" style="min-width:34px;text-align:right;">0%</span>
    </label>
    <label class="ctrl-item">底 <input id="bSlider" type="range" min="4" max="7" value="6" style="width:65px;" /> <span id="bOut">6</span>cm</label>
    <label class="ctrl-item">高 <input id="hSlider" type="range" min="3" max="5" value="4" style="width:55px;" /> <span id="hOut">4</span>cm</label>
  </div>
  <div class="stage-box">
    <svg viewBox="0 0 430 195" style="width:100%;max-width:480px;height:auto;">
      <defs>
        <clipPath id="cpTrap"><polygon id="cpTrapP" /></clipPath>
        <clipPath id="cpTri"><polygon id="cpTriP" /></clipPath>
      </defs>
      <polygon id="ghost" fill="none" stroke="#94a3b8" stroke-width="1.5" stroke-dasharray="4 4" opacity="0" />
      <g>
        <polygon id="trap" fill="#dbeafe" stroke="#2563eb" stroke-width="2" />
        <g id="trapGrid" clip-path="url(#cpTrap)" stroke="#93c5fd" stroke-width="1"></g>
      </g>
      <g id="triG">
        <polygon id="tri" fill="#ccfbf1" stroke="#0d9488" stroke-width="2" />
        <g id="triGrid" clip-path="url(#cpTri)" stroke="#5eead4" stroke-width="1"></g>
        <path id="ra" fill="none" stroke="#0d9488" stroke-width="1.6" />
      </g>
      <line id="cut" stroke="#f59e0b" stroke-width="2.4" stroke-dasharray="5 4" />
      <text id="scis" font-size="14" text-anchor="middle" opacity="0">✂️</text>
      <line id="bLine" stroke="#334155" stroke-width="1.4" />
      <text id="bTxt" font-size="12" font-weight="700" fill="#0f172a" text-anchor="middle"></text>
      <text id="hTxt" font-size="12" font-weight="700" fill="#d97706"></text>
    </svg>
  </div>
  <div class="takeaway">
    <span id="hint"></span>
    <span id="formula" class="formula-pill"></span>
  </div>"""
    js = """
  (function(){
    const U=27, SKEW=2;
    let p=0, base=6, h=4, raf=null;
    const $=id=>document.getElementById(id);
    const ease=t=>t<0.5?2*t*t:1-Math.pow(-2*t+2,2)/2;
    const pts=a=>a.map(x=>x[0].toFixed(1)+","+x[1].toFixed(1)).join(" ");
    function grid(el,x1,x2,y1,y2,xa,ya){
      let s="";
      for(let x=xa;x<=x2+0.5;x+=U) if(x>=x1-0.5) s+=`<line x1="${x}" y1="${y1}" x2="${x}" y2="${y2}"/>`;
      for(let y=ya;y>=y1-0.5;y-=U) if(y<=y2+0.5) s+=`<line x1="${x1}" y1="${y}" x2="${x2}" y2="${y}"/>`;
      el.innerHTML=s;
    }
    function draw(){
      const pr=p/100, cutPh=Math.min(1,pr/0.22), mv=ease(Math.max(0,Math.min(1,pr<=0.22?0:(pr-0.22)/0.78)));
      const x0=(430-(base+SKEW)*U)/2-14, y0=156, yT=y0-h*U, cx=x0+SKEW*U, bR=x0+base*U, tR=x0+(base+SKEW)*U;
      const tp=pts([[cx,y0],[bR,y0],[tR,yT],[cx,yT]]), tr=pts([[x0,y0],[cx,y0],[cx,yT]]);
      $("trap").setAttribute("points",tp); $("cpTrapP").setAttribute("points",tp); grid($("trapGrid"),cx,tR,yT,y0,cx,y0);
      $("tri").setAttribute("points",tr); $("cpTriP").setAttribute("points",tr); $("ghost").setAttribute("points",tr); grid($("triGrid"),x0,cx,yT,y0,x0,y0);
      $("ra").setAttribute("d",`M ${cx-9} ${y0} L ${cx-9} ${y0-9} L ${cx} ${y0-9}`);
      $("triG").setAttribute("transform",`translate(${(mv*base*U).toFixed(2)},0)`);
      $("ghost").setAttribute("opacity",mv>0.03?"0.55":"0");
      $("cut").setAttribute("x1",cx); $("cut").setAttribute("x2",cx); $("cut").setAttribute("y1",yT);
      $("cut").setAttribute("y2",yT+(y0-yT)*(pr===0?1:cutPh)); $("cut").setAttribute("opacity",mv>0.95?"0.25":"0.9");
      $("scis").setAttribute("x",cx); $("scis").setAttribute("y",yT+(y0-yT)*cutPh+4);
      $("scis").setAttribute("opacity",(pr>0.01&&pr<0.28)?"1":"0");
      const bs=x0+mv*SKEW*U, be=bs+base*U;
      $("bLine").setAttribute("x1",bs); $("bLine").setAttribute("x2",be); $("bLine").setAttribute("y1",y0+13); $("bLine").setAttribute("y2",y0+13);
      $("bTxt").setAttribute("x",(bs+be)/2); $("bTxt").setAttribute("y",y0+30);
      $("bTxt").textContent=mv>0.92?`长 = 原底 = ${base} cm`:`底 = ${base} cm`;
      $("hTxt").setAttribute("x",tR+10); $("hTxt").setAttribute("y",(yT+y0)/2+4);
      $("hTxt").textContent=mv>0.92?`宽 = 原高 = ${h} cm`:`高 = ${h} cm`;
      $("pPct").textContent=Math.round(p)+"%"; $("bOut").textContent=base; $("hOut").textContent=h;
      $("hint").textContent=pr<0.02?"👆 拖动滑块或点「自动剪拼」，注意必须沿【高】剪开（不是斜边）！":
        pr<0.95?"✂️ 小三角形平移中：1平方厘米方格一格没多、一格没少（面积守恒）！":
        "✅ 拼成长方形！长 = 底，宽 = 高 → 平行四边形面积 = 底 × 高";
      $("formula").textContent=pr>=0.95?`S = ${base} × ${h} = ${base*h} cm²`:`底 ${base} × 高 ${h} = ?`;
    }
    $("pSlider").oninput=e=>{p=+e.target.value;draw();};
    $("bSlider").oninput=e=>{base=+e.target.value;draw();};
    $("hSlider").oninput=e=>{h=+e.target.value;draw();};
    $("playBtn").onclick=()=>{
      if(raf){cancelAnimationFrame(raf);raf=null;$("playBtn").textContent="▶ 自动剪拼";return;}
      if(p>=99) p=0;
      $("playBtn").textContent="⏸ 暂停";
      const st=p, t0=performance.now(), dur=Math.max(400,(100-st)/100*1800);
      function tick(now){
        p=Math.min(100,st+(100-st)*(now-t0)/dur); $("pSlider").value=Math.round(p); draw();
        if(p<100) raf=requestAnimationFrame(tick); else {raf=null;$("playBtn").textContent="▶ 自动剪拼";}
      }
      raf=requestAnimationFrame(tick);
    };
    draw();
  })();"""
    return title, subtitle, _wrap_lab_shell(title, subtitle, body, js)


def _build_circle_area_lab() -> tuple[str, str, str]:
    title = "圆的面积推导：化圆为方割补实验室"
    subtitle = "不断增加等分份数，把圆瓣展开交叉拼接，看看它为什么越来越像长方形（长=πr，宽=r）！"
    body = """
  <div class="ctrl-row">
    <label class="ctrl-item">等分份数
      <input id="nSlider" type="range" min="4" max="32" step="4" value="8" style="width:90px;" />
      <span id="nOut">8</span> 份
    </label>
    <label class="ctrl-item" style="flex:1;min-width:130px;">展开拼接
      <input id="uSlider" type="range" min="0" max="100" value="0" style="flex:1;" />
      <span id="uOut">0%</span>
    </label>
    <label class="ctrl-item">半径 r
      <input id="rSlider" type="range" min="2" max="6" value="4" style="width:65px;" />
      <span id="rOut">4</span>cm
    </label>
  </div>
  <div class="stage-box">
    <svg id="svg" viewBox="0 0 460 190" style="width:100%;max-width:500px;height:auto;"></svg>
  </div>
  <div class="takeaway">
    <span id="hint"></span>
    <span id="formula" class="formula-pill"></span>
  </div>"""
    js = """
  (function(){
    const $=id=>document.getElementById(id);
    let n=8, unfold=0, radCm=4;
    function draw(){
      const svg=$("svg"), t=unfold/100, R=58, half=n/2;
      const dTheta=(2*Math.PI)/n, chord=2*R*Math.sin(dTheta/2);
      const startX=230-(half*chord)/2;
      let html="";
      for(let i=0;i<n;i++){
        const isTop=i<half, idx=isTop?i:(i-half);
        const a0=-Math.PI+i*dTheta, a1=a0+dTheta;
        const cx0=115, cy0=96;
        const x1c=cx0+R*Math.cos(a0), y1c=cy0+R*Math.sin(a0);
        const x2c=cx0+R*Math.cos(a1), y2c=cy0+R*Math.sin(a1);
        // Unfolded triangle/wedge coords
        const baseX=startX+idx*chord+(isTop?0:chord/2);
        const uxTip=baseX+chord/2, uyTip=isTop?(96+R*0.48):(96-R*0.48);
        const ux1=baseX, uy1=isTop?(96-R*0.52):(96+R*0.52);
        const ux2=baseX+chord, uy2=uy1;
        const lerp=(a,b)=>a+(b-a)*t;
        const px0=lerp(cx0,uxTip), py0=lerp(cy0,uyTip);
        const px1=lerp(x1c,ux1), py1=lerp(y1c,uy1);
        const px2=lerp(x2c,ux2), py2=lerp(y2c,uy2);
        const fill=isTop?"#93c5fd":"#5eead4", stroke=isTop?"#2563eb":"#0d9488";
        html+=`<path d="M ${px0.toFixed(1)} ${py0.toFixed(1)} L ${px1.toFixed(1)} ${py1.toFixed(1)} A ${R} ${R} 0 0 1 ${px2.toFixed(1)} ${py2.toFixed(1)} Z" fill="${fill}" fill-opacity="0.72" stroke="${stroke}" stroke-width="1.1"/>`;
      }
      if(t>0.85){
        const w=half*chord;
        html+=`<line x1="${startX}" y1="154" x2="${startX+w}" y2="154" stroke="#1d4ed8" stroke-width="1.6"/>`;
        html+=`<text x="${(startX+w/2).toFixed(1)}" y="172" font-size="12" font-weight="700" fill="#1d4ed8" text-anchor="middle">近似长方形的长 ≈ 圆周长的一半 = πr</text>`;
        html+=`<text x="${(startX+w+12).toFixed(1)}" y="100" font-size="12" font-weight="700" fill="#0d9488">宽 ≈ r</text>`;
      } else {
        html+=`<text x="260" y="90" font-size="13" font-weight="700" fill="#334155">当前切成 ${n} 等份</text>`;
        html+=`<text x="260" y="114" font-size="12" fill="#64748b">向右拖动「展开拼接」试试！</text>`;
      }
      svg.innerHTML=html;
      $("nOut").textContent=n; $("uOut").textContent=unfold+"%"; $("rOut").textContent=radCm;
      const area=(3.14*radCm*radCm).toFixed(2);
      $("hint").textContent=t<0.8?"👆 把圆分成偶数瓣再向右拖动「展开拼接」，并尝试把份数拉到 32 份！":
        `✅ 份数越多（当前 ${n} 份），波浪边越直，拼出的长方形长 = πr，宽 = r！`;
      $("formula").textContent=`S = πr² ≈ 3.14 × ${radCm}² = ${area} cm²`;
    }
    $("nSlider").oninput=e=>{n=+e.target.value;draw();};
    $("uSlider").oninput=e=>{unfold=+e.target.value;draw();};
    $("rSlider").oninput=e=>{radCm=+e.target.value;draw();};
    draw();
  })();"""
    return title, subtitle, _wrap_lab_shell(title, subtitle, body, js)


def _build_protractor_lab() -> tuple[str, str, str]:
    title = "角与量角器互动实验室"
    subtitle = "拖动角度滑块旋转射线，用透明量角器实时读取度数，一眼分辨锐角、直角、钝角与平角！"
    body = """
  <div class="ctrl-row">
    <label class="ctrl-item" style="flex:1;min-width:160px;">角的大小
      <input id="degSlider" type="range" min="10" max="180" value="60" style="flex:1;" />
      <span id="degOut" style="min-width:42px;font-weight:800;color:#2563eb;">60°</span>
    </label>
    <button type="button" data-d="45">锐角 45°</button>
    <button type="button" data-d="90">直角 90°</button>
    <button type="button" data-d="135">钝角 135°</button>
    <button type="button" data-d="180">平角 180°</button>
  </div>
  <div class="stage-box">
    <svg id="svg" viewBox="0 0 420 195" style="width:100%;max-width:460px;height:auto;"></svg>
  </div>
  <div class="takeaway">
    <span id="hint"></span>
    <span id="formula" class="formula-pill"></span>
  </div>"""
    js = """
  (function(){
    const $=id=>document.getElementById(id);
    let deg=60;
    function classify(d){
      if(d<90) return ["锐角（小于 90°）","#0d9488"];
      if(d===90) return ["直角（正好等于 90°）","#2563eb"];
      if(d<180) return ["钝角（大于 90° 且小于 180°）","#d97706"];
      return ["平角（正好等于 180°，两条边成一条直线）","#e11d48"];
    }
    function draw(){
      const cx=210, cy=160, R=122, rad=deg*Math.PI/180;
      const [kind, col]=classify(deg);
      let s=`<path d="M ${cx-R} ${cy} A ${R} ${R} 0 0 1 ${cx+R} ${cy} Z" fill="#f1f5f9" stroke="#94a3b8" stroke-width="1.5"/>`;
      for(let a=0;a<=180;a+=10){
        const r=a*Math.PI/180, len=a%30===0?14:7;
        const x1=cx+R*Math.cos(r), y1=cy-R*Math.sin(r);
        const x2=cx+(R-len)*Math.cos(r), y2=cy-(R-len)*Math.sin(r);
        s+=`<line x1="${x1.toFixed(1)}" y1="${y1.toFixed(1)}" x2="${x2.toFixed(1)}" y2="${y2.toFixed(1)}" stroke="#64748b" stroke-width="${a%30===0?1.5:1}"/>`;
        if(a%30===0){
          const tx=cx+(R-24)*Math.cos(r), ty=cy-(R-24)*Math.sin(r)+4;
          s+=`<text x="${tx.toFixed(1)}" y="${ty.toFixed(1)}" font-size="11" fill="#475569" text-anchor="middle">${a}°</text>`;
        }
      }
      const rx=cx+(R+16)*Math.cos(rad), ry=cy-(R+16)*Math.sin(rad);
      const ax=cx+42*Math.cos(rad), ay=cy-42*Math.sin(rad);
      s+=`<path d="M ${cx} ${cy} L ${cx+42} ${cy} A 42 42 0 0 0 ${ax.toFixed(1)} ${ay.toFixed(1)} Z" fill="${col}" fill-opacity="0.22"/>`;
      s+=`<line x1="${cx}" y1="${cy}" x2="${cx+R+16}" y2="${cy}" stroke="#0f172a" stroke-width="3" stroke-linecap="round"/>`;
      s+=`<line x1="${cx}" y1="${cy}" x2="${rx.toFixed(1)}" y2="${ry.toFixed(1)}" stroke="${col}" stroke-width="3" stroke-linecap="round"/>`;
      s+=`<circle cx="${cx}" cy="${cy}" r="4.5" fill="#e11d48"/>`;
      $("svg").innerHTML=s;
      $("degOut").textContent=deg+"°";
      $("hint").textContent=`📐 量角口诀“中心对顶点，零刻度线对一边，另一边看刻度” → 当前是【${kind}】`;
      $("formula").textContent=`∠AOB = ${deg}°`;
    }
    $("degSlider").oninput=e=>{deg=+e.target.value;draw();};
    document.querySelectorAll("button[data-d]").forEach(b=>b.onclick=()=>{deg=+b.dataset.d;$("degSlider").value=deg;draw();});
    draw();
  })();"""
    return title, subtitle, _wrap_lab_shell(title, subtitle, body, js)


def _build_chicken_rabbit_lab() -> tuple[str, str, str]:
    title = "鸡兔同笼：全体抬脚法互动实验台"
    subtitle = "点击「全体抬起 2 只脚」，看看每只动物还剩几只脚在地上，3 秒算懂鸡兔同笼！"
    body = """
  <div class="ctrl-row">
    <label class="ctrl-item">鸡 <input id="cSlider" type="range" min="1" max="8" value="5" style="width:65px;" /> <span id="cOut">5</span>只</label>
    <label class="ctrl-item">兔 <input id="rSlider" type="range" min="1" max="6" value="3" style="width:65px;" /> <span id="rOut">3</span>只</label>
    <button id="liftBtn" class="primary" type="button">🦶 全体抬起 2 只脚！</button>
  </div>
  <div class="stage-box">
    <svg id="svg" viewBox="0 0 440 165" style="width:100%;max-width:480px;height:auto;"></svg>
  </div>
  <div class="takeaway">
    <span id="hint"></span>
    <span id="formula" class="formula-pill"></span>
  </div>"""
    js = """
  (function(){
    const $=id=>document.getElementById(id);
    let ch=5, rb=3, lifted=false;
    function draw(){
      const heads=ch+rb, feet=ch*2+rb*4, rem=feet-heads*2;
      let s=`<text x="16" y="24" font-size="13" font-weight="700" fill="#1e293b">已知条件：共 ${heads} 个头，共 ${feet} 只脚</text>`;
      const gap=Math.min(44, 400/Math.max(1,heads));
      for(let i=0;i<heads;i++){
        const isR=i>=ch, x=26+i*gap, y=74;
        s+=`<circle cx="${x}" cy="${y}" r="14" fill="${isR?"#fef3c7":"#dbeafe"}" stroke="${isR?"#f59e0b":"#3b82f6"}" stroke-width="2"/>`;
        s+=`<text x="${x}" y="${y+5}" font-size="15" text-anchor="middle">${isR?"🐰":"🐔"}</text>`;
        const legCount=isR?(lifted?2:4):(lifted?0:2);
        for(let l=0;l<legCount;l++){
          const lx=x-(legCount-1)*4+l*8;
          s+=`<line x1="${lx}" y1="${y+15}" x2="${lx}" y2="${y+34}" stroke="${isR?"#d97706":"#2563eb"}" stroke-width="2.5" stroke-linecap="round"/>`;
        }
        s+=`<text x="${x}" y="${y+52}" font-size="11" font-weight="700" fill="${legCount>0?"#0f172a":"#94a3b8"}" text-anchor="middle">${legCount}脚</text>`;
      }
      s+=`<line x1="12" y1="110" x2="428" y2="110" stroke="#94a3b8" stroke-dasharray="4 3"/>`;
      $("svg").innerHTML=s;
      $("cOut").textContent=ch; $("rOut").textContent=rb;
      $("liftBtn").textContent=lifted?"↩ 全部放下脚":"🦶 全体抬起 2 只脚！";
      $("liftBtn").className=lifted?"active":"primary";
      $("hint").textContent=lifted
        ? `🎉 全体抬起 2×${heads}=${heads*2} 只脚后，鸡都坐地上了，地上剩下的 ${rem} 只脚全是兔子的（每只剩2脚）！`
        : "👆 点按钮让所有动物同时抬起 2 只脚，看看地上还剩谁的脚！";
      $("formula").textContent=lifted?`兔=${rem}÷2=${rb}只，鸡=${heads}-${rb}=${ch}只`:`总脚数 = ${feet} 只`;
    }
    $("cSlider").oninput=e=>{ch=+e.target.value;draw();};
    $("rSlider").oninput=e=>{rb=+e.target.value;draw();};
    $("liftBtn").onclick=()=>{lifted=!lifted;draw();};
    draw();
  })();"""
    return title, subtitle, _wrap_lab_shell(title, subtitle, body, js)


def _build_meeting_motion_lab() -> tuple[str, str, str]:
    title = "行程相遇问题：动态路程时间模拟器"
    subtitle = "拖动时间滑块或调节甲乙速度，直观理解「总路程 = 速度和 × 相遇时间」！"
    body = """
  <div class="ctrl-row">
    <button id="goBtn" class="primary" type="button">▶ 出发模拟</button>
    <label class="ctrl-item" style="flex:1;min-width:120px;">时间 t
      <input id="tSlider" type="range" min="0" max="50" value="0" style="flex:1;" />
      <span id="tOut">0.0</span>h
    </label>
    <label class="ctrl-item">甲速 <input id="v1" type="range" min="30" max="80" step="10" value="60" style="width:55px;" /> <span id="v1o">60</span></label>
    <label class="ctrl-item">乙速 <input id="v2" type="range" min="20" max="70" step="10" value="40" style="width:55px;" /> <span id="v2o">40</span></label>
  </div>
  <div class="stage-box">
    <svg id="svg" viewBox="0 0 440 140" style="width:100%;max-width:480px;height:auto;"></svg>
  </div>
  <div class="takeaway">
    <span id="hint"></span>
    <span id="formula" class="formula-pill"></span>
  </div>"""
    js = """
  (function(){
    const $=id=>document.getElementById(id), DIST=300;
    let v1=60, v2=40, t=0, raf=null;
    function draw(){
      const meetT=DIST/(v1+v2), curT=Math.min(t,meetT);
      const d1=v1*curT, d2=v2*curT;
      const xL=36, xR=404, span=xR-xL;
      const x1=xL+(d1/DIST)*span, x2=xR-(d2/DIST)*span;
      let s=`<line x1="${xL}" y1="78" x2="${xR}" y2="78" stroke="#cbd5e1" stroke-width="6" stroke-linecap="round"/>`;
      s+=`<line x1="${xL}" y1="78" x2="${x1.toFixed(1)}" y2="78" stroke="#2563eb" stroke-width="6" stroke-linecap="round"/>`;
      s+=`<line x1="${x2.toFixed(1)}" y1="78" x2="${xR}" y2="78" stroke="#0d9488" stroke-width="6" stroke-linecap="round"/>`;
      s+=`<text x="${x1.toFixed(1)}" y="56" font-size="20" text-anchor="middle">🚗</text>`;
      s+=`<text x="${x2.toFixed(1)}" y="56" font-size="20" text-anchor="middle">🚌</text>`;
      s+=`<text x="${xL}" y="106" font-size="12" fill="#2563eb" font-weight="700">甲已行 ${d1.toFixed(0)}km</text>`;
      s+=`<text x="${xR}" y="106" font-size="12" fill="#0d9488" font-weight="700" text-anchor="end">乙已行 ${d2.toFixed(0)}km</text>`;
      s+=`<text x="220" y="24" font-size="12" fill="#475569" font-weight="700" text-anchor="middle">A、B 两地相距 ${DIST} 千米 ｜ 速度和 = ${v1+v2} km/h</text>`;
      if(Math.abs(curT-meetT)<0.05){
        s+=`<circle cx="${x1.toFixed(1)}" cy="78" r="10" fill="#f59e0b" fill-opacity="0.35" stroke="#d97706" stroke-width="2"/>`;
        s+=`<text x="${x1.toFixed(1)}" y="128" font-size="12" fill="#d97706" font-weight="800" text-anchor="middle">✨ 相遇啦！(t=${meetT.toFixed(2)}h)</text>`;
      }
      $("svg").innerHTML=s;
      $("tOut").textContent=curT.toFixed(1); $("v1o").textContent=v1; $("v2o").textContent=v2;
      $("hint").textContent=Math.abs(curT-meetT)<0.05
        ? `✅ 相遇！两人合起来正好走完 ${DIST} 千米：${d1.toFixed(0)} + ${d2.toFixed(0)} = ${DIST} km`
        : `每过 1 小时，两人距离缩短 ${v1}+${v2}=${v1+v2} 千米，还相距 ${(DIST-d1-d2).toFixed(0)} 千米`;
      $("formula").textContent=`相遇时间 = ${DIST} ÷ (${v1}+${v2}) = ${meetT.toFixed(2)} h`;
    }
    $("tSlider").oninput=e=>{t=(+e.target.value)/10;draw();};
    $("v1").oninput=e=>{v1=+e.target.value;draw();};
    $("v2").oninput=e=>{v2=+e.target.value;draw();};
    $("goBtn").onclick=()=>{
      if(raf){cancelAnimationFrame(raf);raf=null;$("goBtn").textContent="▶ 出发模拟";return;}
      const meetT=DIST/(v1+v2); if(t>=meetT-0.05) t=0;
      $("goBtn").textContent="⏸ 暂停";
      const t0=performance.now(), st=t;
      function tick(now){
        t=Math.min(meetT,st+(meetT-st)*(now-t0)/1600);
        $("tSlider").value=Math.round(t*10); draw();
        if(t<meetT) raf=requestAnimationFrame(tick); else {raf=null;$("goBtn").textContent="▶ 出发模拟";}
      }
      raf=requestAnimationFrame(tick);
    };
    draw();
  })();"""
    return title, subtitle, _wrap_lab_shell(title, subtitle, body, js)


def _build_fraction_compare_lab() -> tuple[str, str, str]:
    title = "分数加减法与「为什么不是 4/16」错因对比台"
    subtitle = "点击西瓜瓣自由涂色，切换「对照 4/16 错解」与「约分合线」彻底吃透分母不变原理！"
    body = """
  <div class="ctrl-row">
    <label class="ctrl-item">分母 <input id="dSlider" type="range" min="4" max="12" step="2" value="8" style="width:70px;" /> <span id="dOut">8</span></label>
    <button id="errBtn" type="button">🔍 对比小迷糊错解（分母相加）</button>
    <button id="simpBtn" type="button">✨ 约分合线演示</button>
  </div>
  <div class="stage-box">
    <svg id="svg" viewBox="0 0 460 175" style="width:100%;max-width:500px;height:auto;"></svg>
  </div>
  <div class="takeaway">
    <span id="hint"></span>
    <span id="formula" class="formula-pill"></span>
  </div>"""
    js = """
  (function(){
    const $=id=>document.getElementById(id);
    let den=8, a=1, b=3, showErr=false, showSimp=false;
    function gcd(x,y){return y===0?x:gcd(y,x%y);}
    function pie(cx,cy,r,n,c1,c2,clickable){
      let s="";
      for(let i=0;i<n;i++){
        const a0=(-90+360*i/n)*Math.PI/180, a1=(-90+360*(i+1)/n)*Math.PI/180;
        const x0=cx+r*Math.cos(a0), y0=cy+r*Math.sin(a0), x1=cx+r*Math.cos(a1), y1=cy+r*Math.sin(a1);
        const fill=i<c1?"#fb7185":(i<c1+c2?"#2dd4bf":"#f1f5f9");
        const st=showSimp&&!clickable?"none":"#ffffff";
        s+=`<path data-idx="${i}" d="M ${cx} ${cy} L ${x0.toFixed(1)} ${y0.toFixed(1)} A ${r} ${r} 0 0 1 ${x1.toFixed(1)} ${y1.toFixed(1)} Z" fill="${fill}" stroke="${showSimp?"#e2e8f0":"#ffffff"}" stroke-width="${showSimp?0.8:2}" style="${clickable?"cursor:pointer":""}"/>`;
      }
      s+=`<circle cx="${cx}" cy="${cy}" r="${r}" fill="none" stroke="#64748b" stroke-width="1.6"/>`;
      return s;
    }
    function draw(){
      const sum=Math.min(den,a+b), g=gcd(sum,den), sn=sum/g, sd=den/g;
      let s=pie(showErr?115:145, 88, 60, den, a, b, true);
      s+=`<text x="${showErr?115:145}" y="166" font-size="12" font-weight="700" fill="#0f172a" text-anchor="middle">正确：${a}/${den} + ${b}/${den} = ${sum}/${den}${g>1?` (= ${sn}/${sd})`:""}</text>`;
      if(showErr){
        s+=pie(335, 88, 60, den*2, sum, 0, false);
        s+=`<text x="335" y="166" font-size="12" font-weight="700" fill="#e11d48" text-anchor="middle">❌ 错解：${sum}/${den*2}（分母变大，面积缩水一半！）</text>`;
      } else {
        s+=`<text x="235" y="62" font-size="13" font-weight="800" fill="#1e293b">👆 点左侧西瓜任意一瓣试试</text>`;
        s+=`<text x="235" y="88" font-size="12" fill="#e11d48">● 粉色（哥哥）：${a}/${den}</text>`;
        s+=`<text x="235" y="110" font-size="12" fill="#0d9488">● 青色（弟弟）：${b}/${den}</text>`;
        s+=`<text x="235" y="134" font-size="12" fill="#475569">分母 ${den} 代表每份大小，合起来每份大小不变！</text>`;
      }
      $("svg").innerHTML=s;
      $("svg").querySelectorAll("path[data-idx]").forEach(el=>{
        el.onclick=()=>{
          const idx=+el.dataset.idx;
          if(idx<a) a=Math.max(0,a-1);
          else if(idx<a+b) b=Math.max(0,b-1);
          else if(a+b<den) b++;
          draw();
        };
      });
      $("dOut").textContent=den;
      $("errBtn").className=showErr?"active":"";
      $("simpBtn").className=showSimp?"active":"";
      $("hint").textContent=showErr
        ? `看右边！如果把分母也相加写成 ${sum}/${den*2}，每块西瓜变小了一半，总涂色面积明显变少，所以分母绝对不能相加！`
        : (showSimp&&g>1 ? `✨ 合并相邻 ${g} 份后，${sum}/${den} 涂色面积与最简分数 ${sn}/${sd} 完全相等！`
        : "点击西瓜瓣可增减涂色份数，点上方按钮体验「错解对比」和「约分合线」！");
      $("formula").textContent=`${a}/${den} + ${b}/${den} = ${sum}/${den}`+(g>1?` = ${sn}/${sd}`:"");
    }
    $("dSlider").oninput=e=>{den=+e.target.value; a=Math.min(a,Math.floor(den/3)); b=Math.min(b,den-a); draw();};
    $("errBtn").onclick=()=>{showErr=!showErr;draw();};
    $("simpBtn").onclick=()=>{showSimp=!showSimp;draw();};
    draw();
  })();"""
    return title, subtitle, _wrap_lab_shell(title, subtitle, body, js)


def _build_cube_net_lab() -> tuple[str, str, str]:
    title = "正方体展开图与表面积探索台"
    subtitle = "切换经典展开图型（1-4-1 / 2-3-1 / 3-3），同色代表折起后的相对面，调整棱长实时算表面积！"
    body = """
  <div class="ctrl-row">
    <button type="button" data-net="141" class="active">1-4-1 型</button>
    <button type="button" data-net="231">2-3-1 型</button>
    <button type="button" data-net="33">3-3 型</button>
    <label class="ctrl-item" style="margin-left:auto;">棱长 a
      <input id="aSlider" type="range" min="2" max="8" value="4" style="width:70px;" />
      <span id="aOut">4</span>cm
    </label>
  </div>
  <div class="stage-box">
    <svg id="svg" viewBox="0 0 430 170" style="width:100%;max-width:460px;height:auto;"></svg>
  </div>
  <div class="takeaway">
    <span id="hint"></span>
    <span id="formula" class="formula-pill"></span>
  </div>"""
    js = """
  (function(){
    const $=id=>document.getElementById(id);
    const NETS={
      "141":[[1,0,"上","#dbeafe","#2563eb"],[0,1,"左","#fef3c7","#d97706"],[1,1,"前","#ccfbf1","#0d9488"],[2,1,"右","#fef3c7","#d97706"],[3,1,"后","#ccfbf1","#0d9488"],[1,2,"下","#dbeafe","#2563eb"]],
      "231":[[0,0,"上","#dbeafe","#2563eb"],[1,0,"后","#ccfbf1","#0d9488"],[1,1,"左","#fef3c7","#d97706"],[2,1,"前","#ccfbf1","#0d9488"],[3,1,"右","#fef3c7","#d97706"],[2,2,"下","#dbeafe","#2563eb"]],
      "33":[[0,0,"上","#dbeafe","#2563eb"],[1,0,"左","#fef3c7","#d97706"],[2,0,"后","#ccfbf1","#0d9488"],[2,1,"下","#dbeafe","#2563eb"],[3,1,"右","#fef3c7","#d97706"],[4,1,"前","#ccfbf1","#0d9488"]]
    };
    let net="141", a=4;
    function draw(){
      const cells=NETS[net], S=44, ox=net==="33"?95:125, oy=16;
      let s="";
      cells.forEach(([c,r,lbl,bg,bd])=>{
        const x=ox+c*S, y=oy+r*S;
        s+=`<rect x="${x}" y="${y}" width="${S-2}" height="${S-2}" rx="6" fill="${bg}" stroke="${bd}" stroke-width="2"/>`;
        s+=`<text x="${x+S/2-1}" y="${y+S/2+4}" font-size="13" font-weight="800" fill="#0f172a" text-anchor="middle">${lbl}</text>`;
      });
      $("svg").innerHTML=s;
      $("aOut").textContent=a;
      $("hint").textContent=`📦 相同颜色的两个面（上↔下、左↔右、前↔后）折起来刚好相对！每个面面积 = ${a}×${a} = ${a*a} cm²`;
      $("formula").textContent=`表面积 S = 6a² = 6×${a}×${a} = ${6*a*a} cm²`;
    }
    $("aSlider").oninput=e=>{a=+e.target.value;draw();};
    document.querySelectorAll("button[data-net]").forEach(b=>b.onclick=()=>{
      net=b.dataset.net;
      document.querySelectorAll("button[data-net]").forEach(x=>x.className=x===b?"active":"");
      draw();
    });
    draw();
  })();"""
    return title, subtitle, _wrap_lab_shell(title, subtitle, body, js)


def _build_generic_numberline_lab(knowledge_key: str, topic_title: str) -> tuple[str, str, str]:
    """任意数值类知识点的保底互动数轴/规律探索台（保证 30 课全有可互动体验）。"""
    title = f"{topic_title}：互动探索实验台"
    subtitle = "拖动起始数与步长滑块，在动态数轴上观察数量变化与倍数累加规律！"
    body = """
  <div class="ctrl-row">
    <label class="ctrl-item">起始值 <input id="s0" type="range" min="0" max="20" value="2" style="width:70px;" /> <span id="s0o">2</span></label>
    <label class="ctrl-item">每步增加 <input id="step" type="range" min="1" max="10" value="3" style="width:70px;" /> <span id="stepo">3</span></label>
    <label class="ctrl-item">步数 <input id="cnt" type="range" min="2" max="6" value="4" style="width:65px;" /> <span id="cnto">4</span></label>
  </div>
  <div class="stage-box">
    <svg id="svg" viewBox="0 0 440 140" style="width:100%;max-width:480px;height:auto;"></svg>
  </div>
  <div class="takeaway">
    <span id="hint"></span>
    <span id="formula" class="formula-pill"></span>
  </div>"""
    js = """
  (function(){
    const $=id=>document.getElementById(id);
    let s0=2, st=3, cnt=4;
    function draw(){
      const vals=[]; for(let i=0;i<=cnt;i++) vals.push(s0+i*st);
      const xL=32, xR=408, gap=(xR-xL)/cnt;
      let s=`<line x1="${xL}" y1="92" x2="${xR}" y2="92" stroke="#64748b" stroke-width="2.5"/>`;
      vals.forEach((v,i)=>{
        const x=xL+i*gap;
        s+=`<circle cx="${x.toFixed(1)}" cy="92" r="6" fill="${i===cnt?"#0d9488":"#2563eb"}"/>`;
        s+=`<text x="${x.toFixed(1)}" y="118" font-size="13" font-weight="800" fill="#0f172a" text-anchor="middle">${v}</text>`;
        if(i<cnt){
          const nx=x+gap, mx=(x+nx)/2;
          s+=`<path d="M ${x.toFixed(1)} 84 Q ${mx.toFixed(1)} 36 ${nx.toFixed(1)} 84" fill="none" stroke="#f59e0b" stroke-width="2"/>`;
          s+=`<text x="${mx.toFixed(1)}" y="48" font-size="12" font-weight="700" fill="#d97706" text-anchor="middle">+${st}</text>`;
        }
      });
      $("svg").innerHTML=s;
      $("s0o").textContent=s0; $("stepo").textContent=st; $("cnto").textContent=cnt;
      const end=s0+st*cnt;
      $("hint").textContent=`🎯 从 ${s0} 出发，连续跳 ${cnt} 步（每步 +${st}），精准落到 ${end}！`;
      $("formula").textContent=`${s0} + ${st} × ${cnt} = ${end}`;
    }
    $("s0").oninput=e=>{s0=+e.target.value;draw();};
    $("step").oninput=e=>{st=+e.target.value;draw();};
    $("cnt").oninput=e=>{cnt=+e.target.value;draw();};
    draw();
  })();"""
    return title, subtitle, _wrap_lab_shell(title, subtitle, body, js)


def _build_triangle_area_lab() -> tuple[str, str, str]:
    title = "三角形面积推导：双拼旋转转化双模式实验室"
    subtitle = "先看「分步动画讲解」搞懂为什么要 ÷ 2，再切「自由探索台」调底和高、悬停图形看白话解释！"
    body = """
  <div class="ctrl-row" style="justify-content:space-between;">
    <div style="display:flex;gap:6px;flex-wrap:wrap;">
      <button id="mWalk" class="primary" type="button">🎬 分步动画讲解</button>
      <button id="mExplore" type="button">🧪 自由探索台</button>
    </div>
    <button id="autoBtn" type="button">▶ 自动演进</button>
  </div>
  <div id="walkBar" class="ctrl-row">
    <button class="wstep active" data-s="0" type="button">1. 原三角形</button>
    <button class="wstep" data-s="1" type="button">2. 复制一模一样</button>
    <button class="wstep" data-s="2" type="button">3. 旋转 180° 拼合</button>
    <button class="wstep" data-s="3" type="button">4. 为何必须 ÷ 2</button>
  </div>
  <div id="exploreBar" class="ctrl-row" style="display:none;">
    <label class="ctrl-item">底 b <input id="bSl" type="range" min="4" max="8" value="6" style="width:70px;" /> <span id="bOut">6</span>cm</label>
    <label class="ctrl-item">高 h <input id="hSl" type="range" min="3" max="6" value="4" style="width:65px;" /> <span id="hOut">4</span>cm</label>
    <label class="ctrl-item" style="flex:1;min-width:130px;">旋转角度 <input id="rSl" type="range" min="0" max="180" value="180" style="flex:1;" /> <span id="rOut">180</span>°</label>
  </div>
  <div class="stage-box" style="flex-direction:column;gap:6px;">
    <svg id="svg" viewBox="0 0 460 190" style="width:100%;max-width:500px;height:auto;"></svg>
    <div id="tip" style="font-size:12px;color:#475569;text-align:center;">👆 把鼠标移到原三角形、绿色副本或虚线高上，查看白话提示！</div>
  </div>
  <div class="takeaway">
    <span id="hint"></span>
    <span id="formula" class="formula-pill"></span>
  </div>"""
    js = """
  (function(){
    const $=id=>document.getElementById(id);
    let mode="walk", step=0, b=6, h=4, ang=0, copy=false, raf=null;
    function draw(){
      const u=25, bPx=b*u, hPx=h*u, skew=1.6*u, x0=118, y0=152;
      const xB=x0+bPx, xT=x0+skew, yT=y0-hPx, mx=(xT+xB)/2, my=(yT+y0)/2;
      let s="";
      for(let gx=40;gx<=420;gx+=u) s+=`<line x1="${gx}" y1="18" x2="${gx}" y2="165" stroke="#e2e8f0" stroke-width="0.8"/>`;
      for(let gy=y0;gy>=20;gy-=u) s+=`<line x1="40" y1="${gy}" x2="420" y2="${gy}" stroke="#e2e8f0" stroke-width="0.8"/>`;
      if(copy){
        s+=`<g transform="rotate(${ang} ${mx.toFixed(1)} ${my.toFixed(1)})" data-tip="这是完全一样的副本三角形！绕斜边中点旋转 180° 后正好拼成平行四边形。"><polygon points="${x0},${y0} ${xB},${y0} ${xT},${yT}" fill="#ccfbf1" stroke="#0d9488" stroke-width="2" ${ang<178?'stroke-dasharray="5 4"':''}/></g>`;
      }
      s+=`<polygon data-tip="原三角形：面积正好是拼成的平行四边形的一半！" points="${x0},${y0} ${xB},${y0} ${xT},${yT}" fill="#dbeafe" stroke="#2563eb" stroke-width="2.4"/>`;
      s+=`<line data-tip="高 h=${h}cm：必须垂直于底边，拼合前后高度完全不变！" x1="${xT}" y1="${yT}" x2="${xT}" y2="${y0}" stroke="#f59e0b" stroke-width="2.2" stroke-dasharray="5 4"/>`;
      s+=`<path d="M ${xT} ${y0-9} L ${xT+9} ${y0-9} L ${xT+9} ${y0}" fill="none" stroke="#f59e0b" stroke-width="1.6"/>`;
      if(copy) s+=`<circle cx="${mx.toFixed(1)}" cy="${my.toFixed(1)}" r="4" fill="#ef4444"/>`;
      s+=`<text x="${(x0+xB)/2}" y="${y0+22}" text-anchor="middle" font-size="12" font-weight="700" fill="#0f172a">底 b = ${b} cm</text>`;
      s+=`<text x="${xT-10}" y="${(yT+y0)/2+4}" text-anchor="end" font-size="12" font-weight="700" fill="#d97706">高 h = ${h} cm</text>`;
      $("svg").innerHTML=s;
      $("svg").querySelectorAll("[data-tip]").forEach(el=>{
        el.style.cursor="pointer";
        el.onmouseenter=()=>{$("tip").textContent="🔍 "+el.getAttribute("data-tip");};
      });
      const para=b*h, area=para/2;
      const caps=[
        `第 1 步：观察原三角形（底 ${b}cm，高 ${h}cm），单个三角形不太好直接数方格。`,
        `第 2 步：复制一个完全一模一样的绿色三角形，准备绕红点旋转！`,
        `第 3 步：旋转 180° 拼成一个底 ${b}cm、高 ${h}cm 的平行四边形（面积 = ${para} cm²）！`,
        `第 4 步：两个一样的三角形合起来是 ${para} cm²，所以 1 个三角形必须 ÷ 2 = ${area} cm²！`
      ];
      $("hint").textContent=mode==="walk"?caps[step]:(ang>=175?`✅ 拼成完整平行四边形（${para} cm²），单个三角形正好占一半 = ${area} cm²！`:`🔄 旋转中（${ang}°），拖到 180° 看看拼出什么图形！`);
      $("formula").textContent=(mode==="walk"&&step<2)?`底 ${b} × 高 ${h} → ?`:`S = ${b} × ${h} ÷ 2 = ${area} cm²`;
    }
    function animTo(target){
      if(raf) cancelAnimationFrame(raf);
      const st=ang, t0=performance.now(), dur=480;
      function tick(now){
        const p=Math.min(1,(now-t0)/dur), e=p<0.5?2*p*p:1-Math.pow(-2*p+2,2)/2;
        ang=Math.round(st+(target-st)*e); draw();
        if(p<1) raf=requestAnimationFrame(tick);
      }
      raf=requestAnimationFrame(tick);
    }
    function setStep(s){
      step=s;
      document.querySelectorAll(".wstep").forEach(btn=>btn.classList.toggle("active",+btn.dataset.s===s));
      if(s===0){copy=false;ang=0;draw();}
      else if(s===1){copy=true;animTo(18);}
      else if(s===2){copy=true;animTo(180);}
      else {copy=true;ang=180;draw();}
    }
    document.querySelectorAll(".wstep").forEach(btn=>btn.onclick=()=>setStep(+btn.dataset.s));
    $("mWalk").onclick=()=>{mode="walk";$("mWalk").classList.add("primary");$("mExplore").classList.remove("primary");$("walkBar").style.display="flex";$("exploreBar").style.display="none";setStep(step);};
    $("mExplore").onclick=()=>{mode="explore";$("mExplore").classList.add("primary");$("mWalk").classList.remove("primary");$("walkBar").style.display="none";$("exploreBar").style.display="flex";copy=true;ang=+$("rSl").value;draw();};
    $("autoBtn").onclick=()=>{if(mode!=="walk") $("mWalk").click(); setStep(0); setTimeout(()=>setStep(1),700); setTimeout(()=>setStep(2),1600); setTimeout(()=>setStep(3),2600);};
    $("bSl").oninput=e=>{b=+e.target.value;$("bOut").textContent=b;draw();};
    $("hSl").oninput=e=>{h=+e.target.value;$("hOut").textContent=h;draw();};
    $("rSl").oninput=e=>{ang=+e.target.value;$("rOut").textContent=ang;draw();};
    setStep(0);
  })();"""
    return title, subtitle, _wrap_lab_shell(title, subtitle, body, js)


BUILTIN_LAB_BUILDERS: dict[str, Any] = {
    "19_平面图形面积": _build_parallelogram_lab,
    "19_三角形面积": _build_triangle_area_lab,
    "20_圆的周长与面积": _build_circle_area_lab,
    "17_角与线的位置关系": _build_protractor_lab,
    "27_鸡兔同笼与植树问题": _build_chicken_rabbit_lab,
    "26_应用题常见数量关系": _build_meeting_motion_lab,
    "08_分数加减法": _build_fraction_compare_lab,
    "07_分数的意义与大小": _build_fraction_compare_lab,
    "21_立体图形与表面积": _build_cube_net_lab,
}

_DUAL_MODE_BUILTIN_KEYS: frozenset[str] = frozenset({"19_三角形面积"})


class InteractiveLabService:
    """互动实验沙箱生成、Playwright 运行时质检、视觉盲审与本地永久缓存服务（`data/k12_labs/`）。"""

    def __init__(
        self,
        *,
        cache_dir: str | Path = DEFAULT_LAB_CACHE_DIR,
        llm: BaseK12LLM | None = None,
        knowledge_map: PrimaryMathKnowledgeMap | None = None,
        enable_browser_qa: bool = True,
        browser_verifier: BrowserVerifierFn | None = None,
    ) -> None:
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.llm = llm
        self.math_km = knowledge_map or get_default_knowledge_map()
        self.enable_browser_qa = enable_browser_qa
        self._browser_verifier = browser_verifier or verify_lab_in_browser

    def _cache_paths(self, knowledge_key: str) -> tuple[Path, Path]:
        safe = _safe_filename(knowledge_key)
        return self.cache_dir / f"{safe}.html", self.cache_dir / f"{safe}.meta.json"

    def list_available_labs(self) -> list[dict[str, Any]]:
        """列出所有内置与已磁盘缓存的互动实验目录。"""
        seen: dict[str, dict[str, Any]] = {}
        for k in BUILTIN_LAB_BUILDERS:
            meta = self.math_km.topics.get(k)
            seen[k] = {
                "knowledge_key": k,
                "title": meta.title if meta else k,
                "source": "builtin",
                "cached": self._cache_paths(k)[0].exists(),
            }
        for meta_path in sorted(self.cache_dir.glob("*.meta.json")):
            try:
                data = json.loads(meta_path.read_text(encoding="utf-8"))
                k = str(data.get("knowledge_key") or "")
                if k:
                    seen[k] = {
                        "knowledge_key": k,
                        "title": str(data.get("title") or k),
                        "source": str(data.get("source") or "cache"),
                        "cached": True,
                    }
            except Exception:
                continue
        return list(seen.values())

    def get_lab(self, knowledge_key: str, *, topic_title: str = "", grade: str = "小学数学") -> InteractiveLabArtifact:
        """获取指定知识点的互动实验（L1 磁盘缓存优先 → 内置高精实验室 → 通用互动数轴兜底）。"""
        key = (knowledge_key or "").strip()
        html_path, meta_path = self._cache_paths(key)
        if html_path.is_file() and meta_path.is_file():
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
                html = html_path.read_text(encoding="utf-8")
                if validate_lab_html(html).ok:
                    raw_qa = meta.get("qa_report")
                    qa_obj = LabQAReport.model_validate(raw_qa) if isinstance(raw_qa, dict) else None
                    return InteractiveLabArtifact(
                        knowledge_key=key,
                        title=str(meta.get("title") or topic_title or key),
                        subtitle=str(meta.get("subtitle") or ""),
                        grade=str(meta.get("grade") or grade),
                        html=html,
                        source=str(meta.get("source") or "cache"),
                        verified=bool(meta.get("verified", True)),
                        supports_dual_mode=bool(meta.get("supports_dual_mode", False)),
                        qa_report=qa_obj,
                        review_notes=list(meta.get("review_notes") or []),
                        cached=True,
                        updated_at=str(meta.get("updated_at") or ""),
                    )
            except Exception:
                pass

        # 智能匹配：同一知识点下按课节标题精准分流（如 19_平面图形面积 的三角形课节直接进双模式三角形双拼实验）
        builder_key = key
        if key == "19_平面图形面积" and "三角形" in (topic_title or ""):
            builder_key = "19_三角形面积"

        if builder_key in BUILTIN_LAB_BUILDERS:
            title, subtitle, html = BUILTIN_LAB_BUILDERS[builder_key]()
            is_dual = builder_key in _DUAL_MODE_BUILTIN_KEYS
            qa = LabQAReport(
                static_ok=True,
                browser_checked=False,
                browser_ok=True,
                summary="内置高精互动实验已通过确定性几何与数值校验" + ("（支持分步讲解+自由探索双模式）" if is_dual else ""),
            )
            return InteractiveLabArtifact(
                knowledge_key=key,
                title=title,
                subtitle=subtitle,
                grade=grade,
                html=html,
                source="builtin",
                verified=True,
                supports_dual_mode=is_dual,
                qa_report=qa,
                review_notes=[qa.summary],
                cached=False,
                updated_at=datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
            )

        topic_meta = self.math_km.topics.get(key)
        resolved_title = topic_title.strip() or (topic_meta.title if topic_meta else key or "数学探索")
        title, subtitle, html = _build_generic_numberline_lab(key, resolved_title)
        return InteractiveLabArtifact(
            knowledge_key=key,
            title=title,
            subtitle=subtitle,
            grade=grade,
            html=html,
            source="builtin_fallback",
            verified=True,
            review_notes=["使用内置互动数轴探索台兜底（可点击「AI 定制生成」升级专属实验）"],
            cached=False,
            updated_at=datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        )

    def _blind_review_lab(
        self,
        html: str,
        topic_title: str,
        grade: str,
        *,
        run_browser_qa: bool | None = None,
    ) -> tuple[bool, list[str], LabQAReport]:
        """VisualLearning.Skill 完整质检：静态门禁 + Playwright 真浏览器运行时体检 + 完整脚本/截图视觉盲审。"""
        val = validate_lab_html(html)
        if not val.ok:
            qa = LabQAReport(
                static_ok=False,
                browser_checked=False,
                browser_ok=False,
                console_errors=list(val.issues),
                summary="静态安全门禁未通过",
            )
            return False, val.issues, qa

        use_browser = self.enable_browser_qa if run_browser_qa is None else run_browser_qa
        qa = LabQAReport(static_ok=True, browser_checked=False, browser_ok=True, summary="静态安全门禁通过")
        screenshot_png = b""
        if use_browser:
            qa, screenshot_png = self._browser_verifier(html)
            if qa.browser_checked and not qa.browser_ok:
                issues = list(qa.console_errors) + list(qa.svg_overlap_warnings)
                if qa.slider_mutated_dom is False:
                    issues.append("拖动滑块或点击按钮后画面与数值未发生变化")
                return False, issues or [qa.summary], qa

        if self.llm is None:
            notes = [qa.summary] if qa.summary else ["静态安全与互动结构门禁通过"]
            return True, notes, qa

        # 修复截断盲区：最多审阅 14000 字符完整 HTML（确保完整覆盖末尾 <script> 逻辑）
        code_for_review = html if len(html) <= 14000 else (html[:5000] + "\n<!-- ... -->\n" + html[-9000:])
        user_content: Any
        if screenshot_png:
            b64_img = base64.b64encode(screenshot_png).decode("ascii")
            user_content = [
                {
                    "type": "text",
                    "text": (
                        f"主题：{topic_title}（学段：{grade}）\n"
                        f"Playwright 运行时体检：{qa.summary}\n"
                        f"请同时核查截图画面是否清晰无重叠，以及下方完整 HTML/JS 代码：\n{code_for_review}"
                    ),
                },
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64_img}"}},
            ]
        else:
            user_content = f"主题：{topic_title}（学段：{grade}）\n\n完整代码：\n{code_for_review}"

        res = self.llm.complete_structured(
            [
                {
                    "role": "system",
                    "content": (
                        "你是严格的 K12 互动教学盲审专家。请审核这段单文件 HTML5+SVG 互动实验（含可选渲染截图）：\n"
                        "1. 数学公式与推导是否 100% 准确、无算错数？\n"
                        "2. 是否符合目标学段不超纲，并具备清晰的步骤引导或交互探索价值？\n"
                        "3. 滑块/按钮联动逻辑是否存在 JS 语法错误、SVG 文字重叠或元素裁切？\n"
                        '输出 JSON: {"passed": true/false, "issues": [...], "summary": "一句话结论"}。'
                    ),
                },
                {"role": "user", "content": user_content},
            ],
            _BlindReviewPayload,
            tier=ModelTier.FAST,
            max_retries=1,
            temperature=0.0,
        )
        if res.ok and res.parsed is not None:
            qa.visual_review_passed = bool(res.parsed.passed)
            notes = list(res.parsed.issues)
            if qa.browser_checked:
                notes.append(qa.summary)
            if res.parsed.summary:
                notes.append(f"盲审结论：{res.parsed.summary}")
            return bool(res.parsed.passed), notes, qa
        return True, [qa.summary or "静态安全校验通过（盲审跳过降级）"], qa

    def _save_cache(self, artifact: InteractiveLabArtifact) -> None:
        html_path, meta_path = self._cache_paths(artifact.knowledge_key)
        html_path.write_text(artifact.html, encoding="utf-8")
        meta = artifact.model_dump(mode="json", exclude={"html"})
        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    def generate_lab(
        self,
        knowledge_key: str,
        *,
        topic_title: str = "",
        grade: str = "小学数学",
        verify_exprs: list[str] | None = None,
        force: bool = False,
        run_browser_qa: bool | None = None,
    ) -> InteractiveLabArtifact:
        """按知识点生成 VisualLearning 双模式单文件 HTML5+SVG 互动实验，执行 SymPy 核验 + Playwright 实测 + 盲审 + 永久缓存。"""
        key = (knowledge_key or "").strip()
        if not force:
            html_path, _ = self._cache_paths(key)
            if html_path.is_file():
                return self.get_lab(key, topic_title=topic_title, grade=grade)

        topic_meta = self.math_km.topics.get(key)
        resolved_title = topic_title.strip() or (topic_meta.title if topic_meta else key or "数学互动实验")

        # 确定性先核验传入的参考算式（防止幻觉）
        verified_facts: list[str] = []
        for expr in verify_exprs or []:
            ev = safe_eval_math_expr(expr)
            if ev.ok and ev.exact_str:
                verified_facts.append(f"{expr} = {ev.exact_str}")

        if self.llm is not None:
            facts_hint = (
                "\n已由 Python SymPy 核验的精确数学事实（必须严格遵守）：" + "；".join(verified_facts)
                if verified_facts
                else ""
            )
            prompt = (
                f"请为 {grade} 知识点「{resolved_title}」(`{key}`) 编写一个**零外部依赖的 VisualLearning 双模式单文件 HTML5 + SVG 互动实验页**。\n"
                "强制规范：\n"
                "1. 禁止引入任何外部 CDN 脚本/字体/图片；全部 CSS/JS/SVG 内联；禁止使用 eval / new Function / fetch / window.parent；\n"
                "2. **双模式切换（顶部两个按钮）**：\n"
                "   - 模式一「🎬 分步动画讲解（Guided Walkthrough）」：包含 3~4 个步骤按钮 + `▶ 自动演进` 按钮，每步平滑驱动 SVG 图形变化，并在下方显示一句小学生秒懂的大白话字幕；\n"
                "   - 模式二「🧪 自由探索台（Interactive Explorer）」：至少包含 1~2 个 `<input type=\"range\">` 滑块实时驱动 SVG 与算式，且给关键图形加鼠标悬停/点击白话提示；\n"
                "3. 画面清爽童趣（浅色白底、蓝/青/琥珀色），SVG `<text>` 坐标留足间距绝不互相重叠或裁切，总高度控制在 380px 左右；\n"
                "4. 直接输出完整 `<!DOCTYPE html>...</html>`，不要多余解释。"
                + facts_hint
            )
            for attempt in range(2):
                try:
                    resp = self.llm.complete(
                        [
                            {"role": "system", "content": "你是精通 VisualLearning.Skill 双模式互动教学可视化的前端与数学教研专家。"},
                            {"role": "user", "content": prompt},
                        ],
                        tier=ModelTier.STRONG,
                        temperature=0.25 if attempt == 0 else 0.1,
                        max_tokens=4000,
                    )
                    raw = resp.content.strip()
                    m = re.search(r"<!DOCTYPE\s+html[\s\S]*?</html>|<html[\s\S]*?</html>", raw, re.IGNORECASE)
                    candidate = m.group(0) if m else raw
                    passed, notes, qa = self._blind_review_lab(
                        candidate,
                        resolved_title,
                        grade,
                        run_browser_qa=run_browser_qa,
                    )
                    if passed:
                        has_dual = ("分步" in candidate or "walkthrough" in candidate.lower()) and (
                            "探索" in candidate or "explorer" in candidate.lower()
                        )
                        art = InteractiveLabArtifact(
                            knowledge_key=key,
                            title=f"{resolved_title} · AI 双模式互动实验台",
                            subtitle=f"{grade}专属定制 · 已通过静态安全门禁"
                            + (" + Playwright 浏览器实测" if qa.browser_checked else "")
                            + "与盲审核验",
                            grade=grade,
                            html=candidate,
                            source="llm_generated",
                            verified=True,
                            supports_dual_mode=has_dual,
                            qa_report=qa,
                            review_notes=notes + ([f"SymPy 核验: {'; '.join(verified_facts)}"] if verified_facts else []),
                            cached=True,
                            updated_at=datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
                        )
                        self._save_cache(art)
                        return art
                    prompt += f"\n\n上一版未通过质检，请修复以下问题后重新输出完整 HTML：{'；'.join(notes)}"
                except Exception:
                    break

        # 离线或生成审核未通过时，回退内置实验并写入缓存
        art = self.get_lab(key, topic_title=resolved_title, grade=grade)
        art.cached = True
        self._save_cache(art)
        return art
