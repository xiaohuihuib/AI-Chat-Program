"""
启动器主程序
"""
import argparse
import glob
import json
import logging
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

# 尝试导入psutil用于性能监控
try:
    import psutil
    PSUTIL_AVAILABLE = True
except ImportError:
    PSUTIL_AVAILABLE = False
    logging.getLogger('启动器').warning("未安装psutil，性能监控功能将不可用")

# 导入datetime用于高精度时间戳
from datetime import datetime

def setup_logger(log_file: str, launcher_logger: str) -> logging.Logger:
    """
    设置日志记录器
    :param log_file: 日志文件路径
    :param launcher_logger: 日志记录器名称
    :return: 配置好的日志记录器
    """
    local_logger = logging.getLogger(launcher_logger)
    local_logger.setLevel(logging.INFO)
    local_logger.propagate = False

    file_handler = logging.FileHandler(log_file, encoding='utf-8')
    file_handler.setFormatter(
        logging.Formatter('%(asctime)s - %(levelname)s - %(message)s')
    )
    local_logger.addHandler(file_handler)

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(
        logging.Formatter('%(asctime)s - %(levelname)s - %(message)s')
    )
    local_logger.addHandler(console_handler)

    return local_logger


def parse_json_file(file_path: str) -> Tuple[
    Optional[str], Optional[str], Optional[str], Optional[str]
]:
    """
    解析JSON配置文件
    :param file_path: 配置文件路径
    :return: (api_key, base_url, model, prompt) 元组
    """
    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            config_data = json.load(f)
        api_key = config_data.get("api_key")
        base_url = config_data.get("base_url")
        model = config_data.get("model")
        prompt = config_data.get("prompt")
        return api_key, base_url, model, prompt
    except FileNotFoundError:
        print(lang_manager.get_text("config_file_not_exists", file_path))
        return None, None, None, None
    except json.JSONDecodeError as err:
        print(lang_manager.get_text("json_parse_error", err))
        return None, None, None, None
    except OSError as err:
        print(lang_manager.get_text("read_config_error", err))
        return None, None, None, None


def save_json_file(file_path: str, data: Dict[str, Any]) -> bool:
    """
    保存数据到JSON文件，并自动创建备份
    :param file_path: 文件路径
    :param data: 要保存的数据
    :return: 是否保存成功
    """
    try:
        # 创建备份（如果原文件存在）
        file_path_obj = Path(file_path)
        if file_path_obj.exists():
            # 创建备份目录
            backup_dir = file_path_obj.parent / "backups"
            backup_dir.mkdir(exist_ok=True)
            
            # 生成带时间戳的备份文件名
            timestamp = time.strftime("%Y%m%d_%H%M%S")
            backup_filename = f"{file_path_obj.stem}_{timestamp}{file_path_obj.suffix}"
            backup_path = backup_dir / backup_filename
            
            # 复制原文件到备份位置
            import shutil
            shutil.copy2(file_path, backup_path)
            logger.info(lang_manager.get_text("config_backup_success", backup_path))
            
            # 保留最近5个备份文件，删除旧的备份
            backups = sorted(
                backup_dir.glob(f"{file_path_obj.stem}_*{file_path_obj.suffix}"),
                key=lambda x: x.stat().st_mtime, reverse=True
            )
            for old_backup in backups[5:]:  # 保留最近5个备份
                old_backup.unlink()
                logger.info(lang_manager.get_text("delete_old_backup", old_backup))
        
        # 保存新配置
        with open(file_path, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=4)
        return True
    except (OSError, TypeError, ValueError) as e:
        logger.error(lang_manager.get_text("save_file_failed", e))
        return False


def validate_config_file(file_path: str) -> bool:
    """
    验证配置文件是否有效
    :param file_path: 配置文件路径
    :return: 是否有效
    """
    if not Path(file_path).exists():
        return False
    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            config_data = json.load(f)
        return "api_key" in config_data
    except (OSError, json.JSONDecodeError):
        return False


def load_startup_history() -> list:
    """
    加载启动历史记录
    :return: 启动历史记录列表
    """
    history_file = Config.get_startup_history_file()
    if not history_file.exists():
        return []
    
    try:
        with open(history_file, 'r', encoding='utf-8') as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError) as e:
        logger.warning("加载启动历史记录失败: %s", e)
        return []


def save_startup_history(history: list) -> bool:
    """
    保存启动历史记录
    :param history: 启动历史记录列表
    :return: 是否保存成功
    """
    history_file = Config.get_startup_history_file()
    
    # 限制历史记录数量，只保留最近100条
    if len(history) > 100:
        history = history[-100:]
    
    try:
        with open(history_file, 'w', encoding='utf-8') as f:
            json.dump(history, f, ensure_ascii=False, indent=4)
        return True
    except (json.JSONDecodeError, OSError) as e:
        logger.error("保存启动历史记录失败: %s", e)
        return False


class PerformanceMonitor:
    """
    启动器性能监控类
    """
    def __init__(self):
        self.is_monitoring = False
        self.process = psutil.Process(os.getpid()) if PSUTIL_AVAILABLE else None
        self.monitor_thread = None
        self.performance_data = []
        self.start_time = None
        logger.info(f"性能监控初始化: PSUTIL_AVAILABLE={PSUTIL_AVAILABLE}, process={self.process}")
        
    def start_monitoring(self):
        """
        开始性能监控
        """
        logger.info(f"尝试启动性能监控: PSUTIL_AVAILABLE={PSUTIL_AVAILABLE}, process={self.process}")
        if not PSUTIL_AVAILABLE or not self.process:
            logger.warning("无法启动性能监控: psutil不可用或process为None")
            return
            
        self.is_monitoring = True
        self.start_time = time.time()
        self.performance_data = []
        
        logger.info("启动性能监控...")
        
    def stop_monitoring(self):
        """
        停止性能监控并保存数据
        """
        logger.info(f"尝试停止性能监控: PSUTIL_AVAILABLE={PSUTIL_AVAILABLE}, is_monitoring={self.is_monitoring}")
        
        # 不管是否正在监控，都尝试保存性能数据
        self.is_monitoring = False
        
        # 保存性能数据
        self._save_performance_data()
        
        logger.info("停止性能监控...")
        
    def collect_data(self):
        """
        收集性能数据
        """
        logger.info(f"尝试收集性能数据: PSUTIL_AVAILABLE={PSUTIL_AVAILABLE}, process={self.process}, is_monitoring={self.is_monitoring}")
        if not PSUTIL_AVAILABLE or not self.process or not self.is_monitoring:
            logger.info("跳过收集性能数据: 条件不满足")
            return
            
        try:
            cpu_percent = self.process.cpu_percent(interval=0.1)
            memory_info = self.process.memory_info()
            memory_percent = self.process.memory_percent()
            disk_io = psutil.disk_io_counters()
            network_io = psutil.net_io_counters()
            
            performance_info = {
                "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f"),
                "elapsed_time": time.time() - self.start_time,
                "cpu_percent": cpu_percent,
                "memory_rss": memory_info.rss,  # 常驻集大小
                "memory_vms": memory_info.vms,  # 虚拟内存大小
                "memory_percent": memory_percent,
                "disk_read_bytes": disk_io.read_bytes,
                "disk_write_bytes": disk_io.write_bytes,
                "network_sent_bytes": network_io.bytes_sent,
                "network_recv_bytes": network_io.bytes_recv
            }
            
            self.performance_data.append(performance_info)
            logger.debug(f"已收集性能数据，当前数据数量: {len(self.performance_data)}")
            
            # 限制数据量
            if len(self.performance_data) > 1000:  # 最多保存1000条实时数据
                self.performance_data = self.performance_data[-1000:]
                logger.debug("已限制性能数据数量为1000条")
                
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess) as e:
            logger.error("性能数据收集失败: %s", e)
            self.is_monitoring = False

    def _save_performance_data(self):
        """
        保存性能数据到文件
        """
        logger.info(f"尝试保存性能数据: 数据数量={len(self.performance_data)}")
        if not self.performance_data:
            logger.warning("没有性能数据可保存")
            return
            
        # 计算汇总统计信息
        try:
            summary_data = {
                "start_time": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(self.start_time)),
                "end_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "duration": time.time() - self.start_time,
                "max_cpu_percent": max(item["cpu_percent"] for item in self.performance_data),
                "avg_cpu_percent": sum(item["cpu_percent"] for item in self.performance_data) / len(self.performance_data),
                "max_memory_rss": max(item["memory_rss"] for item in self.performance_data),
                "avg_memory_rss": sum(item["memory_rss"] for item in self.performance_data) / len(self.performance_data),
                "total_disk_read": self.performance_data[-1]["disk_read_bytes"] - self.performance_data[0]["disk_read_bytes"],
                "total_disk_write": self.performance_data[-1]["disk_write_bytes"] - self.performance_data[0]["disk_write_bytes"],
                "total_network_sent": self.performance_data[-1]["network_sent_bytes"] - self.performance_data[0]["network_sent_bytes"],
                "total_network_recv": self.performance_data[-1]["network_recv_bytes"] - self.performance_data[0]["network_recv_bytes"],
                "sample_count": len(self.performance_data)
            }
            logger.debug(f"汇总统计信息: {summary_data}")
        except Exception as e:
            logger.error(f"计算汇总统计信息失败: {e}")
            return
        
        # 加载历史性能数据
        try:
            performance_history = load_performance_history()
            logger.debug(f"加载的历史性能数据数量: {len(performance_history)}")
        except Exception as e:
            logger.error(f"加载历史性能数据失败: {e}")
            performance_history = []
        
        # 添加新的汇总数据
        performance_history.append(summary_data)
        
        # 限制历史记录数量
        if len(performance_history) > Config.MAX_PERFORMANCE_RECORDS:
            performance_history = performance_history[-Config.MAX_PERFORMANCE_RECORDS:]
            logger.debug(f"限制历史记录数量为{Config.MAX_PERFORMANCE_RECORDS}")
            
        # 保存到文件
        try:
            logger.info(f"尝试保存到文件: {Config.PERFORMANCE_LOG_FILE}")
            with open(Config.PERFORMANCE_LOG_FILE, 'w', encoding='utf-8') as f:
                json.dump(performance_history, f, ensure_ascii=False, indent=4)
            logger.info(f"性能监控数据已保存到 {Config.PERFORMANCE_LOG_FILE}")
        except (OSError, json.JSONDecodeError) as e:
            logger.error(f"保存性能监控数据失败: {e}")
            logger.error(f"文件路径: {Config.PERFORMANCE_LOG_FILE}")
            logger.error(f"当前工作目录: {os.getcwd()}")


def load_performance_history() -> list:
    """
    加载性能历史记录
    :return: 性能历史记录列表
    """
    logger.info(f"尝试加载性能历史记录: {Config.PERFORMANCE_LOG_FILE}")
    logger.info(f"文件是否存在: {Config.PERFORMANCE_LOG_FILE.exists()}")
    if not Config.PERFORMANCE_LOG_FILE.exists():
        logger.info("性能历史记录文件不存在，返回空列表")
        return []
        
    try:
        with open(Config.PERFORMANCE_LOG_FILE, 'r', encoding='utf-8') as f:
            data = json.load(f)
            logger.info(f"成功加载性能历史记录: {len(data)}条记录")
            return data
    except (json.JSONDecodeError, OSError) as e:
        logger.error("加载性能历史记录失败: %s", e)
        logger.error(f"文件路径: {Config.PERFORMANCE_LOG_FILE}")
        return []


def save_performance_history(history: list) -> bool:
    """
    保存性能历史记录
    :param history: 性能历史记录列表
    :return: 是否保存成功
    """
    try:
        with open(Config.PERFORMANCE_LOG_FILE, 'w', encoding='utf-8') as f:
            json.dump(history, f, ensure_ascii=False, indent=4)
        return True
    except (json.JSONDecodeError, OSError) as e:
        logger.error("保存性能历史记录失败: %s", e)
        return False


def record_startup(args) -> None:
    """
    记录启动事件
    :param args: 命令行参数
    """
    history = load_startup_history()
    
    startup_info = {
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "version": Config.APP_VERSION,
        "exe_version": Config.EXE_VERSION,
        "language": getattr(args, 'language', Config.DEFAULT_LANGUAGE),
        "check_update": getattr(args, 'check_update', True),
        "prompt": getattr(args, 'prompt', None),
        "config": str(getattr(args, 'config', None)) if hasattr(args, 'config') else None,
        "log_level": getattr(args, 'log_level', 'INFO'),
        "module": getattr(args, 'module', 'main_pyqt6'),
        "process_id": os.getpid()
    }
    
    history.append(startup_info)
    save_startup_history(history)


# 多语言支持类
class LanguageManager:
    """
    多语言支持管理器
    """
    def __init__(self, language: str = "zh_CN"):
        """
        初始化语言管理器
        :param language: 语言代码，如zh_CN、en_US
        """
        self.language = language
        self.translations = self.load_translations()
    
    def load_translations(self) -> Dict[str, str]:
        """
        加载翻译文件
        :return: 翻译字典
        """
        lang_dir = Path(__file__).parent / "languages"
        lang_file = lang_dir / f"{self.language}.json"
        
        try:
            with open(lang_file, 'r', encoding='utf-8') as f:
                return json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            # 如果指定语言文件不存在或解析错误，加载默认语言（中文）
            default_lang_file = lang_dir / "zh_CN.json"
            try:
                with open(default_lang_file, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except:
                # 如果默认语言文件也不存在，返回空字典
                return {}
    
    def get_text(self, key: str, *args: Any) -> str:
        """
        获取翻译文本
        :param key: 文本键
        :param args: 格式化参数
        :return: 翻译后的文本
        """
        text = self.translations.get(key, key)
        if args:
            return text % args
        return text

# 配置和常量定义
class Config:
    """
    启动器配置类，集中管理所有配置和常量
    """
    APP_VERSION = "1.7.0"
    EXE_VERSION = "17"

    UPDATE_URL = "https://api.xhhb.dpdns.org/version"
    AUTO_CHECK_UPDATE = True
    UPDATE_CHECK_INTERVAL = 24
    SKIP_VERSION = None
    DEFAULT_LANGUAGE = "zh_CN"

    CURRENT_DIR = Path(__file__).parent
    
    # 性能监控配置
    PERFORMANCE_LOG_FILE = CURRENT_DIR / "performance_log.json"
    MAX_PERFORMANCE_RECORDS = 100
    MONITOR_INTERVAL = 0.5  # 监控间隔（秒）

    @staticmethod
    def get_app_data_dir() -> Path:
        """获取应用数据目录"""
        appdata_dir = os.environ.get('APPDATA')
        if not appdata_dir:
            appdata_dir = Path.home() / 'Documents'
        return Path(appdata_dir) / 'AI_Chat'

    @staticmethod
    def get_logs_dir() -> Path:
        """
        获取日志目录
        """
        return Config.get_app_data_dir() / "logs"
    
    @staticmethod
    def get_languages_dir() -> Path:
        """
        获取语言文件目录
        """
        return Config.CURRENT_DIR / "languages"
    
    @staticmethod
    def get_startup_history_file() -> Path:
        """
        获取启动历史记录文件路径
        """
        return Config.get_app_data_dir() / "startup_history.json"


APP_DATA_DIR = Config.get_app_data_dir()
APP_DATA_DIR.mkdir(parents=True, exist_ok=True)

LOG_DIR = Config.get_logs_dir()
LOG_DIR.mkdir(parents=True, exist_ok=True)

# 初始化语言管理器（默认使用中文）
lang_manager = LanguageManager()

# 创建logger
logger = setup_logger(str(LOG_DIR / "launcher.log"), "启动器")

# 定义全局变量
args = None

# 预处理--language参数，确保--help能使用正确的语言
import argparse
# 创建一个临时解析器，只解析--language参数
lang_parser = argparse.ArgumentParser(add_help=False)
lang_parser.add_argument('--language', type=str, default='zh_CN', choices=['zh_CN', 'en_US'])
# 使用parse_known_args来解析已知的语言参数
lang_args, _ = lang_parser.parse_known_args()
if lang_args.language != 'zh_CN':
    # 如果指定了不同的语言，重新初始化语言管理器
    lang_manager = LanguageManager(lang_args.language)


def parse_arguments() -> argparse.Namespace:
    """
    解析命令行参数
    """
    # 首先解析--language参数，确保在创建ArgumentParser时使用正确的语言
    import sys
    import argparse
    temp_parser = argparse.ArgumentParser(add_help=False)
    temp_parser.add_argument('--language', type=str, default='zh_CN', choices=['zh_CN', 'en_US'])
    temp_args, _ = temp_parser.parse_known_args()
    
    # 如果指定了不同的语言，更新全局语言管理器
    global lang_manager
    if temp_args.language != lang_manager.language:
        lang_manager = LanguageManager(temp_args.language)
    
    parser = argparse.ArgumentParser(
        description=lang_manager.get_text("app_description"),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
{}
  {}
  {}
  {}
  {}
        """
        .format(
            lang_manager.get_text("example"),
            lang_manager.get_text("example_1").strip(),
            lang_manager.get_text("example_2").strip(),
            lang_manager.get_text("example_3").strip(),
            lang_manager.get_text("example_4").strip()
        )
    )

    parser.add_argument(
        '-c', '--config',
        type=Path,
        default=None,
        help=lang_manager.get_text("config_help")
    )

    parser.add_argument(
        '--log-level',
        type=str,
        default='INFO',
        choices=['DEBUG', 'INFO', 'WARNING', 'ERROR'],
        help=lang_manager.get_text("log_level_help")
    )

    parser.add_argument(
        '--module',
        default='main_pyqt6',
        help=lang_manager.get_text("module_help")
    )

    parser.add_argument(
        '--check-update',
        action='store_true',
        default=True,
        help=lang_manager.get_text('check_update_help')
    )

    parser.add_argument(
        '--language',
        type=str,
        default='zh_CN',
        choices=['zh_CN', 'en_US'],
        help=lang_manager.get_text('language_help')
    )

    parser.add_argument(
        '--prompt',
        type=str,
        default=None,
        help=lang_manager.get_text('prompt_help')
    )

    return parser.parse_args()


def set_environment_variables(
    config_path: Optional[Path], args: argparse.Namespace
) -> None:
    """
    设置环境变量
    """
    if config_path:
        config_path = config_path.absolute()
        if config_path.exists():
            logger.info(lang_manager.get_text("using_specified_config", config_path))
            os.environ['AI_CONFIG_PATH'] = str(config_path)
        else:
            logger.warning(lang_manager.get_text("config_file_not_found", config_path))

    os.environ['AI_LAUNCHER_VERSION'] = Config.APP_VERSION
    os.environ['AI_EXE_VERSION'] = Config.EXE_VERSION
    os.environ['AI_CURRENT_DIR'] = str(Config.CURRENT_DIR)

    if args.check_update:
        os.environ['AI_CHECK_UPDATE'] = '1'

    if args.prompt:
        os.environ['AI_INIT_PROMPT'] = args.prompt


def import_main_module(module_name: str) -> Any:
    """
    导入主程序模块
    """
    module_path = Config.CURRENT_DIR / f"{module_name}.py"

    if not module_path.exists():
        logger.error("主程序模块不存在: %s", module_path)
        raise FileNotFoundError(f"模块文件不存在: {module_path}")

    sys.path.insert(0, str(Config.CURRENT_DIR))
    module = __import__(module_name)
    logger.info("成功导入主程序模块: %s", module_name)
    return module


def run_main_program(
    module: Any, _launcher_args: argparse.Namespace
) -> None:
    """
    运行主程序
    """
    if hasattr(module, 'main'):
        logger.info("找到主程序入口点")
        try:
            # 创建启动器接口实例
            launcher_interface = LauncherInterface()
            # 传递launcher_interface给主程序
            module.main(launcher_interface=launcher_interface)
        except KeyboardInterrupt:
            logger.info("用户中断程序执行")
        except Exception as err:
            logger.error("主程序发生错误: %s", err)
            raise
    else:
        logger.error("主程序模块没有main函数")
        raise AttributeError("模块没有main函数")


class LauncherInterface:
    """
    启动器接口类，用于主程序与启动器通信
    """

    def __init__(self):
        self.callbacks = {}

    def register_callback(self, event: str, callback):
        """
        注册事件回调
        """
        self.callbacks[event] = callback

    def send_command(self, command: str, **kwargs):
        """
        发送命令到启动器
        """
        logger.debug("收到命令: %s, 参数: %s", command, kwargs)
        if command == "get_version":
            return {
                "version": Config.APP_VERSION,
                "exe_version": Config.EXE_VERSION,
            }
        if command == "get_config":
            config_data = load_config()
            if config_data:
                return config_data
            return {}
        if command == "status_update":
            self.update_status(kwargs.get("key"), kwargs.get("value"))
            return {"status": "success"}
        if command == "log_message":
            level = kwargs.get("level", "INFO")
            message = kwargs.get("message", "")
            if level == "DEBUG":
                logger.debug(message)
            elif level == "INFO":
                logger.info(message)
            elif level == "WARNING":
                logger.warning(message)
            elif level == "ERROR":
                logger.error(message)
            return {"status": "success"}
        if command == "check_update":
            return check_for_updates()
        if command == "save_performance_data":
            performance_monitor.stop_monitoring()
            return {"status": "success", "message": "性能监控数据已保存"}
        logger.warning("未知命令: %s", command)
        return {"status": "error", "message": "未知命令"}

    def update_status(self, key: str, value: Any) -> None:
        """
        更新状态
        """
        logger.info("状态更新: %s = %s", key, value)


def load_config() -> Tuple[
    Optional[str], Optional[str], Optional[str], Optional[str]
]:
    """
    加载API配置，支持JSON和INI格式
    """
    config_path = os.environ.get('AI_CONFIG_PATH')

    if config_path and Path(config_path).exists():
        logger.info("使用命令行指定的配置文件: %s", config_path)
        return parse_json_file(config_path)

    config_file = Config.CURRENT_DIR / "config.json"
    if config_file.exists():
        logger.info("使用默认配置文件: %s", config_file)
        return parse_json_file(str(config_file))

    logger.warning("未找到配置文件")
    return None, None, None, None


def check_for_updates() -> Tuple[bool, Optional[Dict[str, Any]]]:
    """
    检查是否有新版本可用
    """
    logger.info("开始检查更新...")

    browser_headers = {
        'User-Agent': (
            'AIGuiLauncher (Windows NT 10.0; Win64; x64) '
            'Mozilla/5.0'
        ),
        'Accept': (
            'text/html,application/xhtml+xml,application/xml;'
            'q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8'
        ),
        'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
        'Accept-Encoding': 'gzip, deflate, br',
        'Connection': 'keep-alive',
        'Sec-Fetch-Dest': 'document',
        'Sec-Fetch-Mode': 'navigate',
        'Sec-Fetch-Site': 'none',
        'Sec-Fetch-User': '?1',
        'Cache-Control': 'max-age=0',
        'DNT': '1',
        'Pragma': 'no-cache',
        'Expires': '0',
    }

    def try_httpx() -> Optional[Dict[str, Any]]:
        """尝试使用 httpx 库"""
        try:
            # pylint: disable=import-outside-toplevel
            import httpx
            http_client = httpx.Client(
                headers=browser_headers,
                timeout=10.0,
                follow_redirects=True
            )
            with http_client as client:
                response = client.get(Config.UPDATE_URL)
                response.raise_for_status()
                return response.json()
        except (
            httpx.RequestError, httpx.HTTPError,
            json.JSONDecodeError, UnicodeDecodeError
        ) as err:
            logger.debug("httpx 失败: %s", err)
            return None

    def try_requests() -> Optional[Dict[str, Any]]:
        """尝试使用 requests 库"""
        try:
            # pylint: disable=import-outside-toplevel
            import requests
            session = requests.Session()
            session.headers.update(browser_headers)
            response = session.get(
                Config.UPDATE_URL,
                timeout=10,
                allow_redirects=True
            )
            response.raise_for_status()
            return response.json()
        except (requests.RequestException, json.JSONDecodeError, UnicodeDecodeError) as err:
            logger.debug("requests 失败: %s", err)
            return None

    def try_urllib() -> Optional[Dict[str, Any]]:
        """尝试使用 urllib"""
        try:
            # pylint: disable=import-outside-toplevel
            import urllib.request
            import urllib.error

            request = urllib.request.Request(
                Config.UPDATE_URL,
                headers=browser_headers
            )
            with urllib.request.urlopen(request, timeout=10) as response:
                return json.loads(response.read().decode('utf-8'))
        except (
            urllib.error.URLError,
            urllib.error.HTTPError,
            json.JSONDecodeError,
            UnicodeDecodeError
        ) as err:
            logger.debug("urllib 失败: %s", err)
            return None

    def try_curl() -> Optional[Dict[str, Any]]:
        """尝试使用 curl 命令"""
        try:
            # pylint: disable=import-outside-toplevel
            import subprocess
            curl_user_agent = (
                'AIGuiLauncher (Windows NT 10.0; Win64; x64) '
                'Mozilla/5.0'
            )
            result = subprocess.run(
                [
                    'curl', '-s', '-L', '-A', curl_user_agent,
                    '-H', 'Accept-Language: zh-CN,zh;q=0.9,en;q=0.8',
                    '--connect-timeout', '10',
                    Config.UPDATE_URL
                ],
                capture_output=True,
                text=True,
                encoding='utf-8',
                timeout=15,
                check=True
            )
            if result.returncode == 0 and result.stdout:
                return json.loads(result.stdout)
        except (
            subprocess.CalledProcessError,
            subprocess.TimeoutExpired,
            FileNotFoundError,
            PermissionError,
            OSError,
            json.JSONDecodeError,
            UnicodeDecodeError
        ) as err:
            logger.debug("curl 失败: %s", err)
        return None

    update_data = None
    success = False

    for try_func in [try_httpx, try_curl, try_requests, try_urllib]:
        result = try_func()
        if result:
            update_data = result
            success = True
            break

    if not success:
        logger.warning("所有HTTP方法都无法获取更新信息")
        return False, None

    latest_version = update_data.get("version")
    latest_exe_version = update_data.get("exe_version")

    logger.info("当前版本: %s（%s）", Config.APP_VERSION, Config.EXE_VERSION)
    logger.info("最新版本: %s（%s）", latest_version, latest_exe_version)

    if latest_version == Config.SKIP_VERSION:
        logger.info("用户选择跳过此版本，跳过更新提示")
        return False, None

    if latest_version and (
        latest_version > Config.APP_VERSION or
        latest_exe_version > Config.EXE_VERSION
    ):
        update_data["download_url"] = update_data.get("download_url")
        update_data["force_update"] = update_data.get("force_update", False)
        return True, update_data

    logger.info("当前已是最新版本")
    return False, None


# 初始化语言管理器（默认使用中文）
lang_manager = LanguageManager()

# 设置全局变量
args = None

# 创建一个临时的logger，用于记录启动过程
logger = setup_logger(str(LOG_DIR / "launcher.log"), "启动器")

# 创建性能监控实例
performance_monitor = PerformanceMonitor()

# 注册退出处理函数
import atexit

def exit_handler():
    """
    程序退出时的处理函数
    """
    logger.info("执行程序退出处理函数，保存性能监控数据...")
    performance_monitor.stop_monitoring()

atexit.register(exit_handler)


def main():
    """
    启动器主函数
    """
    global args, lang_manager

    # 解析参数
    args = parse_arguments()

    # 如果指定了不同的语言，重新初始化语言管理器
    if args.language != lang_manager.language:
        lang_manager = LanguageManager(args.language)

    # 清理旧的pyc文件
    for pyc_file in glob.glob(str(Config.CURRENT_DIR / "*.pyc")):
        try:
            os.remove(pyc_file)
            logger.info(lang_manager.get_text("delete_old_pyc", pyc_file))
        except OSError as err:
            logger.warning(lang_manager.get_text("delete_old_pyc_failed", err))

    # 记录启动事件
    record_startup(args)

    start_time = time.time()
    logger.info(
        lang_manager.get_text("program_started", Config.APP_VERSION, Config.EXE_VERSION)
    )

    # 启动性能监控
    performance_monitor.start_monitoring()
    
    try:
        # 设置日志级别
        logging.getLogger().setLevel(getattr(logging, args.log_level))
        logger.info(lang_manager.get_text("log_level_set", args.log_level))
        
        # 收集性能数据
        performance_monitor.collect_data()

        # 检查更新
        if args.check_update:
            logger.info("开始检查更新...")
            performance_monitor.collect_data()
            
            has_update, update_info = check_for_updates()
            performance_monitor.collect_data()
            
            if has_update and update_info:
                latest_version = update_info.get('version')
                latest_exe_version = update_info.get('exe_version')
                download_url = update_info.get('download_url')

                print("\n" + "="*50)
                print(f"  {lang_manager.get_text('found_new_version')}")
                print("="*50)
                print(f"  {lang_manager.get_text('current_version', Config.APP_VERSION, Config.EXE_VERSION)}")
                print(f"  {lang_manager.get_text('latest_version', latest_version, latest_exe_version)}")
                print(f"  {lang_manager.get_text('download_url', download_url)}")
                print("="*50)
                print(f"  {lang_manager.get_text('recommended_update')}")
                print("="*50 + "\n")

                logger.info(
                    "有新版本可用: %s（%s）", 
                    latest_version,
                    latest_exe_version
                )
                logger.info("下载地址: %s", download_url)

        # 设置环境变量
        set_environment_variables(args.config, args)
        performance_monitor.collect_data()

        # 导入主程序模块
        logger.info("开始导入主程序模块...")
        performance_monitor.collect_data()
        
        module = import_main_module(args.module)
        performance_monitor.collect_data()

        # 运行主程序
        logger.info("开始运行主程序...")
        performance_monitor.collect_data()
        
        run_main_program(module, args)
        performance_monitor.collect_data()

    except Exception as e:
        logger.error("程序发生错误: %s", e)
        performance_monitor.collect_data()
        raise
    finally:
        # 停止性能监控
        performance_monitor.stop_monitoring()
        
        elapsed_time = time.time() - start_time
        logger.info(lang_manager.get_text('program_exit', elapsed_time))


if __name__ == "__main__":
    main()
