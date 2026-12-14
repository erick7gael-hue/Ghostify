"""
Ghostify - set a simulated location on your own iPhone from a Windows PC.

Works over USB or Wi-Fi using the iPhone's built-in developer location simulation
(via pymobiledevice3). Needs Administrator rights (iOS 17 and later); the .exe
asks for them automatically.
"""

import json
import os
import re
import subprocess
import sys
import threading
import time
import tkinter as tk
import urllib.parse
import urllib.request
from tkinter import ttk, messagebox

APP_NAME = "Ghostify"
FROZEN = getattr(sys, "frozen", False)
if FROZEN:
    # Ghostify.exe runs the bundled iPhone tools when started with --pmd3
    PY = [sys.executable, "--pmd3"]
else:
    PY = [sys.executable.replace("pythonw.exe", "python.exe"), "-m", "pymobiledevice3"]
NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0
TUNNELD_URL = "http://127.0.0.1:49151/"
DATA_DIR = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "Ghostify")
PLACES_FILE = os.path.join(DATA_DIR, "places.json")
LOG_FILE = os.path.join(DATA_DIR, "tunnel.log")
os.makedirs(DATA_DIR, exist_ok=True)


def run_cli(args, timeout=180):
    try:
        p = subprocess.run(PY + args, capture_output=True, text=True,
                           stdin=subprocess.DEVNULL, timeout=timeout, creationflags=NO_WINDOW)
        return p.returncode, (p.stdout + p.stderr).strip()
    except subprocess.TimeoutExpired:
        return 1, "Timed out."


def tunneld_devices():
    """UDIDs the tunnel service can reach, or None if the service isn't running."""
    try:
        with urllib.request.urlopen(TUNNELD_URL, timeout=2) as r:
            return set(json.loads(r.read().decode() or "{}").keys())
    except Exception:
        return None


def major(version):
    try:
        return int(str(version).split(".")[0])
    except ValueError:
        return 0


class App:
    def __init__(self, root):
        self.root = root
        self.tunnel_proc = None
        self.sim_proc = None
        self.devices = {}          # udid -> dict(name, version, conn)
        self.mounted = set()
        self.search_results = []
        self.places = self.load_places()

        root.title(APP_NAME)
        root.geometry("560x640")
        root.minsize(520, 600)
        style = ttk.Style()
        try:
            style.theme_use("vista")
        except tk.TclError:
            pass

        f = ttk.Frame(root, padding=12)
        f.pack(fill="both", expand=True)

        # --- Device ---
        box = ttk.LabelFrame(f, text="iPhone", padding=8)
        box.pack(fill="x")
        self.status = tk.StringVar(value="Starting...")
        ttk.Label(box, textvariable=self.status).pack(anchor="w")
        row = ttk.Frame(box)
        row.pack(fill="x", pady=(6, 0))
        self.device_var = tk.StringVar()
        self.device_box = ttk.Combobox(row, textvariable=self.device_var, state="readonly", width=38)
        self.device_box.pack(side="left")
        ttk.Button(row, text="Refresh", command=self.refresh_devices_async).pack(side="left", padx=6)
        row2 = ttk.Frame(box)
        row2.pack(fill="x", pady=(6, 0))
        ttk.Button(row2, text="Show Developer Mode option", command=self.reveal_dev_mode).pack(side="left")
        ttk.Button(row2, text="Turn on Wi-Fi connection", command=self.enable_wifi).pack(side="left", padx=6)

        # --- Search ---
        box = ttk.LabelFrame(f, text="Find a place", padding=8)
        box.pack(fill="x", pady=(10, 0))
        row = ttk.Frame(box)
        row.pack(fill="x")
        self.query = tk.StringVar()
        e = ttk.Entry(row, textvariable=self.query, width=44)
        e.pack(side="left", fill="x", expand=True)
        e.bind("<Return>", lambda _e: self.search())
        ttk.Button(row, text="Search", command=self.search).pack(side="left", padx=6)
        self.results = tk.Listbox(box, height=4)
        self.results.pack(fill="x", pady=(6, 0))
        self.results.bind("<<ListboxSelect>>", self.pick_result)

        # --- Location ---
        box = ttk.LabelFrame(f, text="Location (latitude, longitude)", padding=8)
        box.pack(fill="x", pady=(10, 0))
        self.coord = tk.StringVar()
        ttk.Entry(box, textvariable=self.coord, font=("Consolas", 11)).pack(fill="x")
        row = ttk.Frame(box)
        row.pack(fill="x", pady=(6, 0))
        ttk.Button(row, text="Set location", command=self.set_location).pack(side="left")
        ttk.Button(row, text="Back to real location", command=self.clear_location).pack(side="left", padx=6)
        self.active = tk.StringVar(value="Using real location")
        ttk.Label(box, textvariable=self.active, foreground="#555").pack(anchor="w", pady=(6, 0))

        # --- Saved places ---
        box = ttk.LabelFrame(f, text="Saved places", padding=8)
        box.pack(fill="x", pady=(10, 0))
        row = ttk.Frame(box)
        row.pack(fill="x")
        self.place_var = tk.StringVar()
        self.place_box = ttk.Combobox(row, textvariable=self.place_var, state="readonly", width=30)
        self.place_box.pack(side="left")
        self.place_box.bind("<<ComboboxSelected>>", self.pick_place)
        ttk.Button(row, text="Save current", command=self.save_place).pack(side="left", padx=6)
        ttk.Button(row, text="Delete", command=self.delete_place).pack(side="left")
        self.update_place_box()

        # --- Log ---
        ttk.Label(f, text="Log").pack(anchor="w", pady=(10, 0))
        self.log = tk.Text(f, height=7, font=("Consolas", 9), state="disabled", wrap="word")
        self.log.pack(fill="both", expand=True)

        root.protocol("WM_DELETE_WINDOW", self.on_close)
        threading.Thread(target=self.start_tunnel, daemon=True).start()
        self.root.after(5000, self.poll_devices)

    # ---------------- utilities ----------------
    def write(self, msg):
        def _w():
            self.log.configure(state="normal")
            self.log.insert("end", time.strftime("%H:%M:%S  ") + msg.rstrip() + "\n")
            self.log.see("end")
            self.log.configure(state="disabled")
        self.root.after(0, _w)

    def ui(self, fn, *a):
        self.root.after(0, lambda: fn(*a))

    def background(self, fn, *a):
        threading.Thread(target=fn, args=a, daemon=True).start()

    def selected_udid(self):
        label = self.device_var.get()
        for udid, d in self.devices.items():
            if d["label"] == label:
                return udid
        return next(iter(self.devices), None)

    def target_args(self, udid):
        d = self.devices.get(udid, {})
        if major(d.get("version")) >= 17:
            return ["--tunnel", udid]
        return ["--udid", udid]

    # ---------------- connection ----------------
    def start_tunnel(self):
        if tunneld_devices() is None:
            self.write("Starting the connection service...")
            try:
                log = open(LOG_FILE, "a")
                self.tunnel_proc = subprocess.Popen(PY + ["remote", "tunneld"], stdout=log, stderr=log,
                                                    stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
            except Exception as e:
                self.write(f"Could not start the connection service: {e}")
            for _ in range(15):
                time.sleep(1)
                if tunneld_devices() is not None:
                    break
            if tunneld_devices() is None:
                self.write("The connection service didn't start. Open the app with "
                           "Ghostify as Administrator (right-click > Run as administrator).")
        self.refresh_devices()

    def refresh_devices_async(self):
        self.background(self.refresh_devices)

    def refresh_devices(self):
        code, out = run_cli(["usbmux", "list"], timeout=30)
        found = {}
        if code == 0:
            try:
                for d in json.loads(out):
                    udid = d.get("Identifier") or d.get("UniqueDeviceID")
                    if not udid:
                        continue
                    conn = d.get("ConnectionType", "USB")
                    if udid in found and found[udid]["conn"] == "USB":
                        continue
                    found[udid] = {"name": d.get("DeviceName", "iPhone"),
                                   "version": d.get("ProductVersion", "?"), "conn": conn}
            except ValueError:
                pass
        elif "usbmuxd" in out:
            self.ui(self.status.set, "Apple's iPhone service isn't running. Install 'Apple Devices' "
                                     "or iTunes, then click Refresh.")
            return
        tunnel = tunneld_devices() or set()
        for udid, d in found.items():
            via = "Wi-Fi" if d["conn"] != "USB" else "USB"
            ready = major(d["version"]) < 17 or udid in tunnel
            d["label"] = f'{d["name"]} (iOS {d["version"]}, {via})' + ("" if ready else " - connecting")
            d["ready"] = ready
        self.devices = found
        self.ui(self.update_device_box)

    def update_device_box(self):
        labels = [d["label"] for d in self.devices.values()]
        current = self.device_var.get()
        self.device_box["values"] = labels
        if labels and current not in labels:
            self.device_var.set(labels[0])
        if not labels:
            self.device_var.set("")
            self.status.set("No iPhone found. Plug it in, unlock it and tap Trust, then click Refresh.")
        else:
            udid = self.selected_udid()
            d = self.devices[udid]
            self.status.set("Connected - ready." if d["ready"] else
                            "Found your iPhone, still connecting... (Developer Mode must be on)")

    def poll_devices(self):
        if not self.devices or not all(d.get("ready") for d in self.devices.values()):
            self.refresh_devices_async()
        self.root.after(8000, self.poll_devices)

    def reveal_dev_mode(self):
        udid = self.selected_udid()
        if not udid:
            messagebox.showinfo(APP_NAME, "Plug in your iPhone first.")
            return

        def job():
            code, out = run_cli(["amfi", "reveal-developer-mode", "--udid", udid])
            self.write("Done. On the iPhone: Settings > Privacy & Security > Developer Mode, turn it on, "
                       "restart, then tap Turn On." if code == 0 else f"Error: {out[-500:]}")
        self.background(job)

    def enable_wifi(self):
        udid = self.selected_udid()
        if not udid:
            messagebox.showinfo(APP_NAME, "Plug in your iPhone with the cable first.")
            return

        def job():
            code, out = run_cli(["lockdown", "wifi-connections", "on", "--udid", udid])
            self.write("Wi-Fi connection turned on. From now on, when this PC and the iPhone are on the "
                       "same Wi-Fi, you can unplug the cable." if code == 0 else f"Error: {out[-500:]}")
        self.background(job)

    # ---------------- search ----------------
    def search(self):
        q = self.query.get().strip()
        if not q:
            return
        self.write(f"Searching for '{q}'...")

        def job():
            try:
                url = "https://nominatim.openstreetmap.org/search?" + urllib.parse.urlencode(
                    {"q": q, "format": "json", "limit": 6})
                req = urllib.request.Request(url, headers={"User-Agent": "Ghostify/1.0"})
                with urllib.request.urlopen(req, timeout=10) as r:
                    data = json.loads(r.read().decode())
            except Exception as e:
                self.write(f"Search failed: {e}")
                return
            self.search_results = [(d["display_name"], float(d["lat"]), float(d["lon"])) for d in data]

            def show():
                self.results.delete(0, "end")
                for name, _, _ in self.search_results:
                    self.results.insert("end", name)
                if not self.search_results:
                    self.write("No results. Try a different search.")
            self.ui(show)
        self.background(job)

    def pick_result(self, _e):
        sel = self.results.curselection()
        if sel:
            name, lat, lon = self.search_results[sel[0]]
            self.coord.set(f"{lat:.6f}, {lon:.6f}")

    # ---------------- location ----------------
    def parse(self):
        nums = re.findall(r"-?\d+(?:\.\d+)?", self.coord.get())
        if len(nums) < 2:
            raise ValueError("Search for a place, or paste coordinates like 40.7128, -74.0060")
        lat, lon = float(nums[0]), float(nums[1])
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValueError("Latitude must be -90..90 and longitude -180..180")
        return lat, lon

    def stop_sim_proc(self):
        p, self.sim_proc = self.sim_proc, None
        if p and p.poll() is None:
            try:
                p.stdin.write("\n")
                p.stdin.flush()
                p.wait(timeout=3)
            except Exception:
                p.terminate()

    def set_location(self):
        try:
            lat, lon = self.parse()
        except ValueError as e:
            messagebox.showerror(APP_NAME, str(e))
            return
        udid = self.selected_udid()
        if not udid:
            messagebox.showinfo(APP_NAME, "No iPhone connected yet.")
            return
        if not self.devices[udid].get("ready"):
            messagebox.showinfo(APP_NAME, "Your iPhone is still connecting. Make sure Developer Mode is on "
                                          "and the phone is unlocked, then try again.")
            return
        self.background(self._set_job, udid, lat, lon)

    def _set_job(self, udid, lat, lon):
        target = self.target_args(udid)
        if udid not in self.mounted:
            self.write("Preparing the iPhone (first time can take a minute)...")
            code, out = run_cli(["mounter", "auto-mount"] + target)
            if code != 0 and "already" not in out.lower():
                self.write(f"Couldn't prepare the iPhone. Is it unlocked with Developer Mode on?\n{out[-500:]}")
                return
            self.mounted.add(udid)
        self.stop_sim_proc()
        self.write(f"Setting location to {lat:.6f}, {lon:.6f}...")
        p = subprocess.Popen(PY + ["developer", "dvt", "simulate-location", "set"] + target +
                             ["--", str(lat), str(lon)],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, creationflags=NO_WINDOW)
        self.sim_proc = p
        out_lines = []
        threading.Thread(target=lambda: [out_lines.append(l) for l in p.stdout], daemon=True).start()
        for _ in range(8):
            time.sleep(1)
            if p.poll() is not None:
                break
        if p.poll() not in (None, 0):
            self.write("Couldn't set the location:\n" + "".join(out_lines)[-500:])
            self.ui(self.active.set, "Using real location")
            return
        self.write("Location set. Keep this app open while you use it.")
        self.ui(self.active.set, f"Fake location ON: {lat:.6f}, {lon:.6f}")

    def clear_location(self):
        udid = self.selected_udid()

        def job():
            self.stop_sim_proc()
            if udid and self.devices.get(udid, {}).get("ready"):
                run_cli(["developer", "dvt", "simulate-location", "clear"] + self.target_args(udid), timeout=30)
            self.write("Back to your real location.")
            self.ui(self.active.set, "Using real location")
        self.background(job)

    # ---------------- saved places ----------------
    def load_places(self):
        try:
            with open(PLACES_FILE, encoding="utf-8") as fh:
                return json.load(fh)
        except Exception:
            return {}

    def write_places(self):
        with open(PLACES_FILE, "w", encoding="utf-8") as fh:
            json.dump(self.places, fh, indent=2)

    def update_place_box(self):
        self.place_box["values"] = sorted(self.places)

    def save_place(self):
        try:
            lat, lon = self.parse()
        except ValueError as e:
            messagebox.showerror(APP_NAME, str(e))
            return
        win = tk.Toplevel(self.root)
        win.title("Save place")
        win.transient(self.root)
        ttk.Label(win, text="Name:").pack(padx=12, pady=(12, 4), anchor="w")
        name = tk.StringVar()
        e = ttk.Entry(win, textvariable=name, width=32)
        e.pack(padx=12)
        e.focus()

        def ok(_e=None):
            n = name.get().strip()
            if n:
                self.places[n] = [lat, lon]
                self.write_places()
                self.update_place_box()
                self.place_var.set(n)
            win.destroy()
        e.bind("<Return>", ok)
        ttk.Button(win, text="Save", command=ok).pack(pady=12)

    def pick_place(self, _e):
        p = self.places.get(self.place_var.get())
        if p:
            self.coord.set(f"{p[0]:.6f}, {p[1]:.6f}")

    def delete_place(self):
        n = self.place_var.get()
        if n in self.places and messagebox.askyesno(APP_NAME, f"Delete '{n}'?"):
            del self.places[n]
            self.write_places()
            self.place_var.set("")
            self.update_place_box()

    # ---------------- exit ----------------
    def on_close(self):
        if self.sim_proc and self.sim_proc.poll() is None:
            if not messagebox.askyesno(APP_NAME, "Closing the app puts your iPhone back on its real "
                                                 "location. Close anyway?"):
                return
        self.stop_sim_proc()
        if self.tunnel_proc and self.tunnel_proc.poll() is None:
            self.tunnel_proc.terminate()
        self.root.destroy()


def run_pmd3(args):
    """Act as the pymobiledevice3 command line (used by the .exe for its own helper processes)."""
    from pymobiledevice3.__main__ import main
    sys.argv = ["pymobiledevice3"] + args
    main()


if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()
    if len(sys.argv) > 1 and sys.argv[1] == "--pmd3":
        run_pmd3(sys.argv[2:])
        sys.exit(0)
    root = tk.Tk()
    try:
        base = getattr(sys, "_MEIPASS", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets"))
        root.iconbitmap(os.path.join(base, "ghostify.ico"))
    except Exception:
        pass
    App(root)
    root.mainloop()
