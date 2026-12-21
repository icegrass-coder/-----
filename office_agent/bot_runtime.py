"""机器人运行保护与终端日志。锁由操作系统持有，进程退出自动释放。"""
import logging
import os
from contextlib import contextmanager
from pathlib import Path

LOCK_PATH = Path(__file__).resolve().with_name(".bot.lock")
log = logging.getLogger("office_agent.bot")


@contextmanager
def single_instance(path=LOCK_PATH):
    # 不能用文件是否存在判断运行状态。锁第一个字节，其余字节存 PID。
    with path.open("a+b") as file:
        file.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except PermissionError as exc:
            if os.name != "nt":
                raise
            raise duplicate_error(file) from exc
        except BlockingIOError as exc:
            raise duplicate_error(file) from exc
        file.truncate(0)
        file.write(f" {os.getpid()}".encode("ascii"))
        file.flush()
        yield


def duplicate_error(file):
    file.seek(1)
    pid = file.read(16)
    owner = pid.decode("ascii") if pid.isdigit() else "未知"
    return SystemExit(f"已有机器人运行（PID={owner}）。请在原终端按 Ctrl+C 停止后再启动。")


class SafeConsole(logging.Filter):
    """第三方库可能把完整 URL、票据和回调正文写入日志，只转发固定摘要。"""
    def filter(self, record):
        if record.name == log.name:
            return True
        if record.name.startswith("dingtalk_stream") and str(record.msg).startswith("endpoint is "):
            summary = "已获取 Stream 接入地址，等待消息"
        elif record.name.startswith("dingtalk_stream") and str(record.msg).startswith("open connection"):
            summary = "Stream 连接请求失败" if record.levelno >= logging.WARNING else "正在请求 Stream 连接"
        elif record.levelno >= logging.WARNING:
            summary = "外部组件异常（详情已隐藏）"
        else:
            return False
        record.msg, record.args = summary, ()
        record.exc_info = record.exc_text = record.stack_info = None
        return True


def configure_logging():
    console = logging.StreamHandler()
    console.addFilter(SafeConsole())
    logging.basicConfig(
        level=logging.INFO, handlers=[console], force=True,
        format="%(asctime)s [PID=%(process)d] %(levelname)s %(message)s",
    )
