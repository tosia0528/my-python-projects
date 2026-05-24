"""
番茄钟（Pomodoro Timer）桌面应用
=================================
基于 Python tkinter 的番茄工作法计时器。
功能：25 分钟专注 + 5 分钟休息，自动循环交替。
界面：青蓝色背景 + 白色圆形进度环 + 圆角按钮。
适用平台：Windows（使用 winsound 系统提示音）。
"""

import tkinter as tk
from tkinter import messagebox
import winsound


# ============================================================
# 计时引擎 —— 管理倒计时逻辑
# ============================================================
class TimerEngine:
    """倒计时核心引擎，通过 Tk 的 after 方法每秒触发一次 tick。"""

    WORK_SECONDS = 25 * 60   # 专注时长：25 分钟 = 1500 秒
    BREAK_SECONDS = 5 * 60   # 休息时长：5 分钟 = 300 秒

    def __init__(self, on_tick=None, on_finish=None):
        """
        参数：
            on_tick:   每秒触发一次的回调，用于刷新 UI 显示
            on_finish: 计时归零时触发，用于切换模式 + 发送通知
        """
        self.mode = "work"              # 当前模式："work" 或 "break"
        self.remaining = self.WORK_SECONDS  # 剩余秒数，初始为 25 分钟
        self.running = False            # 是否正在计时
        self._job_id = None             # Tk after 调度 ID，用于取消定时器
        self._root = None               # Tk 根窗口引用，用于 after 调用
        self._on_tick = on_tick
        self._on_finish = on_finish

    @property
    def remaining_seconds(self):
        """对外暴露剩余秒数（只读），UI 层通过此属性获取当前时间。"""
        return self.remaining

    def bind_root(self, root):
        """绑定 Tk 根窗口，用于调用 root.after 方法。"""
        self._root = root

    # ----- 用户操作 -----

    def start(self):
        """开始/继续计时。如果已在运行则忽略。"""
        if self.running:
            return
        self.running = True
        self._tick()   # 立即进入第一个 tick 循环

    def pause(self):
        """暂停计时，取消待执行的 after 回调。"""
        self.running = False
        if self._job_id is not None:
            self._root.after_cancel(self._job_id)
            self._job_id = None

    def reset(self):
        """重置计时器：暂停 → 切回工作模式 → 恢复到 25 分钟。"""
        self.pause()
        self.mode = "work"
        self.remaining = self.WORK_SECONDS
        if self._on_tick:
            self._on_tick()   # 通知 UI 刷新显示

    # ----- 内部逻辑 -----

    def _tick(self):
        """每秒执行一次：递减剩余秒数，调度下一次 tick。"""
        if not self.running:
            return
        if self.remaining <= 0:
            self._finish()    # 时间到，触发完成逻辑
            return
        self.remaining -= 1
        if self._on_tick:
            self._on_tick()   # 通知 UI 刷新
        # 调度下一秒的 tick（1000 毫秒后）
        self._job_id = self._root.after(1000, self._tick)

    def _finish(self):
        """计时归零时执行：切换模式、重置时长、通知外部。"""
        self.running = False
        # 工作结束 → 进入休息；休息结束 → 进入工作
        if self.mode == "work":
            self.mode = "break"
            self.remaining = self.BREAK_SECONDS
        else:
            self.mode = "work"
            self.remaining = self.WORK_SECONDS
        # 先通知 UI 刷新，再发送通知
        if self._on_finish:
            self._on_finish()
        if self._on_tick:
            self._on_tick()


# ============================================================
# 通知模块 —— 声音 + 弹窗
# ============================================================
class Notifier:
    """负责播放系统提示音并弹出消息框。"""

    @staticmethod
    def notify(mode):
        """
        根据当前模式弹出对应的通知消息。
        参数 mode: "break" 表示刚进入休息，"work" 表示刚进入工作。
        """
        winsound.MessageBeep(winsound.MB_ICONASTERISK)   # Windows 系统提示音
        if mode == "break":
            messagebox.showinfo("番茄钟", "专注时间结束！休息一下吧 ☕")
        else:
            messagebox.showinfo("番茄钟", "休息结束！开始新的番茄 🍅")


# ============================================================
# 主界面 —— Tkinter 窗口 + Canvas 圆形进度环
# ============================================================
class PomodoroUI:
    """番茄钟主窗口，包含模式标签、圆形进度环 Canvas、三个控制按钮。"""

    MODE_LABELS = {"work": "🍅 工作中...", "break": "☕ 休息中..."}

    # 配色常量
    BG = "#59AEC3"            # 窗口背景色（青蓝色）
    FG = "#FFFFFF"            # 前景色（白色，用于文字和进度环）
    RING_RADIUS = 100         # 进度环半径（像素）
    RING_WIDTH = 10           # 进度环线条宽度
    TRACK_COLOR = "#A8D8E2"   # 底圈颜色（浅蓝，模拟半透明白色在青蓝底上的效果）

    def __init__(self):
        # ---- 创建主窗口 ----
        self.root = tk.Tk()
        self.root.title("番茄钟")
        self.root.resizable(False, False)           # 禁止调整窗口大小
        self.root.geometry("360x440")               # 窗口尺寸
        self.root.configure(bg=self.BG)             # 背景设为青蓝色

        # ---- 创建计时引擎 ----
        self.engine = TimerEngine(
            on_tick=self._refresh_display,   # 每秒刷新 UI
            on_finish=self._on_finish,       # 计时结束 → 通知
        )

        # ---- 构建界面布局 ----
        self._setup_ui()

        # ---- 窗口居中 ----
        self._center_window()

        # 将 Tk 根窗口绑定到引擎（引擎需要它来调用 after 方法）
        self.engine.bind_root(self.root)

        # ---- 右键上下文菜单 ----
        self._always_on_top = tk.BooleanVar(value=False)
        self._build_context_menu()

        # ---- 初始刷新显示（绘制进度环 + 显示"25:00"） ----
        self._refresh_display()

    # ================================================================
    # 界面构建
    # ================================================================

    def _setup_ui(self):
        """
        构造界面布局（从上到下）：
            模式标签（"🍅 工作中..."）
            Canvas 圆形进度环（260×260，内含进度弧 + 倒计时数字）
            三个按钮（开始 / 暂停 / 重置）
        """
        # 主容器 Frame，撑满窗口，带内边距
        main = tk.Frame(self.root, bg=self.BG, padx=24, pady=24)
        main.pack(fill=tk.BOTH, expand=True)

        # ---- 模式标签 ----
        self.mode_label = tk.Label(
            main, text="",
            font=("Microsoft YaHei", 14),
            fg=self.FG, bg=self.BG,
        )
        self.mode_label.pack(pady=(0, 12))

        # ---- Canvas 画布（圆形进度环 + 计时数字） ----
        # 画布尺寸 = 直径 + 环宽余量 + 额外边距
        canvas_size = self.RING_RADIUS * 2 + self.RING_WIDTH * 2 + 40
        self.canvas = tk.Canvas(
            main,
            width=canvas_size, height=canvas_size,
            bg=self.BG,                  # 与窗口背景同色，融为一体
            highlightthickness=0,        # 去掉默认边框
        )
        self.canvas.pack(pady=(0, 20))

        # ---- 按钮区域 ----
        btn_frame = tk.Frame(main, bg=self.BG)
        btn_frame.pack()

        # 按钮通用样式：白底青字，扁平无边框
        btn_style = {
            "font": ("Microsoft YaHei", 11),
            "width": 7, "padx": 10, "pady": 6,
            "bg": self.FG,               # 白色背景
            "fg": self.BG,               # 青蓝色文字
            "activebackground": "#D0ECF2",    # 点击时浅蓝
            "activeforeground": self.BG,
            "relief": "flat",            # 扁平化，无 3D 边框
            "bd": 0,
            "highlightthickness": 0,
            "cursor": "hand2",           # 鼠标悬停时显示手型
        }

        self.start_btn = tk.Button(
            btn_frame, text="开始", command=self.engine.start, **btn_style
        )
        self.start_btn.pack(side=tk.LEFT, padx=4)

        self.pause_btn = tk.Button(
            btn_frame, text="暂停", command=self.engine.pause, **btn_style
        )
        self.pause_btn.pack(side=tk.LEFT, padx=4)

        self.reset_btn = tk.Button(
            btn_frame, text="重置", command=self.engine.reset, **btn_style
        )
        self.reset_btn.pack(side=tk.LEFT, padx=4)

    # ================================================================
    # 右键菜单
    # ================================================================

    def _build_context_menu(self):
        """构建右键菜单：窗口置顶（勾选项）+ 退出。"""
        menu = tk.Menu(self.root, tearoff=0)
        menu.add_checkbutton(
            label="窗口置顶",
            variable=self._always_on_top,
            command=self._toggle_always_on_top,
        )
        menu.add_separator()
        menu.add_command(label="退出", command=self.root.destroy)
        # 绑定鼠标右键（Button-3）弹出菜单
        self.root.bind("<Button-3>", lambda e: menu.post(e.x_root, e.y_root))

    def _toggle_always_on_top(self):
        """切换窗口置顶状态。"""
        self.root.attributes("-topmost", self._always_on_top.get())

    # ================================================================
    # 圆形进度环绘制（核心视觉效果）
    # ================================================================

    def _draw_progress_ring(self):
        """
        在 Canvas 上绘制圆形进度环和倒计时数字。

        绘制顺序（从底到顶）：
        1. 底圈椭圆 —— 完整圆环，浅蓝色，作为进度条的轨道
        2. 进度弧线 —— 白色弧线，从 12 点方向顺时针缩进，表示剩余时间比例
        3. 中心填充圆 —— 用背景色填充内圈，避免弧线末端显露出锯齿/残留
        4. 计时数字 —— "MM:SS" 格式，白色粗体字居中

        进度计算：
        - fraction = 剩余秒数 / 总秒数（25 分钟或 5 分钟）
        - extent = -(fraction × 360°)，负值表示顺时针方向
        - 剩余 100% 时弧线近乎完整圆，0% 时弧线几乎消失
        """
        self.canvas.delete("all")   # 清空画布，准备重绘

        # 计算圆心和边界坐标
        canvas_size = self.RING_RADIUS * 2 + self.RING_WIDTH * 2 + 40
        cx = cy = canvas_size // 2                         # 圆心坐标
        r = self.RING_RADIUS                               # 圆半径
        t = self.RING_WIDTH                                # 环宽

        # 进度环的外接矩形（左上角 → 右下角）
        x0, y0 = cx - r, cy - r
        x1, y1 = cx + r, cy + r

        # 当前阶段的总时长和剩余比例
        total = (
            self.engine.WORK_SECONDS
            if self.engine.mode == "work"
            else self.engine.BREAK_SECONDS
        )
        fraction = max(self.engine.remaining / total, 0.001)  # 避免全 0 导致弧线消失

        # ---- 第 1 层：底圈（完整圆环，描边无填充） ----
        self.canvas.create_oval(
            x0, y0, x1, y1,
            outline=self.TRACK_COLOR, width=t,
        )

        # ---- 第 2 层：进度弧（白色弧线，自 12 点顺时针递减） ----
        # start=90 表示从正上方（12 点位置）开始
        # extent 为负数 = 顺时针方向；fraction 越小弧越短
        extent = -(fraction * 359.999)
        self.canvas.create_arc(
            x0, y0, x1, y1,
            start=90, extent=extent,
            outline=self.FG, width=t,
            style="arc",        # 仅绘制弧线，不填充扇形内部
        )

        # ---- 第 3 层：中心填充圆（遮罩内圈，保持视觉干净） ----
        inner = t + 1
        self.canvas.create_oval(
            x0 + inner, y0 + inner,
            x1 - inner, y1 - inner,
            fill=self.BG, outline="",
        )

        # ---- 第 4 层：计时数字 ----
        mins, secs = divmod(self.engine.remaining, 60)
        self.canvas.create_text(
            cx, cy,
            text=f"{mins:02d}:{secs:02d}",
            font=("Consolas", 40, "bold"),
            fill=self.FG,
        )

    # ================================================================
    # UI 刷新与事件处理
    # ================================================================

    def _refresh_display(self):
        """
        刷新整个显示：更新模式标签文字 + 重绘进度环。
        每秒由 TimerEngine._tick 回调触发一次。
        """
        mode_text = self.MODE_LABELS[self.engine.mode]
        self.mode_label.config(text=mode_text)
        self._draw_progress_ring()

    def _on_finish(self):
        """
        计时结束时回调：弹出声音和消息通知。
        注意：此时引擎已完成模式切换，self.engine.mode 已是新模式。
        """
        Notifier.notify(self.engine.mode)

    # ================================================================
    # 窗口工具
    # ================================================================

    def _center_window(self):
        """
        将窗口居中显示在屏幕上。
        通过 update_idletasks 获取实际窗口尺寸后再计算偏移量。
        """
        self.root.update_idletasks()                # 确保窗口尺寸已计算
        w = self.root.winfo_width()
        h = self.root.winfo_height()
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        x = (sw - w) // 2
        y = (sh - h) // 2
        self.root.geometry(f"+{x}+{y}")

    def run(self):
        """启动 Tkinter 主事件循环（阻塞，直到窗口关闭）。"""
        self.root.mainloop()


# ============================================================
# 入口
# ============================================================
if __name__ == "__main__":
    PomodoroUI().run()
