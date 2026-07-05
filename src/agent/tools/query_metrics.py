import json
import httpx
from datetime import datetime, timedelta, timezone
from langchain_core.tools import tool


# 北京时间
TZ = timezone(timedelta(hours=8))

# 全局 mock 开关（由 main.py 启动时注入）
_mock_enabled: bool = True
_prometheus_base_url: str = "http://localhost:9090"
_prometheus_timeout: int = 10


def set_prometheus_config(mock_enabled: bool, base_url: str = "http://localhost:9090", timeout: int = 10):
    """注入 Prometheus 配置（main.py 启动时调用）"""
    global _mock_enabled, _prometheus_base_url, _prometheus_timeout
    _mock_enabled = mock_enabled
    _prometheus_base_url = base_url
    _prometheus_timeout = timeout


# 模拟告警数据（对应 aiops-docs 中的5种告警类型）
MOCK_ALERTS = [
    {
        "alert_name": "HighCPUUsage",
        "state": "firing",
        "description": (
            "服务 payment-service 的 CPU 使用率持续超过 80%，当前值为 92%。"
            "实例: pod-payment-service-7d8f9c6b5-x2k4m，命名空间: production"
        ),
        "active_at": (datetime.now(TZ) - timedelta(minutes=25)).strftime("%Y-%m-%d %H:%M:%S"),
    },
    {
        "alert_name": "HighMemoryUsage",
        "state": "firing",
        "description": (
            "服务 order-service 的内存使用率持续超过 85%，当前值为 91%。"
            "JVM堆内存使用: 3.8GB/4GB，可能存在内存泄漏风险。"
            "实例: pod-order-service-5c7d8e9f1-m3n2p，命名空间: production"
        ),
        "active_at": (datetime.now(TZ) - timedelta(minutes=15)).strftime("%Y-%m-%d %H:%M:%S"),
    },
    {
        "alert_name": "SlowResponse",
        "state": "firing",
        "description": (
            "服务 user-service 的 P99 响应时间持续超过 3 秒，当前值为 4.2 秒。"
            "受影响接口: /api/v1/users/profile, /api/v1/users/orders。"
            "可能原因：数据库慢查询或下游服务延迟"
        ),
        "active_at": (datetime.now(TZ) - timedelta(minutes=10)).strftime("%Y-%m-%d %H:%M:%S"),
    },
]


def _calculate_duration(active_at_str: str) -> str:
    """计算告警持续时间"""
    try:
        active_at = datetime.strptime(active_at_str, "%Y-%m-%d %H:%M:%S").replace(tzinfo=TZ)
        delta = datetime.now(TZ) - active_at
        minutes = int(delta.total_seconds() // 60)
        if minutes >= 60:
            return f"{minutes // 60}h{minutes % 60}m"
        return f"{minutes}m"
    except Exception:
        return "unknown"


def _query_mock_alerts() -> str:
    """返回模拟告警数据"""
    alerts = []
    for a in MOCK_ALERTS:
        alerts.append({
            "alert_name": a["alert_name"],
            "state": a["state"],
            "description": a["description"],
            "active_at": a["active_at"],
            "duration": _calculate_duration(a["active_at"]),
        })
    return json.dumps(
        {"success": True, "alerts": alerts, "total": len(alerts), "source": "mock"},
        ensure_ascii=False, indent=2,
    )


def _query_real_alerts() -> str:
    """通过 Prometheus HTTP API 查询真实告警"""
    try:
        with httpx.Client(timeout=_prometheus_timeout) as client:
            resp = client.get(f"{_prometheus_base_url}/api/v1/alerts")
            resp.raise_for_status()
            data = resp.json()

            alerts = []
            for a in data.get("data", {}).get("alerts", []):
                if a.get("state") == "firing":
                    alerts.append({
                        "alert_name": a.get("labels", {}).get("alertname", "unknown"),
                        "state": a.get("state", "firing"),
                        "description": a.get("annotations", {}).get("description", ""),
                        "active_at": a.get("activeAt", ""),
                        "duration": _calculate_duration(a.get("activeAt", "")),
                    })

            return json.dumps(
                {"success": True, "alerts": alerts, "total": len(alerts), "source": "prometheus"},
                ensure_ascii=False, indent=2,
            )
    except httpx.ConnectError:
        return json.dumps(
            {"success": False, "error": f"无法连接到 Prometheus ({_prometheus_base_url})，请检查服务是否启动"},
            ensure_ascii=False,
        )
    except Exception as e:
        return json.dumps(
            {"success": False, "error": f"Prometheus 查询失败: {str(e)}"},
            ensure_ascii=False,
        )


@tool
def query_prometheus_alerts() -> str:
    """查询 Prometheus 中当前活跃的告警列表。返回告警名称、级别、描述、触发时间和持续时间。用于检测系统的监控告警状态。"""
    if _mock_enabled:
        return _query_mock_alerts()
    else:
        return _query_real_alerts()
