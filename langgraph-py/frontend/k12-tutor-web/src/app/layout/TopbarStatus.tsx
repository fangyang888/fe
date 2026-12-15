import {
  Activity,
  Copy,
  Flame,
  Maximize2,
  Menu,
  MessageCircleQuestion,
  Minimize2,
  PanelLeftClose,
  PanelLeftOpen,
  Sparkles,
  Star,
  Volume2,
} from "lucide-react";
import { useLocation } from "react-router-dom";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/popover";
import { cn } from "@/lib/utils";
import { ROUTE_META } from "@/shared/config/subjects";
import { useSystemInfo } from "@/shared/hooks/useSystemInfo";
import { useOverlayStore } from "@/shared/stores/useOverlayStore";

function compactLlmLabel(raw: string): string {
  if (!raw) return "离线确定性引擎";
  if (raw.includes("离线")) return "离线引擎 · ¥0";
  const parts = raw.split("→").map((p) => p.trim());
  const first = parts[0].replace(/^智能路由：|^大模型模式：/, "").trim();
  const shortFirst = first.split("/").pop() || first;
  return parts.length > 1 ? `${shortFirst} (+兜底)` : shortFirst;
}

export function TopbarStatus({ onOpenMobileMenu }: { onOpenMobileMenu: () => void }) {
  const { pathname } = useLocation();
  const { data: info } = useSystemInfo();
  const openAskTutor = useOverlayStore((s) => s.openAskTutor);
  const sidebarCollapsed = useOverlayStore((s) => s.sidebarCollapsed);
  const focusMode = useOverlayStore((s) => s.focusMode);
  const toggleSidebar = useOverlayStore((s) => s.toggleSidebar);
  const toggleFocusMode = useOverlayStore((s) => s.toggleFocusMode);
  const baseRoute = "/" + (pathname.split("/")[1] || "lessons");
  const meta = ROUTE_META[baseRoute] || ROUTE_META["/lessons"];
  const gamif = info?.gamification;
  const sidebarHidden = sidebarCollapsed || focusMode;

  const copyLanUrl = async () => {
    const isLocal =
      window.location.hostname === "localhost" ||
      window.location.hostname === "127.0.0.1";
    let targetUrl = window.location.origin;
    if (isLocal && info?.lan_url) {
      try {
        const backendUrl = new URL(info.lan_url);
        targetUrl = `${backendUrl.protocol}//${backendUrl.hostname}:${window.location.port || backendUrl.port}`;
      } catch {
        targetUrl = info.lan_url;
      }
    }
    try {
      await navigator.clipboard.writeText(targetUrl);
      toast.success(`已复制局域网访问地址：${targetUrl}`);
    } catch {
      toast.info(`局域网访问地址：${targetUrl}`);
    }
  };

  return (
    <header
      className={cn(
        "sticky top-0 z-20 flex items-center justify-between gap-3 border-b border-slate-200/80 bg-white/90 px-4 backdrop-blur-md lg:px-5 transition-all",
        focusMode ? "py-2" : "py-2.5"
      )}
    >
      <div className="flex items-center gap-2.5 min-w-0">
        <Button
          variant="outline"
          size="icon"
          className="lg:hidden h-8 w-8 shrink-0"
          onClick={onOpenMobileMenu}
          aria-label="打开导航菜单"
        >
          <Menu className="h-4 w-4" />
        </Button>
        <Button
          variant={sidebarHidden ? "default" : "outline"}
          size="icon"
          className="hidden lg:inline-flex h-8 w-8 shrink-0"
          onClick={toggleSidebar}
          title={sidebarHidden ? "展开左侧主导航栏" : "隐藏左侧主导航栏，增大课堂区"}
          aria-label={sidebarHidden ? "展开左侧主导航栏" : "隐藏左侧主导航栏"}
        >
          {sidebarHidden ? (
            <PanelLeftOpen className="h-4 w-4" />
          ) : (
            <PanelLeftClose className="h-4 w-4" />
          )}
        </Button>
        <div className="min-w-0">
          <h1 className="truncate text-[15px] font-bold text-slate-900 lg:text-base">
            {meta.title}
          </h1>
          {!focusMode && (
            <p className="hidden truncate text-[11.5px] text-slate-500 sm:block">
              {meta.subtitle}
            </p>
          )}
        </div>
      </div>

      <div className="flex items-center gap-2 shrink-0">
        <Button
          variant={focusMode ? "amber" : "outline"}
          size="sm"
          onClick={toggleFocusMode}
          className="hidden sm:inline-flex text-xs h-8"
          title={focusMode ? "退出专注大屏模式 (Esc)" : "隐藏所有侧边栏，最大化课堂学习区"}
        >
          {focusMode ? (
            <>
              <Minimize2 className="h-3.5 w-3.5" />
              <span>退出大屏</span>
            </>
          ) : (
            <>
              <Maximize2 className="h-3.5 w-3.5 text-blue-600" />
              <span>专注大屏</span>
            </>
          )}
        </Button>

        {gamif && !focusMode && (
          <div
            className="hidden sm:inline-flex items-center gap-2 rounded-full border border-amber-200/80 bg-amber-50/80 px-2.5 py-1 text-[11.5px] font-bold text-amber-800"
            title={`Lv.${gamif.level} · 累计 ${gamif.total_xp} XP · 最高连胜 ${gamif.best_streak} 天`}
          >
            <span className="inline-flex items-center gap-0.5">
              <Flame className="h-3.5 w-3.5 text-orange-500" />
              {gamif.streak_days}天
            </span>
            <span className="inline-flex items-center gap-0.5">
              <Star className="h-3.5 w-3.5 text-amber-500" />
              {gamif.stars_count}
            </span>
          </div>
        )}

        <Button
          variant="teal"
          size="sm"
          onClick={() => openAskTutor({ route: pathname })}
          className="text-xs shadow-xs h-8"
          title="打开全局伴学侧边栏：随时提问、拍题与管理 L2 学习画像"
        >
          <MessageCircleQuestion className="h-3.5 w-3.5" />
          <span>随时问老师</span>
        </Button>

        {!focusMode && (
          <Button
            variant="outline"
            size="sm"
            onClick={copyLanUrl}
            className="hidden xl:inline-flex text-xs h-8"
            title="点击复制局域网直连地址（手机/iPad 可同网段访问）"
          >
            <Copy className="h-3.5 w-3.5 text-teal-600" />
            <span>局域网直连</span>
          </Button>
        )}

        {/* Provider & Telemetry Popover (reserved slot for /api/llm/stats) */}
        <Popover>
          <PopoverTrigger asChild>
            <button
              type="button"
              className="inline-flex items-center gap-1.5 rounded-full border border-blue-200/80 bg-blue-50/80 px-3 py-1.5 text-xs font-semibold text-blue-700 transition-colors hover:bg-blue-100/80 cursor-pointer max-w-[220px]"
            >
              <Sparkles className="h-3.5 w-3.5 shrink-0" />
              <span className="truncate">
                {info ? compactLlmLabel(info.llm_mode) : "连接后端中..."}
              </span>
            </button>
          </PopoverTrigger>
          <PopoverContent className="w-80 space-y-3 text-xs">
            <div className="flex items-center justify-between border-b border-slate-100 pb-2">
              <span className="font-bold text-slate-900 flex items-center gap-1.5">
                <Activity className="h-4 w-4 text-blue-600" />
                引擎与音频路由状态
              </span>
              <Badge variant={info?.tts_live ? "teal" : "secondary"}>
                {info?.tts_live ? "云端语音在线" : "离线兜底模式"}
              </Badge>
            </div>

            <div className="space-y-1.5">
              <div className="font-semibold text-slate-500">常规大模型引擎</div>
              <div className="rounded-lg bg-slate-50 p-2 text-slate-700 break-words">
                {info?.llm_mode || "未连接"}
              </div>
            </div>

            {info?.exam_llm_mode && (
              <div className="space-y-1.5">
                <div className="font-semibold text-slate-500">改题 / 出考卷引擎（谷歌优先 → 兜底）</div>
                <div className="rounded-lg bg-blue-50/70 border border-blue-100 p-2 text-blue-900 break-words">
                  {info.exam_llm_mode}
                </div>
              </div>
            )}

            <div className="space-y-1.5">
              <div className="font-semibold text-slate-500 flex items-center gap-1">
                <Volume2 className="h-3.5 w-3.5" /> 英语 / 微课配音
              </div>
              <div className="rounded-lg bg-slate-50 p-2 text-slate-700 break-words">
                {info?.tts_mode || "未连接"}
              </div>
            </div>

            {info?.audio_stats && (
              <div className="grid grid-cols-3 gap-2 pt-1">
                <div className="rounded-lg bg-teal-50/80 p-2 text-center">
                  <div className="text-sm font-bold text-teal-700">
                    {info.audio_stats.total_entries}
                  </div>
                  <div className="text-[11px] text-slate-500">缓存音频</div>
                </div>
                <div className="rounded-lg bg-blue-50/80 p-2 text-center">
                  <div className="text-sm font-bold text-blue-700">
                    {info.audio_stats.total_hits}
                  </div>
                  <div className="text-[11px] text-slate-500">命中次数</div>
                </div>
                <div className="rounded-lg bg-amber-50/80 p-2 text-center">
                  <div className="text-sm font-bold text-amber-700">
                    ¥{info.audio_stats.estimated_cost_rmb}
                  </div>
                  <div className="text-[11px] text-slate-500">估算费用</div>
                </div>
              </div>
            )}

            {info?.kb_stats && (
              <div className="border-t border-slate-100 pt-2 text-[11px] text-slate-500 space-y-1">
                <div>
                  📚 双库教材：{info.kb_stats.textbook_files} 册课本 ·{" "}
                  {info.kb_stats.concept_files} 份概念卡 ·{" "}
                  {info.kb_stats.total_chunks} 切片
                </div>
                {info.features && (
                  <div className="flex flex-wrap gap-1 pt-0.5">
                    <Badge variant="secondary" className="text-[10px]">
                      线路: {info.features.deploy_region === "cn" ? "国内百炼" : "海外/通用"}
                    </Badge>
                    <Badge variant={info.features.auth_enabled ? "teal" : "secondary"} className="text-[10px]">
                      {info.features.auth_enabled ? "🔒 账号鉴权已开" : "本地开放模式"}
                    </Badge>
                    {!info.features.allow_textbook_pages && (
                      <Badge variant="amber" className="text-[10px]">
                        版权模式(无扫描页)
                      </Badge>
                    )}
                  </div>
                )}
              </div>
            )}
          </PopoverContent>
        </Popover>
      </div>
    </header>
  );
}
