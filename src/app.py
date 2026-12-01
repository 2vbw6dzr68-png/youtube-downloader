"""رابط گرافیکی برنامه (Tkinter، فارسی)."""
from __future__ import annotations

import os
import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from . import bootstrap, connection, downloader, nodes, settings, spider, v2ray
from .downloader import Options

FONT = ("Segoe UI", 10)
FONT_BOLD = ("Segoe UI", 10, "bold")
FONT_BIG = ("Segoe UI", 11, "bold")
FONT_SMALL = ("Segoe UI", 8)
MUTED = "#5b6b7f"
TEXT = "#0f172a"
BG = "#f4f7fb"
ACCENT = "#2563eb"
ACCENT_DARK = "#1d4ed8"
OK_GREEN = "#15803d"
BAD_RED = "#b91c1c"
TITLE = "دانلودر یوتیوب"


class App(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title(TITLE)
        self.geometry("960x820")
        self.minsize(820, 680)

        self.cfg = settings.load()
        self.bin_dir = settings.bin_dir()
        self.stop_event = threading.Event()
        self.worker: threading.Thread | None = None
        self.busy = False
        self.detected_proxy = ""
        self.detect_done = threading.Event()
        self.tools_version = ""
        self.tools_ffmpeg = False
        self.spider_stop = threading.Event()
        self.spider_running = False
        self.spider_by_iid: dict = {}
        self.spider_by_url: dict = {}
        self.node_stop = threading.Event()
        self.node_running = False
        self.node_by_iid: dict = {}
        self.node_by_url: dict = {}
        self.tunnel = v2ray.Tunnel(self.bin_dir, settings.data_dir() / "tunnel")
        self.tunnel_proxy = ""
        self.tunnel_connecting = False
        self.pending_connect = False
        self.ui_queue: queue.Queue = queue.Queue()

        self._build_widgets()
        self._apply_config()
        self._poll_queue()
        if self.conn_var.get() == "auto":
            self._detect_proxy(quiet=True)
        self._start_bootstrap()
        self._check_saved_proxy_async()

    # ---------- ساخت ویجت‌ها ----------
    def _build_widgets(self) -> None:
        self._setup_style()
        self.columnconfigure(0, weight=1)

        header = ttk.Frame(self, padding=(16, 12, 16, 2))
        header.grid(row=0, column=0, sticky="ew")
        header.columnconfigure(0, weight=1)

        titles = ttk.Frame(header)
        titles.grid(row=0, column=0, sticky="e")
        ttk.Label(titles, text=TITLE, style="Title.TLabel").pack(anchor="e")
        ttk.Label(
            titles, text="لینک بدهید، کیفیت را انتخاب کنید، دانلود کنید.",
            style="Muted.TLabel",
        ).pack(anchor="e")

        chip = ttk.Frame(header)
        chip.grid(row=0, column=1, sticky="w")
        ttk.Button(chip, text="اتصال سریع به v2ray", style="Accent.TButton",
                   command=lambda: self._node_connect(auto=True)).pack(side="right")
        ttk.Button(chip, text="قطع تونل", style="Danger.TButton",
                   command=self._node_disconnect).pack(side="right", padx=6)
        self.conn_chip_var = tk.StringVar(value="اتصال: بررسی نشده")
        self.conn_chip = tk.Label(
            chip, textvariable=self.conn_chip_var, font=FONT_BOLD,
            fg="#ffffff", bg=MUTED, padx=12, pady=4, bd=0,
        )
        self.conn_chip.pack(side="right", padx=(10, 0))

        self.notebook = ttk.Notebook(self)
        self.notebook.grid(row=1, column=0, sticky="ew", padx=12, pady=(10, 0))
        self.tab_download = ttk.Frame(self.notebook, padding=12)
        self.tab_network = ttk.Frame(self.notebook, padding=12)
        self.tab_spider = ttk.Frame(self.notebook, padding=12)
        self.tab_nodes = ttk.Frame(self.notebook, padding=12)
        self.notebook.add(self.tab_download, text="دانلود")
        self.notebook.add(self.tab_network, text="اتصال و ادامه‌ی دانلود")
        self.notebook.add(self.tab_spider, text="پروکسی‌یاب")
        self.notebook.add(self.tab_nodes, text="کانفیگ v2ray")

        self._build_download_tab(self.tab_download)
        self._build_network_tab(self.tab_network)
        self._build_spider_tab(self.tab_spider)
        self._build_node_tab(self.tab_nodes)

        # دکمه‌های اصلی
        btns = ttk.Frame(self, padding=(0, 10, 0, 0))
        btns.grid(row=2, column=0)
        self.download_btn = ttk.Button(
            btns, text="دانلود", style="Accent.TButton", command=self._start
        )
        self.download_btn.pack(side="right", padx=6, ipadx=24, ipady=4)
        self.stop_btn = ttk.Button(btns, text="توقف", command=self._stop,
                                   state="disabled")
        self.stop_btn.pack(side="right", padx=6, ipadx=14, ipady=4)
        ttk.Button(btns, text="باز کردن پوشه", command=self._open_folder).pack(
            side="right", padx=6, ipady=4
        )

        # پیشرفت
        prog_frame = ttk.Frame(self, padding=(16, 8, 16, 0))
        prog_frame.grid(row=3, column=0, sticky="ew")
        prog_frame.columnconfigure(0, weight=1)
        self.status_var = tk.StringVar(value="در حال آماده‌سازی ابزارها…")
        ttk.Label(prog_frame, textvariable=self.status_var, style="Status.TLabel",
                  anchor="e", justify="right").grid(row=0, column=0, sticky="ew")
        self.progress = ttk.Progressbar(
            prog_frame, mode="determinate", maximum=100,
            style="Accent.Horizontal.TProgressbar",
        )
        self.progress.grid(row=1, column=0, sticky="ew", pady=6)

        # گزارش
        log_frame = ttk.LabelFrame(self, text=" گزارش ", padding=8)
        log_frame.grid(row=4, column=0, sticky="nsew", padx=16, pady=(4, 8))
        log_frame.columnconfigure(0, weight=1)
        log_frame.rowconfigure(0, weight=1)
        self.rowconfigure(4, weight=1)
        self.log_box = tk.Text(
            log_frame, height=6, font=("Consolas", 9), wrap="word",
            state="disabled", bg="#0b1220", fg="#cbd5e1",
            insertbackground="#cbd5e1", relief="flat", bd=0, padx=8, pady=6,
        )
        self.log_box.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(log_frame, command=self.log_box.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.log_box.configure(yscrollcommand=scroll.set)

        # نوار پایین
        bottom = ttk.Frame(self, padding=(16, 0, 16, 12))
        bottom.grid(row=5, column=0, sticky="ew")
        self.tools_var = tk.StringVar(value="")
        ttk.Label(bottom, textvariable=self.tools_var,
                  style="Muted.TLabel").pack(side="right")
        ttk.Button(bottom, text="ابزارها از پوشه‌ی دلخواه…",
                   command=self._pick_tools).pack(side="left")
        ttk.Button(bottom, text="به‌روزرسانی yt-dlp",
                   command=self._update_ytdlp).pack(side="left", padx=6)
        ttk.Button(bottom, text="اگر ویندوز پاکش کرد…",
                   command=self._defender_help).pack(side="left")

        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _setup_style(self) -> None:
        """ظاهر برنامه: روشن، تخت و با لهجه‌ی آبی.

        هر تنظیم جداگانه امتحان می‌شود تا اگر تم ویندوز گزینه‌ای را نشناخت،
        برنامه باز هم بالا بیاید (فقط آن تکه از ظاهر ساده می‌ماند).
        """
        self.configure(bg=BG)
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass

        def cfg(name: str, **options) -> None:
            try:
                style.configure(name, **options)
            except tk.TclError:
                pass

        def mp(name: str, **options) -> None:
            try:
                style.map(name, **options)
            except tk.TclError:
                pass

        cfg(".", font=FONT, background=BG, foreground=TEXT)
        cfg("TFrame", background=BG)
        cfg("TLabel", background=BG, foreground=TEXT)
        cfg("Title.TLabel", font=("Segoe UI", 17, "bold"), foreground=TEXT)
        cfg("Muted.TLabel", font=FONT_SMALL, foreground=MUTED)
        cfg("Status.TLabel", font=FONT_BOLD, foreground=TEXT)

        cfg("TButton", padding=(12, 6), relief="flat", background="#e2e8f0",
            foreground=TEXT)
        mp("TButton",
           background=[("pressed", "#cbd5e1"), ("active", "#d7dfe9"),
                       ("disabled", "#eef2f7")],
           foreground=[("disabled", "#9aa6b5")])
        cfg("Accent.TButton", background=ACCENT, foreground="#ffffff",
            font=FONT_BOLD, padding=(14, 7))
        mp("Accent.TButton",
           background=[("pressed", ACCENT_DARK), ("active", ACCENT_DARK),
                       ("disabled", "#a9c3f5")],
           foreground=[("disabled", "#f2f6ff")])
        cfg("Danger.TButton", background="#fee2e2", foreground="#b91c1c",
            padding=(12, 6))
        mp("Danger.TButton",
           background=[("active", "#fecaca"), ("pressed", "#fca5a5"),
                       ("disabled", "#f8f1f1")],
           foreground=[("disabled", "#d8b4b4")])

        cfg("TNotebook", background=BG)
        cfg("TNotebook.Tab", padding=(18, 8), background="#e6ecf4",
            foreground=TEXT)
        mp("TNotebook.Tab",
           background=[("selected", ACCENT), ("active", "#d7dfe9")],
           foreground=[("selected", "#ffffff")])

        cfg("TLabelframe", background=BG, borderwidth=1, relief="solid")
        cfg("TLabelframe.Label", background=BG, foreground=MUTED, font=FONT_BOLD)

        cfg("TEntry", fieldbackground="#ffffff")
        cfg("TCombobox", fieldbackground="#ffffff")
        cfg("TSpinbox", fieldbackground="#ffffff")
        cfg("TRadiobutton", background=BG, foreground=TEXT)
        mp("TRadiobutton", background=[("active", BG)])
        cfg("TCheckbutton", background=BG, foreground=TEXT)
        mp("TCheckbutton", background=[("active", BG)])

        cfg("Treeview", background="#ffffff", fieldbackground="#ffffff",
            foreground=TEXT, rowheight=26, font=FONT)
        cfg("Treeview.Heading", background="#e6ecf4", foreground=TEXT,
            font=FONT_BOLD)
        mp("Treeview",
           background=[("selected", ACCENT)],
           foreground=[("selected", "#ffffff")])
        cfg("Accent.Horizontal.TProgressbar", background=ACCENT,
            troughcolor="#e2e8f0")

    def _build_download_tab(self, parent: ttk.Frame) -> None:
        parent.columnconfigure(1, weight=1)

        # لینک
        ttk.Label(parent, text="لینک:", font=FONT_BIG).grid(
            row=0, column=2, sticky="e"
        )
        self.url_var = tk.StringVar()
        self.url_entry = ttk.Entry(
            parent, textvariable=self.url_var, justify="left", font=FONT
        )
        self.url_entry.grid(row=0, column=0, columnspan=2, sticky="ew", padx=(0, 8))
        self.url_entry.bind("<Return>", lambda _event: self._start())

        # نوع دانلود
        ttk.Label(parent, text="نوع دانلود:", font=FONT).grid(
            row=1, column=2, sticky="e", pady=6
        )
        mode_box = ttk.Frame(parent)
        mode_box.grid(row=1, column=0, columnspan=2, sticky="w")
        self.mode_var = tk.StringVar(value="video")
        ttk.Radiobutton(
            mode_box, text="ویدیو", value="video", variable=self.mode_var,
            command=self._on_mode_change,
        ).pack(side="right", padx=6)
        ttk.Radiobutton(
            mode_box, text="فقط صدا", value="audio", variable=self.mode_var,
            command=self._on_mode_change,
        ).pack(side="right", padx=6)

        # کیفیت و فرمت
        ttk.Label(parent, text="کیفیت:", font=FONT).grid(
            row=2, column=2, sticky="e", pady=6
        )
        self.quality_var = tk.StringVar()
        self.quality_box = ttk.Combobox(
            parent, textvariable=self.quality_var, state="readonly",
            font=FONT, justify="right",
        )
        self.quality_box["values"] = [label for label, _ in downloader.QUALITY_LABELS]
        self.quality_box.grid(row=2, column=1, sticky="ew", padx=(0, 8))

        fmt_box = ttk.Frame(parent)
        fmt_box.grid(row=2, column=0, sticky="w")
        ttk.Label(fmt_box, text="فرمت:", font=FONT).pack(side="right", padx=(0, 4))
        self.container_var = tk.StringVar(value="mp4")
        self.container_box = ttk.Combobox(
            fmt_box, textvariable=self.container_var, state="readonly", width=6,
            font=FONT, justify="center",
        )
        self.container_box["values"] = ["mp4", "mkv"]
        self.container_box.pack(side="right")

        # پلی‌لیست
        self.playlist_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            parent, text="این لینک پلی‌لیست است (همه‌ی آیتم‌ها دانلود شوند)",
            variable=self.playlist_var, command=self._on_playlist_toggle,
        ).grid(row=3, column=0, columnspan=3, sticky="e", pady=(8, 2))

        range_box = ttk.Frame(parent)
        range_box.grid(row=4, column=0, columnspan=3, sticky="e")
        ttk.Label(range_box, text="(خالی = همه)", font=FONT_SMALL).pack(
            side="right", padx=(0, 8)
        )
        ttk.Label(range_box, text="تا آیتم", font=FONT).pack(side="right")
        self.item_end = tk.StringVar()
        ttk.Entry(range_box, textvariable=self.item_end, width=6,
                  justify="center").pack(side="right", padx=4)
        ttk.Label(range_box, text="از آیتم", font=FONT).pack(side="right")
        self.item_start = tk.StringVar()
        ttk.Entry(range_box, textvariable=self.item_start, width=6,
                  justify="center").pack(side="right", padx=4)

        self.subs_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            parent, text="چسباندن زیرنویس فارسی/انگلیسی (اگر ویدیو داشته باشد)",
            variable=self.subs_var,
        ).grid(row=5, column=0, columnspan=3, sticky="e", pady=4)

        # پوشه‌ی ذخیره
        ttk.Label(parent, text="پوشه ذخیره:", font=FONT).grid(
            row=6, column=2, sticky="e", pady=6
        )
        self.output_var = tk.StringVar()
        ttk.Entry(parent, textvariable=self.output_var, justify="left",
                  font=FONT).grid(row=6, column=1, sticky="ew", padx=(0, 8))
        ttk.Button(parent, text="انتخاب…", command=self._browse_output,
                   width=10).grid(row=6, column=0, sticky="w")

    def _build_network_tab(self, parent: ttk.Frame) -> None:
        net = ttk.LabelFrame(parent, text="عبور از فیلترینگ", padding=10)
        net.pack(fill="x")
        net.columnconfigure(1, weight=1)

        row = ttk.Frame(net)
        row.grid(row=0, column=0, columnspan=3, sticky="e", pady=(0, 8))
        self.conn_var = tk.StringVar(value="auto")
        for text, value in (
            ("خودکار: پیدا کردن پروکسی این دستگاه", "auto"),
            ("دستی", "proxy"),
            ("مستقیم (بدون پروکسی)", "direct"),
        ):
            ttk.Radiobutton(row, text=text, value=value, variable=self.conn_var,
                            command=self._on_conn_change).pack(side="right", padx=4)

        ttk.Label(net, text="آدرس پروکسی:", font=FONT).grid(
            row=1, column=2, sticky="e", pady=3
        )
        self.proxy_var = tk.StringVar()
        self.proxy_entry = ttk.Entry(net, textvariable=self.proxy_var,
                                     justify="left", font=FONT)
        self.proxy_entry.grid(row=1, column=1, sticky="ew", padx=(0, 8), pady=3)

        test_row = ttk.Frame(net)
        test_row.grid(row=2, column=0, columnspan=3, sticky="e", pady=(6, 0))
        self.detect_btn = ttk.Button(test_row, text="پیدا کردن پروکسی محلی",
                                     command=self._detect_proxy)
        self.detect_btn.pack(side="right")
        self.test_btn = ttk.Button(test_row, text="تست اتصال به یوتیوب",
                                   command=self._test_connection)
        self.test_btn.pack(side="right", padx=6)

        self.ipv6_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            net, text="تلاش با IPv6 (گاهی روی برخی اپراتورها بدون پروکسی باز است)",
            variable=self.ipv6_var,
        ).grid(row=3, column=0, columnspan=3, sticky="e", pady=(8, 0))

        self.conn_status_var = tk.StringVar(value="وضعیت اتصال هنوز تست نشده است.")
        ttk.Label(net, textvariable=self.conn_status_var, font=FONT_SMALL,
                  wraplength=740, justify="right", foreground=MUTED).grid(
            row=4, column=0, columnspan=3, sticky="e", pady=(8, 0)
        )

        v2_row = ttk.Frame(net)
        v2_row.grid(row=5, column=0, columnspan=3, sticky="e", pady=(10, 0))
        ttk.Label(
            v2_row, text="بدون v2rayN:", style="Muted.TLabel",
        ).pack(side="right", padx=(0, 8))
        ttk.Button(
            v2_row, text="اتصال سریع به v2ray", style="Accent.TButton",
            command=lambda: self._node_connect(auto=True),
        ).pack(side="right")
        ttk.Button(
            v2_row, text="قطع تونل", style="Danger.TButton",
            command=self._node_disconnect,
        ).pack(side="right", padx=6)

        res = ttk.LabelFrame(parent, text="ادامه‌ی دانلود", padding=10)
        res.pack(fill="x", pady=(10, 0))

        self.resume_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            res, text="ادامه‌ی فایل نیمه‌تمام از همان‌جا که مانده (resume)",
            variable=self.resume_var,
        ).pack(anchor="e", pady=2)

        self.archive_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            res, text="رد کردن آیتم‌هایی که قبلاً دانلود شده‌اند (پلی‌لیست)",
            variable=self.archive_var,
        ).pack(anchor="e", pady=2)

        last_row = ttk.Frame(res)
        last_row.pack(fill="x", pady=(8, 0))
        ttk.Button(last_row, text="ادامه‌ی آخرین دانلود",
                   command=self._resume_last).pack(side="right")
        self.last_job_var = tk.StringVar(value="آخرین دانلود: —")
        ttk.Label(last_row, textvariable=self.last_job_var, font=FONT_SMALL,
                  foreground=MUTED, anchor="e").pack(
            side="right", padx=(0, 10), fill="x", expand=True
        )

    def _build_node_tab(self, parent: ttk.Frame) -> None:
        opts = ttk.Frame(parent)
        opts.pack(fill="x")

        ttk.Label(opts, text="حداکثر کانفیگ:", font=FONT).pack(side="right")
        self.node_limit = tk.StringVar(value="400")
        ttk.Spinbox(opts, from_=50, to=2000, increment=50, width=7,
                    textvariable=self.node_limit,
                    justify="center").pack(side="right", padx=(4, 16))

        self.node_btn = ttk.Button(opts, text="شروع", style="Accent.TButton",
                                   command=self._node_start)
        self.node_btn.pack(side="right", padx=(0, 6))
        self.node_stop_btn = ttk.Button(opts, text="توقف",
                                        command=self._node_stop_run,
                                        state="disabled")
        self.node_stop_btn.pack(side="right")

        src_row = ttk.Frame(parent)
        src_row.pack(fill="x", pady=(8, 0))
        ttk.Label(src_row, text="منبع سفارشی:", font=FONT).pack(side="right")
        self.node_source_var = tk.StringVar()
        ttk.Entry(src_row, textvariable=self.node_source_var,
                  justify="left").pack(side="right", fill="x", expand=True, padx=6)
        ttk.Button(src_row, text="افزودن", width=8,
                   command=self._node_add_source).pack(side="right")

        self.node_status = tk.StringVar(value="آماده")
        ttk.Label(parent, textvariable=self.node_status, font=FONT_SMALL,
                  foreground=MUTED, anchor="e").pack(fill="x", pady=(6, 4))

        table = ttk.Frame(parent)
        table.pack(fill="both", expand=True)
        table.columnconfigure(0, weight=1)
        table.rowconfigure(0, weight=1)

        columns = ("name", "proto", "server", "ping")
        titles = {
            "name": ("نام", 150, "w"),
            "proto": ("پروتکل", 85, "center"),
            "server": ("سرور", 170, "w"),
            "ping": ("پینگ (ms)", 80, "center"),
        }
        self.node_tree = ttk.Treeview(table, columns=columns, show="headings",
                                      height=7, selectmode="browse")
        for key in columns:
            title, width, anchor = titles[key]
            self.node_tree.heading(
                key, text=title, command=lambda k=key: self._node_sort(k)
            )
            self.node_tree.column(key, width=width, anchor=anchor,
                                  stretch=(key in ("name", "server")))
        self.node_tree.grid(row=0, column=0, sticky="nsew")
        self.node_tree.bind("<Double-1>", lambda _event: self._node_connect())

        scroll = ttk.Scrollbar(table, orient="vertical",
                               command=self.node_tree.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.node_tree.configure(yscrollcommand=scroll.set)

        actions = ttk.Frame(parent)
        actions.pack(fill="x", pady=(8, 0))
        ttk.Button(actions, text="کپی کانفیگ انتخاب‌شده",
                   command=self._node_copy_one).pack(side="right")
        ttk.Button(actions, text="کپی همه به‌صورت آبونمان",
                   command=self._node_copy_all).pack(side="right", padx=6)
        ttk.Button(actions, text="پاک کردن",
                   command=self._node_clear).pack(side="right")

        tunnel_row = ttk.Frame(parent)
        tunnel_row.pack(fill="x", pady=(6, 0))
        self.node_connect_btn = ttk.Button(
            tunnel_row, text="اتصال به کانفیگ انتخاب‌شده", style="Accent.TButton",
            command=self._node_connect,
        )
        self.node_connect_btn.pack(side="right")
        self.node_disconnect_btn = ttk.Button(
            tunnel_row, text="قطع اتصال", style="Danger.TButton",
            command=self._node_disconnect, state="disabled",
        )
        self.node_disconnect_btn.pack(side="right", padx=6)
        self.node_tunnel_var = tk.StringVar(value="تونل: قطع")
        ttk.Label(tunnel_row, textvariable=self.node_tunnel_var, font=FONT_SMALL,
                  foreground=MUTED).pack(side="right", padx=10)

        ttk.Label(
            parent,
            text=(
                "یک ردیف را انتخاب کنید و «اتصال به کانفیگ انتخاب‌شده» را بزنید: "
                "برنامه هسته‌ی Xray را خودش می‌آورد، تونل را روی همین دستگاه "
                "باز می‌کند و از آن لحظه دانلودها از همان تونل عبور می‌کنند. "
                "برای استفاده در v2rayN هم می‌توانید با دکمه‌های کپی، کانفیگ یا "
                "آبونمان را در کلیپ‌بورد بگیرید (Servers → Import bulk from "
                "clipboard). توجه: کانفیگ‌های عمومی می‌توانند ناامن باشند و "
                "ترافیک شما از سرور یک غریبه می‌گذرد."
            ),
            font=FONT_SMALL, foreground=MUTED, wraplength=780, justify="right",
        ).pack(fill="x", pady=(8, 0))

    def _build_spider_tab(self, parent: ttk.Frame) -> None:
        opts = ttk.Frame(parent)
        opts.pack(fill="x")

        ttk.Label(opts, text="حداکثر پروکسی:", font=FONT).pack(side="right")
        self.spider_max = tk.StringVar(value="500")
        ttk.Spinbox(opts, from_=50, to=3000, increment=50, width=7,
                    textvariable=self.spider_max,
                    justify="center").pack(side="right", padx=(4, 16))

        ttk.Label(opts, text="تست سرعت روی:", font=FONT).pack(side="right")
        self.spider_deep = tk.StringVar(value="12")
        ttk.Spinbox(opts, from_=0, to=40, increment=2, width=5,
                    textvariable=self.spider_deep,
                    justify="center").pack(side="right", padx=(4, 16))

        self.spider_btn = ttk.Button(opts, text="شروع جست‌وجو",
                                     style="Accent.TButton",
                                     command=self._spider_start)
        self.spider_btn.pack(side="right", padx=(0, 6))
        self.spider_stop_btn = ttk.Button(opts, text="توقف",
                                          command=self._spider_stop_run,
                                          state="disabled")
        self.spider_stop_btn.pack(side="right")

        self.spider_status = tk.StringVar(value="آماده")
        ttk.Label(parent, textvariable=self.spider_status, font=FONT_SMALL,
                  foreground=MUTED, anchor="e").pack(fill="x", pady=(8, 4))

        table = ttk.Frame(parent)
        table.pack(fill="both", expand=True)
        table.columnconfigure(0, weight=1)
        table.rowconfigure(0, weight=1)

        self.spider_sort_by = tk.StringVar(value="score")
        columns = ("endpoint", "proto", "ping", "speed", "yt", "score")
        titles = {
            "endpoint": ("پروکسی", 190, "w", "endpoint"),
            "proto": ("پروتکل", 70, "center", "proto"),
            "ping": ("پینگ (ms)", 85, "center", "ping"),
            "speed": ("سرعت (KB/s)", 95, "center", "speed"),
            "yt": ("یوتیوب", 70, "center", "yt"),
            "score": ("امتیاز", 75, "center", "score"),
        }
        self.spider_tree = ttk.Treeview(
            table, columns=columns, show="headings", height=7,
            selectmode="browse",
        )
        for key in columns:
            title, width, anchor, sort_key = titles[key]
            self.spider_tree.heading(
                key, text=title,
                command=lambda s=sort_key: self._spider_sort(s),
            )
            self.spider_tree.column(key, width=width, anchor=anchor,
                                    stretch=(key == "endpoint"))
        self.spider_tree.tag_configure("ok", foreground="#0b6b3a")
        self.spider_tree.tag_configure("bad", foreground="#8a8a8a")
        self.spider_tree.grid(row=0, column=0, sticky="nsew")
        self.spider_tree.bind("<Double-1>", lambda _event: self._spider_use())

        scroll = ttk.Scrollbar(table, orient="vertical",
                               command=self.spider_tree.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.spider_tree.configure(yscrollcommand=scroll.set)

        actions = ttk.Frame(parent)
        actions.pack(fill="x", pady=(8, 0))
        ttk.Button(actions, text="استفاده از پروکسی انتخاب‌شده",
                   command=self._spider_use).pack(side="right")
        ttk.Button(actions, text="تست مجدد",
                   command=self._spider_retest).pack(side="right", padx=6)
        ttk.Button(actions, text="پاک کردن فهرست",
                   command=self._spider_clear).pack(side="right")

        ttk.Label(
            parent,
            text=(
                "پروکسی‌های عمومی معمولاً ناپایدارند؛ اگر تونل خودتان "
                "(Clash / v2rayN) روشن است، همان از تب «اتصال» بهتر جواب می‌دهد. "
                "دوبار کلیک روی هر ردیف آن را فعال می‌کند."
            ),
            font=FONT_SMALL, foreground=MUTED, wraplength=780, justify="right",
        ).pack(fill="x", pady=(8, 0))

    # ---------- وضعیت اولیه ----------
    def _apply_config(self) -> None:
        self.output_var.set(self.cfg.get("output_dir", ""))
        self.mode_var.set(self.cfg.get("mode", "video"))

        quality = self.cfg.get("quality", "best")
        labels = downloader.QUALITY_LABELS
        self.quality_var.set(
            next((label for label, value in labels if value == quality), labels[0][0])
        )

        mode = self.mode_var.get()
        self.container_var.set(
            self.cfg.get("audio_format", "mp3") if mode == "audio"
            else self.cfg.get("container", "mp4")
        )
        self.playlist_var.set(bool(self.cfg.get("playlist", False)))
        self.subs_var.set(bool(self.cfg.get("subtitles", False)))

        self.conn_var.set(str(self.cfg.get("connection", "auto")))
        self.proxy_var.set(str(self.cfg.get("proxy", "")))
        self.ipv6_var.set(bool(self.cfg.get("force_ipv6", False)))
        self.resume_var.set(bool(self.cfg.get("resume", True)))
        self.archive_var.set(bool(self.cfg.get("use_archive", True)))

        self.spider_max.set(str(self.cfg.get("spider_max", "500")))
        self.spider_deep.set(str(self.cfg.get("spider_deep", "12")))
        self.spider_sort_by.set(str(self.cfg.get("spider_sort", "score")))
        self.node_limit.set(str(self.cfg.get("node_limit", "400")))
        self._node_refresh_status()

        self._on_mode_change()
        self._on_playlist_toggle()
        self._on_conn_change()
        self._refresh_last_job_label()
        self.spider_status.set("پروکسی‌یاب هنوز اجرا نشده است.")
        self._refresh_tools_async()

    def _refresh_tools_label(self) -> None:
        if self.tools_version and self.tools_ffmpeg:
            self.tools_var.set("yt-dlp %s  •  ffmpeg آماده" % self.tools_version)
        elif self.tools_version:
            self.tools_var.set("yt-dlp %s  •  ffmpeg نصب نشده" % self.tools_version)
        else:
            self.tools_var.set("ابزارها نصب نشده‌اند")

    def _refresh_tools_async(self) -> None:
        """بررسی نسخه در پس‌زمینه تا پنجره هنگام باز شدن قفل نشود."""
        def job() -> None:
            version = bootstrap.ytdlp_version(self.bin_dir)
            has_ffmpeg = (self.bin_dir / "ffmpeg.exe").is_file()
            self.ui_queue.put(("tools", (version, has_ffmpeg)))

        threading.Thread(target=job, daemon=True).start()

    def _refresh_last_job_label(self) -> None:
        url = str((self.cfg.get("last_job") or {}).get("url", "")).strip()
        if not url:
            self.last_job_var.set("آخرین دانلود: —")
            return
        short = url if len(url) <= 50 else url[:47] + "…"
        self.last_job_var.set("آخرین دانلود: %s" % short)

    def _on_mode_change(self) -> None:
        if self.mode_var.get() == "audio":
            self.container_box["values"] = ["mp3", "m4a"]
            if self.container_var.get() not in ("mp3", "m4a"):
                self.container_var.set("mp3")
            self.quality_box.configure(state="disabled")
        else:
            self.container_box["values"] = ["mp4", "mkv"]
            if self.container_var.get() not in ("mp4", "mkv"):
                self.container_var.set("mp4")
            self.quality_box.configure(state="readonly")

    def _on_playlist_toggle(self) -> None:
        # بازه‌ی آیتم‌ها فقط برای پلی‌لیست معنا دارد
        if not self.playlist_var.get():
            self.item_start.set("")
            self.item_end.set("")

    def _on_conn_change(self) -> None:
        manual = self.conn_var.get() == "proxy"
        self.proxy_entry.configure(state="normal" if manual else "disabled")
        if manual and not self.proxy_var.get().strip():
            self.proxy_var.set("socks5h://127.0.0.1:1080")

    def _current_proxy(self) -> str:
        mode = self.conn_var.get()
        if mode == "direct":
            return ""
        if mode == "proxy":
            return self.proxy_var.get().strip()
        return self.detected_proxy

    # ---------- صف پیام‌های پس‌زمینه ----------
    def _poll_queue(self) -> None:
        latest_progress = None
        try:
            while True:
                kind, *args = self.ui_queue.get_nowait()
                if kind == "progress":
                    # فقط آخرین وضعیت پیشرفت اعمال می‌شود تا رابط روان بماند
                    latest_progress = args
                    continue
                if kind == "log":
                    self._append_log(args[0])
                elif kind == "status":
                    self.status_var.set(args[0])
                elif kind == "tools":
                    self.tools_version, self.tools_ffmpeg = args[0]
                    self._refresh_tools_label()
                elif kind == "bootstrap_done":
                    ok, message = args
                    self._refresh_tools_async()
                    self._set_busy(False)
                    if ok:
                        self.progress["value"] = 0
                        self.status_var.set("آماده است. لینک را بدهید و دانلود را بزنید.")
                        if message:
                            messagebox.showinfo(TITLE, message)
                    else:
                        self.status_var.set("نصب ابزارها ناموفق بود — پایین را ببینید.")
                        messagebox.showerror(TITLE, message)
                elif kind == "download_done":
                    code, message = args
                    self._set_busy(False)
                    self.progress["value"] = 100 if code == 0 else 0
                    self.status_var.set(message)
                elif kind == "detected":
                    self._handle_detected(args[0])
                elif kind == "conn_status":
                    ok, message = args
                    self.conn_status_var.set(
                        ("اتصال برقرار است — " if ok else "اتصال برقرار نشد — ") + message
                    )
                    self._append_log(message)
                    self._set_chip(
                        "اتصال برقرار است" if ok else "اتصال برقرار نشد",
                        OK_GREEN if ok else BAD_RED,
                    )
                elif kind == "spider_status":
                    self.spider_status.set(args[0])
                elif kind == "spider_source":
                    self.spider_status.set(args[0])
                elif kind == "spider_log":
                    self._append_log(args[0])
                elif kind == "spider_found":
                    self.spider_status.set(
                        "جمع‌آوری شد: %d پروکسی — در حال تست…" % args[0]
                    )
                elif kind == "spider_result":
                    self._spider_add(args[0])
                elif kind == "spider_update":
                    self._spider_add(args[0], update=True)
                elif kind == "spider_counters":
                    tested, alive, total = args[0]
                    self.spider_status.set(
                        "تست‌شده %d از %d — سالم: %d" % (tested, total, alive)
                    )
                elif kind == "spider_done":
                    tested, alive, _ignored = args[0]
                    self._spider_finish(tested, alive)
                elif kind == "node_status":
                    self.node_status.set(args[0])
                elif kind == "node_source":
                    self.node_status.set(args[0])
                elif kind == "node_log":
                    self._append_log(args[0])
                elif kind == "node_found":
                    self.node_status.set(
                        "جمع شد: %d کانفیگ — در حال تست پینگ…" % args[0]
                    )
                elif kind == "node_result":
                    self._node_add(args[0])
                elif kind == "node_counters":
                    tested, alive, total = args[0]
                    self.node_status.set(
                        "تست‌شده %d از %d — سالم: %d" % (tested, total, alive)
                    )
                elif kind == "node_done":
                    tested, alive = args[0]
                    self._node_finish(tested, alive)
                elif kind == "tunnel_up":
                    self._tunnel_connected(args[0], args[1])
                elif kind == "tunnel_failed":
                    self._tunnel_failed(args[0])
                elif kind == "proxy_stale":
                    self._proxy_stale(args[0])
        except queue.Empty:
            pass
        finally:
            if latest_progress is not None:
                fraction, text = latest_progress
                self.progress["value"] = fraction * 100
                self.status_var.set(text)
            try:
                self.after(60, self._poll_queue)
            except tk.TclError:
                pass

    def _check_saved_proxy_async(self) -> None:
        """اگر پروکسی ذخیره‌شده (مثلاً تونل جلسه‌ی قبل) مرده است، خودکار شود."""
        if self.conn_var.get() != "proxy":
            return
        saved = self.proxy_var.get().strip()
        info = connection.parse_proxy(saved)
        if info is None or info.host not in ("127.0.0.1", "localhost"):
            return

        def job() -> None:
            if not connection.check(saved, timeout=4.0)[0]:
                self.ui_queue.put(("proxy_stale", saved))

        threading.Thread(target=job, daemon=True).start()

    def _proxy_stale(self, saved: str) -> None:
        if self.proxy_var.get().strip() != saved:
            return
        self.conn_var.set("auto")
        self.proxy_var.set("")
        self.cfg["connection"] = "auto"
        self.cfg["proxy"] = ""
        settings.save(self.cfg)
        self._on_conn_change()
        self._append_log(
            "پروکسی ذخیره‌شده (%s) پاسخ نداد؛ به حالت خودکار برگشتم." % saved
        )
        self.detected_proxy = ""
        self.detect_done.clear()
        self._set_chip("قطع", MUTED)
        self._detect_proxy(quiet=True)

    def _handle_detected(self, found: str) -> None:
        if found:
            self.proxy_var.set(found)
            self.conn_status_var.set("پروکسی محلی پیدا شد: %s" % found)
            self._append_log("پروکسی محلی پیدا شد: %s" % found)
            self._set_chip("پروکسی محلی", ACCENT)
        else:
            self.conn_status_var.set(
                "پروکسی محلی پیدا نشد. یک برنامه‌ی VPN/پروکسی را روشن کنید و "
                "«پیدا کردن پروکسی محلی» را بزنید."
            )
            self._append_log("پروکسی محلی پیدا نشد؛ اتصال مستقیم استفاده می‌شود.")
            self._set_chip("بدون پروکسی", MUTED)

    def _set_chip(self, text: str, color: str) -> None:
        try:
            self.conn_chip_var.set(text)
            self.conn_chip.configure(bg=color)
        except tk.TclError:
            pass

    def _defender_help(self) -> None:
        """راهنمای وقتی ویندوز دیفندر فایل را پاک می‌کند."""
        folder = bootstrap.app_dir()
        data = settings.data_dir()
        command = (
            "Add-MpPreference -ExclusionPath '%s','%s'" % (folder, data)
        )

        window = tk.Toplevel(self)
        window.title("ویندوز دیفندر")
        window.configure(bg=BG)
        window.transient(self)
        window.resizable(False, False)

        frame = ttk.Frame(window, padding=16)
        frame.pack(fill="both", expand=True)

        ttk.Label(frame, text="اگر ویندوز فایل را پاک می‌کند",
                  style="Title.TLabel").pack(anchor="e")
        ttk.Label(
            frame,
            text=(
                "برنامه امضای دیجیتال ندارد، پس ویندوز گاهی آن را ناشناس "
                "می‌داند.\n"
                "ساده‌ترین راه: نسخه‌ی بدون exe را بردارید "
                "(YouTubeDownloader-source.zip) و Start.cmd را دوبار کلیک "
                "کنید؛ در آن بسته هیچ فایل اجرایی‌ای از ما نیست، پس دیفندر "
                "چیزی برای پاک کردن ندارد و پایتون هم یک‌بار خودکار نصب "
                "می‌شود.\n"
                "اگر با همین exe می‌خواهید کار کنید: نسخه‌ی "
                "YouTubeDownloader-fast.zip را از زیپ خارج کنید، PowerShell را "
                "«Run as administrator» باز کنید و فرمان زیر را بچسبانید تا "
                "پوشه‌ی برنامه و پوشه‌ی ابزارها مستثنی شوند."
            ),
            style="Muted.TLabel", wraplength=520, justify="right",
        ).pack(anchor="e", pady=(8, 10))

        box = tk.Text(frame, height=2, font=("Consolas", 9), bg="#0b1220",
                      fg="#cbd5e1", relief="flat", padx=8, pady=6, wrap="word")
        box.insert("1.0", command)
        box.configure(state="disabled")
        box.pack(fill="x")

        ttk.Label(
            frame,
            text=(
                "رفع همیشگی: فایل exe را امضا کنید. برای پروژه‌های اوپن‌سورس، "
                "SignPath Foundation گواهی امضا را رایگان می‌دهد "
                "(signpath.org/apply). یا فایل را در سایت مایکروسافت به‌عنوان "
                "«تشخیص اشتباه» معرفی کنید (معمولاً ۱ تا ۳ روز)."
            ),
            style="Muted.TLabel", wraplength=520, justify="right",
        ).pack(anchor="e", pady=(10, 0))

        row = ttk.Frame(frame)
        row.pack(fill="x", pady=(12, 0))

        def copy_command() -> None:
            try:
                self.clipboard_clear()
                self.clipboard_append(command)
            except tk.TclError:
                return
            self._append_log("فرمان استثنا کردن دیفندر در کلیپ‌بورد کپی شد.")

        ttk.Button(row, text="کپی فرمان", style="Accent.TButton",
                   command=copy_command).pack(side="right")
        ttk.Button(row, text="باز کردن امنیت ویندوز",
                   command=self._open_windows_security).pack(side="right", padx=6)
        ttk.Button(row, text="بستن",
                   command=window.destroy).pack(side="right")

    def _open_windows_security(self) -> None:
        opener = getattr(os, "startfile", None)
        if opener is None:
            self._append_log("این کار فقط روی ویندوز ممکن است.")
            return
        for target in ("windowsdefender:", "ms-settings:windowsdefender"):
            try:
                opener(target)
                return
            except OSError:
                continue
        self._append_log(
            "باز کردن تنظیمات امنیت ویندوز ممکن نشد؛ از منوی استارت "
            "«Windows Security» را باز کنید."
        )

    def _append_log(self, text: str) -> None:
        self.log_box.configure(state="normal")
        self.log_box.insert("end", text + "\n")
        try:
            lines = int(self.log_box.index("end-1c").split(".")[0])
            if lines > 900:
                self.log_box.delete("1.0", "%d.0" % (lines - 900))
        except (ValueError, tk.TclError):
            pass
        self.log_box.see("end")
        self.log_box.configure(state="disabled")

    def log(self, text: str) -> None:
        self.ui_queue.put(("log", text))

    def _set_busy(self, busy: bool) -> None:
        self.busy = busy
        state = "disabled" if busy else "normal"
        self.download_btn.configure(state=state)
        self.detect_btn.configure(state=state)
        self.test_btn.configure(state=state)
        self.stop_btn.configure(state="normal" if busy else "disabled")

    # ---------- آماده‌سازی ابزارها ----------
    def _start_bootstrap(self) -> None:
        self._set_busy(True)
        self.status_var.set("در حال بررسی و نصب ابزارهای لازم…")
        mode = self.conn_var.get()
        manual_proxy = self.proxy_var.get().strip()
        threading.Thread(
            target=self._bootstrap_job, args=(mode, manual_proxy), daemon=True
        ).start()

    def _bootstrap_job(self, mode: str, manual_proxy: str) -> None:
        if mode == "auto":
            # صبر می‌کنیم تا جست‌وجوی پروکسی تمام شود، وگرنه دانلود ابزارها
            # ممکن است بدون تونل شروع شود و شکست بخورد.
            self.detect_done.wait(timeout=20)
            proxy = self.detected_proxy
        elif mode == "proxy":
            proxy = manual_proxy
        else:
            proxy = ""

        def log(message: str) -> None:
            self.ui_queue.put(("log", message))

        def progress(done: int, total: int, label: str) -> None:
            if total > 0:
                text = "دانلود %s … %d از %d مگابایت" % (
                    label, done // 1048576, total // 1048576,
                )
                self.ui_queue.put(("progress", done / total, text))
            else:
                self.ui_queue.put(
                    ("status", "دانلود %s … %d مگابایت" % (label, done // 1048576))
                )

        try:
            bootstrap.ensure(
                self.bin_dir, log, progress,
                str(self.cfg.get("tools_dir") or ""), proxy=proxy,
            )
            self.ui_queue.put(("bootstrap_done", True, ""))
        except Exception as exc:  # noqa: BLE001
            log("خطا: %s" % exc)
            self.ui_queue.put(("bootstrap_done", False, str(exc)))

    # ---------- تشخیص و تست اتصال ----------
    def _detect_proxy(self, quiet: bool = False) -> None:
        self.conn_var.set("auto")
        self._on_conn_change()
        if not quiet:
            self._append_log("جست‌وجوی پروکسی روی 127.0.0.1 …")
        self.conn_status_var.set("در حال جست‌وجوی پروکسی محلی…")
        threading.Thread(target=self._detect_job, daemon=True).start()

    def _detect_job(self) -> None:
        try:
            found = connection.detect_local_proxy(
                progress=lambda message: self.ui_queue.put(("log", message))
            )
        except Exception as exc:  # noqa: BLE001
            self.ui_queue.put(("log", "خطا در جست‌وجو: %s" % exc))
            found = ""
        self.detected_proxy = found
        self.detect_done.set()
        self.ui_queue.put(("detected", found))

    def _test_connection(self) -> None:
        proxy = self._current_proxy()
        self.conn_status_var.set("در حال تست اتصال…")
        self.progress["value"] = 0
        threading.Thread(target=self._test_job, args=(proxy,), daemon=True).start()

    def _test_job(self, proxy: str) -> None:
        try:
            ok, message = connection.check(proxy)
        except Exception as exc:  # noqa: BLE001
            ok, message = False, "تست اتصال ناموفق بود: %s" % exc
        self.ui_queue.put(("conn_status", (ok, message)))

    # ---------- دانلود ----------
    def _quality_value(self) -> str:
        current = self.quality_var.get()
        for label, value in downloader.QUALITY_LABELS:
            if label == current:
                return value
        return "best"

    def _collect_options(self) -> Options | None:
        url = self.url_var.get().strip()
        if not url.startswith(("http://", "https://")):
            messagebox.showwarning(TITLE, "اول یک لینک معتبر (با https://) وارد کنید.")
            return None
        if not bootstrap.tools_present(self.bin_dir):
            messagebox.showerror(
                TITLE,
                "ابزارهای yt-dlp و ffmpeg آماده نیستند.\n\n"
                "یا صبر کنید تا نصب خودکار تمام شود، یا با دکمه‌ی\n"
                "«ابزارها از پوشه‌ی دلخواه…» فایل‌ها را معرفی کنید.",
            )
            return None

        proxy = self._current_proxy()
        if proxy and connection.parse_proxy(proxy) is None:
            messagebox.showerror(
                TITLE,
                "آدرس پروکسی معتبر نیست.\nنمونه‌ی درست: socks5h://127.0.0.1:1080",
            )
            return None
        if self.conn_var.get() == "auto" and not proxy:
            self._append_log("پروکسی محلی پیدا نشد؛ اتصال مستقیم امتحان می‌شود.")

        out = Path(self.output_var.get().strip() or str(settings.default_output_dir()))
        try:
            out.mkdir(parents=True, exist_ok=True)
        except OSError:
            messagebox.showerror(TITLE, "ساخت پوشه‌ی خروجی ممکن نشد:\n%s" % out)
            return None

        mode = self.mode_var.get()
        container = self.container_var.get()
        quality = self._quality_value()
        playlist = self.playlist_var.get()
        opts = Options(
            url=url,
            output_dir=out,
            quality=quality,
            mode=mode,
            container=container if mode == "video" else "mp4",
            audio_format=container if mode == "audio" else "mp3",
            playlist=playlist,
            item_start=self.item_start.get().strip() if playlist else "",
            item_end=self.item_end.get().strip() if playlist else "",
            subtitles=self.subs_var.get(),
            resume=self.resume_var.get(),
            archive_path=str(settings.archive_file())
            if self.archive_var.get() else "",
            proxy=proxy,
            force_ipv6=self.ipv6_var.get(),
        )

        self.cfg.update({
            "output_dir": str(out),
            "quality": quality,
            "mode": mode,
            "container": container if mode == "video"
            else self.cfg.get("container", "mp4"),
            "audio_format": container if mode == "audio"
            else self.cfg.get("audio_format", "mp3"),
            "playlist": opts.playlist,
            "subtitles": opts.subtitles,
            "connection": self.conn_var.get(),
            "proxy": self.proxy_var.get().strip(),
            "force_ipv6": opts.force_ipv6,
            "resume": opts.resume,
            "use_archive": self.archive_var.get(),
            "last_job": {
                "url": opts.url,
                "output_dir": str(opts.output_dir),
                "quality": opts.quality,
                "mode": opts.mode,
                "container": opts.container,
                "audio_format": opts.audio_format,
                "playlist": opts.playlist,
                "item_start": opts.item_start,
                "item_end": opts.item_end,
                "subtitles": opts.subtitles,
            },
        })
        settings.save(self.cfg)
        self._refresh_last_job_label()
        return opts

    def _start(self) -> None:
        if self.busy:
            return
        opts = self._collect_options()
        if opts is None:
            return
        self.stop_event.clear()
        self._set_busy(True)
        self.progress["value"] = 0
        self.status_var.set("شروع دانلود…")
        if opts.proxy:
            self._append_log("دانلود از طریق پروکسی %s" % opts.proxy)
        if opts.resume:
            self._append_log("حالت ادامه فعال است؛ فایل نیمه‌تمام از همان‌جا ادامه می‌یابد.")
        if opts.mode == "video" and opts.container == "mp4":
            self._append_log(
                "در حالت MP4 از H.264 با صدای AAC استفاده می‌شود تا در ویندوز "
                "صدا داشته باشد (حداکثر 1080p). برای 2K/4K فرمت MKV را بزنید."
            )
        self.worker = threading.Thread(
            target=self._download_job, args=(opts,), daemon=True
        )
        self.worker.start()

    def _resume_last(self) -> None:
        url = str((self.cfg.get("last_job") or {}).get("url", "")).strip()
        if not url:
            messagebox.showinfo(TITLE, "هنوز دانلودی انجام نشده است.")
            return
        self.url_var.set(url)
        self.notebook.select(self.tab_download)
        self._append_log("ادامه‌ی دانلود قبلی: %s" % url)
        self._start()

    def _download_job(self, opts: Options) -> None:
        def on_line(line: str) -> None:
            self.ui_queue.put(("log", line))

        def on_progress(fraction: float, text: str) -> None:
            self.ui_queue.put(("progress", fraction, text))

        def on_final(path_text: str) -> None:
            path = Path(path_text)
            if path.suffix.lower() not in (".mp4", ".mkv", ".webm", ".mov", ".avi"):
                return
            has_audio = downloader.has_audio_stream(
                self.bin_dir / "ffprobe.exe", path
            )
            if has_audio is False:
                self.ui_queue.put((
                    "log",
                    "هشدار: فایل «%s» صدا ندارد. فرمت MKV را انتخاب کنید و "
                    "دوباره دانلود کنید." % path.name,
                ))
            elif has_audio:
                self.ui_queue.put((
                    "log", "بررسی شد: «%s» تصویر و صدا دارد." % path.name,
                ))

        try:
            code = downloader.run(
                self.bin_dir, opts, on_line, on_progress, self.stop_event, on_final
            )
        except FileNotFoundError:
            self.ui_queue.put(("download_done", 1,
                               "ابزارها پیدا نشدند. برنامه را ببندید و دوباره باز کنید."))
            return
        except Exception as exc:  # noqa: BLE001
            self.ui_queue.put(("log", "خطای غیرمنتظره: %s" % exc))
            self.ui_queue.put(("download_done", 1, "خطا رخ داد — گزارش پایین را ببینید."))
            return

        if self.stop_event.is_set():
            self.ui_queue.put(("download_done", 1,
                               "متوقف شد. با «ادامه‌ی آخرین دانلود» از همان‌جا ادامه دهید."))
        elif code == 0:
            self.ui_queue.put(("log", "دانلود کامل شد."))
            self.ui_queue.put(("download_done", 0, "تمام شد! فایل در پوشه‌ی خروجی است."))
        else:
            self.ui_queue.put(("download_done", code,
                               "دانلود ناموفق بود (کد %d) — گزارش را ببینید." % code))

    def _stop(self) -> None:
        if self.busy:
            self.stop_event.set()
            self.status_var.set("در حال توقف… فایل نیمه‌تمام نگه داشته می‌شود.")

    # ---------- کارهای جانبی ----------
    def _browse_output(self) -> None:
        folder = filedialog.askdirectory(initialdir=self.output_var.get() or None)
        if folder:
            self.output_var.set(os.path.normpath(folder))

    def _open_folder(self) -> None:
        folder = self.output_var.get().strip() or str(settings.default_output_dir())
        try:
            Path(folder).mkdir(parents=True, exist_ok=True)
            os.startfile(folder)  # type: ignore[attr-defined]
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror(TITLE, "باز کردن پوشه ممکن نشد:\n%s" % exc)

    def _pick_tools(self) -> None:
        folder = filedialog.askdirectory(
            title="پوشه‌ای که yt-dlp.exe و ffmpeg.exe در آن است"
        )
        if not folder:
            return
        copied = bootstrap.copy_from(Path(folder), self.bin_dir)
        self._refresh_tools_async()
        if copied:
            self.cfg["tools_dir"] = folder
            settings.save(self.cfg)
            messagebox.showinfo(TITLE, "کپی شد: " + ", ".join(copied))
        else:
            messagebox.showwarning(
                TITLE, "در آن پوشه yt-dlp.exe یا ffmpeg.exe پیدا نشد."
            )

    def _update_ytdlp(self) -> None:
        if self.busy:
            messagebox.showinfo(TITLE, "اول صبر کنید کار فعلی تمام شود.")
            return
        self._set_busy(True)
        self.status_var.set("در حال به‌روزرسانی yt-dlp…")
        proxy = self._current_proxy()

        def job() -> None:
            def progress(done: int, total: int, label: str) -> None:
                if total > 0:
                    self.ui_queue.put(
                        ("progress", done / total, "به‌روزرسانی %s …" % label)
                    )

            try:
                version = bootstrap.update_ytdlp(
                    self.bin_dir, self.log, progress, proxy=proxy
                )
                self.ui_queue.put(("bootstrap_done", True,
                                   "yt-dlp به‌روز شد (%s)." % (version or "نسخه نامشخص")))
            except Exception as exc:  # noqa: BLE001
                self.ui_queue.put(("log", "خطا در به‌روزرسانی: %s" % exc))
                self.ui_queue.put(("bootstrap_done", False, str(exc)))

        threading.Thread(target=job, daemon=True).start()

    # ---------- کانفیگ v2ray ----------
    def _node_refresh_status(self) -> None:
        total = len(self.node_by_iid)
        alive = sum(1 for item in self.node_by_iid.values() if item.alive)
        self.node_status.set("آماده — %d سالم (%d تست‌شده)" % (alive, total)
                             if total else "آماده")

    def _node_sort(self, key: str) -> None:
        items = list(self.node_tree.get_children())

        def score(iid: str):
            item = self.node_by_iid.get(iid)
            if item is None:
                return 0
            if key == "ping":
                return item.ping_ms or 1e9
            if key == "proto":
                return item.protocol
            if key == "server":
                return item.endpoint
            return item.title

        try:
            ordered = sorted(items, key=score, reverse=False)
        except TypeError:
            return
        for index, iid in enumerate(ordered):
            self.node_tree.move(iid, "", index)
        self._node_stripe()

    def _node_stripe(self) -> None:
        """ردیف‌های یکی‌درمیان با پس‌زمینه‌ی روشن، برای خوانایی جدول."""
        try:
            self.node_tree.tag_configure("odd", background="#eef2ff")
        except tk.TclError:
            return
        for index, iid in enumerate(self.node_tree.get_children()):
            self.node_tree.item(iid, tags=("odd",) if index % 2 else ())

    def _node_short_name(self, node) -> str:
        text = node.title
        if "://" in text or len(text) > 40:
            text = ""
        return text or node.endpoint

    def _node_add(self, node) -> None:
        name = self._node_short_name(node)
        values = (name, node.protocol, node.endpoint, "%.0f" % node.ping_ms)
        iid = self.node_by_url.get(node.raw)
        if iid is not None:
            self.node_tree.item(iid, values=values)
            self.node_by_iid[iid] = node
        else:
            iid = self.node_tree.insert("", "end", values=values)
            self.node_by_url[node.raw] = iid
            self.node_by_iid[iid] = node

    def _node_start(self) -> None:
        if self.node_running:
            return
        try:
            limit = max(50, min(2000, int(self.node_limit.get())))
        except (TypeError, ValueError):
            limit = 400
        self.node_limit.set(str(limit))
        self.cfg["node_limit"] = str(limit)
        settings.save(self.cfg)

        self.node_stop.clear()
        self.node_running = True
        self.node_btn.configure(state="disabled")
        self.node_stop_btn.configure(state="normal")
        self._append_log("جمع‌آوری کانفیگ v2ray شروع شد.")
        threading.Thread(
            target=self._node_job,
            args=(self._current_proxy(), limit,
                  list(self.cfg.get("node_sources", []))),
            daemon=True,
        ).start()

    def _node_job(self, proxy: str, limit: int, extra) -> None:
        def emit(kind: str, payload=None) -> None:
            self.ui_queue.put(("node_" + kind, payload))

        try:
            nodes.run(proxy, limit, extra, self.node_stop, emit)
        except Exception as exc:  # noqa: BLE001
            self.ui_queue.put(("node_log", "خطا: %s" % exc))
            self.ui_queue.put(("node_done", (0, 0)))

    def _node_stop_run(self) -> None:
        if self.node_running:
            self.node_stop.set()
            self.node_status.set("در حال توقف…")

    def _node_finish(self, tested: int, alive: int) -> None:
        self.node_running = False
        self.node_btn.configure(state="normal")
        self.node_stop_btn.configure(state="disabled")
        self._node_sort("ping")
        if self.node_stop.is_set():
            self.node_status.set("متوقف شد — %d سالم از %d" % (alive, tested))
        elif not alive:
            self.node_status.set(
                "هیچ کانفیگ سالمی پیدا نشد. VPN را روشن کنید و دوباره امتحان کنید."
            )
        else:
            self.node_status.set(
                "تمام شد — %d سالم از %d. کپی کنید و در v2rayN وارد کنید."
                % (alive, tested)
            )

        if self.pending_connect:
            self.pending_connect = False
            if self.node_tree.get_children():
                self._node_connect(auto=True)
            else:
                self._set_chip("کانفیگی پیدا نشد", BAD_RED)
                self._append_log(
                    "هیچ کانفیگی پیدا نشد؛ برای رسیدن به منابع گیت‌هاب به "
                    "اتصال سالم نیاز است (VPN سیستمی را روشن کنید)."
                )

    def _node_selected(self):
        selection = self.node_tree.selection()
        if not selection:
            return None
        return self.node_by_iid.get(selection[0])

    def _node_copy_one(self) -> None:
        node = self._node_selected()
        if node is None:
            messagebox.showinfo(TITLE, "اول یک ردیف را انتخاب کنید.")
            return
        try:
            self.clipboard_clear()
            self.clipboard_append(node.raw)
        except tk.TclError:
            pass
        self._append_log("در کلیپ‌بورد کپی شد: %s (%s)" % (node.endpoint, node.protocol))

    def _node_copy_all(self) -> None:
        items = list(self.node_by_iid.values())
        if not items:
            messagebox.showinfo(TITLE, "فهرست خالی است.")
            return
        items.sort(key=lambda item: item.ping_ms or 1e9)
        payload = nodes.to_subscription(items)
        try:
            self.clipboard_clear()
            self.clipboard_append(payload)
        except tk.TclError:
            pass
        self._append_log("آبونمان %d کانفیگ در کلیپ‌بورد کپی شد." % len(items))

    def _node_clear(self) -> None:
        for iid in self.node_tree.get_children():
            self.node_tree.delete(iid)
        self.node_by_iid.clear()
        self.node_by_url.clear()
        self._node_refresh_status()

    def _node_add_source(self) -> None:
        url = self.node_source_var.get().strip()
        if not url.startswith(("http://", "https://")):
            messagebox.showinfo(
                TITLE, "آدرس منبع باید با http:// یا https:// شروع شود."
            )
            return
        sources = list(self.cfg.get("node_sources", []))
        if url not in sources:
            sources.append(url)
            self.cfg["node_sources"] = sources
            settings.save(self.cfg)
        self.node_source_var.set("")
        self._append_log("منبع اضافه شد: %s" % url)

    # ---------- اتصال با کانفیگ انتخاب‌شده ----------
    def _download_proxy(self) -> str:
        """پروکسی مناسب برای دانلود خودِ هسته (نه تونلی که خودمان می‌سازیم)."""
        proxy = self._current_proxy()
        if not proxy or connection.parse_proxy(proxy) is None:
            return ""
        if connection.check(proxy, timeout=5.0)[0]:
            return proxy
        self._append_log("پروکسی فعلی جواب نداد؛ دانلود مستقیم امتحان می‌شود.")
        return ""

    def _node_connect(self, auto: bool = False) -> None:
        node = self._node_selected()
        if node is None and auto:
            children = self.node_tree.get_children()
            if children:
                self.node_tree.selection_set(children[0])
                self.node_tree.see(children[0])
                node = self.node_by_iid.get(children[0])
        if node is None and auto and not self.pending_connect:
            # هیچ کانفیگی نداریم: اول جمع‌آوری، بعد خودکار وصل می‌شود
            self.pending_connect = True
            self._set_chip("جست‌وجوی کانفیگ…", ACCENT_DARK)
            self.notebook.select(self.tab_nodes)
            self._append_log(
                "اتصال: اول کانفیگ‌ها جمع‌آوری و پینگ می‌شوند، بعد خودکار به "
                "سالم‌ترین وصل می‌شوم."
            )
            if not self.node_running:
                self._node_start()
            return
        if node is None:
            messagebox.showinfo(
                TITLE,
                "هنوز کانفیگی پیدا نشده است.\n\n"
                "«اتصال سریع به v2ray» را بزنید تا خودش کانفیگ‌ها را جمع کند "
                "و به بهترین وصل شود، یا در تب «کانفیگ v2ray» اول «شروع» را "
                "بزنید و بعد یک ردیف را انتخاب کنید.",
            )
            return
        if self.tunnel_connecting:
            return
        self.tunnel_connecting = True
        self.node_connect_btn.configure(state="disabled")
        self.node_tunnel_var.set("در حال اتصال به %s …" % node.endpoint)
        self._set_chip("در حال اتصال…", ACCENT_DARK)
        self._append_log(
            "اتصال به کانفیگ %s (%s)…" % (node.endpoint, node.protocol)
        )
        threading.Thread(
            target=self._node_connect_job, args=(node,), daemon=True
        ).start()

    def _node_connect_job(self, node) -> None:
        def log(message: str) -> None:
            self.ui_queue.put(("node_log", message))

        def progress(done: int, total: int, label: str) -> None:
            if total > 0:
                text = "دانلود %s … %d از %d مگابایت" % (
                    label, done // 1048576, total // 1048576,
                )
            else:
                text = "دانلود %s … %d مگابایت" % (label, done // 1048576)
            self.ui_queue.put(("node_status", text))

        try:
            core = v2ray.ensure_core(
                self.bin_dir, log, progress, proxy=self._download_proxy(),
                extra_dir=str(self.cfg.get("tools_dir") or ""),
            )
            self.ui_queue.put(
                ("node_status", "راه‌اندازی تونل با %s…" % node.endpoint)
            )
            self.tunnel.start(node, core, log)
            ok, message = connection.check(self.tunnel.socks_url, timeout=12.0)
            if ok:
                self.ui_queue.put(("tunnel_up", (self.tunnel.proxy_url, message)))
                return
            detail = self.tunnel.last_error()
            self.tunnel.stop()
            self.ui_queue.put((
                "tunnel_failed",
                "%s\n%s" % (message, detail) if detail else message,
            ))
        except Exception as exc:  # noqa: BLE001
            self.tunnel.stop()
            self.ui_queue.put(("tunnel_failed", str(exc)))

    def _tunnel_connected(self, proxy_url: str, message: str) -> None:
        self.tunnel_connecting = False
        self.tunnel_proxy = proxy_url
        self.node_connect_btn.configure(state="normal")
        self.node_disconnect_btn.configure(state="normal")
        self.conn_var.set("proxy")
        self.proxy_var.set(proxy_url)
        self._on_conn_change()
        self.cfg["connection"] = "proxy"
        self.cfg["proxy"] = proxy_url
        settings.save(self.cfg)
        self.detected_proxy = proxy_url
        self.detect_done.set()
        self.conn_status_var.set("متصل به کانفیگ انتخابی — %s" % proxy_url)
        self.node_tunnel_var.set("تونل: متصل روی %s" % proxy_url)
        self._set_chip("متصل به v2ray", OK_GREEN)
        self._append_log("تونل برقرار شد: %s" % message)
        self._append_log("از این به بعد دانلودها از %s عبور می‌کنند." % proxy_url)

    def _tunnel_failed(self, message: str) -> None:
        self.tunnel_connecting = False
        self.node_connect_btn.configure(state="normal")
        self.node_disconnect_btn.configure(
            state="normal" if self.tunnel.running else "disabled"
        )
        self.node_tunnel_var.set("تونل: اتصال برقرار نشد")
        self._set_chip("اتصال برقرار نشد", BAD_RED)
        first = (message or "").splitlines()
        self.conn_status_var.set(first[0] if first else "اتصال ناموفق بود.")
        self._append_log("اتصال ناموفق: " + (message or "").replace("\n", " | "))

    def _node_disconnect(self) -> None:
        was_connected = bool(self.tunnel_proxy) or self.tunnel.running
        self.tunnel.stop()
        self.node_disconnect_btn.configure(state="disabled")
        self.node_tunnel_var.set("تونل: قطع")
        if not was_connected:
            return
        self._append_log("تونل داخلی بسته شد.")
        if self.proxy_var.get().strip() == self.tunnel_proxy:
            self.conn_var.set("auto")
            self.proxy_var.set("")
            self.cfg["connection"] = "auto"
            self.cfg["proxy"] = ""
            settings.save(self.cfg)
            self._on_conn_change()
            self.detected_proxy = ""
            self.detect_done.clear()
            self._detect_proxy(quiet=True)
        self.tunnel_proxy = ""
        self.conn_status_var.set("اتصال به تونل داخلی قطع شد.")
        self._set_chip("قطع", MUTED)

    # ---------- پروکسی‌یاب ----------
    def _spider_sort(self, sort_key: str) -> None:
        items = list(self.spider_tree.get_children())

        def key_of(iid: str):
            result = self.spider_by_iid.get(iid)
            if result is None:
                return 0
            if sort_key == "ping":
                return result.ping_ms
            if sort_key == "speed":
                return result.speed_kbps
            if sort_key == "yt":
                return 1 if result.youtube else 0
            if sort_key == "score":
                return result.score
            if sort_key == "proto":
                return result.scheme
            return result.endpoint

        reverse = sort_key in ("speed", "yt", "score")
        try:
            ordered = sorted(items, key=key_of, reverse=reverse)
        except TypeError:
            return
        for index, iid in enumerate(ordered):
            self.spider_tree.move(iid, "", index)
        self.spider_sort_by.set(sort_key)

    def _spider_add(self, result, update: bool = False) -> None:
        values = (
            result.endpoint,
            "SOCKS5" if result.scheme.startswith("socks5") else "HTTP",
            "%.0f" % result.ping_ms,
            ("%.0f" % result.speed_kbps) if result.speed_kbps else "—",
            "بله" if result.youtube else "نه",
            "%.1f" % result.score,
        )
        tag = "ok" if result.youtube else "bad"
        iid = self.spider_by_url.get(result.url)
        if iid is not None and update:
            self.spider_tree.item(iid, values=values, tags=(tag,))
            self.spider_by_iid[iid] = result
        elif iid is None:
            iid = self.spider_tree.insert("", "end", values=values, tags=(tag,))
            self.spider_by_url[result.url] = iid
            self.spider_by_iid[iid] = result

    def _spider_start(self) -> None:
        if self.spider_running or self.busy:
            return
        try:
            limit = max(50, min(3000, int(self.spider_max.get())))
        except (TypeError, ValueError):
            limit = 500
        try:
            deep = max(0, min(40, int(self.spider_deep.get())))
        except (TypeError, ValueError):
            deep = 12
        self.spider_max.set(str(limit))
        self.spider_deep.set(str(deep))
        self.cfg["spider_max"] = str(limit)
        self.cfg["spider_deep"] = str(deep)
        settings.save(self.cfg)

        self.spider_stop.clear()
        self.spider_running = True
        self.spider_btn.configure(state="disabled")
        self.spider_stop_btn.configure(state="normal")
        self.spider_status.set("در حال جمع‌آوری فهرست…")
        self._append_log("پروکسی‌یاب شروع شد (حداکثر %d پروکسی)." % limit)
        threading.Thread(
            target=self._spider_job,
            args=(self._current_proxy(), limit, deep),
            daemon=True,
        ).start()

    def _spider_job(self, proxy: str, limit: int, deep: int) -> None:
        def emit(kind: str, payload=None) -> None:
            self.ui_queue.put(("spider_" + kind, payload))

        try:
            spider.run(proxy, limit, deep, self.spider_stop, emit)
        except Exception as exc:  # noqa: BLE001
            self.ui_queue.put(("spider_log", "خطای پروکسی‌یاب: %s" % exc))
            self.ui_queue.put(("spider_done", (0, 0, 0)))

    def _spider_stop_run(self) -> None:
        if self.spider_running:
            self.spider_stop.set()
            self.spider_status.set("در حال توقف…")

    def _spider_finish(self, tested: int, alive: int) -> None:
        self.spider_running = False
        self.spider_btn.configure(state="normal")
        self.spider_stop_btn.configure(state="disabled")
        self._spider_sort(self.spider_sort_by.get() or "score")
        if self.spider_stop.is_set():
            self.spider_status.set(
                "متوقف شد — تست‌شده %d، سالم %d" % (tested, alive)
            )
        elif not alive:
            self.spider_status.set(
                "هیچ پروکسی سالمی پیدا نشد. یک VPN روشن کنید و دوباره امتحان کنید."
            )
        else:
            self.spider_status.set(
                "تمام شد — %d سالم از %d تست‌شده. یک ردیف را انتخاب و "
                "«استفاده» را بزنید." % (alive, tested)
            )

    def _spider_use(self) -> None:
        selection = self.spider_tree.selection()
        if not selection:
            messagebox.showinfo(TITLE, "اول یک ردیف از فهرست را انتخاب کنید.")
            return
        result = self.spider_by_iid.get(selection[0])
        if result is None:
            return
        self.conn_var.set("proxy")
        self.proxy_var.set(result.url)
        self._on_conn_change()
        self.cfg["connection"] = "proxy"
        self.cfg["proxy"] = result.url
        settings.save(self.cfg)
        self.notebook.select(self.tab_network)
        self.conn_status_var.set("پروکسی انتخاب شد: %s" % result.url)
        self._append_log("پروکسی فعال شد: %s" % result.url)

    def _spider_retest(self) -> None:
        selection = self.spider_tree.selection()
        if not selection:
            messagebox.showinfo(TITLE, "اول یک ردیف را انتخاب کنید.")
            return
        result = self.spider_by_iid.get(selection[0])
        if result is None:
            return
        self.spider_status.set("تست مجدد %s …" % result.endpoint)

        def job() -> None:
            fresh = spider.probe((result.host, result.port, result.scheme), True)
            if fresh is None:
                self.ui_queue.put(
                    ("spider_log", "%s دیگر پاسخ نمی‌دهد." % result.endpoint)
                )
                return
            self.ui_queue.put(("spider_update", fresh))
            self.ui_queue.put((
                "spider_log",
                "تست مجدد %s: %s" % (
                    fresh.endpoint, "سالم" if fresh.youtube else "ناموفق"
                ),
            ))

        threading.Thread(target=job, daemon=True).start()

    def _spider_clear(self) -> None:
        for iid in self.spider_tree.get_children():
            self.spider_tree.delete(iid)
        self.spider_by_iid.clear()
        self.spider_by_url.clear()
        self.spider_status.set("فهرست پاک شد.")

    def _on_close(self) -> None:
        self.stop_event.set()
        self.spider_stop.set()
        self.node_stop.set()
        self.tunnel.stop()
        self.destroy()


def main() -> None:
    App().mainloop()
