"""
Python版AI对话聊天程序 - GUI版本 (PyQt6)
"""
from __future__ import annotations
import os
import sys
import logging
import threading
import json
import signal
import uuid
import ctypes
import time
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from typing import Optional, Dict, Any, Protocol, Callable

# PyQt6导入
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QTextEdit, QLineEdit, QPushButton, QLabel, QFileDialog,
    QInputDialog, QMessageBox, QStyleFactory, QListWidget, QListWidgetItem,
    QDialog, QGridLayout, QDialogButtonBox, QMenu, QDateTimeEdit
)
from PyQt6.QtCore import (
    Qt, QThread, pyqtSignal, QTimer, QEventLoop, QMutex, QDateTime
)
from PyQt6.QtGui import (
    QAction, QFont, QColor, QPalette, QTextCursor,
    QCloseEvent, QShortcut, QKeySequence
)

# OpenAI导入
from openai import OpenAI
from openai import OpenAIError, RateLimitError, AuthenticationError
from openai.types.chat import ChatCompletionMessageParam
from requests import Session
from requests.exceptions import Timeout

# Markdown支持
import markdown

# 定义启动器接口协议
class LauncherInterfaceProtocol(Protocol):
    """
    启动器接口协议，定义了启动器应该实现的方法
    """
    def send_command(self, command: str, **params: Any) -> Dict[str, Any] | None:
        """
        发送命令到启动器
        """

    def register_callback(self, name: str, callback: Callable[..., Dict[str, Any] | None]) -> None:
        """
        注册回调函数
        """

    def unregister_callback(self, name: str) -> None:
        """
        注销回调函数
        """

    def update_status(self, key: str, value: Any) -> None:
        """
        更新状态信息
        """

    def get_status(self) -> Dict[str, Any]:
        """
        获取状态信息
        """

# 获取AppData目录路径（漫游目录，配置会跟随用户）
appdata_dir = os.environ.get('APPDATA')
if not appdata_dir:
    # 如果APPDATA环境变量不可用，回退到用户文档目录
    appdata_dir = Path.home() / 'Documents'

# 定义应用程序数据目录
APP_DATA_DIR = Path(appdata_dir) / 'AI_Chat'
APP_DATA_DIR.mkdir(parents=True, exist_ok=True)

# 创建logs目录（如果不存在）
LOGS_DIR = APP_DATA_DIR / "logs"
LOGS_DIR.mkdir(parents=True, exist_ok=True)

# 配置日志
# 移除所有现有的控制台处理器（防止启动器的处理器影响主程序）
root_logger = logging.getLogger()
for handler in root_logger.handlers[:]:
    if isinstance(handler, logging.StreamHandler):
        root_logger.removeHandler(handler)

# 创建主程序自己的命名记录器
logger = logging.getLogger('main_program')
logger.setLevel(logging.INFO)
logger.propagate = False

# 添加主程序自己的控制台处理器
console_handler = logging.StreamHandler()
console_handler.setFormatter(logging.Formatter('%(asctime)s - %(levelname)s - 主程序 - %(message)s'))
logger.addHandler(console_handler)

# 添加主程序自己的文件处理器
file_handler = logging.FileHandler(LOGS_DIR / 'ai_chat.log', encoding='utf-8')
file_handler.setFormatter(logging.Formatter(
    '%(asctime)s - %(levelname)s - %(filename)s:%(lineno)d - %(message)s'
))
logger.addHandler(file_handler)

# 使用自定义的logger对象进行日志记录

# 常量定义
APP_VERSION = "1.7.0"
EXE_VERSION = "17"
DEFAULT_MODEL = "deepseek-ai/DeepSeek-R1-0528-Qwen3-8B"

# 配置文件路径（使用AppData目录）
CONFIG_FILE = APP_DATA_DIR / 'ai_config.txt'
CHAT_HISTORY_FILE = APP_DATA_DIR / 'chat_history.json'
SHORTCUTS_CONFIG_FILE = APP_DATA_DIR / 'shortcuts_config.json'
MAX_MESSAGE_HISTORY = 50  # 最大消息历史记录数量
MAX_MEMORY_MESSAGES = 20  # 内存中保存的最大消息数量
RETRY_ATTEMPTS = 3  # API调用失败重试次数
RETRY_DELAY = 1  # 重试延迟（秒）
API_TIMEOUT = 30  # API调用超时时间（秒）
THREAD_POOL_SIZE = 3  # 线程池大小

# 默认快捷键配置
DEFAULT_SHORTCUTS = {
    "发送消息": "Enter",
    "取消API调用": "Ctrl+C",
    "搜索消息": "Ctrl+F",
    "导出聊天记录": "Ctrl+E",
    "重新配置API": "Ctrl+R",
    "修改模型": "Ctrl+M"
}

# 主题常量
THEMES = {
    "默认": {
        "background": "#FFFFFF",
        "foreground": "#000000",
        "chat_background": "#F5F5F5",
        "user_bubble": "#DCF8C6",
        "ai_bubble": "#FFFFFF",
        "border_color": "#CCCCCC",
        "button_color": "#3498DB"
    },
    "深色": {
        "background": "#2D2D2D",
        "foreground": "#FFFFFF",
        "chat_background": "#1E1E1E",
        "user_bubble": "#0066CC",
        "ai_bubble": "#3D3D3D",
        "border_color": "#555555",
        "button_color": "#0099FF"
    },
    "护眼": {
        "background": "#F0F8FF",
        "foreground": "#000000",
        "chat_background": "#E6F3FF",
        "user_bubble": "#B3E5FC",
        "ai_bubble": "#FFFFFF",
        "border_color": "#90CAF9",
        "button_color": "#3498DB"
    }
}

# 线程池将在main函数内部创建和管理

# 修改validate_api_key函数，简化验证
def validate_api_key(api_key: str) -> bool:
    """
    验证API密钥
    :param api_key: API密钥
    :return: bool 是否有效
    """
    return bool(api_key and api_key.strip())

# 修改validate_base_url函数，简化验证
def validate_base_url(base_url: str) -> bool:
    """
    验证API地址
    :param base_url: API地址
    :return: bool 是否有效
    """
    stripped_url = base_url.strip()
    return bool(stripped_url and stripped_url.startswith('https://'))

# 加载快捷键配置
def load_shortcuts() -> dict[str, str]:
    """
    加载快捷键配置
    :return: dict[str, str] 快捷键配置
    """
    try:
        if SHORTCUTS_CONFIG_FILE.exists():
            with open(SHORTCUTS_CONFIG_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
    except (FileNotFoundError, PermissionError, json.JSONDecodeError) as e:
        logger.warning("加载快捷键配置失败: %s，将使用默认配置", e)
    return DEFAULT_SHORTCUTS.copy()

# 保存快捷键配置
def save_shortcuts(shortcuts: dict[str, str]) -> None:
    """
    保存快捷键配置
    :param shortcuts: 快捷键配置
    """
    try:
        with open(SHORTCUTS_CONFIG_FILE, 'w', encoding='utf-8') as f:
            json.dump(shortcuts, f, ensure_ascii=False, indent=2)
        logger.info("快捷键配置已保存到 %s", SHORTCUTS_CONFIG_FILE)
    except (PermissionError, OSError, json.JSONDecodeError) as e:
        logger.error("保存快捷键配置失败: %s", e)

# 修改show_config_window函数，使用PyQt6实现
def show_config_window(parent=None, theme="默认") -> tuple[str, str, str, str]:
    """
    显示API配置窗口（PyQt6版本）
    :param parent: 父窗口，可选
    :param theme: 当前主题
    :return: tuple (api_key, base_url, http_proxy, https_proxy)
    """

    dialog = QDialog(parent)
    dialog.setWindowTitle("AI对话聊天程序 - API配置")
    dialog.setGeometry(300, 200, 600, 200)
    dialog.setModal(True)

    # 应用主题配置
    dialog_palette = dialog.palette()
    dialog_palette.setColor(QPalette.ColorRole.Window, QColor(THEMES[theme]["background"]))
    dialog_palette.setColor(QPalette.ColorRole.WindowText, QColor(THEMES[theme]["foreground"]))
    dialog.setPalette(dialog_palette)

    # 创建布局
    layout = QGridLayout(dialog)

    # 添加标题
    title_label = QLabel("API配置")
    title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    title_label.setStyleSheet(f"font-size: 16px; font-weight: bold; "
                             f"color: {THEMES[theme]["foreground"]};")
    layout.addWidget(title_label, 0, 0, 1, 2)

    # 添加API密钥标签和输入框
    api_key_label = QLabel("API密钥:")
    api_key_label.setStyleSheet(f"color: {THEMES[theme]["foreground"]};")
    layout.addWidget(api_key_label, 1, 0)

    api_key_entry = QLineEdit()
    api_key_entry.setStyleSheet("background-color: white; color: black;")
    layout.addWidget(api_key_entry, 1, 1)

    # 添加API地址标签和输入框
    base_url_label = QLabel("API地址:")
    base_url_label.setStyleSheet(f"color: {THEMES[theme]["foreground"]};")
    layout.addWidget(base_url_label, 2, 0)

    base_url_entry = QLineEdit()
    base_url_entry.setStyleSheet("background-color: white; color: black;")
    layout.addWidget(base_url_entry, 2, 1)

    # 添加HTTP代理标签和输入框
    http_proxy_label = QLabel("HTTP代理 (可选):")
    http_proxy_label.setStyleSheet(f"color: {THEMES[theme]["foreground"]};")
    layout.addWidget(http_proxy_label, 3, 0)

    http_proxy_entry = QLineEdit()
    http_proxy_entry.setStyleSheet("background-color: white; color: black;")
    http_proxy_entry.setPlaceholderText("http://proxy:port")
    layout.addWidget(http_proxy_entry, 3, 1)

    # 添加HTTPS代理标签和输入框
    https_proxy_label = QLabel("HTTPS代理 (可选):")
    https_proxy_label.setStyleSheet(f"color: {THEMES[theme]["foreground"]};")
    layout.addWidget(https_proxy_label, 4, 0)

    https_proxy_entry = QLineEdit()
    https_proxy_entry.setStyleSheet("background-color: white; color: black;")
    https_proxy_entry.setPlaceholderText("https://proxy:port")
    layout.addWidget(https_proxy_entry, 4, 1)

    # 添加按钮
    button_box = QDialogButtonBox(
        QDialogButtonBox.StandardButton.Save |
        QDialogButtonBox.StandardButton.Cancel
    )
    save_button = button_box.button(QDialogButtonBox.StandardButton.Save)
    if save_button:
        save_button.setStyleSheet(
            f"background-color: {THEMES[theme]['button_color']}; color: white;")
    layout.addWidget(button_box, 5, 0, 1, 2)

    # 连接信号
    button_box.accepted.connect(dialog.accept)
    button_box.rejected.connect(dialog.reject)

    # 加载现有配置（如果有）
    logger.info("尝试从 %s 加载配置", CONFIG_FILE)
    if CONFIG_FILE.exists():
        try:
            with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
                config_data = json.load(f)
                if 'api_key' in config_data:
                    api_key_entry.setText(config_data['api_key'])
                    logger.info("已加载API密钥")
                if 'base_url' in config_data:
                    base_url_entry.setText(config_data['base_url'])
                    logger.info("已加载API地址")
                if 'http_proxy' in config_data:
                    http_proxy_entry.setText(config_data['http_proxy'])
                    logger.info("已加载HTTP代理")
                if 'https_proxy' in config_data:
                    https_proxy_entry.setText(config_data['https_proxy'])
                    logger.info("已加载HTTPS代理")
        except (FileNotFoundError, PermissionError, json.JSONDecodeError) as e:
            logger.error("加载配置文件失败: %s", e)

    # 显示对话框
    if dialog.exec() == QDialog.DialogCode.Accepted:
        api_key = api_key_entry.text().strip()
        base_url = base_url_entry.text().strip()
        http_proxy = http_proxy_entry.text().strip()
        https_proxy = https_proxy_entry.text().strip()

        # 验证输入
        if not api_key:
            logger.warning("API密钥验证失败：为空或空白")
            QMessageBox.critical(dialog, "错误", "API密钥不能为空")
            return "", "", "", ""
        if not base_url:
            logger.warning("API地址验证失败：为空或空白")
            QMessageBox.critical(dialog, "错误", "API地址不能为空")
            return "", "", "", ""

        # 保存配置
        try:
            config_data = {
                'api_key': api_key,
                'base_url': base_url
            }

            # 只有当代理值不为空时才保存
            if http_proxy:
                config_data['http_proxy'] = http_proxy
            if https_proxy:
                config_data['https_proxy'] = https_proxy

            with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
                json.dump(config_data, f, ensure_ascii=False, indent=2)

            logger.info("配置已成功保存到 %s", CONFIG_FILE)
            return api_key, base_url, http_proxy, https_proxy
        except (PermissionError, OSError, json.JSONDecodeError) as e:
            logger.error("保存配置文件失败: %s", e)
            QMessageBox.critical(dialog, "错误", f"保存配置失败: {e}")

    return "", "", "", ""

# 完全独立的模型选择窗口 - 使用PyQt6实现
def show_model_selection_window(default_model: str, parent=None, theme="默认") -> str:
    """
    显示模型选择窗口（PyQt6版本）
    :param default_model: 默认模型
    :param parent: 父窗口，可选
    :param theme: 当前主题
    :return: str 选择的模型
    """
    dialog = QDialog(parent)
    dialog.setWindowTitle("选择AI模型")
    dialog.setGeometry(300, 200, 650, 550)
    dialog.setModal(True)

    # 应用主题配置
    dialog_palette = dialog.palette()
    dialog_palette.setColor(QPalette.ColorRole.Window, QColor(THEMES[theme]["background"]))
    dialog_palette.setColor(QPalette.ColorRole.WindowText, QColor(THEMES[theme]["foreground"]))
    dialog.setPalette(dialog_palette)

    # 创建布局
    layout = QVBoxLayout(dialog)

    # 添加标题
    title_label = QLabel("请选择AI模型")
    title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    title_label.setStyleSheet(
        f"font-size: 18px; font-weight: bold; color: {THEMES[theme]['foreground']};")
    layout.addWidget(title_label)

    # 创建并填充模型列表
    model_list = QListWidget()
    model_list.setStyleSheet("background-color: white; color: black;")

    for model in [
        "deepseek-ai/DeepSeek-R1-0528-Qwen3-8B",
        "deepseek-ai/DeepSeek-R1-Distill-Qwen-7B",
        "THUDM/glm-4-9b-chat",
        "THUDM/GLM-Z1-9B-0414",
        "THUDM/GLM-4-Flash",
        "THUDM/GLM-4-AllTools",
        "qwen/qwen-2.5-7b-instruct",
        "qwen/qwen-2.5-14b-instruct",
        "qwen/qwen-2.5-32b-instruct",
        "qwen/qwen-2.5-72b-instruct",
        "qwen/qwen-2-7b-instruct",
        "qwen/qwen-2-14b-instruct",
        "qwen/qwen-2-72b-instruct",
        "baichuan-inc/Baichuan2-Turbo-192K",
        "baichuan-inc/Baichuan2-13B-Chat",
        "baichuan-inc/Baichuan2-7B-Chat",
        "01-ai/Yi-1.5-9B-Chat",
        "01-ai/Yi-1.5-6B-Chat",
        "01-ai/Yi-1.5-34B-Chat",
        "mistralai/Mistral-7B-Instruct-v0.3",
        "mistralai/Mixtral-8x7B-Instruct-v0.1",
        "meta-llama/Llama-3-8B-Instruct",
        "meta-llama/Llama-3-70B-Instruct",
        "google/gemma-7b-it",
        "google/gemma-2-9b-it",
        "google/gemma-2-27b-it"
    ]:
        item = QListWidgetItem(model)
        model_list.addItem(item)
        if model == default_model:
            model_list.setCurrentItem(item)

    layout.addWidget(model_list)

    # 添加确认按钮
    confirm_button = QPushButton("确认选择")
    confirm_button.setStyleSheet(
        f"background-color: {THEMES[theme]['button_color']}; "
        f"color: white; font-size: 14px; font-weight: bold;")

    button_layout = QHBoxLayout()
    button_layout.addStretch()
    button_layout.addWidget(confirm_button)
    button_layout.addStretch()
    layout.addLayout(button_layout)

    # 连接信号
    confirm_button.clicked.connect(dialog.accept)
    model_list.itemDoubleClicked.connect(dialog.accept)

    # 显示对话框并返回结果
    if dialog.exec() == QDialog.DialogCode.Accepted:
        selected_item = model_list.currentItem()
        if selected_item:
            return selected_item.text()

    return default_model

# 快捷键自定义窗口
def show_shortcuts_customization_window(parent=None, theme="默认") -> dict[str, str]:
    """
    显示快捷键自定义窗口
    :param parent: 父窗口，可选
    :param theme: 当前主题
    :return: dict[str, str] 更新后的快捷键配置
    """
    dialog = QDialog(parent)
    dialog.setWindowTitle("自定义快捷键")
    dialog.setGeometry(300, 200, 450, 350)
    dialog.setModal(True)

    # 应用主题配置
    dialog_palette = dialog.palette()
    dialog_palette.setColor(QPalette.ColorRole.Window, QColor(THEMES[theme]["background"]))
    dialog_palette.setColor(QPalette.ColorRole.WindowText, QColor(THEMES[theme]["foreground"]))
    dialog.setPalette(dialog_palette)

    # 创建布局
    layout = QGridLayout(dialog)

    # 加载当前快捷键配置
    current_shortcuts = load_shortcuts()
    shortcuts_to_update = current_shortcuts.copy()

    # 创建标签和输入框
    row = 0
    input_widgets = {}

    for action, shortcut in current_shortcuts.items():
        # 添加操作标签
        action_label = QLabel(action)
        action_label.setStyleSheet(f"color: {THEMES[theme]['foreground']};")
        layout.addWidget(action_label, row, 0)

        # 添加快捷键输入框
        shortcut_edit = QLineEdit(shortcut)
        shortcut_edit.setStyleSheet("background-color: white; color: black;")
        shortcut_edit.setPlaceholderText("输入新的快捷键")
        layout.addWidget(shortcut_edit, row, 1)

        # 保存输入框引用
        input_widgets[action] = shortcut_edit

        row += 1

    # 添加重置按钮
    reset_button = QPushButton("恢复默认")
    reset_button.setStyleSheet(f"background-color: {THEMES[theme]['button_color']}; color: white;")
    reset_button.clicked.connect(lambda: _reset_shortcuts(input_widgets))
    layout.addWidget(reset_button, row, 0)

    # 添加按钮
    button_box = QDialogButtonBox(
        QDialogButtonBox.StandardButton.Save |
        QDialogButtonBox.StandardButton.Cancel
    )
    save_button = button_box.button(QDialogButtonBox.StandardButton.Save)
    if save_button:
        save_button.setStyleSheet(
            f"background-color: {THEMES[theme]['button_color']}; color: white;")
    layout.addWidget(button_box, row, 1)

    # 连接信号
    button_box.accepted.connect(dialog.accept)
    button_box.rejected.connect(dialog.reject)

    # 显示对话框
    if dialog.exec() == QDialog.DialogCode.Accepted:
        # 更新快捷键配置
        for action, edit in input_widgets.items():
            new_shortcut = edit.text().strip()
            if new_shortcut:
                shortcuts_to_update[action] = new_shortcut
            else:
                # 如果输入为空，使用默认快捷键
                shortcuts_to_update[action] = DEFAULT_SHORTCUTS[action]

        # 保存配置
        save_shortcuts(shortcuts_to_update)
        return shortcuts_to_update

    return current_shortcuts

def _reset_shortcuts(input_widgets: dict[str, QLineEdit]) -> None:
    """
    恢复默认快捷键
    :param input_widgets: 输入框字典
    """
    for action, edit in input_widgets.items():
        edit.setText(DEFAULT_SHORTCUTS[action])

def format_message_history(messages: list[dict]) -> list[dict]:
    """
    格式化消息历史，限制消息数量
    :param messages: 原始消息历史
    :return: list[dict] 格式化后的消息历史
    """
    # 保留系统消息和最近的MAX_MESSAGE_HISTORY条消息
    if len(messages) <= MAX_MESSAGE_HISTORY + 1:  # +1 是因为要保留系统消息
        return messages

    # 只保留系统消息和最近的MAX_MESSAGE_HISTORY条消息
    return [messages[0]] + messages[-(MAX_MESSAGE_HISTORY):]

# API调用线程类
class ApiCallThread(QThread):
    """
    API调用线程类
    """
    finished = pyqtSignal(str)  # 发送AI回复内容
    error = pyqtSignal(str)  # 发送错误信息

    def __init__(self, client: OpenAI, model: str, messages: list[ChatCompletionMessageParam]):
        super().__init__()
        self.client = client
        self.model = model
        self.messages = messages
        self.stop_event = threading.Event()

    def run(self):
        """
        线程运行函数
        """
        try:
            response = self._call_api()
            self.finished.emit(response)
        except (ConnectionError, TimeoutError, ValueError) as e:
            self.error.emit(str(e))

    def stop(self):
        """
        停止API调用
        """
        self.stop_event.set()

    def _should_retry(self, attempt: int, error_type: str) -> bool:
        """
        判断是否应该重试API调用
        :param attempt: 当前尝试次数
        :param error_type: 错误类型
        :return: 是否应该重试
        """
        if attempt >= RETRY_ATTEMPTS - 1:
            return False

        wait_time = RETRY_DELAY * (2 ** attempt)

        if error_type == "rate_limit":
            logger.warning("API速率限制，%s秒后重试...", wait_time)
        else:
            logger.info("%s秒后重试...", wait_time)

        return self._wait_with_stop_event(wait_time)

    def _call_api(self) -> str:
        """
        调用OpenAI API获取回复
        """
        for attempt in range(RETRY_ATTEMPTS):
            if self.stop_event.is_set():
                logger.info("API调用已被取消")
                return "API调用已被取消"

            try:
                # 将messages转换为ChatCompletionMessageParam类型
                messages_param = self.messages
                response = self.client.chat.completions.create(
                    model=self.model,
                    messages=messages_param,
                    stream=False,
                    temperature=0.7,
                    max_tokens=2000,
                    timeout=API_TIMEOUT
                )
                return response.choices[0].message.content
            except AuthenticationError:
                logger.error("API认证失败，请检查API密钥")
                return "API认证失败，请检查API密钥是否正确"
            except RateLimitError:
                if self._should_retry(attempt, "rate_limit"):
                    continue
                logger.error("API速率限制，已达到最大重试次数")
                return "API速率限制，已达到最大重试次数"
            except Timeout:
                logger.error("API调用超时（%s秒）", API_TIMEOUT)
                if self._should_retry(attempt, "timeout"):
                    continue
                return f"API调用超时，已达到最大重试次数（{API_TIMEOUT}秒/次）"
            except OpenAIError as e:
                logger.error("API调用出错: %s", e)
                if self._should_retry(attempt, "openai_error"):
                    continue
                logger.error("API调用失败，已达到最大重试次数")
                return f"API调用失败，已达到最大重试次数\n错误信息: {e}"
            except (ConnectionError, TimeoutError, ValueError, RuntimeError) as e:
                logger.error("发生未知错误: %s", e)
                return f"发生未知错误: {e}"

    def _wait_with_stop_event(self, wait_time: float) -> bool:
        """
        等待指定时间，同时检查stop_event
        :param wait_time: 等待时间（秒）
        :return: True表示正常等待完成，False表示被stop_event中断
        """
        # 使用Event.wait()进行非阻塞等待，这样可以减少CPU使用率
        return not self.stop_event.wait(wait_time)

# 聊天窗口类
class AIChatGUI(QMainWindow):
    """
    AI聊天程序GUI类（PyQt6版本）
    """
    def __init__(self, client: OpenAI, model: str, system_prompt: str, executor: ThreadPoolExecutor,
                 *, launcher_interface: Optional[LauncherInterfaceProtocol] = None):
        """
        初始化GUI
        :param client: OpenAI客户端
        :param model: 模型名称
        :param system_prompt: 系统提示词
        :param executor: 线程池
        :param launcher_interface: 启动器接口
        """
        super().__init__()

        self.client = client
        self.model = model
        self.system_prompt = system_prompt
        self.executor = executor
        self.launcher_interface = launcher_interface

        # 保存API配置，用于后续保存配置文件
        self.api_key = client.api_key
        self.base_url = str(client.base_url)

        # 消息历史
        self.messages = [{"role": "system", "content": system_prompt}]

        # 线程安全锁
        self.lock = QMutex()

        # 防抖机制相关属性
        self.save_timer = QTimer(self)
        self.save_timer.setSingleShot(True)
        self.save_timer.timeout.connect(self._save_chat_history_async)

        # 状态管理字典
        self.state = {
            'is_processing': False,
            'current_api_thread': None,
            'chat_history_cache': None,
            'current_conversation_id': "default"
        }

        # 配置管理字典
        self.config = {
            'current_theme': "默认",
            'theme_config': THEMES["默认"],
            'save_debounce_delay': 2000  # 防抖延迟时间（毫秒）
        }

        # 对话管理
        self.conversations: Dict[str, list[ChatCompletionMessageParam]] = {}  # 存储所有对话
        self.conversation_titles: Dict[str, str] = {}  # 存储对话标题

        # 定时发送管理
        self.scheduled_messages: Dict[str, Dict[str, Any]] = {}  # 存储所有定时消息
        self.scheduled_timers: Dict[str, QTimer] = {}  # 存储定时发送的QTimer实例

        # 初始化UI组件字典，减少实例属性数量
        self.ui_components = {
            'conversation_frame': None,
            'conversation_label': None,
            'new_conversation_button': None,
            'conversation_list': None,
            'chat_frame': None,
            'chat_label': None,
            'chat_history': None,
            'input_frame': None,
            'input_entry': None,
            'cancel_button': None,
            'send_button': None
        }

        # 初始化GUI
        self.init_ui()

        # 初始化对话
        self._init_conversations()

        # 先显示欢迎消息，然后再异步加载聊天记录
        self._update_chat_history_display()

        # 异步加载聊天记录
        self._load_chat_history_async()

    def init_ui(self) -> None:
        """
        初始化用户界面
        """
        # 设置窗口标题和大小
        self.setWindowTitle(f"AI对话聊天程序 V{APP_VERSION}")
        self.setGeometry(100, 100, 1000, 600)  # 增加窗口宽度以容纳对话列表

        # 设置全局字体
        font = QFont("微软雅黑", 10)
        QApplication.setFont(font)

        # 创建中心部件
        central_widget = QWidget()
        self.setCentralWidget(central_widget)

        # 创建主布局（水平布局）
        main_layout = QHBoxLayout(central_widget)

        # 创建菜单
        self.create_menu()

        # 对话列表区域
        self.create_conversation_list()
        main_layout.addWidget(
            self.ui_components['conversation_frame'],
            0,
            Qt.AlignmentFlag.AlignTop
        )

        # 右侧布局（聊天和输入区域）
        right_layout = QVBoxLayout()

        # 聊天记录区域
        self.create_chat_history()
        right_layout.addWidget(self.ui_components['chat_frame'], 1)

        # 输入区域
        self.create_input_area()
        right_layout.addWidget(self.ui_components['input_frame'])

        # 将右侧布局添加到主布局
        main_layout.addLayout(right_layout, 1)

        # 应用主题
        self.apply_theme()

        # 设置快捷键
        self.set_shortcuts()

    def create_menu(self) -> None:
        """
        创建菜单
        """
        # 创建菜单栏
        menubar = self.menuBar()
        if not menubar:
            return

        # 文件菜单
        file_menu = menubar.addMenu("文件")
        if file_menu:
            reconfigure_action = QAction("重新配置API", self)
            reconfigure_action.triggered.connect(self.reconfigure_api)
            file_menu.addAction(reconfigure_action)

            change_model_action = QAction("修改模型", self)
            change_model_action.triggered.connect(self.change_model)
            file_menu.addAction(change_model_action)

            # 添加自定义系统提示词菜单项
            custom_prompt_action = QAction("自定义系统提示词", self)
            custom_prompt_action.triggered.connect(self.customize_system_prompt)
            file_menu.addAction(custom_prompt_action)

            import_action = QAction("导入聊天记录", self)
            import_action.triggered.connect(self.import_chat_history)
            file_menu.addAction(import_action)

            export_action = QAction("导出聊天记录", self)
            export_action.triggered.connect(self.export_chat_history)
            file_menu.addAction(export_action)

            clear_action = QAction("清空聊天记录", self)
            clear_action.triggered.connect(self.clear_chat_history)
            file_menu.addAction(clear_action)

            file_menu.addSeparator()

            exit_action = QAction("退出", self)
            exit_action.triggered.connect(self.on_close)
            file_menu.addAction(exit_action)

        # 搜索菜单
        search_menu = menubar.addMenu("搜索")
        if search_menu:
            search_action = QAction("搜索消息", self)
            search_action.triggered.connect(self.search_messages)
            search_menu.addAction(search_action)

        # 定时发送菜单
        schedule_menu = menubar.addMenu("定时发送")
        if schedule_menu:
            add_schedule_action = QAction("添加定时消息", self)
            add_schedule_action.triggered.connect(self.show_scheduled_message_dialog)
            schedule_menu.addAction(add_schedule_action)

            manage_schedule_action = QAction("管理定时消息", self)
            manage_schedule_action.triggered.connect(self.manage_scheduled_messages)
            schedule_menu.addAction(manage_schedule_action)

        # 主题菜单
        theme_menu = menubar.addMenu("主题")
        if theme_menu:
            for theme_name in THEMES:
                theme_action = QAction(theme_name, self)
                theme_action.setCheckable(True)
                if theme_name == self.config['current_theme']:
                    theme_action.setChecked(True)
                theme_action.triggered.connect(lambda checked, t=theme_name: self.change_theme(t))
                theme_menu.addAction(theme_action)

        # 帮助菜单
        help_menu = menubar.addMenu("帮助")
        if help_menu:
            about_action = QAction("关于", self)
            about_action.triggered.connect(self.show_about)
            help_menu.addAction(about_action)

    def create_chat_history(self) -> None:
        """
        创建聊天记录区域
        """
        self.ui_components['chat_frame'] = QWidget()
        chat_layout = QVBoxLayout(self.ui_components['chat_frame'])

        # 聊天记录标题
        self.ui_components['chat_label'] = QLabel("聊天记录")
        self.ui_components['chat_label'].setStyleSheet(
            f"font-size: 14px; font-weight: bold; margin-bottom: 5px; "
            f"color: {self.config['theme_config']['foreground']};")
        chat_layout.addWidget(self.ui_components['chat_label'])

        # 聊天记录文本框
        self.ui_components['chat_history'] = QTextEdit()
        self.ui_components['chat_history'].setReadOnly(True)
        self.ui_components['chat_history'].setLineWrapMode(
            QTextEdit.LineWrapMode.WidgetWidth
        )
        self.ui_components['chat_history'].setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOn
        )

        # 添加右键菜单支持
        self.ui_components['chat_history'].setContextMenuPolicy(
            Qt.ContextMenuPolicy.CustomContextMenu
        )
        self.ui_components['chat_history'].customContextMenuRequested.connect(
            self._show_message_menu
        )

        chat_layout.addWidget(self.ui_components['chat_history'], 1)

    def create_conversation_list(self) -> None:
        """
        创建对话列表区域
        """
        self.ui_components['conversation_frame'] = QWidget()
        conversation_layout = QVBoxLayout(self.ui_components['conversation_frame'])
        conversation_layout.setContentsMargins(5, 5, 5, 5)
        conversation_layout.setSpacing(5)
        self.ui_components['conversation_frame'].setMaximumWidth(200)

        # 对话列表标题
        self.ui_components['conversation_label'] = QLabel("对话列表")
        self.ui_components['conversation_label'].setStyleSheet(
            f"font-size: 12px; font-weight: bold; margin-bottom: 5px; "
            f"color: {self.config['theme_config']['foreground']};")
        conversation_layout.addWidget(self.ui_components['conversation_label'])

        # 新建对话按钮
        self.ui_components['new_conversation_button'] = QPushButton("新建对话")
        self.ui_components['new_conversation_button'].setStyleSheet(
            f"background-color: {self.config['theme_config']['button_color']}; color: white;")
        self.ui_components['new_conversation_button'].clicked.connect(self.new_conversation)
        conversation_layout.addWidget(self.ui_components['new_conversation_button'])

        # 对话列表
        self.ui_components['conversation_list'] = QListWidget()
        self.ui_components['conversation_list'].setSelectionMode(
            QListWidget.SelectionMode.SingleSelection
        )
        self.ui_components['conversation_list'].currentRowChanged.connect(
            self.switch_conversation
        )

        # 添加右键菜单
        self.ui_components['conversation_list'].setContextMenuPolicy(
            Qt.ContextMenuPolicy.CustomContextMenu
        )
        self.ui_components['conversation_list'].customContextMenuRequested.connect(
            self._show_conversation_menu
        )

        conversation_layout.addWidget(self.ui_components['conversation_list'], 1)

        # 更新对话列表显示
        self.update_conversation_list()

    def _show_conversation_menu(self, position) -> None:
        """
        显示对话列表的右键菜单
        :param position: 菜单显示位置
        """


        item = self.ui_components['conversation_list'].itemAt(position)
        if not item:
            return

        menu = QMenu()

        # 重命名对话菜单项
        rename_action = menu.addAction("重命名对话")
        rename_action.triggered.connect(lambda: self.rename_conversation(item))

        # 删除对话菜单项
        delete_action = menu.addAction("删除对话")
        delete_action.triggered.connect(lambda: self.delete_conversation(item))

        # 显示菜单
        menu.exec(self.ui_components['conversation_list'].viewport().mapToGlobal(position))

    def _show_message_menu(self, position) -> None:
        """
        显示消息的右键菜单
        :param position: 菜单显示位置
        """


        # 获取选中的文本
        selected_text = self.ui_components['chat_history'].textCursor().selectedText()

        menu = QMenu()

        # 复制菜单项
        copy_action = menu.addAction("复制")
        copy_action.setEnabled(not selected_text.strip() == "")  # 只有选中了文本才启用
        copy_action.triggered.connect(self._copy_selected_text)

        # 全选菜单项
        select_all_action = menu.addAction("全选")
        select_all_action.triggered.connect(self.ui_components['chat_history'].selectAll)

        # 显示菜单
        menu.exec(self.ui_components['chat_history'].viewport().mapToGlobal(position))

    def _copy_selected_text(self) -> None:
        """
        复制选中的文本到剪贴板
        """


        selected_text = self.ui_components['chat_history'].textCursor().selectedText()
        if selected_text.strip():
            clipboard = QApplication.clipboard()
            clipboard.setText(selected_text)
            logger.info("已复制选中的文本到剪贴板")

    def update_conversation_list(self) -> None:
        """
        更新对话列表显示
        """
        self.ui_components['conversation_list'].clear()

        for conv_id, title in self.conversation_titles.items():
            item = QListWidgetItem(title)
            item.setData(Qt.ItemDataRole.UserRole, conv_id)
            self.ui_components['conversation_list'].addItem(item)

            # 选中当前对话
            if conv_id == self.state['current_conversation_id']:
                self.ui_components['conversation_list'].setCurrentItem(item)

    def new_conversation(self) -> None:
        """
        创建新对话
        """
        # 生成新对话ID
        new_conv_id = str(uuid.uuid4())

        # 创建新对话
        self.conversations[new_conv_id] = [{"role": "system", "content": self.system_prompt}]

        # 生成对话标题
        title_index = len(self.conversations)
        self.conversation_titles[new_conv_id] = f"新对话 {title_index}"

        # 切换到新对话
        self.switch_to_conversation(new_conv_id)

    def rename_conversation(self, item: QListWidgetItem) -> None:
        """
        重命名对话
        :param item: 对话列表项
        """
        # 获取对话ID
        conv_id = item.data(Qt.ItemDataRole.UserRole)
        if not conv_id:
            return

        # 获取当前对话标题
        current_title = self.conversation_titles.get(conv_id, f"新对话 {len(self.conversations)}")

        # 弹出输入对话框
        new_title, ok = QInputDialog.getText(self, "重命名对话", "请输入新的对话标题:", text=current_title)

        if ok and new_title.strip():
            # 更新对话标题
            self.lock.lock()
            try:
                self.conversation_titles[conv_id] = new_title.strip()
            finally:
                self.lock.unlock()

            # 更新对话列表显示
            self.update_conversation_list()

            # 异步保存更新后的对话数据
            self._schedule_save_chat_history()

            logger.info("对话已重命名为: %s", new_title.strip())

    def switch_to_conversation(self, conv_id: str) -> None:
        """
        切换到指定对话
        :param conv_id: 对话ID
        """
        if conv_id == self.state['current_conversation_id']:
            return

        # 保存当前对话
        self._save_chat_history()

        # 切换对话
        self.state['current_conversation_id'] = conv_id

        # 设置当前对话的消息
        if conv_id in self.conversations:
            self.messages = self.conversations[conv_id].copy()

        # 更新对话列表和聊天记录显示
        self.update_conversation_list()
        self._update_chat_history_display()

    def switch_conversation(self, row: int) -> None:
        """
        根据行号切换对话
        :param row: 行号
        """
        if row < 0 or row >= self.ui_components['conversation_list'].count():
            return

        item = self.ui_components['conversation_list'].item(row)
        conv_id = item.data(Qt.ItemDataRole.UserRole)
        self.switch_to_conversation(conv_id)

    def delete_conversation(self, item: QListWidgetItem) -> None:
        """
        删除对话
        :param item: 对话列表项
        """
        # 获取对话ID
        conv_id = item.data(Qt.ItemDataRole.UserRole)
        if not conv_id:
            return

        # 如果只有一个对话，不允许删除
        if len(self.conversations) <= 1:
            QMessageBox.warning(self, "警告", "不能删除最后一个对话")
            return

        # 弹出确认对话框
        reply = QMessageBox.question(self, "确认删除", "确定要删除这个对话吗？删除后无法恢复。",
                                   QMessageBox.StandardButton.Yes |
                                   QMessageBox.StandardButton.No,
                                   QMessageBox.StandardButton.No)

        if reply == QMessageBox.StandardButton.Yes:
            # 如果删除的是当前对话，需要切换到其他对话
            if conv_id == self.state['current_conversation_id']:
                # 找到第一个不是当前对话的ID
                new_conv_id = next(
                    (cid for cid in self.conversations.keys() if cid != conv_id),
                    "default"
                )

                # 保存当前对话
                self._save_chat_history()

                # 切换到新对话
                self.state['current_conversation_id'] = new_conv_id
                if new_conv_id in self.conversations:
                    self.messages = self.conversations[new_conv_id].copy()

            # 删除对话
            self.lock.lock()
            try:
                if conv_id in self.conversations:
                    del self.conversations[conv_id]
                if conv_id in self.conversation_titles:
                    del self.conversation_titles[conv_id]
            finally:
                self.lock.unlock()

            # 更新对话列表和聊天记录
            self.update_conversation_list()
            if conv_id == self.state['current_conversation_id']:
                self._update_chat_history_display()

            # 异步保存更新后的对话数据
            self._schedule_save_chat_history()

            logger.info("对话已删除")

    def create_input_area(self) -> None:
        """
        创建输入区域
        """
        self.ui_components['input_frame'] = QWidget()
        input_layout = QHBoxLayout(self.ui_components['input_frame'])

        # 输入框
        self.ui_components['input_entry'] = QLineEdit()
        self.ui_components['input_entry'].returnPressed.connect(self.send_message)
        input_layout.addWidget(self.ui_components['input_entry'], 1)

        # 取消按钮
        self.ui_components['cancel_button'] = QPushButton("取消")
        self.ui_components['cancel_button'].setEnabled(False)
        self.ui_components['cancel_button'].clicked.connect(self.cancel_api_call)
        input_layout.addWidget(self.ui_components['cancel_button'])

        # 发送按钮
        self.ui_components['send_button'] = QPushButton("发送")
        self.ui_components['send_button'].clicked.connect(self.send_message)
        input_layout.addWidget(self.ui_components['send_button'])

    def apply_theme(self) -> None:
        """
        应用主题
        """
        theme_config = self.config['theme_config']

        # 设置主窗口主题
        palette = self.palette()
        palette.setColor(QPalette.ColorRole.Window, QColor(theme_config["background"]))
        palette.setColor(QPalette.ColorRole.WindowText, QColor(theme_config["foreground"]))
        self.setPalette(palette)

        # 设置聊天记录区域主题
        self.ui_components['chat_history'].setStyleSheet(
            f"background-color: {theme_config['chat_background']}; "
            f"color: {theme_config['foreground']};"
        )

        # 设置输入框主题
        self.ui_components['input_entry'].setStyleSheet(
            "background-color: white; "
            "color: black;"
        )

        # 设置按钮主题
        button_style = f"background-color: {theme_config['button_color']}; color: white;"
        self.ui_components['send_button'].setStyleSheet(button_style)
        self.ui_components['cancel_button'].setStyleSheet(button_style)

        # 更新标签颜色
        self.ui_components['chat_label'].setStyleSheet(
            f"font-size: 14px; font-weight: bold; margin-bottom: 5px; "
            f"color: {theme_config['foreground']};")

        logger.info("主题已应用: %s", self.config['current_theme'])

    def set_shortcuts(self) -> None:
        """
        设置快捷键
        """
        # 加载快捷键配置
        shortcuts = load_shortcuts()

        # 发送消息快捷键
        send_shortcut = QShortcut(QKeySequence(shortcuts["发送消息"]), self)
        send_shortcut.activated.connect(self.send_message)

        # 取消API调用快捷键
        cancel_shortcut = QShortcut(QKeySequence(shortcuts["取消API调用"]), self)
        cancel_shortcut.activated.connect(self.cancel_api_call)

        # 搜索消息快捷键
        search_shortcut = QShortcut(QKeySequence(shortcuts["搜索消息"]), self)
        search_shortcut.activated.connect(self.search_messages)

        # 导出聊天记录快捷键
        export_shortcut = QShortcut(QKeySequence(shortcuts["导出聊天记录"]), self)
        export_shortcut.activated.connect(self.export_chat_history)

        # 重新配置API快捷键
        config_shortcut = QShortcut(QKeySequence(shortcuts["重新配置API"]), self)
        config_shortcut.activated.connect(self.reconfigure_api)

        # 修改模型快捷键
        model_shortcut = QShortcut(QKeySequence(shortcuts["修改模型"]), self)
        model_shortcut.activated.connect(self.change_model)

    def _init_conversations(self) -> None:
        """
        初始化对话系统
        """
        # 创建默认对话
        if self.state['current_conversation_id'] not in self.conversations:
            self.conversations[self.state['current_conversation_id']] = [
                {"role": "system", "content": self.system_prompt}
            ]
            self.conversation_titles[self.state['current_conversation_id']] = "新对话 1"

    def print_welcome_message(self) -> None:
        """
        打印欢迎信息
        """
        welcome_msg = f"欢迎使用AI对话聊天程序 V{APP_VERSION}！\n"
        welcome_msg += f"当前使用模型: {self.model}\n"
        welcome_msg += "输入您的问题并按Enter发送，或点击发送按钮。\n"
        welcome_msg += "您可以通过文件菜单重新配置API、修改模型、清空聊天记录或导出聊天记录。\n"
        welcome_msg += "关于本程序的更多信息，请加入官方QQ交流群：1005431425。\n"
        welcome_msg += "如果没有API接口，可从啸AI公益服务站获取API接口：" \
                     "注册地址：https://skydogai.toccw.me/register?aff=KECh\n"
        welcome_msg += "初始注册送 1000w Token，每日签到可获得 10w - 12w token 不等的额度，" \
                     "通过本链接注册可再获得 500w token！\n"
        self.print_message(welcome_msg, self.config['theme_config']["user_bubble"])

    def print_message(self, message: str, bg_color: Optional[str] = None) -> None:
        """
        打印消息到聊天记录区域（支持Markdown渲染）
        :param message: 消息内容
        :param bg_color: 背景颜色，可选
        """
        self.ui_components['chat_history'].moveCursor(QTextCursor.MoveOperation.End)

        # 获取主题的前景色
        foreground_color = self.config['theme_config']['foreground']

        # 将Markdown转换为HTML
        html_content = markdown.markdown(message)

        # 创建基础样式
        base_style = (
            f'color: {foreground_color}; '
            f'font-family: 微软雅黑, Arial, sans-serif; '
            f'font-size: 14px; '
            f'line-height: 1.5; '
        )

        # 获取主题的背景色和前景色
        theme_background = self.config['theme_config']['background']
        theme_foreground = self.config['theme_config']['foreground']

        # 计算合适的背景色和边框色（根据当前主题明暗自动调整）
        is_dark_theme = QColor(theme_background).lightness() < 128
        if is_dark_theme:
            # 深色主题下使用较亮的背景和边框
            code_bg_color = "rgba(255, 255, 255, 0.1)"
            pre_bg_color = "rgba(255, 255, 255, 0.1)"
            table_border_color = "rgba(255, 255, 255, 0.2)"
            table_header_bg = "rgba(255, 255, 255, 0.08)"
            link_color = "#4DA8DA"
        else:
            # 浅色主题下使用较暗的背景和边框
            code_bg_color = "rgba(0, 0, 0, 0.1)"
            pre_bg_color = "rgba(0, 0, 0, 0.1)"
            table_border_color = "rgba(0, 0, 0, 0.2)"
            table_header_bg = "rgba(0, 0, 0, 0.05)"
            link_color = "#3498DB"

        # 针对不同元素的样式
        enhanced_style = (
            f'<style> '
            f'  p {{ margin: 0 0 8px 0; }} '
            f'  ul, ol {{ margin: 8px 0; padding-left: 20px; }} '
            f'  li {{ margin: 4px 0; }} '
            f'  a {{ color: {link_color}; text-decoration: none; }} '
            f'  a:hover {{ text-decoration: underline; }} '
            f'  code {{ background-color: {code_bg_color}; padding: 2px 4px; border-radius: 4px; '\
            f'font-family: Consolas, monospace; }} '
            f'  pre {{ background-color: {pre_bg_color}; padding: 10px; border-radius: 4px; '\
            f'overflow-x: auto; }} '
            f'  blockquote {{ border-left: 3px solid {theme_foreground}; padding-left: 10px; '\
            f'margin: 8px 0; opacity: 0.8; }} '
            f'  strong {{ font-weight: bold; }} '
            f'  em {{ font-style: italic; }} '
            f'  h1, h2, h3, h4, h5, h6 {{ margin: 12px 0 8px 0; font-weight: bold; }} '
            f'  h1 {{ font-size: 24px; }} '
            f'  h2 {{ font-size: 20px; }} '
            f'  h3 {{ font-size: 18px; }} '
            f'  table {{ border-collapse: collapse; margin: 12px 0; }} '
            f'  th, td {{ border: 1px solid {table_border_color}; padding: 6px 10px; }} '
            f'  th {{ background-color: {table_header_bg}; font-weight: bold; }} '
            f'</style>'
        )

        # 如果有背景颜色，需要在HTML中添加样式
        if bg_color:
            # 创建带背景色的HTML内容
            formatted_html = (
                f'{enhanced_style}<div style="{base_style}background-color: {bg_color}; '\
                f'padding: 8px; border-radius: 8px; margin-bottom: 8px; '\
                f'display: inline-block;">{html_content}</div>'
            )
        else:
            formatted_html = f'{enhanced_style}<div style="{base_style}">{html_content}</div>'

        # 插入HTML内容
        cursor = self.ui_components['chat_history'].textCursor()
        cursor.insertHtml(formatted_html + '<br>')

        # 滚动到底部
        self.ui_components['chat_history'].moveCursor(QTextCursor.MoveOperation.End)

    def send_message(self, message: Optional[str] = None) -> None:
        """
        发送消息

        Args:
            message: 可选的消息内容，如果不提供则从输入框获取
        """
        if self.state['is_processing']:
            return

        # 获取消息内容
        if message is not None:
            user_input = message.strip()
        else:
            user_input = self.ui_components['input_entry'].text().strip()
            if not user_input:
                return
            # 清空输入框
            self.ui_components['input_entry'].clear()

        # 显示用户消息
        user_msg = f"用户: {user_input}\n"
        self.print_message(user_msg, self.config['theme_config']["user_bubble"])

        # 更新消息历史
        self.messages.append({"role": "user", "content": user_input, "timestamp": time.time()})
        self.messages = format_message_history(self.messages)

        # 异步保存聊天记录
        self._schedule_save_chat_history()

        # 显示"正在思考"消息
        self.print_message("AI: 正在思考...\n", self.config['theme_config']["ai_bubble"])

        # 禁用输入和发送按钮，启用取消按钮
        self.ui_components['input_entry'].setEnabled(False)
        self.ui_components['send_button'].setEnabled(False)
        self.ui_components['cancel_button'].setEnabled(True)

        # 向启动器发送状态更新
        if self.launcher_interface:
            self.launcher_interface.send_command("status_update", key="is_processing", value=True)

        # 设置处理状态
        self.state['is_processing'] = True

        # 创建消息副本
        messages_copy = [msg.copy() for msg in self.messages]

        # 创建API调用线程
        self.state['current_api_thread'] = ApiCallThread(self.client, self.model, messages_copy)
        self.state['current_api_thread'].finished.connect(self._on_api_call_finished)
        self.state['current_api_thread'].error.connect(self._on_api_call_error)
        self.state['current_api_thread'].start()

    def cancel_api_call(self) -> None:
        """
        取消API调用
        """
        if (self.state['current_api_thread'] and
            self.state['current_api_thread'].isRunning()):
            self.state['current_api_thread'].stop()
            self.state['current_api_thread'].wait()

            logger.info("已请求取消API调用")
            self.print_message("AI: API调用已取消\n", self.config['theme_config']["ai_bubble"])

            # 恢复界面状态
            self._restore_ui_state()

            # 向启动器发送状态更新
            if self.launcher_interface:
                self.launcher_interface.send_command(
                    "status_update", key="is_processing", value=False
                )

    def _on_api_call_finished(self, ai_response: str) -> None:
        """
        API调用完成处理
        """
        try:
            # 获取当前聊天记录内容
            current_content = self.ui_components['chat_history'].toPlainText()

            # 移除"正在思考"消息
            thinking_index = current_content.rfind("AI: 正在思考...\n")
            if thinking_index != -1:
                # 在QTextEdit中移除"正在思考"消息
                cursor = self.ui_components['chat_history'].textCursor()
                cursor.movePosition(QTextCursor.MoveOperation.End)
                cursor.setPosition(thinking_index)
                cursor.movePosition(
                            QTextCursor.MoveOperation.EndOfLine,
                            QTextCursor.MoveMode.KeepAnchor
                        )
                cursor.removeSelectedText()

            if ai_response and "API调用已被取消" not in ai_response:
                # 检查是否为错误消息
                if any(error in ai_response for error in ["认证失败", "速率限制", "超时", "错误"]):
                    # 显示错误消息
                    error_msg = f"AI: 抱歉，{ai_response}\n"
                    self.print_message(error_msg, self.config['theme_config']["ai_bubble"])
                else:
                    # 显示AI回复
                    ai_msg = f"AI: {ai_response}\n"
                    self.print_message(ai_msg, self.config['theme_config']["ai_bubble"])

                    # 更新消息历史
                    self.messages.append({
                        "role": "assistant",
                        "content": ai_response,
                        "timestamp": time.time()
                    })
                    self.messages = format_message_history(self.messages)

                    # 异步保存聊天记录
                    self._schedule_save_chat_history()
        finally:
            # 恢复界面状态
            self._restore_ui_state()

            # 向启动器发送状态更新
            if self.launcher_interface:
                self.launcher_interface.send_command(
                            "status_update", key="is_processing", value=False
                        )

    def _on_api_call_error(self, error_msg: str) -> None:
        """
        API调用错误处理
        """
        logger.error("API调用出错: %s", error_msg)

        # 移除"正在思考"消息
        current_content = self.ui_components['chat_history'].toPlainText()
        thinking_index = current_content.rfind("AI: 正在思考...\n")
        if thinking_index != -1:
            cursor = self.ui_components['chat_history'].textCursor()
            cursor.movePosition(QTextCursor.MoveOperation.End)
            cursor.setPosition(thinking_index)
            cursor.movePosition(
                            QTextCursor.MoveOperation.EndOfLine,
                            QTextCursor.MoveMode.KeepAnchor
                        )
            cursor.removeSelectedText()

        # 显示错误消息
        error_msg = f"AI: API调用出错: {error_msg}\n"
        self.print_message(error_msg, self.config['theme_config']["ai_bubble"])

        # 恢复界面状态
        self._restore_ui_state()

        # 向启动器发送状态更新
        if self.launcher_interface:
            self.launcher_interface.send_command("status_update", key="is_processing", value=False)

    def _restore_ui_state(self) -> None:
        """
        恢复界面状态
        """
        # 恢复输入和发送按钮状态
        self.ui_components['input_entry'].setEnabled(True)
        self.ui_components['send_button'].setEnabled(True)
        self.ui_components['cancel_button'].setEnabled(False)

        # 重置处理状态
        self.state['is_processing'] = False

        # 聚焦输入框
        self.ui_components['input_entry'].setFocus()

        # 清空当前线程
        self.state['current_api_thread'] = None

    def _schedule_save_chat_history(self) -> None:
        """
        调度保存聊天记录（防抖）
        """
        self.save_timer.start(self.config['save_debounce_delay'])

    def _save_chat_history_async(self) -> None:
        """
        异步保存聊天记录
        """
        self.executor.submit(self._save_chat_history)

    def _save_chat_history(self) -> None:
        """
        保存聊天记录到文件（支持多对话）
        """
        try:
            self.lock.lock()
            try:
                # 更新当前对话的消息
                self.conversations[self.state['current_conversation_id']] = self.messages.copy()

                # 准备保存的数据结构
                data_to_save = {
                    "conversations": self.conversations,
                    "conversation_titles": self.conversation_titles,
                    "current_conversation_id": self.state['current_conversation_id']
                }
            finally:
                self.lock.unlock()

            # 确保目录存在
            CHAT_HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)

            # 保存到文件
            with open(CHAT_HISTORY_FILE, "w", encoding="utf-8") as f:
                json.dump(data_to_save, f, ensure_ascii=False, indent=2)

            logger.info("所有对话记录已保存，共%d个对话", len(self.conversations))
        except (PermissionError, OSError, json.JSONDecodeError) as e:
            logger.error("保存聊天记录失败: %s", e)

    def _load_chat_history_async(self) -> None:
        """
        异步加载聊天记录
        """
        self.executor.submit(self._load_chat_history)

    def _load_chat_history(self) -> None:
        """
        加载聊天记录从文件（支持多对话）
        """
        try:
            if CHAT_HISTORY_FILE.exists():
                with open(CHAT_HISTORY_FILE, "r", encoding="utf-8") as f:
                    saved_data = json.load(f)

                # 使用线程锁保护共享资源的修改
                self.lock.lock()
                try:
                    # 恢复对话数据
                    if "conversations" in saved_data:
                        self.conversations = saved_data["conversations"]

                    # 恢复对话标题
                    if "conversation_titles" in saved_data:
                        self.conversation_titles = saved_data["conversation_titles"]

                    # 恢复当前对话ID
                    if "current_conversation_id" in saved_data:
                        self.state['current_conversation_id'] = \
                        saved_data["current_conversation_id"]

                    # 设置当前对话的消息
                    if self.state['current_conversation_id'] in self.conversations:
                        self.messages = \
                            self.conversations[self.state['current_conversation_id']].copy()

                        # 检查完成后直接更新界面

                        # 更新对话列表
                        QTimer.singleShot(0, self.update_conversation_list)

                        # 更新聊天记录显示，不管有没有内容（_update_chat_history_display方法会处理）
                        QTimer.singleShot(0, self._update_chat_history_display)
                    else:
                        # 如果当前对话不存在，使用默认对话
                        self.messages = [{"role": "system", "content": self.system_prompt}]
                        self.conversations[self.state['current_conversation_id']] = \
                            self.messages.copy()

                        # 更新对话列表
                        QTimer.singleShot(0, self.update_conversation_list)

                        # 更新聊天记录显示（会显示欢迎消息，因为没有用户/助手消息）
                        QTimer.singleShot(0, self._update_chat_history_display)
                finally:
                    self.lock.unlock()

                logger.info("已加载所有对话记录，共%d个对话", len(self.conversations))
        except (FileNotFoundError, PermissionError, json.JSONDecodeError, OSError) as e:
            logger.error("加载聊天记录失败: %s", e)

            # 加载失败，只需要更新对话列表
            QTimer.singleShot(0, self.update_conversation_list)

    def _update_chat_history_display(
        self, chat_history: Optional[list[Dict[str, str]]] = None
    ) -> None:
        """
        更新聊天记录显示
        :param chat_history: 可选的聊天记录列表，如果为None则使用当前messages
        """
        # 清空当前聊天记录
        self.ui_components['chat_history'].clear()

        # 始终显示欢迎消息
        self.print_welcome_message()

        # 获取要显示的消息列表
        messages_to_display = chat_history if chat_history is not None else self.messages

        # 检查是否有用户或助手消息需要显示
        has_content = any(msg["role"] in ["user", "assistant"] for msg in messages_to_display)

        # 如果有实际内容，显示聊天记录
        if has_content:
            # 显示分隔线
            self.print_message("\n" + "="*50 + "\n", None)

            # 显示实际的聊天记录
            for msg in messages_to_display:
                if msg["role"] == "user":
                    self.print_message(
                        f"用户: {msg['content']}\n",
                        self.config['theme_config']["user_bubble"]
                    )
                elif msg["role"] == "assistant":
                    self.print_message(
                        f"AI: {msg['content']}\n",
                        self.config['theme_config']["ai_bubble"]
                    )

    def _clear_chat_history_file(self) -> None:
        """
        清空聊天记录文件（支持多对话）
        """
        try:
            # 清空内存中的对话数据
            self.lock.lock()
            try:
                self.conversations = {}
                self.state['current_conversation_id'] = "default"
                self.conversation_titles = {}
                self.messages = [{"role": "system", "content": self.system_prompt}]
                self.conversations[self.state['current_conversation_id']] = self.messages.copy()
                self.conversation_titles[self.state['current_conversation_id']] = "新对话 1"
            finally:
                self.lock.unlock()

            # 删除文件
            if CHAT_HISTORY_FILE.exists():
                CHAT_HISTORY_FILE.unlink()

            # 更新GUI
            self.update_conversation_list()
            self._update_chat_history_display()

            logger.info("所有聊天记录已清空")
        except (OSError, json.JSONDecodeError, PermissionError) as e:
            logger.error("清空聊天记录文件失败: %s", e)

    def clear_chat_history(self) -> None:
        """
        清空当前对话的聊天记录
        """
        if self.state['is_processing']:
            QMessageBox.information(self, "提示", "当前有消息正在处理中，请稍后再试")
            return

        # 清空当前对话的消息
        self.lock.lock()
        try:
            self.messages = [{"role": "system", "content": self.system_prompt}]
            self.conversations[self.state['current_conversation_id']] = self.messages.copy()
        finally:
            self.lock.unlock()

        # 更新GUI
        self._update_chat_history_display()

        # 异步保存更新后的对话数据
        self._schedule_save_chat_history()

        logger.info("当前对话的聊天记录已清空")

    def reconfigure_api(self) -> None:
        """
        重新配置API
        """
        if self.state['is_processing']:
            QMessageBox.information(self, "提示", "当前有消息正在处理中，请稍后再试")
            return

        new_api_key, new_base_url, new_http_proxy, new_https_proxy = \
            show_config_window(self, self.config['current_theme'])
        if new_api_key and new_base_url:
            try:
                # 创建代理配置
                proxy_config = {}
                if new_http_proxy:
                    proxy_config["http"] = new_http_proxy
                if new_https_proxy:
                    proxy_config["https"] = new_https_proxy

                # 初始化OpenAI客户端
                if proxy_config:
                    # 如果有代理配置，使用带代理的客户端
                    session = Session()
                    session.proxies = proxy_config
                    self.client = OpenAI(
                        api_key=new_api_key,
                        base_url=new_base_url,
                        http_client=session
                    )
                    logger.info("OpenAI客户端重新初始化成功（带代理配置）")
                else:
                    # 如果没有代理配置，使用默认客户端
                    self.client = OpenAI(api_key=new_api_key, base_url=new_base_url)
                    logger.info("OpenAI客户端重新初始化成功")

                QMessageBox.information(self, "信息", "API配置已更新，客户端已重新初始化")
            except (OpenAIError, AuthenticationError, RateLimitError) as e:
                logger.error("重新初始化OpenAI客户端失败: %s", e)
                QMessageBox.critical(self, "错误", f"重新初始化OpenAI客户端失败: {e}")

    def change_model(self):
        """
        切换模型
        """
        if self.state['is_processing']:
            QMessageBox.information(self, "提示", "当前有消息正在处理中，请稍后再试")
            return

        new_model = show_model_selection_window(self.model, self, self.config['current_theme'])
        if new_model != self.model:
            self.model = new_model
            logger.info("模型已更改为: %s", self.model)
            model_msg = f"\n已切换到模型: {self.model}\n"
            self.print_message(model_msg, self.config['theme_config']["user_bubble"])

            # 保存配置
            self.save_config()

    def save_config(self):
        """
        保存当前配置到文件
        """
        save_config(self.api_key, self.base_url, self.model, self.system_prompt)

    def change_theme(self, theme_name: str) -> None:
        """
        切换主题
        """
        if theme_name in THEMES:
            self.config['current_theme'] = theme_name
            self.config['theme_config'] = THEMES[self.config['current_theme']]

            # 更新界面主题
            self.apply_theme()

            logger.info("主题已切换为: %s", self.config['current_theme'])

    def _search_messages_generator(self, keyword: str):
        """搜索消息的生成器函数，减少主方法中的局部变量"""
        for conv_id, conv_messages in self.conversations.items():
            for msg in conv_messages:
                if (msg["role"] in ["user", "assistant"] and \
                        keyword.lower() in msg["content"].lower()):
                    yield (
                        conv_id,
                        self.conversation_titles.get(conv_id, f"对话 {conv_id[:8]}"),
                        msg
                    )

    def search_messages(self) -> None:
        """
        搜索消息
        """
        # 获取搜索关键词并验证
        keyword_input = QInputDialog.getText(self, "搜索消息", "请输入搜索关键词:")
        if not keyword_input[1] or not keyword_input[0]:
            return

        keyword = keyword_input[0]

        # 使用生成器函数获取搜索结果
        results = list(self._search_messages_generator(keyword))
        result_count = len(results)

        if result_count:
            # 创建窗口和布局
            search_window = QDialog(self)
            search_window.setWindowTitle(f"搜索结果 - '{keyword}'")
            search_window.setGeometry(400, 300, 700, 500)
            layout = QVBoxLayout(search_window)

            # 创建结果列表并填充
            result_list = QListWidget()
            for idx, (conv_id, conv_title, msg) in enumerate(results):
                # 格式化时间戳
                timestamp_str = ""
                if "timestamp" in msg:
                    try:
                        timestamp_str = time.strftime("%Y-%m-%d %H:%M:%S",
                                                  time.localtime(msg["timestamp"]))
                        timestamp_str = f" [{timestamp_str}]"
                    except (ValueError, OSError):
                        pass

                # 直接生成预览并添加列表项
                result_list.addItem(
                    f"[{conv_title}] [{msg['role'].capitalize()}]"
                    f"{timestamp_str} "
                    f"{msg['content'][:97]}..." if len(msg['content']) > 100 else msg['content']
                )
                result_list.item(idx).setData(Qt.ItemDataRole.UserRole, (conv_id, msg))

            layout.addWidget(result_list, 1)

            # 创建按钮布局和按钮 - 合并创建和信号连接
            btn_layout = QHBoxLayout()

            # 创建切换按钮
            switch_btn = QPushButton("切换到对话")
            btn_layout.addWidget(switch_btn)

            def handle_selection():
                item = result_list.currentItem()
                if item:
                    data = item.data(Qt.ItemDataRole.UserRole)
                    if data:
                        if data[0] != self.state['current_conversation_id']:
                            self.switch_to_conversation(data[0])
                        self._highlight_message_in_chat(data[1])

            switch_btn.clicked.connect(handle_selection)

            # 创建清除高亮按钮
            clear_highlight_btn = QPushButton("清除高亮")
            btn_layout.addWidget(clear_highlight_btn)
            clear_highlight_btn.clicked.connect(
                lambda: self.ui_components['chat_history'].setExtraSelections([])
            )

            # 创建关闭按钮
            close_btn = QPushButton("关闭")
            btn_layout.addWidget(close_btn)
            close_btn.clicked.connect(search_window.close)

            layout.addLayout(btn_layout)

            # 连接列表点击信号
            result_list.itemClicked.connect(handle_selection)

            search_window.exec()
            QMessageBox.information(self, "搜索完成", f"找到 {result_count} 条包含关键词 '{keyword}' 的消息")
        else:
            QMessageBox.information(self, "搜索完成", f"没有找到包含关键词 '{keyword}' 的消息")

    def _highlight_message_in_chat(self, message: Dict[str, str]) -> None:
        """
        在聊天记录中高亮显示指定消息
        """
        # 清除之前的高亮
        self.ui_components['chat_history'].setExtraSelections([])

        # 在聊天记录中查找消息
        document = self.ui_components['chat_history'].document()
        cursor = QTextCursor(document)

        # 构建要查找的文本（不包含换行符）
        content = message['content'].strip()
        if message["role"] == "user":
            search_text = f"用户: {content}"
        else:
            search_text = f"AI: {content}"

        # 查找文本（使用不区分大小写的查找）
        cursor.movePosition(QTextCursor.MoveOperation.Start)
        found = False

        # 获取文档内容作为普通文本进行查找
        plain_text = document.toPlainText()
        start_pos = 0

        while True:
            # 不区分大小写地查找
            position = plain_text.lower().find(search_text.lower(), start_pos)
            if position == -1:
                break

            # 创建光标并设置位置
            match_cursor = QTextCursor(document)
            match_cursor.setPosition(position)
            match_cursor.movePosition(
                QTextCursor.MoveOperation.Right,
                QTextCursor.MoveMode.KeepAnchor,
                len(search_text)
            )

            # 验证找到的内容是否与搜索文本完全匹配（考虑大小写）
            selected_text = match_cursor.selectedText()
            if selected_text.startswith(search_text[:5]):
                # 创建高亮选择
                selection = QTextEdit.ExtraSelection()
                selection.cursor = match_cursor
                selection.format.setBackground(QColor("yellow"))

                # 添加到高亮列表
                selections = self.ui_components['chat_history'].extraSelections()
                selections.append(selection)
                self.ui_components['chat_history'].setExtraSelections(selections)

                # 滚动到找到的位置
                self.ui_components['chat_history'].setTextCursor(match_cursor)

                found = True
                break  # 只高亮第一个匹配项

            # 继续查找下一个匹配
            start_pos = position + 1

        if not found:
            # 如果没有找到精确匹配，尝试查找部分内容
            partial_search = content[:100]  # 使用消息的前100个字符进行查找
            if message["role"] == "user":
                partial_search_text = f"用户: {partial_search}"
            else:
                partial_search_text = f"AI: {partial_search}"

            # 获取文档内容作为普通文本进行查找
            plain_text = document.toPlainText()
            # 不区分大小写地查找
            partial_position = plain_text.lower().find(partial_search_text.lower())
            if partial_position != -1:
                # 创建光标并设置位置
                partial_cursor = QTextCursor(document)
                partial_cursor.setPosition(partial_position)
                partial_cursor.movePosition(
                    QTextCursor.MoveOperation.Right,
                    QTextCursor.MoveMode.KeepAnchor,
                    len(partial_search_text)
                )

                # 创建高亮选择
                selection = QTextEdit.ExtraSelection()
                selection.cursor = partial_cursor
                selection.format.setBackground(QColor("yellow"))

                # 添加到高亮列表
                selections = self.ui_components['chat_history'].extraSelections()
                selections.append(selection)
                self.ui_components['chat_history'].setExtraSelections(selections)

                # 滚动到找到的位置
                self.ui_components['chat_history'].setTextCursor(partial_cursor)

    def show_scheduled_message_dialog(self) -> None:
        """
        显示定时发送对话框
        """
        dialog = QDialog(self)
        dialog.setWindowTitle("添加定时消息")
        dialog.setGeometry(400, 300, 600, 400)

        layout = QVBoxLayout(dialog)

        # 消息内容
        content_label = QLabel("消息内容:")
        layout.addWidget(content_label)

        content_text_edit = QTextEdit(dialog)
        content_text_edit.setPlaceholderText("请输入要定时发送的消息内容")
        layout.addWidget(content_text_edit)

        # 发送时间
        time_label = QLabel("发送时间:")
        layout.addWidget(time_label)

        time_layout = QHBoxLayout()

        datetime_edit = QDateTimeEdit(dialog)
        datetime_edit.setDateTime(QDateTime.currentDateTime())
        datetime_edit.setCalendarPopup(True)
        time_layout.addWidget(datetime_edit)

        layout.addLayout(time_layout)

        # 对话选择
        conv_label = QLabel("发送到对话:")
        layout.addWidget(conv_label)

        conv_list = QListWidget(dialog)
        for conv_id, conv_title in self.conversation_titles.items():
            item = QListWidgetItem(conv_title)
            item.setData(Qt.ItemDataRole.UserRole, conv_id)
            conv_list.addItem(item)

        # 默认选择当前对话
        if self.state['current_conversation_id']:
            for i in range(conv_list.count()):
                item = conv_list.item(i)
                if item.data(Qt.ItemDataRole.UserRole) == self.state['current_conversation_id']:
                    conv_list.setCurrentItem(item)
                    break

        layout.addWidget(conv_list)

        # 按钮
        button_box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        layout.addWidget(button_box)

        # 连接按钮信号
        button_box.accepted.connect(dialog.accept)
        button_box.rejected.connect(dialog.reject)

        # 执行对话框
        if dialog.exec() == QDialog.DialogCode.Accepted:
            # 获取用户输入
            content = content_text_edit.toPlainText().strip()
            send_datetime = datetime_edit.dateTime()
            selected_item = conv_list.currentItem()

            if not content:
                QMessageBox.warning(self, "警告", "消息内容不能为空")
                return

            if not selected_item:
                QMessageBox.warning(self, "警告", "请选择要发送的对话")
                return

            # 获取对话ID
            conv_id = selected_item.data(Qt.ItemDataRole.UserRole)

            # 计算距离发送时间的毫秒数
            now = QDateTime.currentDateTime()
            milliseconds_to_wait = now.msecsTo(send_datetime)

            if milliseconds_to_wait <= 0:
                QMessageBox.warning(self, "警告", "发送时间必须晚于当前时间")
                return

            # 创建定时消息
            schedule_id = str(uuid.uuid4())
            scheduled_message = {
                'id': schedule_id,
                'content': content,
                'send_time': send_datetime.toSecsSinceEpoch(),
                'conversation_id': conv_id,
                'status': 'scheduled',  # scheduled, sent, canceled
                'created_at': time.time()
            }

            # 保存定时消息
            self.scheduled_messages[schedule_id] = scheduled_message

            # 创建定时器
            timer = QTimer(self)
            timer.setSingleShot(True)
            timer.timeout.connect(lambda sid=schedule_id:
                                 self._send_scheduled_message(sid))
            timer.start(milliseconds_to_wait)

            # 保存定时器引用
            self.scheduled_timers[schedule_id] = timer

            send_time_str = send_datetime.toString('yyyy-MM-dd HH:mm:ss')
            QMessageBox.information(self, "成功", f"定时消息已设置，将在 {send_time_str} 发送")

            logger.info("创建定时消息成功: %s, 发送时间: %s",
                       schedule_id, send_time_str)

    def _send_scheduled_message(self, schedule_id: str) -> None:
        """
        发送定时消息

        Args:
            schedule_id: 定时消息的唯一标识符
        """
        if schedule_id not in self.scheduled_messages:
            logger.warning("定时消息ID %s 不存在", schedule_id)
            return

        scheduled_msg = self.scheduled_messages[schedule_id]

        # 检查消息状态
        if scheduled_msg['status'] != 'scheduled':
            logger.warning(
                "定时消息 %s 状态不是 'scheduled'，当前状态: %s",
                schedule_id, scheduled_msg['status']
            )
            return

        try:
            # 切换到目标对话
            if scheduled_msg['conversation_id'] != self.state['current_conversation_id']:
                logger.info("切换到对话 %s 以发送定时消息", scheduled_msg['conversation_id'])
                self.switch_to_conversation(scheduled_msg['conversation_id'])

            # 直接发送消息
            self.send_message(scheduled_msg['content'])

            # 更新消息状态
            scheduled_msg['status'] = 'sent'
            scheduled_msg['sent_at'] = time.time()

            logger.info("定时消息 %s 发送成功", schedule_id)

        except (OpenAIError, RateLimitError, AuthenticationError, Timeout) as e:
            logger.error("发送定时消息 %s 失败: %s", schedule_id, str(e))
            scheduled_msg['status'] = 'failed'
            scheduled_msg['error'] = str(e)

        # 清理定时器
        if schedule_id in self.scheduled_timers:
            self.scheduled_timers[schedule_id].deleteLater()
            del self.scheduled_timers[schedule_id]



    def customize_system_prompt(self) -> None:
        """
        自定义当前对话的系统提示词
        """


        # 获取当前对话的系统提示词
        if (self.state['current_conversation_id'] in self.conversations and \
                self.conversations[self.state['current_conversation_id']]):
            current_prompt = self.conversations[self.state['current_conversation_id']][0]["content"]
        else:
            current_prompt = self.system_prompt

        # 显示输入对话框，允许用户修改系统提示词
        new_prompt, ok = QInputDialog.getMultiLineText(
            self,
            "自定义系统提示词",
            "请输入新的系统提示词:",
            current_prompt
        )

        if not ok or not new_prompt.strip():
            return

        # 更新当前对话的系统提示词
        self.lock.lock()
        try:
            # 确保当前对话存在
            if self.state['current_conversation_id'] not in self.conversations:
                self.conversations[self.state['current_conversation_id']] = []

            # 更新系统提示词
            current_conv = self.conversations[self.state['current_conversation_id']]
            if current_conv and current_conv[0]["role"] == "system":
                current_conv[0]["content"] = new_prompt.strip()
            else:
                # 如果没有系统提示词，添加一个
                current_conv.insert(0, {"role": "system", "content": new_prompt.strip()})

            # 更新当前会话的消息
            if self.messages and self.messages[0]["role"] == "system":
                self.messages[0]["content"] = new_prompt.strip()
            else:
                self.messages.insert(0, {"role": "system", "content": new_prompt.strip()})

            # 更新全局系统提示词
            self.system_prompt = new_prompt.strip()

            # 异步保存更新后的对话数据
            self._schedule_save_chat_history()

            logger.info("系统提示词已更新")
            QMessageBox.information(self, "成功", "系统提示词已更新")

            # 保存配置
            self.save_config()
        finally:
            self.lock.unlock()

    def manage_scheduled_messages(self) -> None:
        """
        管理定时消息
        """
        dialog = QDialog(self)
        dialog.setWindowTitle("管理定时消息")
        dialog.setGeometry(400, 200, 700, 500)

        layout = QVBoxLayout(dialog)

        # 创建消息列表
        msg_list = QListWidget(dialog)
        msg_list.setSelectionMode(QListWidget.SelectionMode.SingleSelection)
        layout.addWidget(msg_list)

        # 填充消息列表
        def populate_list():
            msg_list.clear()
            for schedule_id, msg_data in self.scheduled_messages.items():
                status_color = {
                    'scheduled': 'blue',
                    'sent': 'green',
                    'failed': 'red',
                    'canceled': 'gray'
                }.get(msg_data['status'], 'black')

                conv_id = msg_data['conversation_id']
                conv_title = self.conversation_titles.get(conv_id, f"对话 {conv_id}")

                send_time = msg_data['send_time']
                send_time_str = QDateTime.fromSecsSinceEpoch(send_time)\
                    .toString('yyyy-MM-dd HH:mm:ss')

                item_text = f"[{msg_data['status']}] {conv_title} - "
                item_text += f"{send_time_str}: {msg_data['content'][:50]}..."
                item = QListWidgetItem(item_text)
                item.setData(Qt.ItemDataRole.UserRole, schedule_id)
                item.setForeground(QColor(status_color))
                msg_list.addItem(item)

        populate_list()

        # 创建按钮布局
        button_layout = QHBoxLayout()

        # 取消消息按钮
        cancel_button = QPushButton("取消选中的消息")
        cancel_button.clicked.connect(lambda:
            cancel_selected_message(msg_list)
        )
        button_layout.addWidget(cancel_button)

        # 刷新按钮
        refresh_button = QPushButton("刷新列表")
        refresh_button.clicked.connect(populate_list)
        button_layout.addWidget(refresh_button)

        # 关闭按钮
        close_button = QPushButton("关闭")
        close_button.clicked.connect(dialog.accept)
        button_layout.addWidget(close_button)

        layout.addLayout(button_layout)

        # 取消选中消息的函数
        def cancel_selected_message(list_widget):
            selected_item = list_widget.currentItem()
            if not selected_item:
                QMessageBox.warning(self, "警告", "请选择要取消的消息")
                return

            schedule_id = selected_item.data(Qt.ItemDataRole.UserRole)
            if schedule_id not in self.scheduled_messages:
                QMessageBox.warning(self, "警告", "选中的消息不存在")
                return

            scheduled_msg = self.scheduled_messages[schedule_id]

            # 只有未发送的消息可以取消
            if scheduled_msg['status'] != 'scheduled':
                QMessageBox.warning(self, "警告", "只能取消状态为'已计划'的消息")
                return

            # 取消定时器
            if schedule_id in self.scheduled_timers:
                self.scheduled_timers[schedule_id].stop()
                self.scheduled_timers[schedule_id].deleteLater()
                del self.scheduled_timers[schedule_id]

            # 更新消息状态
            scheduled_msg['status'] = 'canceled'
            scheduled_msg['canceled_at'] = time.time()

            logger.info("定时消息 %s 已取消", schedule_id)
            QMessageBox.information(self, "成功", "定时消息已取消")

            # 刷新列表
            populate_list()

        # 执行对话框
        dialog.exec()

    def export_chat_history(self) -> None:
        """
        导出聊天记录
        """
        # 弹出文件选择对话框
        file_path, _ = QFileDialog.getSaveFileName(
            self,
            "导出聊天记录",
            str(Path.home() / "chat_history.txt"),
            "文本文件 (*.txt);;JSON文件 (*.json);;Markdown文件 (*.md);;所有文件 (*.*)"
        )

        if not file_path:
            return

        try:
            # 根据文件扩展名选择导出格式
            if file_path.endswith(".json"):
                # 导出为JSON格式
                with open(file_path, "w", encoding="utf-8") as f:
                    json.dump(self.messages, f, ensure_ascii=False, indent=2)
            elif file_path.endswith(".md"):
                # 导出为Markdown格式
                with open(file_path, "w", encoding="utf-8") as f:
                    # 添加标题
                    f.write("# 聊天记录\n\n")

                    # 添加导出信息
                    f.write(f"> 导出时间: {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
                    f.write(f"> 使用模型: {self.model}\n\n")

                    # 导出聊天内容
                    for msg in self.messages:
                        if msg["role"] == "system":
                            continue

                        if msg["role"] == "user":
                            f.write("## 用户\n\n")
                        else:  # assistant
                            f.write("## AI\n\n")

                        # 添加时间戳
                        if "timestamp" in msg:
                            timestamp_str = time.strftime(
                                "%Y-%m-%d %H:%M:%S",
                                time.localtime(msg["timestamp"])
                            )
                            f.write(f"**时间**: {timestamp_str}\n\n")

                        # 保留原始的Markdown格式
                        f.write(f"{msg['content']}\n\n")

                        # 添加分隔线
                        f.write("---\n\n")
            else:
                # 导出为文本格式
                with open(file_path, "w", encoding="utf-8") as f:
                    for msg in self.messages:
                        if msg["role"] == "system":
                            continue
                        f.write(f"{msg['role'].capitalize()}: {msg['content']}\n\n")

            QMessageBox.information(self, "导出成功", f"聊天记录已成功导出到:\n{file_path}")
        except (OSError, json.JSONDecodeError, PermissionError) as e:
            logger.error("导出聊天记录失败: %s", e)
            QMessageBox.critical(self, "导出失败", f"导出聊天记录时发生错误: {str(e)}")

    def _parse_markdown_history(self, content: str) -> list[Dict[str, str]]:
        """
        解析Markdown格式的聊天记录
        """
        messages = []
        lines = content.splitlines()
        current_role = None
        current_content = []

        for line in lines:
            line = line.strip()

            # 检查是否是角色标题
            if line.startswith("## 用户"):
                # 如果有未处理的内容，先保存
                if current_role and current_content:
                    messages.append({
                        "role": current_role,
                        "content": "\n".join(current_content).strip()
                    })
                    current_content = []
                current_role = "user"
            elif line.startswith("## AI"):
                # 如果有未处理的内容，先保存
                if current_role and current_content:
                    messages.append({
                        "role": current_role,
                        "content": "\n".join(current_content).strip()
                    })
                    current_content = []
                current_role = "assistant"
            elif line == "---":
                # 分隔线表示一条消息结束
                if current_role and current_content:
                    messages.append({
                        "role": current_role,
                        "content": "\n".join(current_content).strip()
                    })
                    current_role = None
                    current_content = []
            elif current_role and line and not line.startswith("**时间**:"):
                # 跳过时间戳行，只收集消息内容
                current_content.append(line)

        # 保存最后一条消息
        if current_role and current_content:
            messages.append({
                "role": current_role,
                "content": "\n".join(current_content).strip()
            })

        return messages

    def _parse_text_history(self, content: str) -> list[Dict[str, str]]:
        """
        解析普通文本格式的聊天记录
        """
        messages = []
        lines = content.strip().split("\n\n")
        for line in lines:
            line = line.strip()
            if not line:
                continue

            # 尝试解析用户或AI的消息
            if line.startswith("User:"):
                role = "user"
                content = line[5:].strip()
            elif line.startswith("AI:"):
                role = "assistant"
                content = line[3:].strip()
            elif line.startswith("用户:"):
                role = "user"
                content = line[3:].strip()
            elif line.startswith("Assistant:"):
                role = "assistant"
                content = line[10:].strip()
            else:
                # 跳过无法识别的行
                continue

            messages.append({"role": role, "content": content})

        return messages

    def import_chat_history(self) -> None:
        """
        导入聊天记录
        """
        # 弹出文件选择对话框
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "导入聊天记录",
            str(Path.home()),
            "文本文件 (*.txt);;JSON文件 (*.json);;Markdown文件 (*.md);;所有文件 (*.*)"
        )

        if not file_path:
            return

        try:
            imported_messages = []

            # 根据文件扩展名选择导入格式
            if file_path.endswith(".json"):
                # 导入JSON格式
                with open(file_path, "r", encoding="utf-8") as f:
                    imported_messages = json.load(f)
            else:
                # 导入文本或Markdown格式
                with open(file_path, "r", encoding="utf-8") as f:
                    content = f.read()

                # 检查是否是Markdown格式（根据导出时的格式特征判断）
                is_markdown = file_path.endswith(".md") or content.startswith("# 聊天记录")

                if is_markdown:
                    # 解析Markdown格式的聊天记录
                    imported_messages = self._parse_markdown_history(content)
                else:
                    # 解析普通文本格式的聊天记录
                    imported_messages = self._parse_text_history(content)

            # 确保导入的消息格式正确
            valid_messages = []
            for msg in imported_messages:
                if isinstance(msg, dict) and "role" in msg and "content" in msg:
                    if msg["role"] in ["user", "assistant"] and msg["content"].strip():
                        valid_messages.append(msg)

            if not valid_messages:
                QMessageBox.warning(self, "导入失败", "未找到有效的聊天记录")
                return

            # 清空当前聊天记录
            self.clear_chat_history()

            # 使用线程锁保护共享资源的修改
            self.lock.lock()
            try:
                # 更新消息历史
                for msg in valid_messages:
                    self.messages.append(msg)

                # 格式化消息历史
                self.messages = format_message_history(self.messages)

                # 更新聊天记录缓存
                self.state['chat_history_cache'] = [
                    msg for msg in self.messages \
                    if msg["role"] in ["user", "assistant"]
                ]
            finally:
                self.lock.unlock()

            # 在GUI线程中显示聊天记录
            self._update_chat_history_display(valid_messages)

            QMessageBox.information(self, "导入成功", f"已成功导入{len(valid_messages)}条聊天记录")
            logger.info("已成功导入聊天记录，共%d条消息", len(valid_messages))
        except (OSError, json.JSONDecodeError, PermissionError) as e:
            logger.error("导入聊天记录失败: %s", e)
            QMessageBox.critical(self, "导入失败", f"导入聊天记录时发生错误: {str(e)}")

    def show_about(self) -> None:
        """
        显示关于窗口
        """
        about_text = f"""
Python版AI对话聊天程序 V{APP_VERSION}（{EXE_VERSION}）

本程序基于OpenAI API接口开发，提供智能对话功能。

主要功能：
- 支持自定义API配置
- 支持多种AI模型选择
- 美观的聊天界面
- 消息历史记录管理
- 多线程API调用，支持取消操作

作者：小辉辉b
官方QQ交流群：1005431425

更新日志：
{APP_VERSION}（{EXE_VERSION}）2025/12/27
- 修复了一些bug
- 优化用户体验
- 新增性能监控功能
- 新增消息定时发送功能
- 优化搜索消息功能
        """
        QMessageBox.about(self, "关于", about_text)

    # pylint: disable=invalid-name
    def closeEvent(self, a0: QCloseEvent | None):
        """
        关闭窗口事件处理
        """
        self.on_close()
        if a0:
            a0.accept()

    def on_close(self) -> None:
        """
        关闭窗口 - 采用快速退出策略
        """
        logger.info("开始快速关闭程序...")

        # 立即设置停止事件
        if self.state['current_api_thread'] and self.state['current_api_thread'].isRunning():
            self.state['current_api_thread'].stop()
            self.state['current_api_thread'].wait()

        # 不等待线程结束，直接关闭线程池
        if self.executor:
            logger.info("关闭线程池...")
            try:
                self.executor.shutdown(wait=False)  # 非阻塞关闭
                self.executor = None
            except RuntimeError:
                logger.error("关闭线程池失败，忽略错误")

        # 向启动器发送退出消息（非阻塞）
        try:
            self.send_to_launcher("exit")
        except (AttributeError, TypeError) as e:
            logger.error("发送退出消息失败: %s", e)

        # 保存聊天记录
        self._save_chat_history()

        # 通知启动器保存性能监控数据
        logger.info("通知启动器保存性能监控数据...")
        self.send_to_launcher("save_performance_data")

        # 强制终止所有线程，立即退出程序
        logger.info("强制终止程序...")
        if os.name == 'nt':  # Windows系统
            ctypes.windll.kernel32.ExitProcess(0)
        else:  # Linux/macOS系统
            os.kill(os.getpid(), signal.SIGTERM)

    def send_to_launcher(self, command: str, **params: Any) -> Dict[str, Any] | None:
        """
        向启动器发送命令
        """
        if self.launcher_interface:
            try:
                logger.debug("向启动器发送命令: %s, 参数: %s", command, params)
                result = self.launcher_interface.send_command(command, **params)
                logger.debug("启动器命令执行结果: %s", result)
                return result
            except AttributeError:
                logger.error("向启动器发送命令失败: 启动器接口未正确初始化或缺少send_command方法")
            except TypeError:
                logger.error("向启动器发送命令失败: 参数类型不匹配")
            except RuntimeError as e:
                logger.error("向启动器发送命令失败: 运行时错误 - %s", e)
            except (ConnectionError, TimeoutError) as e:
                logger.error("向启动器发送命令失败: 连接或超时错误 - %s", e)
            except (ValueError, OSError) as e:
                logger.error("向启动器发送命令失败: 未知错误 - %s", e)
                logger.debug("未知错误详情:", exc_info=True)
        return None

    def _wait_with_stop_event(self, wait_time: float) -> bool:
        """
        等待指定时间，同时检查stop_event
        :param wait_time: 等待时间（秒）
        :return: True表示正常等待完成，False表示被stop_event中断
        """
        loop = QEventLoop()
        timer = QTimer()
        timer.timeout.connect(loop.quit)
        timer.start(int(wait_time * 1000))
        loop.exec()
        return True

def load_config() -> tuple[str, str, str, str]:
    """
    加载API配置，支持JSON和INI格式
    :return: tuple (api_key, base_url, model, system_prompt)
    """
    # 默认值
    default_model = DEFAULT_MODEL
    default_prompt = "你是一个智能AI助手，能够回答用户的各种问题，提供有用的信息和建议。请使用友好、专业的语言进行交流。"
    default_api_key = ""
    default_base_url = ""

    if CONFIG_FILE.exists():
        try:
            with open(CONFIG_FILE, 'r', encoding='utf-8-sig') as f:  # 使用utf-8-sig处理BOM
                content = f.read().strip()

            # 检查文件是否为空
            if not content:
                logger.warning("配置文件为空: %s", CONFIG_FILE)
                return default_api_key, default_base_url, default_model, default_prompt

            # 尝试解析JSON格式
            try:
                config = json.loads(content)
                api_key = config.get('api_key', '').strip()
                base_url = config.get('base_url', '').strip()
                model = config.get('model', default_model).strip()
                system_prompt = config.get('system_prompt', default_prompt).strip()
                logger.info("使用JSON格式的配置文件")
            except json.JSONDecodeError:
                # 如果JSON解析失败，尝试解析INI格式
                api_key = ''
                base_url = ''
                model = default_model
                system_prompt = default_prompt
                for line in content.splitlines():
                    line = line.strip()
                    if line.startswith('API_KEY') or line.startswith('api_key'):
                        api_key = line.split('=', 1)[1].strip()
                    elif line.startswith('BASE_URL') or line.startswith('base_url'):
                        base_url = line.split('=', 1)[1].strip()
                    elif line.startswith('MODEL') or line.startswith('model'):
                        model = line.split('=', 1)[1].strip()
                    elif line.startswith('SYSTEM_PROMPT') or line.startswith('system_prompt'):
                        system_prompt = line.split('=', 1)[1].strip()
                logger.info("使用INI格式的配置文件")

            if validate_api_key(api_key) and validate_base_url(base_url):
                logger.info("成功加载配置: API密钥长度=%s, 地址=%s, 模型=%s", len(api_key), base_url, model)
                return api_key, base_url, model, system_prompt

            logger.warning("配置文件中的API密钥或地址格式无效")
        except (OSError, json.JSONDecodeError, PermissionError) as e:
            logger.error("加载配置文件失败: %s", e, exc_info=True)

    # 如果配置文件不存在或无效，返回默认值
    logger.info("未找到有效配置，返回默认值")
    return default_api_key, default_base_url, default_model, default_prompt

def save_config(api_key: str, base_url: str, model: str, system_prompt: str) -> None:
    """
    保存配置到文件
    :param api_key: API密钥
    :param base_url: API地址
    :param model: 模型名称
    :param system_prompt: 系统提示词
    """
    try:
        config_data = {
            'api_key': api_key,
            'base_url': base_url,
            'model': model,
            'system_prompt': system_prompt
        }

        with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
            json.dump(config_data, f, ensure_ascii=False, indent=2)

        logger.info("配置已成功保存到 %s", CONFIG_FILE)
    except (OSError, json.JSONDecodeError, PermissionError) as e:
        logger.error("保存配置文件失败: %s", e, exc_info=True)

def main(launcher_interface: Optional[Any] = None, args: Optional[Any] = None) -> None:
    """
    主程序入口
    :param launcher_interface: 启动器接口
    :param args: 命令行参数
    """
    # 创建局部线程池变量
    thread_pool_executor = None

    try:
        # 创建线程池
        thread_pool_executor = ThreadPoolExecutor(max_workers=THREAD_POOL_SIZE)

        # 加载API配置
        api_key, base_url, model, system_prompt = load_config()

        # 从命令行参数获取初始提示词（如果有）
        if args and hasattr(args, 'prompt') and args.prompt:
            system_prompt = args.prompt
        elif os.environ.get('AI_INIT_PROMPT'):
            system_prompt = os.environ['AI_INIT_PROMPT']

        # 从命令行参数获取初始模型（如果有）
        if args and hasattr(args, 'model') and args.model:
            model = args.model
        elif os.environ.get('AI_DEFAULT_MODEL'):
            model = os.environ['AI_DEFAULT_MODEL']

        # 创建PyQt6应用程序
        app = QApplication(sys.argv)

        # 设置应用程序主题
        app.setStyle(QStyleFactory.create("Fusion"))

        # 如果API密钥或base_url为空，显示配置窗口
        if not api_key or not base_url:
            api_key, base_url = show_config_window()
            if not api_key or not base_url:
                logger.error("API配置无效，程序退出")
                return

        # 创建OpenAI客户端
        client = OpenAI(api_key=api_key, base_url=base_url)

        # 创建主窗口
        window = AIChatGUI(
            client, model, system_prompt, thread_pool_executor,
            launcher_interface=launcher_interface
        )
        window.show()

        # 运行应用程序
        sys.exit(app.exec())
    except (
        ValueError, RuntimeError, OSError, json.JSONDecodeError, PermissionError,
        AuthenticationError, OpenAIError, AttributeError, TypeError
    ) as e:
        logger.error("程序启动失败: %s", e, exc_info=True)
        print(f"程序启动失败: {e}")
        sys.exit(1)
    finally:
        # 关闭线程池
        if thread_pool_executor:
            thread_pool_executor.shutdown(wait=False)

if __name__ == "__main__":
    main()
