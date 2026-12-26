"""Small dependency-free desktop setup assistant for the portable release."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk


def bundle_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[1]


def user_home() -> Path:
    return Path.home() / ".agent-router"


def user_claude_config() -> Path:
    return Path.home() / ".claude.json"


def default_config_path() -> Path:
    return user_home() / "defaults.json"


class RouterSetupApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        root.title("Agent Router 配置助手")
        root.geometry("720x650")
        root.minsize(650, 560)
        self.vars = {name: tk.StringVar() for name in (
            "project", "provider_id", "provider_name", "protocol", "base_url",
            "api_key", "models", "default_model", "kind", "roles", "plan_model",
            "develop_model", "review_model")}
        self.vars["providers"] = tk.StringVar(value=str(user_home() / "providers.json"))
        self.vars["project"].set(str(Path.cwd()))
        self.vars["provider_id"].set("zhipu-main")
        self.vars["provider_name"].set("我的模型账号")
        self.vars["protocol"].set("openai-compatible")
        self.vars["kind"].set("api_model")
        self.vars["roles"].set("plan,develop,review")
        self.vars["plan_model"].set("")
        self.vars["develop_model"].set("")
        self.vars["review_model"].set("")
        self.status = tk.StringVar(value="填写配置后点击“保存并接入项目”。")
        self._build()

    def _row(self, parent, row, label, variable, button=None, show=None):
        ttk.Label(parent, text=label, width=18).grid(row=row, column=0, sticky="w", padx=8, pady=6)
        entry = ttk.Entry(parent, textvariable=variable, show=show or "")
        entry.grid(row=row, column=1, sticky="ew", padx=8, pady=6)
        if button:
            ttk.Button(parent, text=button[0], command=button[1]).grid(row=row, column=2, padx=8)
        return entry

    def _build(self):
        outer = ttk.Frame(self.root, padding=14)
        outer.pack(fill="both", expand=True)
        outer.columnconfigure(1, weight=1)
        ttk.Label(outer, text="Agent Router 配置助手", font=("Arial", 16, "bold")).grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 4))
        ttk.Label(outer, text="首次使用只需选择项目并填写自己的 Provider。密钥只保存在本机，不会上传。", wraplength=650).grid(row=1, column=0, columnspan=3, sticky="w", pady=(0, 12))
        self._row(outer, 2, "项目目录", self.vars["project"], ("选择", self.pick_project))
        self._row(outer, 3, "机器级账号文件", self.vars["providers"], ("选择", self.pick_providers))
        ttk.Button(outer, text="读取已有 Provider", command=self.load_existing).grid(row=3, column=2, padx=8)
        ttk.Button(outer, text="添加本机 Codex", command=self.add_codex).grid(row=3, column=3, padx=8)
        sep = ttk.Separator(outer)
        sep.grid(row=4, column=0, columnspan=3, sticky="ew", pady=8)
        ttk.Label(outer, text="Provider 配置", font=("Arial", 12, "bold")).grid(row=5, column=0, columnspan=3, sticky="w")
        self._row(outer, 6, "Provider ID", self.vars["provider_id"])
        self._row(outer, 7, "显示名称", self.vars["provider_name"])
        ttk.Label(outer, text="类型", width=18).grid(row=8, column=0, sticky="w", padx=8, pady=6)
        ttk.Combobox(outer, textvariable=self.vars["kind"], values=("api_model", "codex_cli"), state="normal").grid(row=8, column=1, sticky="ew", padx=8, pady=6)
        ttk.Label(outer, text="协议", width=18).grid(row=9, column=0, sticky="w", padx=8, pady=6)
        ttk.Combobox(outer, textvariable=self.vars["protocol"], values=("openai-compatible", "cli"), state="normal").grid(row=9, column=1, sticky="ew", padx=8, pady=6)
        self._row(outer, 10, "API 地址", self.vars["base_url"])
        self._row(outer, 11, "API Key", self.vars["api_key"], show="*")
        self._row(outer, 12, "模型列表", self.vars["models"])
        self._row(outer, 13, "默认模型", self.vars["default_model"])
        self._row(outer, 14, "启用角色", self.vars["roles"])
        self._row(outer, 15, "plan 模型（可选）", self.vars["plan_model"])
        self._row(outer, 16, "develop 模型（可选）", self.vars["develop_model"])
        self._row(outer, 17, "review 模型（可选）", self.vars["review_model"])
        ttk.Label(outer, text="角色用逗号分隔。每个角色可填写不同模型，留空则使用默认模型。工作流在 Claude Code 中通过 /ag-flow 选择。", wraplength=650).grid(row=18, column=0, columnspan=3, sticky="w", padx=8)
        ttk.Button(outer, text="保存并接入项目", command=self.apply).grid(row=19, column=0, columnspan=3, sticky="ew", padx=8, pady=(18, 8), ipady=7)
        ttk.Button(outer, text="保存为用户默认", command=self.save_defaults).grid(row=20, column=0, columnspan=3, sticky="ew", padx=8)
        ttk.Button(outer, text="打开发布包使用文档", command=self.show_help).grid(row=21, column=0, columnspan=3, sticky="ew", padx=8)
        ttk.Button(outer, text="检查并升级 Agent Router", command=self.update).grid(row=22, column=0, columnspan=3, sticky="ew", padx=8, pady=(8, 0))
        ttk.Label(outer, textvariable=self.status, foreground="#245b2a", wraplength=650).grid(row=23, column=0, columnspan=3, sticky="w", padx=8, pady=12)

    def pick_project(self):
        path = filedialog.askdirectory(title="选择项目根目录")
        if path:
            self.vars["project"].set(path)

    def pick_providers(self):
        path = filedialog.asksaveasfilename(title="选择机器级 providers.json", defaultextension=".json", filetypes=[("JSON", "*.json")])
        if path:
            self.vars["providers"].set(path)

    def load_existing(self):
        try:
            path = Path(self.vars["providers"].get()).expanduser()
            data = json.loads(path.read_text(encoding="utf-8"))
            profiles = data.get("providers", [])
            selected = next((item for item in profiles if item.get("id") == self.vars["provider_id"].get().strip()), None)
            if selected is None:
                if not profiles:
                    raise ValueError("账号文件中没有 Provider")
                selected = profiles[0]
                self.vars["provider_id"].set(selected.get("id", ""))
            for key in ("name", "protocol", "base_url", "api_key", "default_model", "kind"):
                if key in selected and selected[key] is not None:
                    value = selected[key]
                    if key == "kind" and value == "agent_runtime":
                        value = "codex_cli"
                    self.vars[key if key != "name" else "provider_name"].set(str(value))
            self.vars["models"].set(",".join(selected.get("models", [])))
            self.status.set(f"已读取 Provider：{selected.get('id', '')}。修改后点击保存即可覆盖该条配置。")
        except Exception as exc:
            messagebox.showerror("读取失败", str(exc))

    def add_codex(self):
        self.vars["provider_id"].set("codex-local")
        self.vars["provider_name"].set("本机 Codex")
        self.vars["kind"].set("codex_cli")
        self.vars["protocol"].set("cli")
        self.vars["base_url"].set("")
        self.vars["api_key"].set("")
        self.vars["models"].set("")
        self.vars["default_model"].set("")
        self.status.set("已填入本机 Codex 配置。保存前请确认当前电脑已安装并登录 codex CLI。")

    def _provider(self):
        kind = self.vars["kind"].get().strip() or "api_model"
        models = [x.strip() for x in self.vars["models"].get().split(",") if x.strip()]
        profile = {"id": self.vars["provider_id"].get().strip(), "name": self.vars["provider_name"].get().strip(), "kind": kind,
                   "protocol": self.vars["protocol"].get().strip(), "models": models,
                   "default_model": self.vars["default_model"].get().strip() or (models[0] if models else None),
                   "enabled": True, "timeout_seconds": 120}
        if kind == "api_model":
            profile["base_url"] = self.vars["base_url"].get().strip()
            profile["api_key"] = self.vars["api_key"].get()
        else:
            profile["command"] = "codex"
        return profile

    def _default_config(self, provider):
        role_models = {"plan": self.vars["plan_model"].get().strip(), "develop": self.vars["develop_model"].get().strip(), "review": self.vars["review_model"].get().strip()}
        return {"default_provider": provider["id"], "default_model": provider.get("default_model"),
                "allowed_providers": ["mock", "mock-slow", provider["id"]],
                "roles": {role.strip(): {"provider": provider["id"], "model": role_models.get(role.strip()) or provider.get("default_model"), "permission_mode": "confirm_writes" if role.strip() == "develop" else "read_only"} for role in self.vars["roles"].get().split(",") if role.strip()}}

    def save_defaults(self):
        try:
            provider = self._provider()
            if not provider["id"]:
                raise ValueError("Provider ID 不能为空")
            path = default_config_path()
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(self._default_config(provider), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            self.status.set(f"用户默认配置已保存：{path}。已有项目不会被覆盖，新项目会复制这份配置。")
            messagebox.showinfo("已保存", "用户默认配置已保存。已有项目配置不会自动改变。")
        except Exception as exc:
            messagebox.showerror("保存失败", str(exc))

    def apply(self):
        try:
            project = Path(self.vars["project"].get()).expanduser().resolve(strict=True)
            providers_path = Path(self.vars["providers"].get()).expanduser().resolve()
            provider = self._provider()
            if not provider["id"]:
                raise ValueError("Provider ID 不能为空")
            if not provider["models"] and provider["kind"] == "api_model":
                raise ValueError("API 模型至少填写一个模型")
            providers_path.parent.mkdir(parents=True, exist_ok=True)
            data = {"providers": []}
            if providers_path.exists():
                data = json.loads(providers_path.read_text(encoding="utf-8"))
                if not isinstance(data.get("providers"), list):
                    raise ValueError("providers.json 的 providers 必须是数组")
            data["providers"] = [p for p in data["providers"] if p.get("id") != provider["id"]] + [provider]
            providers_path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            cfg_path = project / "agent-router.json"
            role_models = {"plan": self.vars["plan_model"].get().strip(), "develop": self.vars["develop_model"].get().strip(), "review": self.vars["review_model"].get().strip()}
            defaults = default_config_path()
            if defaults.exists():
                cfg = json.loads(defaults.read_text(encoding="utf-8"))
            else:
                cfg = self._default_config(provider)
                defaults.parent.mkdir(parents=True, exist_ok=True)
                defaults.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            if not cfg_path.exists():
                cfg["project_id"] = project.name
                cfg["root"] = "."
                cfg_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            state = project / ".agent-router"
            state.mkdir(parents=True, exist_ok=True)
            exe = Path(sys.executable).resolve().parent / ("agent-router-mcp.exe" if os.name == "nt" else "agent-router-mcp")
            claude_config = user_claude_config()
            claude_data = json.loads(claude_config.read_text(encoding="utf-8")) if claude_config.exists() else {}
            claude_data.setdefault("mcpServers", {})["agent-router"] = {"command": str(exe), "args": [], "env": {"AGENT_ROUTER_PROVIDERS": str(providers_path), "AGENT_ROUTER_DB": ".agent-router/tasks.db", "AGENT_ROUTER_PROJECT_CONFIG": "agent-router.json"}}
            claude_config.write_text(json.dumps(claude_data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            commands = bundle_root() / "claude-commands"
            if commands.is_dir():
                target = Path.home() / ".claude" / "commands"
                target.mkdir(parents=True, exist_ok=True)
                for source in commands.glob("ag-*.md"):
                    destination = target / source.name
                    if not destination.exists():
                        shutil.copy2(source, destination)
            self.status.set(f"已完成：Provider 已保存，用户级 MCP 和命令已安装，项目默认配置已生成。请重启 Claude Code，然后执行 /ag-doctor。\n账号文件：{providers_path}")
            messagebox.showinfo("完成", "配置已保存并接入项目。请重启 Claude Code 后执行 /ag-doctor。")
        except Exception as exc:
            self.status.set(f"失败：{exc}")
            messagebox.showerror("配置失败", str(exc))

    def show_help(self):
        messagebox.showinfo("使用提示", "下载 Release ZIP，解压后运行本程序。填写项目目录和 Provider，点击保存并接入项目。不要下载 Source code。")

    def update(self):
        updater = bundle_root() / ("agent-router-update.exe" if os.name == "nt" else "agent-router-update")
        if not updater.exists():
            messagebox.showwarning("无法升级", "当前发布包没有包含升级程序，请下载最新 Release。")
            return
        if not messagebox.askyesno("检查更新", "将检查 GitHub Release。发现新版本后会下载并替换程序文件，账号和项目配置会保留。继续吗？"):
            return
        self.status.set("正在检查最新版本，配置窗口会关闭，账号和项目配置会保留。")
        self.root.after(200, lambda: (subprocess.Popen([str(updater), "--install-dir", str(bundle_root())]), self.root.destroy()))


def main():
    root = tk.Tk()
    RouterSetupApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
