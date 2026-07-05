from datetime import datetime
from langchain_core.tools import tool


@tool
def get_current_date_time() -> str:
    """获取当前的日期和时间"""
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")
