import json
import os
import sys

from PyQt6.QtCore import QSettings, Qt, QTimer, QUrl
from PyQt6.QtGui import QDesktopServices, QIcon
from PyQt6.QtWidgets import (
    QApplication, QFileDialog, QFrame, QHBoxLayout, QLabel, QMenu, QMessageBox,
    QPushButton, QScrollArea, QSizePolicy, QTabBar, QVBoxLayout, QWidget,
)


def check_summary(project):
    try:
        if not os.path.isfile(project):
            return "waiting", "Не проверен", ""
        with open(project + ".print-check.json", encoding="utf-8") as file:
            objects = json.load(file)["objects"]
        if not objects:
            return "waiting", "Не проверен", ""

        states = [item.get("status", "unchecked") for item in objects]
        issues = states.count("issues")
        checked = states.count("passed") + issues
        details = [f"Проверено моделей: {checked} из {len(objects)}"]
        details.append(f"Моделей с проблемами: {issues}")
        for item in objects:
            name = item["name"]
            state = item.get("status")
            if state in ("passed", "issues"):
                size = " × ".join(f"{value:g}" for value in item["dimensions_mm"])
                lines = [f"{name} — {size} мм", f'Открытых рёбер: {item["open_edges"]}']
                lines.extend(item["issues"])
            elif state == "stale":
                lines = [f"{name} — проверка устарела"]
            else:
                lines = [f"{name} — не проверена"]
            details.append("\n".join(lines))

        explanation = "\n\n".join(details)
        if issues:
            return "issues", f"С проблемами: {issues} из {len(objects)}", explanation
        elif checked == len(objects):
            return "passed", "Проверка пройдена", explanation
        elif "stale" in states:
            return "waiting", "Проверка устарела", explanation
        elif checked:
            return "waiting", f"Проверено: {checked} из {len(objects)}", explanation
        return "waiting", "Не проверен", explanation
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return "waiting", "Не проверен", ""


class PrintChecker(QWidget):
    def __init__(self):
        super().__init__()
        self.settings = QSettings("Print Checker", "Менеджер проектов")
        self.projects = self.settings.value("projects", {})
        self.check_cards = {}

        self.setWindowTitle("Print Checker")
        self.resize(700, 500)
        self.setMinimumSize(480, 320)

        title = QLabel("Проекты")
        title.setObjectName("title")
        add_button = QPushButton("＋ Добавить")
        add_button.setObjectName("addButton")
        add_button.clicked.connect(self.add_projects)

        header = QHBoxLayout()
        header.addWidget(title)
        header.addStretch()
        header.addWidget(add_button)

        self.tabs = QTabBar()
        self.tabs.addTab("В работе")
        self.tabs.addTab("Завершённые")
        self.tabs.setExpanding(False)
        self.tabs.setDrawBase(False)

        project_list = QWidget()
        self.rows = QVBoxLayout(project_list)
        self.rows.setContentsMargins(0, 0, 8, 0)
        self.rows.setSpacing(8)

        scroll = QScrollArea()
        scroll.setWidget(project_list)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 20, 20)
        layout.setSpacing(16)
        layout.addLayout(header)
        layout.addWidget(self.tabs)
        layout.addWidget(scroll, 1)

        self.tabs.currentChanged.connect(self.show_projects)
        self.show_projects()
        self.check_timer = QTimer(self)
        self.check_timer.timeout.connect(self.refresh_checks)
        self.check_timer.start(1000)

    def add_projects(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Добавить проекты Blender", "", "Проекты Blender (*.blend)"
        )
        if paths:
            for path in paths:
                project_path = os.path.realpath(path)
                if project_path not in self.projects:
                    self.projects[project_path] = False

            self.settings.setValue("projects", self.projects)
            if self.tabs.currentIndex():
                self.tabs.setCurrentIndex(0)
            else:
                self.show_projects()

    def show_projects(self):
        self.check_cards.clear()
        while self.rows.count():
            self.rows.takeAt(0).widget().deleteLater()

        completed = self.tabs.currentIndex() == 1
        self.rows.setAlignment(Qt.AlignmentFlag.AlignTop)
        for path, is_completed in self.projects.items():
            if is_completed == completed:
                self.rows.addWidget(self.project_row(path))

        if not self.rows.count():
            if completed:
                message = "Завершённых проектов пока нет"
            else:
                message = "Добавьте проект Blender (.blend)"
            empty = QLabel(message)
            empty.setObjectName("empty")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.rows.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.rows.addWidget(empty)

        self.refresh_checks()

    def refresh_checks(self):
        for project, (status, report) in self.check_cards.items():
            state, label, details = check_summary(project)
            status.setText(f"{label} ▾" if details else label)
            status.setEnabled(bool(details))
            if status.property("result") != state:
                status.setProperty("result", state)
                status.style().unpolish(status)
                status.style().polish(status)
            report.setText(details)
            if not details:
                report.hide()

    def project_row(self, path):
        project_name = os.path.basename(path)
        name = QLabel(project_name)
        name.setObjectName("projectName")
        name.setWordWrap(True)
        folder = QLabel(os.path.basename(os.path.dirname(path)))
        folder.setObjectName("folder")
        for label in (name, folder):
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            label.setToolTip(path)

        status = QPushButton()
        status.setObjectName("checkStatus")
        status.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        report = QLabel()
        report.setObjectName("checkDetails")
        report.setTextFormat(Qt.TextFormat.PlainText)
        report.setWordWrap(True)
        report.hide()
        status.clicked.connect(lambda: report.setVisible(report.isHidden()))
        self.check_cards[path] = (status, report)

        details = QVBoxLayout()
        details.setSpacing(3)
        details.addWidget(name)
        details.addWidget(folder)
        details.addWidget(status, alignment=Qt.AlignmentFlag.AlignLeft)

        open_button = QPushButton("Открыть")
        open_button.clicked.connect(lambda: self.open_project(path))
        menu_button = QPushButton("…")
        menu_button.setObjectName("menuButton")
        menu_button.setAccessibleName(f"Действия проекта {project_name}")
        menu_button.clicked.connect(lambda: self.project_menu(path, menu_button))
        for button in (open_button, menu_button):
            button.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

        row = QFrame()
        row.setObjectName("projectRow")
        layout = QVBoxLayout(row)
        layout.setContentsMargins(15, 11, 10, 11)
        header = QHBoxLayout()
        header.addLayout(details, 1)
        header.addWidget(open_button)
        header.addWidget(menu_button)
        layout.addLayout(header)
        layout.addWidget(report)
        return row

    def open_project(self, path):
        if not os.path.isfile(path):
            QMessageBox.information(self, "Проект не найден", "Файл был перемещён или удалён.")
        elif not QDesktopServices.openUrl(QUrl.fromLocalFile(path)):
            QMessageBox.information(
                self, "Не удалось открыть проект", "Назначьте Blender для файлов .blend в Windows."
            )

    def project_menu(self, path, button):
        menu = QMenu(button)
        if self.projects[path]:
            change_status = menu.addAction("Вернуть в работу")
        else:
            change_status = menu.addAction("Отметить завершённым")
        action = menu.exec(button.mapToGlobal(button.rect().bottomLeft()))
        if action == change_status:
            self.projects[path] = not self.projects[path]
            self.settings.setValue("projects", self.projects)
            self.show_projects()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    folder = os.path.dirname(os.path.abspath(__file__))
    app.setWindowIcon(QIcon(os.path.join(folder, "icon.png")))
    with open(os.path.join(folder, "styles.css"), encoding="utf-8") as file:
        light, dark = file.read().split("/* Тёмная тема */")
    hints = app.styleHints()

    def apply_theme(scheme):
        app.setStyleSheet(light + dark if scheme == Qt.ColorScheme.Dark else light)

    hints.colorSchemeChanged.connect(apply_theme)
    apply_theme(hints.colorScheme())
    window = PrintChecker()
    window.show()
    sys.exit(app.exec())
