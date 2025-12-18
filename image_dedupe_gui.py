#!/usr/bin/env python3
"""
image_dedupe_gui.py
優化版（單視窗、平滑 ETA、macOS 通知）
功能修改：
1. 重複檔案移動至“重複資料夾”
2. 每組重複檔案保留最新檔案在原資料夾
3. 分析完成時顯示統計：
   - 原資料夾圖檔數
   - 重複資料夾圖檔數
   - 原資料夾剩餘圖檔數
依賴: pillow, imagehash
"""

import os
import sys
import shutil
import csv
import time
import subprocess
from datetime import datetime
from PIL import Image, UnidentifiedImageError
import imagehash
from difflib import SequenceMatcher
from concurrent.futures import ThreadPoolExecutor, as_completed
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import threading
import math

# -------------------------
# Configurable thresholds
# -------------------------
NAME_SIMILARITY_THRESHOLD = 0.82
HAMMING_THRESHOLD = 6
EXT = (".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff")
MAX_WORKERS = min(32, (os.cpu_count() or 4) * 5)
ETA_ALPHA = 0.15

# -------------------------
# Utilities
# -------------------------
def name_similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, a, b).ratio()

def safe_open_image(path):
    try:
        img = Image.open(path)
        img.verify()
        return Image.open(path).convert("RGB")
    except Exception:
        return None

def file_metadata(path):
    try:
        with Image.open(path) as img:
            width, height = img.size
        size_bytes = os.path.getsize(path)
        return (width, height, size_bytes)
    except Exception:
        return None

def phash_for_path(path, hash_size=16):
    img = safe_open_image(path)
    if img is None:
        return None
    try:
        return imagehash.phash(img, hash_size=hash_size)
    except Exception:
        return None

def process_file_entry(path):
    meta = file_metadata(path)
    if meta is None:
        return (None, None)
    ph = phash_for_path(path)
    return (meta, ph)

def format_seconds(s):
    if s is None:
        return "未知"
    try:
        s = int(round(s))
    except Exception:
        return "未知"
    if s < 60:
        return f"{s} 秒"
    m, sec = divmod(s, 60)
    if m < 60:
        return f"{m} 分 {sec} 秒"
    h, m = divmod(m, 60)
    return f"{h} 小時 {m} 分"

def send_macos_notification(title, message):
    try:
        safe_title = str(title).replace('"', "'")
        safe_message = str(message).replace('"', "'")
        script = f'display notification "{safe_message}" with title "{safe_title}"'
        subprocess.run(["osascript", "-e", script], check=False)
    except Exception:
        pass

# -------------------------
# Analysis core with move
# -------------------------
def analyze_folder(target_folder, update_progress=None, cancel_flag=None):
    start_ts = time.time()
    DUP_FOLDER = os.path.join(target_folder, "重複資料夾")
    os.makedirs(DUP_FOLDER, exist_ok=True)

    # 1) collect files
    all_files = []
    for root, _, files in os.walk(target_folder):
        for f in files:
            if f.lower().endswith(EXT):
                full = os.path.join(root, f)
                try:
                    if os.path.commonpath([full, DUP_FOLDER]) == DUP_FOLDER:
                        continue
                except Exception:
                    pass
                all_files.append(full)

    total_files = len(all_files)
    if total_files == 0:
        return {"duplicates": [], "temp_folder": DUP_FOLDER, "csv_log": None, "scanned": 0, "errors": [], "time_sec": 0.0}

    results = {}
    errors = []
    completed_files = 0
    ema_time = None
    last_update_time = time.time()

    if update_progress:
        update_progress(0, f"收集 metadata/hash：0/{total_files}", eta_seconds=None, processed=0, total=total_files)

    # 2) compute metadata + phash in parallel
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as ex:
        futures = {ex.submit(process_file_entry, p): p for p in all_files}
        for fut in as_completed(futures):
            p = futures[fut]
            t0 = time.time()
            try:
                meta, ph = fut.result()
                if meta is not None and ph is not None:
                    results[p] = {"meta": meta, "phash": ph}
                else:
                    errors.append(p)
            except Exception:
                errors.append(p)
            t1 = time.time()
            took = t1 - t0
            if ema_time is None:
                ema_time = took
            else:
                ema_time = ETA_ALPHA * took + (1 - ETA_ALPHA) * ema_time
            completed_files += 1
            remaining = total_files - completed_files
            eta_seconds = ema_time * remaining if ema_time else None

            if cancel_flag and cancel_flag.is_set():
                if update_progress:
                    update_progress(0, "已取消", eta_seconds=0, processed=completed_files, total=total_files)
                return {"duplicates": [], "temp_folder": DUP_FOLDER, "csv_log": None, "scanned": completed_files, "errors": errors, "time_sec": time.time()-start_ts}

            now = time.time()
            if update_progress and (now - last_update_time) > 0.08:
                percent = math.floor(100 * completed_files / total_files)
                update_progress(percent, f"收集 metadata/hash：{completed_files}/{total_files}", eta_seconds=eta_seconds, processed=completed_files, total=total_files)
                last_update_time = now

    # 3) group by metadata
    buckets = {}
    for p, v in results.items():
        key = v["meta"]
        buckets.setdefault(key, []).append((p, v["phash"]))

    duplicates = []
    checked = set()
    bucket_items = list(buckets.items())
    total_buckets = len(bucket_items)
    processed_buckets = 0
    bucket_ema = None
    last_bucket_update = time.time()

    if update_progress:
        update_progress(0, f"開始比對 {total_buckets} 群組...", eta_seconds=None, processed=0, total=total_buckets)

    # 4) compare within bucket
    for meta_key, items in bucket_items:
        tb0 = time.time()
        n = len(items)
        if n > 1:
            for i in range(n):
                p_i, h_i = items[i]
                if p_i in checked:
                    continue
                group = [p_i]
                checked.add(p_i)
                for j in range(i + 1, n):
                    p_j, h_j = items[j]
                    if p_j in checked:
                        continue
                    try:
                        dist = h_i - h_j
                    except Exception:
                        dist = HAMMING_THRESHOLD + 1
                    if dist <= HAMMING_THRESHOLD:
                        name_sim = name_similarity(os.path.basename(p_i).lower(), os.path.basename(p_j).lower())
                        if name_sim >= NAME_SIMILARITY_THRESHOLD or dist <= (HAMMING_THRESHOLD // 2):
                            group.append(p_j)
                            checked.add(p_j)

                if len(group) > 1:
                    duplicates.append(group)
                    # 移動重複檔案，只保留最新檔案在原資料夾
                    latest_file = max(group, key=lambda f: os.path.getmtime(f))
                    for src in group:
                        if src == latest_file:
                            continue
                        dst = os.path.join(DUP_FOLDER, os.path.basename(src))
                        if os.path.exists(dst):
                            base, ext = os.path.splitext(os.path.basename(src))
                            dst = os.path.join(DUP_FOLDER, f"{base}_{int(time.time() * 1000) % 100000}{ext}")
                        try:
                            shutil.move(src, dst)
                        except Exception:
                            pass

        tb1 = time.time()
        took_bucket = tb1 - tb0
        if bucket_ema is None:
            bucket_ema = took_bucket
        else:
            bucket_ema = ETA_ALPHA * took_bucket + (1 - ETA_ALPHA) * bucket_ema
        processed_buckets += 1
        remaining_buckets = total_buckets - processed_buckets
        eta_buckets = bucket_ema * remaining_buckets if bucket_ema else None

        if cancel_flag and cancel_flag.is_set():
            if update_progress:
                update_progress(0, "已取消", eta_seconds=0, processed=processed_buckets, total=total_buckets)
            return {"duplicates": duplicates, "temp_folder": DUP_FOLDER, "csv_log": None, "scanned": total_files, "errors": errors, "time_sec": time.time()-start_ts}

        now = time.time()
        if update_progress and (now - last_bucket_update) > 0.08:
            percent_overall = math.floor(100 * (processed_buckets / total_buckets))
            update_progress(percent_overall, f"比較群組：{processed_buckets}/{total_buckets}", eta_seconds=eta_buckets, processed=processed_buckets, total=total_buckets)
            last_bucket_update = now

    # 5) CSV log
    csv_log = os.path.join(target_folder, f"duplicate_log_{int(time.time())}.csv")
    try:
        with open(csv_log, "w", newline='', encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["群組編號", "檔名(原路徑)"])
            for i, group in enumerate(duplicates, 1):
                for g in group:
                    writer.writerow([i, g])
    except Exception:
        csv_log = None

    elapsed = time.time() - start_ts
    original_count = total_files
    new_folder_count = len(os.listdir(DUP_FOLDER)) if os.path.isdir(DUP_FOLDER) else 0
    moved_count = original_count - new_folder_count

    return {
        "duplicates": duplicates,
        "temp_folder": DUP_FOLDER,
        "csv_log": csv_log,
        "scanned": total_files,
        "errors": errors,
        "time_sec": elapsed,
        "original_count": original_count,
        "moved_count": moved_count,
        "new_folder_count": new_folder_count
    }

# -------------------------
# Tkinter GUI
# -------------------------
class App:
    def __init__(self, root):
        self.root = root
        root.title("圖片去重比對工具（含 ETA）")
        root.geometry("620x300")
        self.cancel_event = threading.Event()
        self.result_info = {}

        tk.Label(root, text="請選擇要分析的圖片資料夾", font=("Arial", 14)).pack(pady=(12, 6))
        self.path_var = tk.StringVar()
        frame = tk.Frame(root)
        frame.pack(fill="x", padx=16)
        self.path_entry = tk.Entry(frame, textvariable=self.path_var, font=("Arial", 11))
        self.path_entry.pack(side="left", fill="x", expand=True)
        tk.Button(frame, text="瀏覽", command=self.browse_folder).pack(side="left", padx=6)

        ctrl_frame = tk.Frame(root)
        ctrl_frame.pack(pady=10)
        self.start_btn = tk.Button(ctrl_frame, text="開始分析", font=("Arial", 12), command=self.start_analysis)
        self.start_btn.pack(side="left", padx=8)
        self.cancel_btn = tk.Button(ctrl_frame, text="取消分析", font=("Arial", 12), command=self.cancel_analysis, state="disabled")
        self.cancel_btn.pack(side="left", padx=8)

        self.progress = ttk.Progressbar(root, orient="horizontal", length=560, mode="determinate")
        self.progress.pack(pady=(6, 2))
        self.status_label = tk.Label(root, text="狀態：等待中", anchor="w")
        self.status_label.pack(fill="x", padx=16)

        self.detail_label = tk.Label(root, text="進度：0%    處理：0/0    預估剩餘：未知", anchor="w", font=("Arial", 10))
        self.detail_label.pack(fill="x", padx=16, pady=(4, 0))

        bottom_frame = tk.Frame(root)
        bottom_frame.pack(fill="x", pady=12, padx=16)
        self.open_temp_btn = tk.Button(bottom_frame, text="開啟重複資料夾", command=self.open_temp_folder, state="disabled")
        self.open_temp_btn.pack(side="left")
        self.open_csv_btn = tk.Button(bottom_frame, text="開啟 CSV", command=self.open_csv, state="disabled")
        self.open_csv_btn.pack(side="left", padx=8)

    def browse_folder(self):
        folder = filedialog.askdirectory()
        if folder:
            self.path_var.set(folder)

    def start_analysis(self):
        folder = self.path_var.get().strip()
        if not folder or not os.path.isdir(folder):
            messagebox.showwarning("警告", "請選擇有效的資料夾")
            return
        self.start_btn.config(state="disabled")
        self.cancel_btn.config(state="normal")
        self.open_temp_btn.config(state="disabled")
        self.open_csv_btn.config(state="disabled")
        self.progress['value'] = 0
        self.status_label.config(text="狀態：啟動分析...")
        self.detail_label.config(text="進度：0%    處理：0/0    預估剩餘：未知")
        self.cancel_event.clear()
        thread = threading.Thread(target=self._run_analysis_thread, args=(folder,))
        thread.daemon = True
        thread.start()

    def _run_analysis_thread(self, folder):
        def progress_cb(percent, message, eta_seconds=None, processed=0, total=0):
            try:
                self.root.after(0, lambda: self._update_progress_ui(percent, message, eta_seconds, processed, total))
            except Exception:
                pass

        res = analyze_folder(folder, update_progress=progress_cb, cancel_flag=self.cancel_event)
        self.result_info = res

        def finish_ui():
            self.start_btn.config(state="normal")
            self.cancel_btn.config(state="disabled")
            if res.get("temp_folder") and os.path.isdir(res.get("temp_folder")) and res.get("duplicates"):
                self.open_temp_btn.config(state="normal")
            if res.get("csv_log") and os.path.exists(res.get("csv_log")):
                self.open_csv_btn.config(state="normal")

            if res.get("duplicates"):
                msg = (
                    f"分析完成 🎉\n\n"
                    f"找到 {len(res['duplicates'])} 個重複群組\n"
                    f"原資料夾圖檔數：{res['original_count']}\n"
                    f"重複資料夾內圖檔數：{res['new_folder_count']}\n"
                    f"原資料夾剩餘圖檔數：{res['moved_count']}\n"
                    f"重複資料夾位置：{res['temp_folder']}\n"
                    f"結果 CSV：{res['csv_log']}"
                )
                messagebox.showinfo("完成", msg)
                send_macos_notification("Image Dedupe - 分析完成",
                                        f"找到 {len(res['duplicates'])} 個重複群組")
                self.status_label.config(text=f"完成：找到 {len(res['duplicates'])} 群組，掃描 {res.get('scanned',0)} 檔案，耗時 {res.get('time_sec',0):.1f}s")
            else:
                scanned = res.get("scanned", 0)
                if scanned == 0:
                    messagebox.showinfo("結果", "未找到支援的圖片檔案。")
                    self.status_label.config(text="完成：未找到支援的圖片檔案")
                else:
                    messagebox.showinfo("完成", "分析完成，但未偵測到重複群組。")
                    self.status_label.config(text=f"完成：未偵測到重複群組，掃描 {scanned} 檔案，耗時 {res.get('time_sec',0):.1f}s")

        self.root.after(0, finish_ui)

    def _update_progress_ui(self, percent, message, eta_seconds, processed, total):
        self.progress['value'] = max(0, min(100, percent))
        eta_text = format_seconds(eta_seconds) if eta_seconds is not None else "未知"
        self.status_label.config(text=f"狀態：{message}")
        processed_label = f"{processed}/{total}" if total else "0/0"
        self.detail_label.config(text=f"進度：{self.progress['value']}%    處理：{processed_label}    預估剩餘：{eta_text}")

    def open_temp_folder(self):
        tf = self.result_info.get("temp_folder")
        if tf and os.path.isdir(tf):
            try:
                if os.name == 'nt':
                    os.startfile(tf)
                elif sys.platform == 'darwin':
                    os.system(f'open "{tf}"')
                else:
                    os.system(f'xdg-open "{tf}"')
            except Exception:
                messagebox.showinfo("提示", f"資料夾位置：{tf}")

    def open_csv(self):
        csvp = self.result_info.get("csv_log")
        if csvp and os.path.exists(csvp):
            try:
                if os.name == 'nt':
                    os.startfile(csvp)
                elif sys.platform == 'darwin':
                    os.system(f'open "{csvp}"')
                else:
                    os.system(f'xdg-open "{csvp}"')
            except Exception:
                messagebox.showinfo("提示", f"CSV 路徑：{csvp}")

    def cancel_analysis(self):
        self.cancel_event.set()
        self.status_label.config(text="已發出取消請求，正在停止...")
        self.cancel_btn.config(state="disabled")

# -------------------------
# Main
# -------------------------
if __name__ == "__main__":
    root = tk.Tk()
    app = App(root)
    root.mainloop()
    
# 執行方式：python3 image_dedupe_gui.py
