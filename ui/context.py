"""UI 层共享的应用上下文（由 app.py 组装后传给各页面）。"""


class AppCtx:
    def __init__(self, state, logger, config, projects, runner, scheduler, bus):
        self.state = state
        self.logger = logger
        self.config = config          # core.appconfig.AppConfig
        self.projects = projects      # core.project.ProjectManager
        self.runner = runner
        self.scheduler = scheduler
        self.bus = bus                # ui.bus.UiBus

    # ---------- 当前项目 ----------
    def current_project(self):
        pid = self.config.get("current_project") or ""
        ids = self.projects.list_ids()
        if pid not in ids:
            pid = ids[0] if ids else ""
            if pid:
                self.config.set("current_project", pid)
        return self.projects.get(pid) if pid else None

    def switch_project(self, pid: str):
        self.config.set("current_project", pid)
        self.state.switch_project(pid)
