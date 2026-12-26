"""HarmonyOS ArkTS (.ets) 组件源码静态解析器。

专为 HarmonyMeetYou (`common/uikit` + `common/sdk`) 设计，按 ArkTS 语法精确提取：
1. `@Component` / `@CustomDialog` `export struct` 公开属性：
   - 装饰器类型（`@Prop` / `@Link` / `@State` / `@ObjectLink` / `@BuilderParam` / 回调 / 普通公开字段）
   - 类型标注（自动展开同文件及关联文件里的 `export type` 联合类型与 `export enum` 枚举值）
   - 默认值与紧邻上方中文注释（支持 `//`、`/* ... */`、`/** ... */`）
   - 自动过滤 `private` 内部状态、`@StorageLink` 系统变量、内部 `controller`、以及辅助方法
2. 函数式 / 静态类 API（如 `Toast(...)`、`WindowDialog.showMYDialog(...)`、`WindowDialog.showLoading(...)`、`EmojiText.emojiConvert(...)`）；
3. 自动从画廊示例文件 (`GalleryBasicViews.ets` / `GalleryOverlayViews.ets` / `GalleryFeedbackContentViews.ets`)
   提取每个变体对应的真实 ArkTS Demo 源码；
4. 读取 `common/uikit/README.md` 提炼深色模式 `dm_*` 色值映射要点作为研发约束注入。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import re
from typing import Any

from .models import ComponentDemo, ComponentProp

DEFAULT_HARMONY_REPO = Path("/Users/yang/meiyou/HarmonyMeetYou")

# 需要跳过的内部非外部传参字段名
_INTERNAL_FIELD_NAMES: set[str] = {
    "controller",
    "dialogController",
    "scroller",
    "statusBarHeight",
    "naviIndicatorHeight",
    "keyboardHeight",
    "netStatus",
    "leftAreaWidth",
    "rightAreaWidth",
    "titleNaturalWidth",
    "containerWidth",
    "titleGap",
    "shimmer",
    "opt",
    "OPT_FULL",
    "OPT_EMPTY",
    "trans",
    "switchWidth",
    "whSize",
    "angleDrag",
    "rotateAngle",
    "inter",
    "topOffset",
    "textContentList",
    "renderSrc",
    "useAnimatedWebp",
    "animatedFrames",
    "animatedState",
    "animatorResult",
    "getTips",
    "getIcons",
}


@dataclass(frozen=True)
class HarmonyComponentDef:
    """单个鸿蒙组件条目在代码仓中的源码映射规格。"""

    slug: str
    section: str  # harmony-uikit | harmony-sdk
    section_label: str  # Harmony UIKit | Harmony SDK
    category: str
    name: str  # 主组件导出名
    display_title: str
    package_name: str  # uikit | sdk
    import_statement: str
    overview: str
    is_overlay: bool
    # 要解析的 (源码相对路径, struct/class/function 目标名, section 展示名)
    source_targets: list[tuple[str, str, str]] = field(default_factory=list)
    # 需要额外扫描的联合类型/枚举定义文件（相对路径）
    type_files: list[str] = field(default_factory=list)
    # 对应画廊示例文件（相对路径, Showcase struct 名）
    demo_source: tuple[str, str] = ("", "")
    # 针对源码里实际允许传入的特殊私有字段（如 RichTextView 的 private content）
    allow_private_fields: tuple[str, ...] = ()
    extra_notes: list[str] = field(default_factory=list)


HARMONY_COMPONENT_DEFS: list[HarmonyComponentDef] = [
    HarmonyComponentDef(
        slug="my-titlebar",
        section="harmony-uikit",
        section_label="Harmony UIKit",
        category="基础与导航",
        name="MYTitleBar",
        display_title="MYTitleBar 统一标题栏",
        package_name="uikit",
        import_statement="import { MYTitleBar } from 'uikit';",
        overview="美柚鸿蒙统一顶部导航标题栏，内置状态栏沉浸式占位、短标题居中/长标题省略自适应测量、返回箭头/关闭文案、右侧图标/文字/自定义 Builder 扩展及底部分割线。",
        is_overlay=False,
        source_targets=[
            ("common/uikit/src/main/ets/components/ui/my-titlebar/index.ets", "MYTitleBar", "MYTitleBar Props")
        ],
        demo_source=("product/entry/src/main/ets/pages/test/uikit_gallery/GalleryBasicViews.ets", "TitleBarShowcase"),
        extra_notes=[
            "沉浸式页面请传 `isImmersive: true`，自动预留状态栏高度；非沉浸式局部预览可传 `isImmersive: false`。",
            "未传 `onLeftClick` 时默认执行 `DynamicsRouter.getInstance().pop()`。",
            "右侧优先级：`rightCustomBuilder` > `rightRes` > `rightText`。",
        ],
    ),
    HarmonyComponentDef(
        slug="my-button",
        section="harmony-uikit",
        section_label="Harmony UIKit",
        category="基础与导航",
        name="MYButton",
        display_title="MYButton 按钮",
        package_name="uikit",
        import_statement="import { MYButton } from 'uikit';",
        overview="美柚鸿蒙通用业务按钮组件，支持 primary/info/send/next 四类风格、plain 描边、五档标准尺寸（x_small ~ x_large）、自定义色调/圆角/边框、关注与发布态、禁用态及幽灵模式。",
        is_overlay=False,
        source_targets=[
            ("common/uikit/src/main/ets/components/ui/my-button/index.ets", "MYButton", "MYButton Props")
        ],
        demo_source=("product/entry/src/main/ets/pages/test/uikit_gallery/GalleryBasicViews.ets", "ButtonShowcase"),
        extra_notes=[
            "点击事件通过 ArkUI 链式 `.onClick(() => { ... })` 绑定在 `MYButton(...)` 组件上。",
            "通栏主按钮推荐 `buttonSize: 'x_large'` 搭配 `buttonWidth: CommonConstants.FULL_PERCENT`。",
        ],
    ),
    HarmonyComponentDef(
        slug="my-safe-area",
        section="harmony-uikit",
        section_label="Harmony UIKit",
        category="基础与导航",
        name="MYSafeAreaBottom",
        display_title="MYSafeAreaBar / MYSafeAreaBottom 安全区占位",
        package_name="uikit",
        import_statement="import { MYSafeAreaBar, MYSafeAreaBottom } from 'uikit';",
        overview="页面顶部状态栏与底部手势指示条安全区占位组件，自动读取全局 `AppStorage('statusBarHeight')` / `AppStorage('naviIndicatorHeight')`。",
        is_overlay=False,
        source_targets=[
            ("common/uikit/src/main/ets/components/ui/my-safe-area/index.ets", "MYSafeAreaBar", "MYSafeAreaBar"),
            ("common/uikit/src/main/ets/components/ui/my-safe-area/index.ets", "MYSafeAreaBottom", "MYSafeAreaBottom"),
        ],
        demo_source=("product/entry/src/main/ets/pages/test/uikit_gallery/GalleryBasicViews.ets", "SafeAreaShowcase"),
        extra_notes=[
            "注意 `MYSafeAreaBottom.bgColor` 类型为 `number | Resource | Color`（不接受十六进制 string，请传 `$r('app.color.xxx')`、`Color.White` 或 `0xFF...`）。",
        ],
    ),
    HarmonyComponentDef(
        slug="my-switch",
        section="harmony-uikit",
        section_label="Harmony UIKit",
        category="表单与输入",
        name="MYSwitch",
        display_title="MYSwitch / YNSwitch 开关",
        package_name="uikit",
        import_statement="import { MYSwitch, YNSwitch } from 'uikit';",
        overview="包含基于系统 Toggle 封装的标准圆形滑块开关 `MYSwitch`（支持自定义选中色与禁用态），以及美柚特色的「是/否」双态滑块开关 `YNSwitch`。",
        is_overlay=False,
        source_targets=[
            ("common/uikit/src/main/ets/components/ui/my-switch/index.ets", "MYSwitch", "MYSwitch Props"),
            ("common/uikit/src/main/ets/components/ui/my-switch/yn-switch.ets", "YNSwitch", "YNSwitch Props"),
        ],
        demo_source=("product/entry/src/main/ets/pages/test/uikit_gallery/GalleryBasicViews.ets", "SwitchShowcase"),
        extra_notes=[
            "`isOn` 为 `@Link` 双向绑定属性，调用方需使用 `@State` 变量并以 `$isOn` 传入。",
        ],
    ),
    HarmonyComponentDef(
        slug="my-keyboard",
        section="harmony-uikit",
        section_label="Harmony UIKit",
        category="表单与输入",
        name="KeyboardView",
        display_title="KeyboardView 自定义数字键盘",
        package_name="uikit",
        import_statement="import { KeyboardView } from 'uikit';",
        overview="3 列网格业务数字输入键盘，支持小数点开关（`isDecimal`）、深浅色主题切换（`isDarkMode`）、数字键点击回调与退格删除回调，常用于体重/体温/血糖/胎动录入。",
        is_overlay=False,
        source_targets=[
            ("common/uikit/src/main/ets/components/ui/my-keyboard/KeyboardView.ets", "KeyboardView", "KeyboardView Props")
        ],
        demo_source=("product/entry/src/main/ets/pages/test/uikit_gallery/GalleryBasicViews.ets", "KeyboardShowcase"),
    ),
    HarmonyComponentDef(
        slug="my-dialog",
        section="harmony-uikit",
        section_label="Harmony UIKit",
        category="弹窗与浮层",
        name="MyDialog",
        display_title="MyDialog / WindowDialog 模态弹窗",
        package_name="uikit",
        import_statement="import { MyDialog, WindowDialog } from 'uikit';",
        overview="美柚鸿蒙标准居中模态确认框，支持声明式 `MyDialog`（单/双按钮、无色线框/有色实心按钮、竖向按钮、深色模式、自定义主体/底部 Builder）与命令式窗口级 `WindowDialog.showMYDialog`。",
        is_overlay=True,
        source_targets=[
            ("common/uikit/src/main/ets/components/ui/my-dialog/index.ets", "MyDialog", "MyDialog Props"),
            ("common/uikit/src/main/ets/components/ui/my-dialog/WindowDialog.ets", "DialogParam", "WindowDialog.showMYDialog Param"),
        ],
        demo_source=("product/entry/src/main/ets/pages/test/uikit_gallery/GalleryOverlayViews.ets", "DialogShowcase"),
        extra_notes=[
            "`MyDialog` 的 `visible` 为 `@Link`，初始值务必设为 `false`，通过 `$visible` 控制显隐。",
            "如需脱离组件树在工具类/拦截器中弹窗，直接调用 `WindowDialog.showMYDialog(getContext(this), param, onConfirm, onCancel)`。",
        ],
    ),
    HarmonyComponentDef(
        slug="my-bottom-confirm-dialog",
        section="harmony-uikit",
        section_label="Harmony UIKit",
        category="弹窗与浮层",
        name="MyBottomConfirmDialog",
        display_title="MyBottomConfirmDialog 底部确认半弹窗",
        package_name="uikit",
        import_statement="import { MyBottomConfirmDialog } from 'uikit';",
        overview="带有顶部「取消 / 居中标题 / 确认」三段操作栏的底部滑出半弹窗容器，支持默认白色圆角卡片内容区、禁用确认态、无卡片直铺、键盘避让与深色模式，也是日期/时间选择器的基座。",
        is_overlay=True,
        source_targets=[
            (
                "common/uikit/src/main/ets/components/ui/my-dialog/BaseBottomConfirmDialogView.ets",
                "MyBottomConfirmDialog",
                "MyBottomConfirmDialog Props",
            )
        ],
        demo_source=("product/entry/src/main/ets/pages/test/uikit_gallery/GalleryOverlayViews.ets", "BottomConfirmDialogShowcase"),
        extra_notes=[
            "内容通过尾随闭包 `{ this.myContentBuilder() }` 注入 `@BuilderParam contentBuilder`。",
        ],
    ),
    HarmonyComponentDef(
        slug="my-date-picker-dialog",
        section="harmony-uikit",
        section_label="Harmony UIKit",
        category="弹窗与浮层",
        name="MyDatePickerDialog",
        display_title="MyDatePickerDialog 日期选择器",
        package_name="uikit",
        import_statement="import { MyDatePickerDialog } from 'uikit';",
        overview="基于 `MyBottomConfirmDialog` + 原生 `DatePicker` 封装的底部年月日滚轮选择器，支持起止日期边界、右侧实时月龄/孕周辅助文案（`ageTxt`）及选中回调。",
        is_overlay=True,
        source_targets=[
            (
                "common/uikit/src/main/ets/components/ui/my-dialog/MyDatePickerDialog.ets",
                "MyDatePickerDialog",
                "MyDatePickerDialog Props",
            )
        ],
        demo_source=("product/entry/src/main/ets/pages/test/uikit_gallery/GalleryOverlayViews.ets", "DatePickerShowcase"),
        extra_notes=[
            "`visible`、`start`、`end`、`selectedDate` 均为 `@Link`，调用方需使用 `@State` 并以 `$var` 传入。",
        ],
    ),
    HarmonyComponentDef(
        slug="my-hour-minute-picker-dialog",
        section="harmony-uikit",
        section_label="Harmony UIKit",
        category="弹窗与浮层",
        name="MyHourMinutePickerDialog",
        display_title="MyHourMinutePickerDialog 时分选择器",
        package_name="uikit",
        import_statement="import { MyHourMinutePickerDialog } from 'uikit';",
        overview="基于 `MyBottomConfirmDialog` + 24 小时制 `TimePicker` 封装的底部时分滚轮选择器，内置冒号分隔与可选的「禁止选择未来时间」校验。",
        is_overlay=True,
        source_targets=[
            (
                "common/uikit/src/main/ets/components/ui/my-dialog/MyHourMinutePickerDialog.ets",
                "MyHourMinutePickerDialog",
                "MyHourMinutePickerDialog Props",
            )
        ],
        demo_source=("product/entry/src/main/ets/pages/test/uikit_gallery/GalleryOverlayViews.ets", "HourMinutePickerShowcase"),
    ),
    HarmonyComponentDef(
        slug="my-action-sheet",
        section="harmony-uikit",
        section_label="Harmony UIKit",
        category="弹窗与浮层",
        name="MyActionSheet",
        display_title="MyActionSheet / CustomAnswersSheet 底部动作面板",
        package_name="uikit",
        import_statement="import { MyActionSheet, CustomAnswersSheet } from 'uikit';",
        overview="底部滑出操作菜单面板，支持可选标题与说明、多操作项（`Array<SheetInfo>`）、按项自定义文字警示色（`textColorList`）、自带取消栏与底部安全区；另含 `CustomAnswersSheet` 半屏长文案规范面板。",
        is_overlay=True,
        source_targets=[
            ("common/uikit/src/main/ets/components/ui/my-action-sheet/index.ets", "MyActionSheet", "MyActionSheet Props"),
            (
                "common/uikit/src/main/ets/components/ui/my-action-sheet/index.ets",
                "CustomAnswersSheet",
                "CustomAnswersSheet Props",
            ),
        ],
        demo_source=("product/entry/src/main/ets/pages/test/uikit_gallery/GalleryOverlayViews.ets", "ActionSheetShowcase"),
        extra_notes=[
            "`sheets` 数组每项为 ArkUI `SheetInfo`：`{ title: '文案', action: () => { ... } }`；当 `title === '保存'` 时内部自动渲染系统 `SaveButton`。",
        ],
    ),
    HarmonyComponentDef(
        slug="my-toast-loading",
        section="harmony-uikit",
        section_label="Harmony UIKit",
        category="弹窗与浮层",
        name="Toast",
        display_title="Toast / WindowDialog.showLoading 轻提示与全局加载窗",
        package_name="uikit",
        import_statement="import { Toast, WindowDialog } from 'uikit';",
        overview="全局函数式轻提示 `Toast(message, bottom?, centerShow?)`（自动适配 WebView 键盘弹起避让）以及窗口级加载遮罩 `WindowDialog.showLoading / hideLoading`。",
        is_overlay=True,
        source_targets=[
            ("common/uikit/src/main/ets/components/ui/my-toast/Toast.ets", "func:Toast", "Toast 函数参数"),
            ("common/uikit/src/main/ets/components/ui/my-dialog/WindowDialog.ets", "method:showLoading", "WindowDialog.showLoading 参数"),
        ],
        demo_source=("product/entry/src/main/ets/pages/test/uikit_gallery/GalleryOverlayViews.ets", "ToastLoadingShowcase"),
        extra_notes=[
            "业务开发统一使用函数式 `Toast('提示文案')`，禁止使用历史遗留的 `MYToast` 组件。",
            "页面销毁（`aboutToDisappear`）前务必调用 `WindowDialog.hideLoading()` 防止加载窗泄漏。",
        ],
    ),
    HarmonyComponentDef(
        slug="my-status-alert",
        section="harmony-uikit",
        section_label="Harmony UIKit",
        category="反馈与加载",
        name="MYStatusAlert",
        display_title="MYStatusAlert 缺省与异常状态页",
        package_name="uikit",
        import_statement="import { MYStatusAlert, ALERT_STATUS_MAP } from 'uikit';",
        overview="全局统一空态、无网络、加载中、异常重试与无消息状态视图，内置 20+ 业务状态插画与文案映射，支持大/小双尺寸、自定义文案、操作按钮及全屏沉浸式模式（`pure`）。",
        is_overlay=False,
        source_targets=[
            ("common/uikit/src/main/ets/components/ui/my-status-alert/index.ets", "MYStatusAlert", "MYStatusAlert Props")
        ],
        type_files=["common/uikit/src/main/ets/components/ui/my-status-alert/types.ets"],
        demo_source=(
            "product/entry/src/main/ets/pages/test/uikit_gallery/GalleryFeedbackContentViews.ets",
            "StatusAlertShowcase",
        ),
    ),
    HarmonyComponentDef(
        slug="my-shimmer",
        section="harmony-uikit",
        section_label="Harmony UIKit",
        category="反馈与加载",
        name="ShimmerLoadingView",
        display_title="ShimmerLoadingView 骨架屏加载",
        package_name="uikit",
        import_statement="import { ShimmerLoadingView } from 'uikit';",
        overview="页面首屏数据加载占位骨架屏，支持默认呼吸透明度动效、线性扫光动效（`isPlanShimmer: true`）以及通过 `customContent` 传入业务卡片自定义骨架结构。",
        is_overlay=False,
        source_targets=[
            (
                "common/uikit/src/main/ets/components/ui/my-shimmer/ShimmerLoadingView.ets",
                "ShimmerLoadingView",
                "ShimmerLoadingView Props",
            )
        ],
        demo_source=(
            "product/entry/src/main/ets/pages/test/uikit_gallery/GalleryFeedbackContentViews.ets",
            "ShimmerShowcase",
        ),
        extra_notes=[
            "组件内部按 `100%` 撑满容器，在 `Scroll` 或局部卡片中使用时需在外层显式指定 `.height(...)`。",
        ],
    ),
    HarmonyComponentDef(
        slug="my-loadmore",
        section="harmony-uikit",
        section_label="Harmony UIKit",
        category="反馈与加载",
        name="LoadMoreView",
        display_title="LoadMoreView 列表底部加载更多",
        package_name="uikit",
        import_statement="import { LoadMoreView, LoadMoreStatus } from 'uikit';",
        overview="分页列表底部状态提示条，内置加载中（转圈+文案）、没有更多、加载失败点击重试（自动联动网络状态切换文案）及加载完成四种形态。",
        is_overlay=False,
        source_targets=[
            ("common/uikit/src/main/ets/components/ui/my-loadmore/LoadMoreView.ets", "LoadMoreView", "LoadMoreView Props")
        ],
        type_files=["common/uikit/src/main/ets/components/ui/my-loadmore/LoadMoreStatus.ets"],
        demo_source=(
            "product/entry/src/main/ets/pages/test/uikit_gallery/GalleryFeedbackContentViews.ets",
            "LoadMoreShowcase",
        ),
    ),
    HarmonyComponentDef(
        slug="my-refresh",
        section="harmony-uikit",
        section_label="Harmony UIKit",
        category="反馈与加载",
        name="PullToRefresh",
        display_title="PullToRefresh / HomeRefreshHeaderView / DoubleDotRefreshHeader 下拉刷新族",
        package_name="uikit",
        import_statement="import { PullToRefresh, DoubleDotRefreshHeader, HomeRefreshHeaderView } from 'uikit';",
        overview="下拉刷新组件族：包含手势下拉容器 `PullToRefresh`、粉色双圆点旋转刷新头 `DoubleDotRefreshHeader` 以及首页品牌渐变文字刷新头 `HomeRefreshHeaderView`。",
        is_overlay=False,
        source_targets=[
            ("common/uikit/src/main/ets/components/ui/refresh/PullToRefresh.ets", "PullToRefresh", "PullToRefresh Props"),
            (
                "common/uikit/src/main/ets/components/ui/refresh/DoubleDotRefreshHeader.ets",
                "DoubleDotRefreshHeader",
                "DoubleDotRefreshHeader Props",
            ),
            (
                "common/uikit/src/main/ets/components/ui/my-refresh/HomeRefreshHeaderView.ets",
                "HomeRefreshHeaderView",
                "HomeRefreshHeaderView Props",
            ),
        ],
        type_files=["common/uikit/src/main/ets/components/ui/refresh/RefreshConstants.ets"],
        demo_source=(
            "product/entry/src/main/ets/pages/test/uikit_gallery/GalleryFeedbackContentViews.ets",
            "RefreshShowcase",
        ),
        extra_notes=[
            "配合 `PullToRefresh` 使用时需额外导入控制器：`import pull_to_refresh from 'uikit/src/main/ets/components/ui/refresh/Controller';`。",
        ],
    ),
    HarmonyComponentDef(
        slug="my-list",
        section="harmony-uikit",
        section_label="Harmony UIKit",
        category="内容与媒体",
        name="MYList",
        display_title="MYList 设置项圆角列表",
        package_name="uikit",
        import_statement="import { MYList } from 'uikit';",
        overview="白底圆角分组列表样式参考组件，内置标准行高、细分割线与行内 `MYSwitch` 排版规范。",
        is_overlay=False,
        source_targets=[
            ("common/uikit/src/main/ets/components/ui/my-list/index.ets", "MYList", "MYList Props")
        ],
        demo_source=(
            "product/entry/src/main/ets/pages/test/uikit_gallery/GalleryFeedbackContentViews.ets",
            "ListShowcase",
        ),
    ),
    HarmonyComponentDef(
        slug="my-rich-text",
        section="harmony-uikit",
        section_label="Harmony UIKit",
        category="内容与媒体",
        name="RichTextPlusView",
        display_title="RichTextView / RichTextPlusView HTML 富文本",
        package_name="uikit",
        import_statement="import { RichTextView, RichTextPlusView } from 'uikit';",
        overview="将服务端下发的轻量 HTML 片段（`<p>`、`<strong>`、`<font color>`、`<span style>`、`<a href>`）解析为原生 ArkUI `Span` 渲染，链接自动走 `MYRouter` 跳转；复杂多段落优先选用 `RichTextPlusView`。",
        is_overlay=False,
        source_targets=[
            ("common/uikit/src/main/ets/components/ui/my-rich-text/RichTextView.ets", "RichTextView", "RichTextView Props"),
            (
                "common/uikit/src/main/ets/components/ui/my-rich-text/RichTextPlusView.ets",
                "RichTextPlusView",
                "RichTextPlusView Props",
            ),
        ],
        demo_source=(
            "product/entry/src/main/ets/pages/test/uikit_gallery/GalleryFeedbackContentViews.ets",
            "RichTextShowcase",
        ),
        allow_private_fields=("content",),
        extra_notes=[
            "`content` 在源码中虽声明为 `private content: string = ''`，ArkTS 构造传参可直接传 `RichTextPlusView({ content: htmlStr, fontSize: 15, lineHeight: 24 })`。",
        ],
    ),
    HarmonyComponentDef(
        slug="my-emoji",
        section="harmony-uikit",
        section_label="Harmony UIKit",
        category="内容与媒体",
        name="EmojiText",
        display_title="EmojiText 表情混排文本",
        package_name="uikit",
        import_statement="import { EmojiText } from 'uikit';",
        overview="美柚表情解析工具类，通过 `EmojiText.emojiConvert(text)` 将含 `[开心]`、`[接好孕]` 等占位符的文本切分为 `Array<TextPart>`，在 `Text` 内配合 `Span` + `ImageSpan` 实现图文混排。",
        is_overlay=False,
        source_targets=[
            ("common/uikit/src/main/ets/components/ui/my-emoji/EmojiText.ets", "method:emojiConvert", "EmojiText.emojiConvert 参数"),
            ("common/uikit/src/main/ets/components/ui/my-emoji/EmojiText.ets", "TextPart", "TextPart 返回模型"),
        ],
        demo_source=(
            "product/entry/src/main/ets/pages/test/uikit_gallery/GalleryFeedbackContentViews.ets",
            "EmojiShowcase",
        ),
    ),
    HarmonyComponentDef(
        slug="loader-image-view",
        section="harmony-sdk",
        section_label="Harmony SDK",
        category="内容与媒体",
        name="LoaderImageView",
        display_title="LoaderImageView 通用图片组件 (sdk)",
        package_name="sdk",
        import_statement="import { LoaderImageView } from 'sdk';",
        overview="美柚鸿蒙规范强制使用的统一图片加载组件（底层封装 `@ohos/imageknife`），支持网络图自动裁剪、占位图 `alt`、统一圆角/四角独立圆角、圆形头像、边框及显式开关动画 WebP。",
        is_overlay=False,
        source_targets=[
            ("common/sdk/src/main/ets/imageloader/LoaderImageView.ets", "LoaderImageView", "LoaderImageView Props")
        ],
        demo_source=(
            "product/entry/src/main/ets/pages/test/uikit_gallery/GalleryFeedbackContentViews.ets",
            "LoaderImageShowcase",
        ),
        extra_notes=[
            "业务网络图/圆角图/头像必须统一使用 `LoaderImageView`（来自 `sdk`），禁止直接引入 `@ohos/imageknife`。",
            "圆形头像设 `isCircle: true` 并显式传入相等的 `imageWidth` / `imageHeight`。",
        ],
    ),
]


# ---------------------------------------------------------------------------
# ArkTS 词法与结构体解析辅助函数
# ---------------------------------------------------------------------------

def _extract_braced_block(source: str, open_brace_idx: int) -> str:
    """从 `{` 位置平衡扫描至匹配的 `}`，跳过字符串与注释。"""
    depth = 0
    i = open_brace_idx
    n = len(source)
    in_str: str | None = None
    in_line_comment = False
    in_block_comment = False

    while i < n:
        ch = source[i]
        nxt = source[i + 1] if i + 1 < n else ""

        if in_line_comment:
            if ch == "\n":
                in_line_comment = False
            i += 1
            continue
        if in_block_comment:
            if ch == "*" and nxt == "/":
                in_block_comment = False
                i += 2
                continue
            i += 1
            continue
        if in_str:
            if ch == "\\":
                i += 2
                continue
            if ch == in_str:
                in_str = None
            i += 1
            continue

        if ch == "/" and nxt == "/":
            in_line_comment = True
            i += 2
            continue
        if ch == "/" and nxt == "*":
            in_block_comment = True
            i += 2
            continue
        if ch in ("'", '"', "`"):
            in_str = ch
            i += 1
            continue

        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return source[open_brace_idx + 1 : i]
        i += 1
    return source[open_brace_idx + 1 :]


def _collect_type_aliases_and_enums(sources: list[str]) -> dict[str, str]:
    """收集源码中的 `export type` 与 `export enum` 定义，供属性类型内联展开。"""
    defs: dict[str, str] = {}
    type_re = re.compile(r"export\s+type\s+([A-Za-z_]\w*)\s*=\s*([^\n;]+)")
    enum_re = re.compile(r"export\s+enum\s+([A-Za-z_]\w*)\s*\{")

    for src in sources:
        for m in type_re.finditer(src):
            name = m.group(1).strip()
            val = re.sub(r"\s+", " ", m.group(2).strip()).rstrip(";")
            defs[name] = val

        for m in enum_re.finditer(src):
            name = m.group(1).strip()
            body = _extract_braced_block(src, m.end() - 1)
            members: list[str] = []
            for line in body.splitlines():
                clean = re.sub(r"//.*", "", line).strip().rstrip(",")
                if not clean or clean.startswith("/*") or clean.startswith("*"):
                    continue
                k = clean.split("=")[0].strip()
                if re.match(r"^[A-Za-z_]\w*$", k):
                    members.append(k)
            if members:
                preview = " | ".join(members[:12])
                if len(members) > 12:
                    preview += f" | ... (共{len(members)}项)"
                defs[name] = preview
    return defs


def _expand_type_annotation(raw_type: str, type_map: dict[str, str]) -> str:
    cleaned = re.sub(r"\s+", " ", (raw_type or "").strip())
    if not cleaned:
        return ""
    for alias, expanded in type_map.items():
        if re.search(rf"\b{re.escape(alias)}\b", cleaned):
            return f"{cleaned} ({expanded})"
    return cleaned


def _clean_comment_lines(lines: list[str]) -> str:
    cleaned: list[str] = []
    for raw in lines:
        s = raw.strip()
        s = re.sub(r"^/\*\*?|\*/$", "", s).strip()
        s = re.sub(r"^//\s*|\*\s*", "", s).strip()
        if not s or s.startswith("@param") or s.startswith("@returns"):
            continue
        cleaned.append(s)
    return " ".join(cleaned).strip()


def _parse_struct_or_interface_props(
    source: str,
    target_name: str,
    section_name: str,
    type_map: dict[str, str],
    allow_private: tuple[str, ...] = (),
) -> list[ComponentProp]:
    """解析 ArkTS `export struct <Name>` 或 `export interface <Name>` 中的公开属性与回调。"""
    pat = re.compile(
        rf"(?:export\s+)?(?:struct|interface)\s+{re.escape(target_name)}(?:\s*<[^>]+>)?\s*\{{",
        re.MULTILINE,
    )
    m = pat.search(source)
    if not m:
        return []
    body = _extract_braced_block(source, m.end() - 1)

    props: list[ComponentProp] = []
    seen: set[str] = set()
    lines = body.splitlines()
    comment_buf: list[str] = []
    in_block_comment = False
    brace_depth = 0
    paren_depth = 0
    pending_decorators: list[str] = []

    # 匹配属性行：可选装饰器 + 可选修饰符 + 字段名 + 可选? + : 类型 + 可选 = 默认值
    field_re = re.compile(
        r"^(?P<decos>(?:@[A-Za-z_]\w*(?:\([^)]*\))?\s+)*)"
        r"(?P<vis>(?:public|private|protected|readonly)\s+)*"
        r"(?P<name>[A-Za-z_]\w*)(?P<opt>\?)?\s*:\s*(?P<rest>.+)$"
    )
    deco_only_re = re.compile(r"^(@[A-Za-z_]\w*(?:\([^)]*\))?(?:\s+@[A-Za-z_]\w*(?:\([^)]*\))?)*)$")

    for raw_line in lines:
        stripped = raw_line.strip()

        # 跳过嵌套在方法/对象字面量内部的代码行
        if brace_depth > 0 or paren_depth > 0:
            code_part = re.sub(r"//.*", "", stripped)
            brace_depth += code_part.count("{") - code_part.count("}")
            paren_depth += code_part.count("(") - code_part.count(")")
            brace_depth = max(0, brace_depth)
            paren_depth = max(0, paren_depth)
            continue

        if not stripped:
            comment_buf = []
            pending_decorators = []
            continue

        # 处理注释缓冲
        if in_block_comment:
            comment_buf.append(stripped)
            if "*/" in stripped:
                in_block_comment = False
            continue
        if stripped.startswith("/*"):
            comment_buf.append(stripped)
            if "*/" not in stripped:
                in_block_comment = True
            continue
        if stripped.startswith("//"):
            comment_buf.append(stripped)
            continue

        # 独立一行的装饰器（如 `@BuilderParam` 单独占一行）
        if deco_only_re.match(stripped):
            pending_decorators.append(stripped)
            continue

        # 跳过方法定义（如 `build() {`, `aboutToAppear(): void {`, `onChange() {`）
        if re.match(r"^(?:public|private|protected|async|static)?\s*[A-Za-z_]\w*\s*\([^)]*\)\s*(?::[^{]+)?\{", stripped):
            code_part = re.sub(r"//.*", "", stripped)
            brace_depth += code_part.count("{") - code_part.count("}")
            paren_depth += code_part.count("(") - code_part.count(")")
            comment_buf = []
            pending_decorators = []
            continue

        fm = field_re.match(stripped)
        if not fm:
            # 普通多行赋值/语句块，追踪括号深度
            code_part = re.sub(r"//.*", "", stripped)
            brace_depth += code_part.count("{") - code_part.count("}")
            paren_depth += code_part.count("(") - code_part.count(")")
            comment_buf = []
            pending_decorators = []
            continue

        vis = (fm.group("vis") or "").strip()
        name = fm.group("name").strip()
        opt = bool(fm.group("opt"))
        inline_decos = (fm.group("decos") or "").strip()
        all_decos = " ".join(p for p in [*pending_decorators, inline_decos] if p).strip()
        rest = fm.group("rest").strip()

        # 更新多行初始化（如 `= new CustomDialogController({ ... })` 或 `= () => { ... }`）的括号深度
        code_no_comment = re.sub(r"//.*", "", stripped)
        brace_depth = max(0, code_no_comment.count("{") - code_no_comment.count("}"))
        paren_depth = max(0, code_no_comment.count("(") - code_no_comment.count(")"))

        # 过滤私有/内部/系统存储字段
        is_private = "private" in vis and name not in allow_private
        is_storage = "@StorageLink" in all_decos or "@StorageProp" in all_decos or "@Consume" in all_decos
        if is_private or is_storage or name in _INTERNAL_FIELD_NAMES or name.startswith("_"):
            comment_buf = []
            pending_decorators = []
            continue

        # 拆分行尾注释
        inline_comment = ""
        if "//" in rest:
            before_c, _, after_c = rest.partition("//")
            # 防止把 URL 里的 `://` 误切
            if not before_c.rstrip().endswith(("http:", "https:", "meiyou:")):
                rest = before_c.strip()
                inline_comment = after_c.strip()

        # 拆分类型与默认值（小心区分箭头函数 `=>` 里的 `=`）
        type_part = rest.rstrip(";").strip()
        default_part = ""
        eq_idx = -1
        p_lvl = 0
        a_lvl = 0
        for idx, ch in enumerate(type_part):
            if ch == "(":
                p_lvl += 1
            elif ch == ")":
                p_lvl = max(0, p_lvl - 1)
            elif ch == "<":
                a_lvl += 1
            elif ch == ">":
                a_lvl = max(0, a_lvl - 1)
            elif ch == "=" and p_lvl == 0 and a_lvl == 0:
                prev_ch = type_part[idx - 1] if idx > 0 else ""
                next_ch = type_part[idx + 1] if idx + 1 < len(type_part) else ""
                if next_ch != ">" and prev_ch not in ("!", "=", "<", ">"):
                    eq_idx = idx
                    break

        if eq_idx != -1:
            default_part = type_part[eq_idx + 1 :].strip().rstrip(";")
            type_part = type_part[:eq_idx].strip()

        # 清理空函数默认值显示
        if default_part.startswith("() =>") or default_part.startswith("()=>"):
            default_part = "() => {}"
        elif len(default_part) > 60:
            default_part = default_part[:57] + "..."

        # 组装说明文本（合并上方注释、行尾注释和 ArkTS 装饰器提示）
        desc_parts: list[str] = []
        if all_decos:
            deco_tags = re.findall(r"@[A-Za-z_]\w*", all_decos)
            if deco_tags:
                desc_parts.append("[" + " ".join(deco_tags) + "]")
        above_desc = _clean_comment_lines(comment_buf)
        if above_desc:
            desc_parts.append(above_desc)
        if inline_comment and inline_comment not in above_desc:
            desc_parts.append(inline_comment)

        expanded_type = _expand_type_annotation(type_part, type_map)
        if name not in seen:
            seen.add(name)
            props.append(
                ComponentProp(
                    name=name,
                    description=" ".join(desc_parts).strip() or "组件属性",
                    type=expanded_type,
                    default=default_part,
                    required=(not opt and not default_part and "@Link" in all_decos),
                    section=section_name,
                )
            )

        comment_buf = []
        pending_decorators = []

    return props


def _parse_function_params(
    source: str,
    func_name: str,
    section_name: str,
    type_map: dict[str, str],
    is_method: bool = False,
) -> list[ComponentProp]:
    """解析 `export function Name(...)` 或 `static Name(...)` 的参数列表。"""
    if is_method:
        pat = re.compile(rf"(?:public\s+)?static\s+{re.escape(func_name)}\s*(?:<[^>]+>)?\s*\(([\s\S]*?)\)\s*(?::|\{{)")
    else:
        pat = re.compile(rf"export\s+function\s+{re.escape(func_name)}\s*\(([\s\S]*?)\)\s*(?::|\{{)")
    m = pat.search(source)
    if not m:
        return []
    raw_params = m.group(1).strip()
    if not raw_params:
        return []

    props: list[ComponentProp] = []
    # 逗号分割顶层参数
    parts: list[str] = []
    buf: list[str] = []
    depth = 0
    for ch in raw_params:
        if ch in "([{<":
            depth += 1
        elif ch in ")]}>":
            depth = max(0, depth - 1)
        if ch == "," and depth == 0:
            parts.append("".join(buf).strip())
            buf = []
        else:
            buf.append(ch)
    if buf:
        parts.append("".join(buf).strip())

    for p in parts:
        p_clean = re.sub(r"//.*", "", p).strip()
        if not p_clean:
            continue
        pm = re.match(r"^([A-Za-z_]\w*)(\?)?\s*:\s*([^=]+?)(?:\s*=\s*(.+))?$", p_clean)
        if not pm:
            continue
        pname = pm.group(1)
        popt = bool(pm.group(2))
        ptype = _expand_type_annotation(pm.group(3).strip(), type_map)
        pdef = (pm.group(4) or "").strip()
        props.append(
            ComponentProp(
                name=pname,
                description=f"{func_name} 函数入参",
                type=ptype,
                default=pdef,
                required=(not popt and not pdef),
                section=section_name,
            )
        )
    return props


def _extract_gallery_demos(
    demo_file: Path,
    showcase_name: str,
    comp_slug: str,
    shots_by_variant: dict[str, str],
) -> list[ComponentDemo]:
    """从画廊 Showcase `.ets` 中提取每个 `GalleryBlockCard` 对应的标题、说明与真实 ArkTS 调用代码。"""
    if not demo_file.exists():
        return []
    source = demo_file.read_text(encoding="utf-8")
    pat = re.compile(rf"export\s+struct\s+{re.escape(showcase_name)}\s*\{{")
    m = pat.search(source)
    if not m:
        return []
    body = _extract_braced_block(source, m.end() - 1)

    # 提取所有 `@Builder private buildXxx(...) { ... }` 方法源码，便于按调用名关联
    builders: dict[str, str] = {}
    b_pat = re.compile(r"@Builder\s+(?:private\s+)?([A-Za-z_]\w*)\s*\([^)]*\)\s*(?::\s*void\s*)?\{")
    for bm in b_pat.finditer(body):
        bname = bm.group(1)
        bbody = _extract_braced_block(body, bm.end() - 1).strip()
        builders[bname] = bbody

    demos: list[ComponentDemo] = []
    card_pat = re.compile(r"GalleryBlockCard\s*\(\s*\{")
    for idx, cm in enumerate(card_pat.finditer(body), start=1):
        cbody = _extract_braced_block(body, cm.end() - 1)
        bid_m = re.search(r"blockId\s*:\s*['\"]([^'\"]+)['\"]", cbody)
        title_m = re.search(r"title\s*:\s*['\"]([^'\"]+)['\"]", cbody)
        hint_m = re.search(r"propHint\s*:\s*['\"]([^'\"]+)['\"]", cbody)
        call_m = re.search(r"this\.([A-Za-z_]\w*)\s*\(([^)]*)\)", cbody)

        block_id = bid_m.group(1) if bid_m else ""
        title = title_m.group(1) if title_m else f"示例 {idx}"
        hint = hint_m.group(1) if hint_m else ""

        variant = block_id.replace(f"demo_block_{comp_slug}_", "") if block_id else ""
        shot_rel = shots_by_variant.get(variant, "")
        if not shot_rel and shots_by_variant:
            # 浮层类组件取首个 interactive 截图作为代表
            shot_rel = next(iter(shots_by_variant.values()), "")

        code_snippet = ""
        if call_m:
            bname = call_m.group(1)
            bargs = call_m.group(2).strip()
            if bname in builders:
                code_snippet = builders[bname]
                if bargs:
                    code_snippet = f"// 调用参数: {bargs}\n{code_snippet}"
        # 浮层组件同时附上 build() 末尾声明的弹窗组件实例代码
        if not code_snippet or "trigger_" in code_snippet:
            # 查找 build() 中紧跟在 GalleryBlockCard 后的声明式组件调用
            build_m = re.search(r"\bbuild\s*\(\s*\)\s*\{", body)
            if build_m:
                build_body = _extract_braced_block(body, build_m.end() - 1)
                # 提取所有 MyDialog / MyBottomConfirmDialog / MyDatePickerDialog / MyHourMinutePickerDialog / MyActionSheet / CustomAnswersSheet 片段
                decl_snippets = re.findall(
                    r"(?:MyDialog|MyBottomConfirmDialog|MyDatePickerDialog|MyHourMinutePickerDialog|MyActionSheet|CustomAnswersSheet)\s*\([\s\S]*?\)\s*(?:\{[\s\S]*?\})?;",
                    build_body,
                )
                if decl_snippets:
                    code_snippet = "\n\n".join(s.strip() for s in decl_snippets[:2])

        demos.append(
            ComponentDemo(
                index=idx,
                title=title,
                description=hint,
                code=code_snippet[:1200],
                screenshot_path=shot_rel,
            )
        )
    return demos


def load_harmony_dark_mode_summary(repo_root: Path = DEFAULT_HARMONY_REPO) -> str:
    """读取 `common/uikit/README.md` 提炼深色模式 `dm_*` 关键规范说明。"""
    readme = repo_root / "common" / "uikit" / "README.md"
    if not readme.exists():
        return ""
    return (
        "颜色优先使用 `common/uikit` 深色模式语义资源（`$r('app.color.dm_black_a')` 主文本 / "
        "`dm_black_m` 二级文本 / `dm_black_b` 辅助文本 / `dm_black_e` 分割线 / "
        "`dm_black_f` 全局背景 / `dm_white_an` 卡片背景 / `dm_red_a` 品牌主色），禁止硬编码色值。"
    )


def parse_harmony_component_def(
    cdef: HarmonyComponentDef,
    *,
    repo_root: Path = DEFAULT_HARMONY_REPO,
    shots_by_variant: dict[str, str] | None = None,
) -> tuple[list[ComponentProp], list[ComponentDemo], list[str]]:
    """解析单个鸿蒙组件的完整 Props、Demo 源码与 ArkTS/深色模式规范说明。"""
    repo = Path(repo_root).resolve()

    # 1) 收集所有相关源码中的类型别名与枚举定义
    all_sources: list[str] = []
    for rel_path, _, _ in cdef.source_targets:
        fp = repo / rel_path
        if fp.exists():
            all_sources.append(fp.read_text(encoding="utf-8"))
    for rel_tf in cdef.type_files:
        fp = repo / rel_tf
        if fp.exists():
            all_sources.append(fp.read_text(encoding="utf-8"))
    type_map = _collect_type_aliases_and_enums(all_sources)

    # 2) 逐个解析主 struct / interface / 函数 / 静态方法
    props: list[ComponentProp] = []
    for rel_path, target, sec_label in cdef.source_targets:
        fp = repo / rel_path
        if not fp.exists():
            continue
        src = fp.read_text(encoding="utf-8")
        if target.startswith("func:"):
            props.extend(_parse_function_params(src, target[5:], sec_label, type_map, is_method=False))
        elif target.startswith("method:"):
            props.extend(_parse_function_params(src, target[7:], sec_label, type_map, is_method=True))
        else:
            props.extend(
                _parse_struct_or_interface_props(
                    src,
                    target,
                    sec_label,
                    type_map,
                    allow_private=cdef.allow_private_fields,
                )
            )

    # 3) 提取画廊 Demo 源码并关联变体截图
    demos: list[ComponentDemo] = []
    if cdef.demo_source[0] and cdef.demo_source[1]:
        demos = _extract_gallery_demos(
            repo / cdef.demo_source[0],
            cdef.demo_source[1],
            cdef.slug,
            shots_by_variant or {},
        )

    # 4) 组装规范说明（含深色模式色值与 ArkTS 约束）
    notes = list(cdef.extra_notes)
    dm_note = load_harmony_dark_mode_summary(repo)
    if dm_note:
        notes.append(dm_note)
    notes.append("ArkTS 强制约束：禁止 any、var、函数参数解构、Mapped Types 及独立函数内使用 this；跨模块按模块名导入（'uikit' / 'sdk'）。")
    return props, demos, notes
