import json
import os
import queue
import re
import secrets
import shutil
import subprocess
import sys
import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import ttk, messagebox

APP_TITLE = "YK MAIL Installer"
# exe olarak çalışırken app-source, exe dosyasının yanında aranır.
BASE = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
SOURCE = BASE / "app-source"
CLI = ["npx.cmd", "--yes", "cf@1.4.0"]

BG, CARD, INK, MUTED, LINE, SOFT = "#f2f5f7", "#ffffff", "#132b36", "#5d6f79", "#d8e1e6", "#e8eef1"
ACCENT, ACCENT_HOVER = "#0b7d69", "#096654"
SIDE, SIDE_ACTIVE, SIDE_MUTED = "#0f2d3a", "#1d4a5b", "#93adb8"
WARN_BG, WARN_LINE, WARN_INK = "#fff5df", "#e0a22b", "#6f4a05"
STATUS_COLORS = {"#ff8c8c": "#b42318"}
STEPS = ["Başlangıç", "Cloudflare", "Alan adı", "Kontrol ve özet", "Yönetici", "Kurulum"]
STEP_OF = {"Hoş geldin": 0, "Cloudflare bağlantısı": 1, "Cloudflare hesabına bağlan": 1, "Alan adı seçimi": 2,
           "DNS güvenlik kontrolü": 3, "Kurulum özeti": 3, "Yönetici hesabı": 4, "Kurulum yapılıyor": 5,
           "Kurulum adımları tamamlandı": 6}


def extract_json(output):
    decoder = json.JSONDecoder()
    found = []
    end = 0
    for i, char in enumerate(output):
        # Okunan bir JSON'un içindeki alt nesne/dizileri ayrıca sayma.
        if i < end or char not in "[{":
            continue
        try:
            value, end = decoder.raw_decode(output, i)
            found.append(value)
        except json.JSONDecodeError:
            pass
    return found


def collect_zones(value):
    zones = []
    if isinstance(value, list):
        for item in value:
            zones.extend(collect_zones(item))
    elif isinstance(value, dict):
        if isinstance(value.get("name"), str) and isinstance(value.get("id"), str):
            zones.append({"name": value["name"], "id": value["id"]})
        for key in ("result", "zones", "data", "items"):
            if key in value:
                zones.extend(collect_zones(value[key]))
    unique = {z["id"]: z for z in zones}
    return list(unique.values())


def extract_records(output):
    candidates = extract_json(output)
    arrays = [x for x in candidates if isinstance(x, list)]
    if arrays:
        return arrays[-1]
    for item in reversed(candidates):
        if isinstance(item, dict):
            for key in ("result", "records"):
                if isinstance(item.get(key), list):
                    return item[key]
    raise RuntimeError("DNS çıktısı okunamadı. Güvenlik için kurulum durduruldu.")


def extract_api_result(output, label):
    candidates = extract_json(output)
    for item in reversed(candidates):
        if isinstance(item, dict):
            if item.get("success") is False:
                errors = item.get("errors") or item.get("messages") or []
                detail = "; ".join(str(x.get("message", x)) if isinstance(x, dict) else str(x) for x in errors)
                raise RuntimeError(f"{label}: {detail or 'Cloudflare API işlemi başarısız.'}")
            if isinstance(item.get("result"), dict):
                return item["result"]
            if any(k in item for k in ("enabled", "status", "id")):
                return item
    raise RuntimeError(f"{label}: Cloudflare yanıtı okunamadı. İşlem güvenlik için durduruldu.")


class Installer:
    def __init__(self, root):
        self.root = root
        root.title(APP_TITLE)
        # Windows ekran ölçeğine (%125, %150) göre boyutlar; pencere ekrandan taşmaz.
        self.scale = max(1.0, root.winfo_fpixels("1i") / 96)
        width = min(self.px(980), root.winfo_screenwidth() - 40)
        height = min(self.px(700), root.winfo_screenheight() - 100)
        root.geometry(f"{width}x{height}")
        root.minsize(min(self.px(760), width), min(self.px(480), height))
        root.configure(bg=BG)
        self.events = queue.Queue()
        self.busy = False
        self.zones = []
        self.zone = None
        self.email_zone = None
        self.web_zone = None
        self.hostname = None
        self.worker_name = None
        self.db_name = None
        self.db_id = None
        self.admin_user = None
        self.admin_pass = None
        self.status_label = None
        self.style = ttk.Style()
        self.style.theme_use("clam")
        self.style.configure("TCombobox", padding=self.px(8), fieldbackground=CARD, background=CARD,
                             foreground=INK, bordercolor=LINE, lightcolor=LINE, darkcolor=LINE, arrowcolor=ACCENT)
        self.style.map("TCombobox", fieldbackground=[("readonly", CARD)], foreground=[("readonly", INK)],
                       selectbackground=[("readonly", CARD)], selectforeground=[("readonly", INK)],
                       bordercolor=[("focus", ACCENT)])
        self.build_layout()
        self.show_welcome()
        root.after(150, self.poll)

    def px(self, value):
        return int(value * self.scale)

    def build_layout(self):
        self.root.grid_columnconfigure(1, weight=1)
        self.root.grid_rowconfigure(0, weight=1)

        side = tk.Frame(self.root, bg=SIDE, width=self.px(220))
        side.grid(row=0, column=0, rowspan=2, sticky="ns")
        side.pack_propagate(False)
        tk.Label(side, text="✉  YK MAIL", font=("Segoe UI", 18, "bold"), fg="white", bg=SIDE).pack(anchor="w", padx=self.px(22), pady=(self.px(28), 0))
        tk.Label(side, text="Kurulum sihirbazı", font=("Segoe UI", 9), fg=SIDE_MUTED, bg=SIDE).pack(anchor="w", padx=self.px(24), pady=(2, self.px(30)))
        self.step_labels = []
        for name in STEPS:
            item = tk.Label(side, font=("Segoe UI", 10), anchor="w", padx=self.px(14), pady=self.px(9))
            item.pack(fill="x", padx=self.px(10), pady=1)
            self.step_labels.append((item, name))

        # Alt çubuk ayrı bir satırda durur: içerik ne kadar uzun olursa olsun butonlar görünür.
        footer_wrap = tk.Frame(self.root, bg=CARD)
        footer_wrap.grid(row=1, column=1, sticky="ew")
        tk.Frame(footer_wrap, bg=LINE, height=1).pack(fill="x")
        self.footer = tk.Frame(footer_wrap, bg=CARD, padx=self.px(34), pady=self.px(14), height=self.px(72))
        self.footer.pack(fill="x")

        area = tk.Frame(self.root, bg=BG)
        area.grid(row=0, column=1, sticky="nsew")
        area.grid_rowconfigure(0, weight=1)
        area.grid_columnconfigure(0, weight=1)
        self.canvas = tk.Canvas(area, bg=BG, highlightthickness=0, width=1, height=1)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        scrollbar = ttk.Scrollbar(area, orient="vertical", command=self.canvas.yview)
        scrollbar.grid(row=0, column=1, sticky="ns")
        def on_scroll(first, last):
            # Kaydırma çubuğu yalnızca içerik sığmadığında görünür.
            if float(first) <= 0 and float(last) >= 1:
                scrollbar.grid_remove()
            else:
                scrollbar.grid()
            scrollbar.set(first, last)
        self.canvas.configure(yscrollcommand=on_scroll)
        self.body = tk.Frame(self.canvas, bg=BG, padx=self.px(34), pady=self.px(24))
        window = self.canvas.create_window(0, 0, window=self.body, anchor="nw")
        self.body.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=(0, 0, e.width, e.height)))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(window, width=e.width))
        self.root.bind_all("<MouseWheel>", self.on_wheel)

    def on_wheel(self, event):
        if isinstance(event.widget, str):  # açılır listenin kendi kaydırması
            return
        if self.body.winfo_height() > self.canvas.winfo_height():
            self.canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")

    def set_step(self, current):
        for i, (item, name) in enumerate(self.step_labels):
            if i < current:
                item.configure(text=f"✓   {name}", fg="#7fd8c4", bg=SIDE, font=("Segoe UI", 10))
            elif i == current:
                item.configure(text=f"{i + 1}   {name}", fg="white", bg=SIDE_ACTIVE, font=("Segoe UI", 10, "bold"))
            else:
                item.configure(text=f"{i + 1}   {name}", fg=SIDE_MUTED, bg=SIDE, font=("Segoe UI", 10))

    def clear(self):
        for w in self.body.winfo_children() + self.footer.winfo_children():
            w.destroy()
        self.canvas.yview_moveto(0)

    def wrap(self, widget):
        widget.bind("<Configure>", lambda e: widget.configure(wraplength=max(e.width - 8, 100)))
        return widget

    def heading(self, title, subtitle):
        self.set_step(STEP_OF.get(title, 0))
        self.wrap(tk.Label(self.body, text=title, font=("Segoe UI", 22, "bold"), fg=INK, bg=BG, anchor="w", justify="left")).pack(fill="x")
        self.wrap(tk.Label(self.body, text=subtitle, font=("Segoe UI", 10), fg=MUTED, bg=BG, anchor="w", justify="left")).pack(fill="x", pady=(self.px(4), self.px(18)))

    def label(self, parent, text, **kw):
        options = {"font": ("Segoe UI", 10), "fg": INK, "bg": parent["bg"]}
        options.update(kw)  # fg gibi değerler çakışmadan değiştirilebilir
        return tk.Label(parent, text=text, **options)

    def card(self):
        frame = tk.Frame(self.body, bg=CARD, padx=self.px(22), pady=self.px(18), highlightthickness=1, highlightbackground=LINE, highlightcolor=LINE)
        frame.pack(fill="x", pady=(0, self.px(14)))
        return frame

    def notice(self, text):
        box = tk.Frame(self.body, bg=WARN_BG)
        box.pack(fill="x", pady=(0, self.px(12)))
        tk.Frame(box, bg=WARN_LINE, width=self.px(4)).pack(side="left", fill="y")
        self.wrap(tk.Label(box, text=text, font=("Segoe UI", 9), fg=WARN_INK, bg=WARN_BG, anchor="w", justify="left")).pack(side="left", fill="x", expand=True, padx=self.px(12), pady=self.px(10))

    def entry(self, parent, variable=None, show=""):
        widget = tk.Entry(parent, textvariable=variable, show=show, font=("Segoe UI", 11), bg=CARD, fg=INK,
                          insertbackground=INK, relief="flat", highlightthickness=1,
                          highlightbackground=LINE, highlightcolor=ACCENT)
        widget.pack(fill="x", ipady=self.px(8))
        return widget

    def button(self, text, command, primary=True):
        color, hover, fg = (ACCENT, ACCENT_HOVER, "white") if primary else (SOFT, LINE, INK)
        widget = tk.Button(self.footer, text=text, command=command, font=("Segoe UI", 10, "bold"), fg=fg, bg=color,
                           activebackground=hover, activeforeground=fg, relief="flat", bd=0, cursor="hand2",
                           padx=self.px(24), pady=self.px(9))
        widget.bind("<Enter>", lambda e: widget.configure(bg=hover))
        widget.bind("<Leave>", lambda e: widget.configure(bg=color))
        widget.pack(side="right" if primary else "left")
        return widget

    def status(self, text, color=MUTED):
        self.status_label = self.wrap(self.label(self.body, text, fg=color, anchor="w", justify="left"))
        self.status_label.pack(fill="x", pady=(self.px(10), 0))

    def set_status(self, text, color=MUTED):
        if self.status_label and self.status_label.winfo_exists():
            self.status_label.configure(text=text, fg=STATUS_COLORS.get(color, color))

    def run(self, command, cwd=None, timeout=300, input_text=None):
        result = subprocess.run(command, cwd=str(cwd) if cwd else None, capture_output=True,
                                text=True, encoding="utf-8", errors="replace", timeout=timeout,
                                input=input_text, shell=False,
                                stdin=subprocess.DEVNULL if input_text is None else None,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        output = (result.stdout or "") + "\n" + (result.stderr or "")
        output = re.sub(r"\x1b\[[0-9;]*m", "", output)  # terminal renk kodlarını temizle
        if result.returncode:
            raise RuntimeError(output.strip()[-5000:] or "Komut başarısız oldu.")
        return output

    def wr(self, args, timeout=300, input_text=None):
        node = shutil.which("node")
        script = SOURCE / "node_modules" / "wrangler" / "bin" / "wrangler.js"
        if not node:
            raise RuntimeError("Node.js bulunamadı. Bu geliştirme sürümünde Node.js kurulu olmalı.")
        if not script.exists():
            npm = shutil.which("npm.cmd") or shutil.which("npm")
            if not npm:
                raise RuntimeError("npm bulunamadı; Wrangler bağımlılıkları kurulamadı.")
            self.run([npm, "ci"], cwd=SOURCE, timeout=600)
        if not script.exists():
            raise RuntimeError("Wrangler kurulumu tamamlanamadı.")
        return self.run([node, str(script), *args], cwd=SOURCE, timeout=timeout, input_text=input_text)

    def require_cf_login(self):
        out = self.run(CLI + ["auth", "whoami"], timeout=60)
        if any(isinstance(x, dict) and x.get("authenticated") is False for x in extract_json(out)):
            raise RuntimeError("Cloudflare oturumu açık değil.")

    def background(self, fn, callback):
        if self.busy:
            return
        self.busy = True
        def job():
            try:
                self.events.put((True, callback, fn()))
            except Exception as e:
                self.events.put((False, str(e), None))
        threading.Thread(target=job, daemon=True).start()

    def poll(self):
        try:
            while True:
                ok, callback, result = self.events.get_nowait()
                self.busy = False
                if ok:
                    callback(result)
                else:
                    self.admin_pass = None
                    try:
                        (BASE / "kurulum-hata.log").write_text(callback, encoding="utf-8")
                        callback += "\n\n(Hata ayrıca kurulum-hata.log dosyasına kaydedildi.)"
                    except OSError:
                        pass
                    self.set_status("İşlem durduruldu: " + callback, "#ff8c8c")
                    if not self.footer.winfo_children():
                        self.button("Başa dön", self.show_welcome, primary=False)
                    messagebox.showerror("İşlem başarısız", callback)
        except queue.Empty:
            pass
        self.root.after(150, self.poll)

    def show_welcome(self):
        self.clear()
        self.heading("Hoş geldin", "Cloudflare üzerinde bağımsız bir YK MAIL kurulumu oluştur.")
        card = self.card()
        self.label(card, "Neler yapılacak?", font=("Segoe UI", 13, "bold")).pack(anchor="w", pady=(0, self.px(8)))
        for item in ("Cloudflare hesabını bağla", "Alan adını ve web alt alan adını seç", "Çakışma kontrolü yap",
                     "Yeni D1 oluştur ve dört migration'ı uygula", "Yeni Worker dağıt", "Yönetici hesabını tanımla"):
            self.label(card, "✓   " + item).pack(anchor="w", pady=self.px(3))
        self.button("Başla", self.check_cf)

    def check_cf(self):
        self.clear(); self.heading("Cloudflare bağlantısı", "Cloudflare CLI oturumunu kontrol ediyoruz.")
        self.status("Bağlantı kontrol ediliyor...")
        def task():
            try:
                self.require_cf_login()
                return True
            except Exception:
                return False
        self.background(task, lambda ok: self.load_zones() if ok else self.show_cf_login())

    def show_cf_login(self):
        self.clear(); self.heading("Cloudflare hesabına bağlan", "Resmî Cloudflare yetkilendirmesi tarayıcıda açılır.")
        card = self.card()
        self.wrap(self.label(card, "Cloudflare girişini kendi resmî ekranında tamamla. Şifreni bu uygulamaya yazma.", anchor="w", justify="left")).pack(fill="x")
        self.status("")
        self.button("Cloudflare ile giriş yap", self.login_cf)

    def login_cf(self):
        self.set_status("Tarayıcı açılıyor...")
        def task():
            self.run(CLI + ["auth", "login", "--no-device", "--force"], timeout=300)
            self.require_cf_login()
        self.background(task, lambda _: self.load_zones())

    def load_zones(self):
        self.clear(); self.heading("Alan adı seçimi", "Cloudflare hesabındaki alan adları yükleniyor.")
        self.status("Alan adları getiriliyor...")
        def task():
            out = self.run(CLI + ["zones", "list"], timeout=120)
            zones = []
            for item in extract_json(out):
                zones.extend(collect_zones(item))
            if not zones:
                raise RuntimeError("Alan adları okunamadı veya hesapta uygun alan adı yok.")
            return zones
        self.background(task, self.show_domains)

    def show_domains(self, zones):
        self.zones = zones
        self.clear()
        self.heading("Alan adı seçimi", "E-posta adresleri ve web sitesi için alan adlarını birbirinden bağımsız seç.")
        names = [z["name"] for z in zones]
        card = self.card()
        gap = (self.px(14), self.px(5))
        self.label(card, "E-posta adreslerinin kullanılacağı domain").pack(anchor="w", pady=(0, self.px(5)))
        self.email_zone_var = tk.StringVar(value=names[0])
        ttk.Combobox(card, textvariable=self.email_zone_var, values=names, state="readonly").pack(fill="x")
        self.label(card, "Web sitesinin yayınlanacağı domain").pack(anchor="w", pady=gap)
        self.web_zone_var = tk.StringVar(value=names[0])
        ttk.Combobox(card, textvariable=self.web_zone_var, values=names, state="readonly").pack(fill="x")
        self.label(card, "Web alt alan adı (ör. mail)").pack(anchor="w", pady=gap)
        self.sub_var = tk.StringVar(value="mail")
        self.entry(card, self.sub_var)
        self.preview = self.label(card, "", fg=ACCENT, font=("Segoe UI", 10, "bold"), justify="left")
        self.preview.pack(anchor="w", pady=(self.px(14), 0))
        def update_preview(*_):
            self.preview.configure(text=f"E-posta domaini: {self.email_zone_var.get().strip()}\nWeb adresi: {self.sub_var.get().strip()}.{self.web_zone_var.get().strip()}")
        self.email_zone_var.trace_add("write", update_preview)
        self.web_zone_var.trace_add("write", update_preview)
        self.sub_var.trace_add("write", update_preview)
        update_preview()
        self.status("DNS kontrolü yalnızca web adresinde yapılır. Mevcut e-posta kayıtları değiştirilmez.")
        self.button("DNS kontrolü", self.check_dns)

    def check_dns(self):
        email_zone_name = self.email_zone_var.get().strip().lower()
        web_zone_name = self.web_zone_var.get().strip().lower()
        sub = self.sub_var.get().strip().lower()
        email_zone = next((x for x in self.zones if x["name"].lower() == email_zone_name), None)
        web_zone = next((x for x in self.zones if x["name"].lower() == web_zone_name), None)
        if not email_zone or not web_zone:
            messagebox.showerror("Hata", "E-posta ve web için geçerli domainleri seç."); return
        labels = sub.split(".")
        pat = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
        if not labels or any(not re.fullmatch(pat, p) for p in labels):
            messagebox.showerror("Geçersiz alt alan adı", "Yalnızca harf, rakam ve tire kullan; her bölüm 1-63 karakter olmalı."); return
        host = sub + "." + web_zone_name
        if len(host) > 253:
            messagebox.showerror("Hata", "Hostname çok uzun."); return
        self.email_zone, self.web_zone, self.zone, self.hostname = email_zone, web_zone, web_zone, host
        self.clear(); self.heading("DNS güvenlik kontrolü", "Yalnızca seçilen web hostname'i kontrol ediliyor.")
        self.status("DNS kayıtları sorgulanıyor: " + host)
        def task():
            out = self.run(CLI + ["dns", "records", "list", "--zone", web_zone_name, "--name", host], timeout=120)
            records = extract_records(out)
            if records:
                raise RuntimeError(f"{host} için {len(records)} mevcut DNS kaydı bulundu. Mevcut kaydı değiştirmemek için kurulum durduruldu. Başka bir alt alan adı seç.")
            return True
        self.background(task, lambda _: self.show_summary())

    def show_summary(self):
        self.clear(); self.heading("Kurulum özeti", "Devam etmeden önce işlemleri kontrol et.")
        card = self.card()
        card.grid_columnconfigure(1, weight=1)
        rows = [("E-posta domaini", self.email_zone["name"]), ("Web domaini", self.web_zone["name"]), ("Web adresi", self.hostname), ("Worker", "Yeni ve benzersiz ad"), ("D1", "Yeni ve benzersiz veritabanı"), ("Migration", "0001–0004"), ("Mevcut e-posta kayıtları", "Değiştirilmeyecek"), ("Yeni web DNS kaydı", "Cloudflare custom domain tarafından oluşturulabilir")]
        for i, (a, b) in enumerate(rows):
            self.label(card, a, fg=MUTED).grid(row=i, column=0, sticky="nw", padx=(0, self.px(20)), pady=self.px(4))
            self.wrap(self.label(card, b, font=("Segoe UI", 10, "bold"), anchor="w", justify="left")).grid(row=i, column=1, sticky="ew", pady=self.px(4))
        self.notice(f"Devam edersen yeni D1 ve Worker oluşturulur. {self.email_zone['name']} için Email Routing etkinleştirilir (gerekli MX/SPF kayıtları Cloudflare tarafından eklenir) ve *@{self.email_zone['name']} catch-all kuralı bu Worker'a yönlendirilir. Bu kural aynı domainin ve kural tanımlanmamış alt domainlerinin diğer e-postalarını da etkiler. Mevcut MX veya SPF kaydı varsa kurulum durur; mevcut kayıtlar otomatik silinmez/değiştirilmez. Web adresi ayrı olarak bağlanır.")
        self.button("Kuruluma geç", self.confirm_install)
        self.button("Geri dön", self.load_zones, primary=False)

    def confirm_install(self):
        warning = (f"E-posta domaini: {self.email_zone['name']}\n"
                   f"Catch-all: *@{self.email_zone['name']} → yeni Worker\n"
                   f"Web sitesi: {self.hostname}\n\n"
                   "Email Routing etkinleştirilirse Cloudflare gerekli MX/SPF kayıtlarını ekler. "
                   "Catch-all, bu domainin mevcut başka e-posta adreslerini de etkileyebilir. "
                   "Bu domainin e-posta için ayrıldığını ve bu değişikliği istediğini onaylıyor musun?")
        if not messagebox.askyesno("E-posta yönlendirmesi kurulacak", warning):
            return
        self.show_admin_form()

    def show_admin_form(self):
        self.clear(); self.heading("Yönetici hesabı", "Kurulumun son aşamasında kullanılacak yönetici bilgilerini belirle.")
        card = self.card()
        self.label(card, "Yönetici kullanıcı adı").pack(anchor="w", pady=(0, self.px(5)))
        self.user_entry = self.entry(card)
        self.label(card, "Yönetici şifresi").pack(anchor="w", pady=(self.px(14), self.px(5)))
        self.pass_entry = self.entry(card, show="•")
        self.label(card, "Şifre en az 12 karakter olmalı.", fg=MUTED).pack(anchor="w", pady=(self.px(5), 0))
        self.notice("Not: Şifrenizi ve kullanıcı adınızı bir kere seçebilirsiniz. Daha sonra tekrar değiştirmek sizi uğraştırır. :)")
        self.status("Şifre yalnızca doğrudan Cloudflare Secret olarak gönderilecek; dosyaya kaydedilmeyecek.")
        self.button("Devam et", self.start_install)
        self.user_entry.bind("<Return>", lambda e: self.pass_entry.focus_set())
        self.pass_entry.bind("<Return>", lambda e: self.start_install())
        self.user_entry.focus_set()

    def start_install(self):
        username = self.user_entry.get().strip()
        password = self.pass_entry.get()
        if len(username) < 3 or len(username) > 64:
            messagebox.showerror("Geçersiz kullanıcı adı", "Kullanıcı adı 3-64 karakter olmalı."); return
        if len(password) < 12 or "\n" in password or "\r" in password:
            messagebox.showerror("Geçersiz şifre", "Şifre en az 12 karakter olmalı ve satır sonu içermemeli."); return
        if not SOURCE.exists() or not (SOURCE / "migrations" / "0004_mail_pro_address_change.sql").exists():
            messagebox.showerror("Kaynak dosyalar eksik", "main.py ile aynı klasörde app-source ve dört migration bulunmalı."); return
        self.admin_user, self.admin_pass = username, password
        self.clear(); self.heading("Kurulum yapılıyor", "Bu işlem birkaç dakika sürebilir. Pencereyi kapatma.")
        self.status("Önce Wrangler yetkilendirmesi kontrol ediliyor...")
        def task():
            # cf CLI and Wrangler use separate OAuth sessions; never assume one authorizes the other.
            try:
                self.wr(["whoami", "--json"], timeout=60)
            except Exception:
                self.wr(["login"], timeout=300)
                self.wr(["whoami", "--json"], timeout=60)
            # Verify Email Routing state before making any DNS or routing changes.
            email_zone_id = self.email_zone["id"]
            email_domain = self.email_zone["name"].lower()
            try:
                settings_out = self.run(CLI + ["email-routing", "settings", "get", "--zone", email_zone_id], timeout=120)
                settings = extract_api_result(settings_out, "Email Routing durumu okunamadı")
            except Exception as e:
                raise RuntimeError("Email Routing durumu güvenli biçimde okunamadı. Cloudflare CLI oturumunu Zone Settings Read/Write izinleriyle yeniden yetkilendir; hiçbir e-posta/DNS değişikliği yapılmadı. Ayrıntı: " + str(e))

            if not settings.get("enabled"):
                dns_out = self.run(CLI + ["dns", "records", "list", "--zone", email_domain], timeout=120)
                dns_records = extract_records(dns_out)
                root_mx = [r for r in dns_records if str(r.get("type", "")).upper() == "MX" and str(r.get("name", "")).lower().rstrip(".") in (email_domain, "@")]
                root_spf = [r for r in dns_records if str(r.get("type", "")).upper() == "TXT" and str(r.get("name", "")).lower().rstrip(".") in (email_domain, "@") and "v=spf1" in str(r.get("content", "")).lower()]
                if root_mx or root_spf:
                    raise RuntimeError(f"{email_domain} üzerinde mevcut MX veya SPF kaydı bulundu. Mevcut e-posta hizmetini bozmamak için Email Routing etkinleştirilmedi ve hiçbir DNS kaydı değiştirilmedi. Ayrı/boş bir e-posta domaini seç.")
                enable_out = self.run(CLI + ["email-routing", "enable", "--zone", email_zone_id], timeout=180)
                settings = extract_api_result(enable_out, "Email Routing etkinleştirilemedi")
                if not settings.get("enabled"):
                    raise RuntimeError("Cloudflare Email Routing etkinleşmedi. DNS kayıtlarına dokunulmadan kurulum durduruldu.")

            if settings.get("status") not in (None, "ready"):
                raise RuntimeError(f"{email_domain} Email Routing durumu '{settings.get('status')}'. 'ready' olmadan kurulum devam etmiyor.")

            # Never take over an already-active catch-all rule belonging to another mail setup.
            catch_out = self.run(CLI + ["email-routing", "rules", "catch-all", "get", "--zone", email_zone_id], timeout=120)
            catch_all = extract_api_result(catch_out, "Mevcut catch-all kuralı okunamadı")
            if catch_all.get("enabled"):
                raise RuntimeError(f"{email_domain} üzerinde zaten etkin bir catch-all kuralı var. Mevcut e-posta yönlendirmesini devralmamak için kurulum durduruldu. Başka, bu proje için ayrılmış bir domain seç.")

            token = secrets.token_hex(3)
            slug = re.sub(r"[^a-z0-9-]", "-", self.zone["name"].lower())[:18].strip("-") or "zone"
            worker = f"yk-mail-{slug}-{token}"
            database = f"yk-mail-db-{token}"
            # Create a new, isolated D1 database; never read or reuse any existing D1 id.
            out = self.wr(["d1", "create", database], timeout=180)
            m = re.search(r"database_id\s*[:=]\s*['\"]?([0-9a-fA-F-]{36})", out)
            if not m:
                m = re.search(r"([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})", out)
            if not m:
                raise RuntimeError("D1 oluşturuldu ancak kimliği çıktıda güvenli şekilde bulunamadı. Otomatik devam edilmedi. Cloudflare'daki yeni D1 kaynağını kontrol et.")
            dbid = m.group(1)
            config = {
                "$schema": "node_modules/wrangler/config-schema.json",
                "name": worker,
                "main": "src/worker.js",
                "compatibility_date": "2026-12-20",
                "compatibility_flags": ["nodejs_compat"],
                "workers_dev": False,
                "addresses": [f"*@{self.email_zone['name']}"] ,
                "vars": {"MAIL_DOMAIN": self.email_zone["name"], "ADMIN_USERNAME": username},
                "assets": {"directory": "./public", "binding": "ASSETS", "run_worker_first": ["/api/*"]},
                "triggers": {"crons": ["17 3 * * *"]},
                "routes": [{"pattern": self.hostname, "custom_domain": True}],
                "d1_databases": [{"binding": "DB", "database_name": database, "database_id": dbid, "migrations_dir": "migrations"}]
            }
            config_path = SOURCE / "wrangler.generated.json"
            config_path.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
            # Run remote migrations against the newly-created database only.
            self.wr(["d1", "migrations", "apply", database, "--remote", "--config", str(config_path), "--force"], timeout=300)
            # Secret goes through stdin; never appears in argv, config, or a file.
            self.wr(["secret", "put", "ADMIN_PASSWORD", "--name", worker, "--config", str(config_path)], timeout=180, input_text=password + "\n")
            cron_pending = False
            try:
                self.wr(["deploy", "--config", str(config_path)], timeout=300)
            except RuntimeError as e:
                # Site ve e-posta kurulduysa, yalnızca zamanlayıcı eksikse kurulumu başarısız sayma.
                text = str(e)
                if not all(k in text for k in ("code: 10063", "Cron schedules", "Email Routing addresses applied")):
                    raise
                cron_pending = True
            return {"worker": worker, "database": database, "hostname": self.hostname, "config": str(config_path), "cron_pending": cron_pending}
        self.background(task, self.install_done)

    def install_done(self, result):
        self.admin_pass = None
        self.clear(); self.heading("Kurulum adımları tamamlandı", "Worker, D1 ve e-posta yönlendirme kuralı oluşturuldu.")
        card = self.card()
        self.wrap(self.label(card, f"Site: https://{result['hostname']}\nE-posta adresleri: *@{self.email_zone['name']}\nWorker: {result['worker']}\nD1: {result['database']}\n\nEmail Routing DNS kurulumu yapıldı ve catch-all kuralı Worker'a bağlandı. Gerçek teslimat için harici bir e-posta hesabından test mesajı gönderip gelen kutuda kontrol et.", font=("Segoe UI", 11), anchor="w", justify="left")).pack(fill="x")
        self.status("Kurulum komutları tamamlandı. Gerçek e-posta teslimatı henüz dışarıdan test edilmedi; bir test e-postası gönderip kontrol et.", ACCENT)
        self.button("Siteyi aç", lambda: webbrowser.open("https://" + result["hostname"]))
        if result.get("cron_pending"):
            self.notice("Günlük temizlik zamanlayıcısı henüz kurulmadı. Cloudflare panelinde Workers & Pages sayfasını bir kez aç (workers.dev alt alan adı oluşur), sonra \"Zamanlayıcıyı kur\" butonuna bas.")
            self.button("Zamanlayıcıyı kur", lambda: self.retry_cron(result), primary=False)

    def retry_cron(self, result):
        self.set_status("Zamanlayıcı kuruluyor...")
        def task():
            self.wr(["triggers", "deploy", "--config", result["config"]], timeout=180)
        def done(_):
            self.install_done({**result, "cron_pending": False})
            self.set_status("Zamanlayıcı kuruldu.", ACCENT)
        self.background(task, done)


if __name__ == "__main__":
    root = tk.Tk()
    app = Installer(root)
    root.mainloop()
