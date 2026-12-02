import os
import glob
import json
import shutil
import zipfile
import threading
import subprocess
import urllib.parse
import tkinter as tk
from tkinter import filedialog
import requests
import customtkinter as ctk
import minecraft_launcher_lib as mclib

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("green")

HOME = os.path.expanduser("~")
BASE_DIR = os.path.join(HOME, ".local", "share", "NoviyPiratLauncher")
MINECRAFT_DIR = os.path.join(BASE_DIR, "minecraft")
PROFILES_DIR = os.path.join(BASE_DIR, "profiles")
PROFILES_JSON = os.path.join(BASE_DIR, "profiles.json")
MODRINTH_API = "https://modrinth.com"
HEADERS = {"User-Agent": "NoviyPiratLauncher/1.0 (linux)"}


def find_linux_java(mc_version: str) -> str:
    needed = "21" if any(mc_version.startswith(v) for v in ("1.20.5", "1.20.6", "1.21")) else "17"
    candidates = glob.glob(f"/usr/lib/jvm/*{needed}*/bin/java")
    if candidates:
        return candidates[0]
    return shutil.which("java") or "java"


class NoviyPiratLauncher(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("Noviy Pirat Launcher")
        self.geometry("820x540")
        self.resizable(False, False)

        try:
            ip = os.path.join(BASE_DIR, "icon.png")
            if os.path.exists(ip):
                self._icon_img = tk.PhotoImage(file=ip)
                self.iconphoto(True, self._icon_img)
        except Exception:
            pass

        os.makedirs(MINECRAFT_DIR, exist_ok=True)
        os.makedirs(PROFILES_DIR, exist_ok=True)
        self.profiles = self.load_profiles()
        self.current_profile = list(self.profiles.keys())[0]

        self.left_frame = ctk.CTkFrame(self, width=300, corner_radius=10)
        self.left_frame.pack(side="left", fill="y", padx=12, pady=12)
        self.left_frame.pack_propagate(False)

        ctk.CTkLabel(self.left_frame, text="NOVIY PIRAT LAUNCHER", font=("Sans", 18, "bold")).pack(pady=(15, 10))

        self.nick_entry = ctk.CTkEntry(self.left_frame, placeholder_text="Никнейм", width=260)
        self.nick_entry.insert(0, os.getenv("USER", "LinuxPlayer"))
        self.nick_entry.pack(pady=6)

        ctk.CTkLabel(self.left_frame, text="Активная сборка:", font=("Sans", 12)).pack(anchor="w", padx=20, pady=(6, 0))
        self.profile_var = ctk.StringVar(value=self.current_profile)
        self.profile_menu = ctk.CTkOptionMenu(
            self.left_frame, values=list(self.profiles.keys()), variable=self.profile_var,
            width=260, command=self.on_profile_change
        )
        self.profile_menu.pack(pady=4)

        btn_row = ctk.CTkFrame(self.left_frame, fg_color="transparent")
        btn_row.pack(pady=4)
        ctk.CTkButton(btn_row, text="+ Новая", width=82, command=self.create_profile_dialog).pack(side="left", padx=2)
        ctk.CTkButton(btn_row, text="Экспорт ZIP", width=86, fg_color="#2b5b84", command=self.export_zip).pack(side="left", padx=2)
        ctk.CTkButton(btn_row, text="Импорт ZIP", width=86, fg_color="#2b5b84", command=self.import_zip).pack(side="left", padx=2)

        self.version_var = ctk.StringVar(value=self.profiles[self.current_profile]["version"])
        self.version_menu = ctk.CTkOptionMenu(
            self.left_frame, values=["1.20.1", "1.21.1", "1.21.4"], variable=self.version_var,
            width=260, command=lambda _: self.save_current_settings()
        )
        self.version_menu.pack(pady=6)

        self.loader_var = ctk.StringVar(value=self.profiles[self.current_profile]["loader"])
        self.loader_menu = ctk.CTkOptionMenu(
            self.left_frame, values=["Fabric", "Vanilla"], variable=self.loader_var,
            width=260, command=lambda _: self.save_current_settings()
        )
        self.loader_menu.pack(pady=6)

        self.ram_label = ctk.CTkLabel(self.left_frame, text=f"ОЗУ: {self.profiles[self.current_profile]['ram']} ГБ")
        self.ram_label.pack(pady=(6, 0))
        self.ram_slider = ctk.CTkSlider(self.left_frame, from_=2, to=12, number_of_steps=10, width=250, command=self.on_ram_change)
        self.ram_slider.set(self.profiles[self.current_profile]["ram"])
        self.ram_slider.pack(pady=4)

        self.play_btn = ctk.CTkButton(
            self.left_frame, text="СОБРАТЬ И ИГРАТЬ", font=("Sans", 14, "bold"),
            height=42, width=260, command=self.start_launch_thread
        )
        self.play_btn.pack(pady=(16, 8))

        self.status_label = ctk.CTkLabel(self.left_frame, text="Готов к работе", text_color="gray", wraplength=260)
        self.status_label.pack(pady=4)

        self.progress = ctk.CTkProgressBar(self.left_frame, width=260)
        self.progress.set(0)
        self.progress.pack(pady=6)

        self.tabview = ctk.CTkTabview(self, width=480)
        self.tabview.pack(side="right", fill="both", expand=True, padx=(0, 12), pady=12)

        self.tab_installed = self.tabview.add("Моды в сборке")
        self.tab_modrinth = self.tabview.add("Скачать с Modrinth")

        top_inst = ctk.CTkFrame(self.tab_installed, fg_color="transparent")
        top_inst.pack(fill="x", pady=4)
        ctk.CTkButton(top_inst, text="Открыть папку модов", width=160, command=self.open_mods_folder).pack(side="left", padx=4)
        ctk.CTkButton(top_inst, text="Обновить список", width=140, command=self.refresh_installed_mods).pack(side="right", padx=4)

        self.installed_scroll = ctk.CTkScrollableFrame(self.tab_installed)
        self.installed_scroll.pack(fill="both", expand=True, pady=6)

        search_bar = ctk.CTkFrame(self.tab_modrinth, fg_color="transparent")
        search_bar.pack(fill="x", pady=4)
        self.search_entry = ctk.CTkEntry(search_bar, placeholder_text="Поиск модов (sodium, jei, create)...")
        self.search_entry.pack(side="left", fill="x", expand=True, padx=(0, 6))
        self.search_entry.bind("<Return>", lambda _: self.search_modrinth_thread())
        ctk.CTkButton(search_bar, text="Найти", width=80, command=self.search_modrinth_thread).pack(side="right")

        self.search_scroll = ctk.CTkScrollableFrame(self.tab_modrinth)
        self.search_scroll.pack(fill="both", expand=True, pady=6)

        self.refresh_installed_mods()

    def load_profiles(self):
        if os.path.exists(PROFILES_JSON):
            with open(PROFILES_JSON, "r", encoding="utf-8") as f:
                data = json.load(f)
                if data:
                    return data
        default = {"Default Pack": {"version": "1.20.1", "loader": "Fabric", "ram": 4}}
        os.makedirs(os.path.join(PROFILES_DIR, "Default Pack", "mods"), exist_ok=True)
        with open(PROFILES_JSON, "w", encoding="utf-8") as f:
            json.dump(default, f, indent=2)
        return default

    def save_profiles(self):
        with open(PROFILES_JSON, "w", encoding="utf-8") as f:
            json.dump(self.profiles, f, indent=2, ensure_ascii=False)

    def get_profile_mods_dir(self, name=None):
        p_name = name or self.current_profile
        path = os.path.join(PROFILES_DIR, p_name, "mods")
        os.makedirs(path, exist_ok=True)
        return path

    def on_profile_change(self, choice):
        self.current_profile = choice
        cfg = self.profiles[choice]
        self.version_var.set(cfg["version"])
        self.loader_var.set(cfg["loader"])
        self.ram_slider.set(cfg["ram"])
        self.ram_label.configure(text=f"ОЗУ: {cfg['ram']} ГБ")
        self.refresh_installed_mods()

    def on_ram_change(self, val):
        ram = int(val)
        self.ram_label.configure(text=f"ОЗУ: {ram} ГБ")
        self.save_current_settings()

    def save_current_settings(self):
        self.profiles[self.current_profile] = {
            "version": self.version_var.get(),
            "loader": self.loader_var.get(),
            "ram": int(self.ram_slider.get()),
        }
        self.save_profiles()

    def create_profile_dialog(self):
        dialog = ctk.CTkInputDialog(text="Название новой сборки:", title="Создать сборку")
        name = dialog.get_input()
        if name and name.strip():
            name = name.strip()
            if name not in self.profiles:
                self.profiles[name] = {"version": "1.20.1", "loader": "Fabric", "ram": 4}
                os.makedirs(self.get_profile_mods_dir(name), exist_ok=True)
                self.save_profiles()
                self.profile_menu.configure(values=list(self.profiles.keys()))
                self.profile_var.set(name)
                self.on_profile_change(name)

    def export_zip(self):
        save_path = filedialog.asksaveasfilename(
            defaultextension=".zip",
            initialfile=f"{self.current_profile}.zip",
            filetypes=[("ZIP archive", "*.zip")]
        )
        if not save_path:
            return
        prof_folder = os.path.join(PROFILES_DIR, self.current_profile)
        with open(os.path.join(prof_folder, "pack_meta.json"), "w", encoding="utf-8") as f:
            json.dump({"name": self.current_profile, **self.profiles[self.current_profile]}, f, indent=2)
        shutil.make_archive(save_path.replace(".zip", ""), "zip", prof_folder)
        self.set_status("Сборка экспортирована в ZIP!")

    def import_zip(self):
        zip_path = filedialog.askopenfilename(filetypes=[("ZIP archive", "*.zip")])
        if not zip_path:
            return
        base_name = os.path.splitext(os.path.basename(zip_path))[0]
        dest_folder = os.path.join(PROFILES_DIR, base_name)
        os.makedirs(dest_folder, exist_ok=True)
        with zipfile.ZipFile(zip_path, "r") as zf:
            zf.extractall(dest_folder)
        meta_path = os.path.join(dest_folder, "pack_meta.json")
        if os.path.exists(meta_path):
            with open(meta_path, "r", encoding="utf-8") as f:
                meta = json.load(f)
            self.profiles[base_name] = {
                "version": meta.get("version", "1.20.1"),
                "loader": meta.get("loader", "Fabric"),
                "ram": meta.get("ram", 4),
            }
        else:
            self.profiles[base_name] = {"version": "1.20.1", "loader": "Fabric", "ram": 4}
        self.save_profiles()
        self.profile_menu.configure(values=list(self.profiles.keys()))
        self.profile_var.set(base_name)
        self.on_profile_change(base_name)
        self.set_status(f"Импортирована сборка: {base_name}")

    def refresh_installed_mods(self):
        for w in self.installed_scroll.winfo_children():
            w.destroy()
        mods_dir = self.get_profile_mods_dir()
        files = sorted([f for f in os.listdir(mods_dir) if f.endswith(".jar")])
        if not files:
            ctk.CTkLabel(self.installed_scroll, text="В этой сборке пока нет модов.\nПерейди во вкладку 'Скачать с Modrinth'!", text_color="gray").pack(pady=30)
            return
        for fname in files:
            row = ctk.CTkFrame(self.installed_scroll)
            row.pack(fill="x", pady=3, padx=4)
            ctk.CTkLabel(row, text=fname, anchor="w").pack(side="left", padx=8, pady=6)
            ctk.CTkButton(
                row, text="Удалить", width=70, fg_color="#8b2635", hover_color="#a83244",
                command=lambda fn=fname: self.delete_mod(fn)
            ).pack(side="right", padx=6, pady=4)

    def delete_mod(self, fname):
        path = os.path.join(self.get_profile_mods_dir(), fname)
        if os.path.exists(path):
            os.remove(path)
        self.refresh_installed_mods()

    def open_mods_folder(self):
        subprocess.Popen(["xdg-open", self.get_profile_mods_dir()])

    def search_modrinth_thread(self):
        query = self.search_entry.get().strip()
        if not query:
            return
        for w in self.search_scroll.winfo_children():
            w.destroy()
        ctk.CTkLabel(self.search_scroll, text="Поиск на Modrinth...").pack(pady=20)
        threading.Thread(target=self.search_modrinth, args=(query,), daemon=True).start()

    def search_modrinth(self, query):
        try:
            mc_ver = self.version_var.get()
            loader = self.loader_var.get().lower()
            facets = [[f"versions:{mc_ver}"], ["project_type:mod"]]
            if loader != "vanilla":
                facets.append([f"categories:{loader}"])
            params = {"query": query, "facets": json.dumps(facets), "limit": 15}
            url = f"{MODRINTH_API}/search?{urllib.parse.urlencode(params)}"
            resp = requests.get(url, headers=HEADERS, timeout=10).json()
            hits = resp.get("hits", [])
            self.after(0, lambda: self.render_search_results(hits))
        except Exception as e:
            self.after(0, lambda: self.set_status(f"Ошибка Modrinth: {str(e)[:35]}"))

    def render_search_results(self, hits):
        for w in self.search_scroll.winfo_children():
            w.destroy()
        if not hits:
            ctk.CTkLabel(self.search_scroll, text="Ничего не найдено под эту версию/загрузчик.", text_color="gray").pack(pady=20)
            return
        for mod in hits:
            card = ctk.CTkFrame(self.search_scroll)
            card.pack(fill="x", pady=4, padx=4)
            info = ctk.CTkFrame(card, fg_color="transparent")
            info.pack(side="left", fill="both", expand=True, padx=8, pady=6)
            ctk.CTkLabel(info, text=mod["title"], font=("Sans", 13, "bold"), anchor="w").pack(anchor="w")
            desc = (mod.get("description") or "")[:75] + "..."
            ctk.CTkLabel(info, text=desc, font=("Sans", 11), text_color="gray", anchor="w").pack(anchor="w")

            btn = ctk.CTkButton(card, text="Установить", width=95)
            btn.configure(command=lambda pid=mod["project_id"], b=btn: self.install_mod_thread(pid, b))
            btn.pack(side="right", padx=8)

    def install_mod_thread(self, project_id, btn):
        btn.configure(state="disabled", text="Качаю...")
        threading.Thread(target=self.install_mod_recursive, args=(project_id, btn), daemon=True).start()

    def install_mod_recursive(self, project_id, btn=None, visited=None):
        if visited is None:
            visited = set()
        if project_id in visited:
            return
        visited.add(project_id)
        try:
            mc_ver = self.version_var.get()
            loader = self.loader_var.get().lower()
            loaders_param = json.dumps([loader]) if loader != "vanilla" else json.dumps(["fabric"])
            versions_param = json.dumps([mc_ver])
            url = f"{MODRINTH_API}/project/{project_id}/version?loaders={urllib.parse.quote(loaders_param)}&game_versions={urllib.parse.quote(versions_param)}"
            versions = requests.get(url, headers=HEADERS, timeout=10).json()
            if not versions:
                if btn:
                    self.after(0, lambda: btn.configure(text="Нет файла"))
                return
            latest = versions[0]
            for dep in latest.get("dependencies", []):
                if dep.get("dependency_type") == "required" and dep.get("project_id"):
                    self.install_mod_recursive(dep["project_id"], None, visited)

            file_info = next((f for f in latest["files"] if f.get("primary")), latest["files"][0])
            dest_path = os.path.join(self.get_profile_mods_dir(), file_info["filename"])
            if not os.path.exists(dest_path):
                self.set_status(f"Скачивание {file_info['filename'][:28]}...")
                r = requests.get(file_info["url"], headers=HEADERS, timeout=30)
                with open(dest_path, "wb") as f:
                    f.write(r.content)

            self.after(0, self.refresh_installed_mods)
            if btn:
                self.after(0, lambda: btn.configure(text="Готово ✓", fg_color="#2e7d32"))
                self.set_status("Мод и зависимости установлены!")
        except Exception as e:
            if btn:
                self.after(0, lambda: btn.configure(text="Ошибка", state="normal"))
            self.set_status(f"Ошибка загрузки: {str(e)[:30]}")

    def set_status(self, text):
        self.after(0, lambda: self.status_label.configure(text=text))

    def set_progress(self, value):
        self.after(0, lambda: self.progress.set(value))

    def start_launch_thread(self):
        self.play_btn.configure(state="disabled")
        threading.Thread(target=self.build_and_launch, daemon=True).start()

    def build_and_launch(self):
        try:
            nick = self.nick_entry.get().strip() or "LinuxPlayer"
            mc_ver = self.version_var.get()
            loader = self.loader_var.get()
            ram = int(self.ram_slider.get())

            max_val = [100]
            callback = {
                "setStatus": lambda text: self.set_status(text[:42]),
                "setProgress": lambda val: self.set_progress(val / max(max_val[0], 1)),
                "setMax": lambda val: max_val.__setitem__(0, val),
            }

            if loader == "Fabric":
                self.set_status(f"Установка Fabric {mc_ver}...")
                mclib.fabric.install_fabric(mc_ver, MINECRAFT_DIR, callback=callback)
                installed = mclib.utils.get_installed_versions(MINECRAFT_DIR)
                launch_version = next(
                    (v["id"] for v in installed if "fabric-loader" in v["id"] and mc_ver in v["id"]),
                    mc_ver
                )
            else:
                self.set_status(f"Установка Vanilla {mc_ver}...")
                mclib.install.install_minecraft_version(mc_ver, MINECRAFT_DIR, callback=callback)
                launch_version = mc_ver

            self.set_status("Сборка модпака...")
            target_mods = os.path.join(MINECRAFT_DIR, "mods")
            if os.path.exists(target_mods):
                shutil.rmtree(target_mods)
            shutil.copytree(self.get_profile_mods_dir(), target_mods)

            java_path = find_linux_java(mc_ver)
            self.set_status(f"Запуск ({ram} ГБ RAM)...")
            self.set_progress(1.0)

            options = {
                "username": nick,
                "uuid": "00000000-0000-0000-0000-000000000000",
                "token": "",
                "executablePath": java_path,
                "jvmArguments": [f"-Xmx{ram}G", "-Xms2G"],
            }

            cmd = mclib.command.get_minecraft_command(launch_version, MINECRAFT_DIR, options)
            subprocess.Popen(cmd, cwd=MINECRAFT_DIR)
            self.set_status("Minecraft запущен!")

        except Exception as e:
            self.set_status(f"Ошибка: {str(e)[:42]}")
        finally:
            self.after(0, lambda: self.play_btn.configure(state="normal"))


if __name__ == "__main__":
    app = NoviyPiratLauncher()
    app.mainloop()
