import json
import hashlib
import hmac
import time as _time
from datetime import datetime, timedelta, timezone
from langchain_core.tools import tool

import httpx


TZ = timezone(timedelta(hours=8))

# ==================== 全局配置（由 main.py 启动时注入） ====================

_mock_enabled: bool = True
_cls_timeout: int = 10
_cls_secret_id: str = ""
_cls_secret_key: str = ""


def set_cls_config(
    mock_enabled: bool,
    secret_id: str = "",
    secret_key: str = "",
    timeout: int = 10,
):
    """注入 CLS 配置（main.py 启动时调用）"""
    global _mock_enabled, _cls_timeout, _cls_secret_id, _cls_secret_key
    _mock_enabled = mock_enabled
    _cls_secret_id = secret_id
    _cls_secret_key = secret_key
    _cls_timeout = timeout


# ==================== Mock 实现 ====================

def _mock_get_available_log_topics() -> str:
    topics = [
        {
            "topic_name": "system-metrics",
            "description": "系统指标日志，包含 CPU、内存、磁盘使用率等系统资源监控数据",
            "related_alerts": ["HighCPUUsage", "HighMemoryUsage", "HighDiskUsage"],
        },
        {
            "topic_name": "application-logs",
            "description": "应用日志，包含错误日志、慢请求日志、下游依赖调用日志等",
            "related_alerts": ["ServiceUnavailable", "SlowResponse", "HighMemoryUsage"],
        },
        {
            "topic_name": "database-slow-query",
            "description": "数据库慢查询日志，包含执行时间较长的 SQL 查询",
            "related_alerts": ["SlowResponse", "ServiceUnavailable"],
        },
        {
            "topic_name": "system-events",
            "description": "系统事件日志，包含 Pod 重启、OOM Kill、容器崩溃等系统级事件",
            "related_alerts": ["ServiceUnavailable", "HighMemoryUsage"],
        },
    ]
    return json.dumps(
        {"success": True, "topics": topics, "default_region": "ap-guangzhou", "source": "mock"},
        ensure_ascii=False, indent=2,
    )


def _mock_query_logs(region: str, log_topic: str, query: str, limit: int) -> str:
    now = datetime.now(TZ)
    limit = min(limit or 20, 100)
    logs = []

    if log_topic == "system-metrics":
        if "cpu" in query.lower() or ">80" in query:
            for i in range(5):
                logs.append({
                    "timestamp": (now - timedelta(minutes=i * 2)).strftime("%Y-%m-%d %H:%M:%S"),
                    "level": "WARN",
                    "service": "payment-service",
                    "instance": "pod-payment-service-7d8f9c6b5-x2k4m",
                    "message": (
                        f"CPU使用率过高: {92.0 - i * 1.5:.1f}%, "
                        f"进程: java (PID: 1), 线程数: 245"
                    ),
                })
        if "memory" in query.lower() or ">85" in query.lower() or "oom" in query.lower():
            for i in range(5):
                logs.append({
                    "timestamp": (now - timedelta(minutes=i * 3)).strftime("%Y-%m-%d %H:%M:%S"),
                    "level": "WARN",
                    "service": "order-service",
                    "instance": "pod-order-service-5c7d8e9f1-m3n2p",
                    "message": (
                        f"内存使用率过高: {91.0 - i * 1.2:.1f}%, "
                        f"JVM堆内存: {3.8 - i * 0.1:.1f}GB/4GB"
                    ),
                })
            logs.append({
                "timestamp": (now - timedelta(minutes=8)).strftime("%Y-%m-%d %H:%M:%S"),
                "level": "WARN",
                "service": "order-service",
                "instance": "pod-order-service-5c7d8e9f1-m3n2p",
                "message": (
                    "频繁 Full GC 警告: 过去10分钟内发生 15 次 Full GC, "
                    "平均耗时 850ms, 建议检查内存泄漏"
                ),
            })

    elif log_topic == "application-logs":
        if "error" in query.lower() or query == "":
            logs.append({
                "timestamp": (now - timedelta(minutes=5)).strftime("%Y-%m-%d %H:%M:%S"),
                "level": "ERROR",
                "service": "order-service",
                "instance": "pod-order-service-5c7d8e9f1-m3n2p",
                "message": (
                    "数据库连接池耗尽: Cannot acquire connection from pool, "
                    "active: 50/50, waiting: 23"
                ),
            })
            logs.append({
                "timestamp": (now - timedelta(minutes=12)).strftime("%Y-%m-%d %H:%M:%S"),
                "level": "FATAL",
                "service": "order-service",
                "instance": "pod-order-service-5c7d8e9f1-m3n2p",
                "message": (
                    "java.lang.OutOfMemoryError: Java heap space "
                    "at OrderService.processLargeOrder(OrderService.java:156)"
                ),
            })
        if "slow" in query.lower() or "response_time" in query.lower():
            for i in range(5):
                logs.append({
                    "timestamp": (now - timedelta(minutes=i * 2)).strftime("%Y-%m-%d %H:%M:%S"),
                    "level": "WARN",
                    "service": "user-service",
                    "instance": "pod-user-service-8e9f0a1b2-k5j6h",
                    "message": (
                        f"慢请求警告: /api/v1/users/profile, "
                        f"响应时间: {4200 - i * 150}ms, 阈值: 3000ms"
                    ),
                })

    elif log_topic == "database-slow-query":
        logs.extend([
            {
                "timestamp": (now - timedelta(minutes=3)).strftime("%Y-%m-%d %H:%M:%S"),
                "level": "WARN",
                "service": "mysql",
                "instance": "mysql-primary-01",
                "message": (
                    "慢查询: SELECT * FROM orders WHERE user_id = ? AND status IN (?, ?, ?) "
                    "ORDER BY created_at DESC LIMIT 100, 执行时间: 3.2s, 扫描行数: 1,245,678"
                ),
            },
            {
                "timestamp": (now - timedelta(minutes=6)).strftime("%Y-%m-%d %H:%M:%S"),
                "level": "WARN",
                "service": "mysql",
                "instance": "mysql-primary-01",
                "message": (
                    "慢查询: SELECT u.*, p.* FROM users u LEFT JOIN user_profiles p "
                    "ON u.id = p.user_id WHERE u.last_login > ?, 执行时间: 2.8s, 全表扫描"
                ),
            },
            {
                "timestamp": (now - timedelta(minutes=8)).strftime("%Y-%m-%d %H:%M:%S"),
                "level": "WARN",
                "service": "mysql",
                "instance": "mysql-primary-01",
                "message": (
                    "慢查询: UPDATE orders SET status = ? WHERE created_at < ? AND status = ?, "
                    "执行时间: 4.5s, 锁等待时间: 2.1s"
                ),
            },
        ])

    elif log_topic == "system-events":
        logs.extend([
            {
                "timestamp": (now - timedelta(minutes=15)).strftime("%Y-%m-%d %H:%M:%S"),
                "level": "WARN",
                "service": "kubernetes",
                "instance": "kube-controller-manager",
                "message": (
                    "Pod 重启事件: pod-order-service-5c7d8e9f1-m3n2p, "
                    "原因: OOMKilled, 退出码: 137, 重启次数: 3"
                ),
            },
            {
                "timestamp": (now - timedelta(minutes=16)).strftime("%Y-%m-%d %H:%M:%S"),
                "level": "ERROR",
                "service": "kernel",
                "instance": "node-worker-02",
                "message": (
                    "OOM Killer 触发: 进程 java (PID: 12345) 被杀死, "
                    "内存使用: 3.9GB, 内存限制: 4GB"
                ),
            },
        ])

    if not logs:
        for i in range(min(limit, 5)):
            logs.append({
                "timestamp": (now - timedelta(minutes=i)).strftime("%Y-%m-%d %H:%M:%S"),
                "level": "INFO",
                "service": log_topic,
                "message": f"日志消息 #{i}, 查询条件: {query}",
            })

    return json.dumps(
        {
            "success": True, "region": region, "log_topic": log_topic,
            "total": len(logs[:limit]), "logs": logs[:limit], "source": "mock",
        },
        ensure_ascii=False, indent=2,
    )


# ==================== 腾讯云 CLS 真实 API ====================

CLS_ENDPOINT = "cls.tencentcloudapi.com"


def _tc3_sign(secret_id: str, secret_key: str, service: str, host: str,
              action: str, payload: dict, region: str) -> dict:
    """腾讯云 API v3 TC3-HMAC-SHA256 签名"""
    algorithm = "TC3-HMAC-SHA256"
    timestamp = int(_time.time())
    date = datetime.utcfromtimestamp(timestamp).strftime("%Y-%m-%d")

    # 1. CanonicalRequest
    http_request_method = "POST"
    canonical_uri = "/"
    canonical_querystring = ""
    ct = "application/json; charset=utf-8"
    payload_str = json.dumps(payload)
    canonical_headers = f"content-type:{ct}\nhost:{host}\nx-tc-action:{action.lower()}\n"
    signed_headers = "content-type;host;x-tc-action"
    hashed_payload = hashlib.sha256(payload_str.encode("utf-8")).hexdigest()
    canonical_request = (
        f"{http_request_method}\n{canonical_uri}\n{canonical_querystring}\n"
        f"{canonical_headers}\n{signed_headers}\n{hashed_payload}"
    )

    # 2. StringToSign
    credential_scope = f"{date}/{service}/tc3_request"
    hashed_canonical = hashlib.sha256(canonical_request.encode("utf-8")).hexdigest()
    string_to_sign = f"{algorithm}\n{timestamp}\n{credential_scope}\n{hashed_canonical}"

    # 3. Signature
    def _sign(key, msg):
        return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).digest()

    secret_date = _sign(("TC3" + secret_key).encode("utf-8"), date)
    secret_service = _sign(secret_date, service)
    secret_signing = _sign(secret_service, "tc3_request")
    signature = hmac.new(secret_signing, string_to_sign.encode("utf-8"),
                         hashlib.sha256).hexdigest()

    # 4. Authorization header
    authorization = (
        f"{algorithm} Credential={secret_id}/{credential_scope}, "
        f"SignedHeaders={signed_headers}, Signature={signature}"
    )

    return {
        "Authorization": authorization,
        "Content-Type": ct,
        "Host": host,
        "X-TC-Action": action,
        "X-TC-Timestamp": str(timestamp),
        "X-TC-Version": "2020-10-16",
        "X-TC-Region": region,
    }


def _real_get_available_log_topics() -> str:
    """通过腾讯云 CLS API 获取日志主题列表"""
    if not _cls_secret_id or not _cls_secret_key:
        return json.dumps({
            "success": False,
            "error": "CLS 凭证未配置，请在 .env 中设置 CLS_SECRET_ID 和 CLS_SECRET_KEY",
        }, ensure_ascii=False)

    try:
        headers = _tc3_sign(
            secret_id=_cls_secret_id,
            secret_key=_cls_secret_key,
            service="cls",
            host=CLS_ENDPOINT,
            action="DescribeTopics",
            payload={"Offset": 0, "Limit": 20},
            region="ap-guangzhou",
        )

        with httpx.Client(timeout=_cls_timeout) as client:
            resp = client.post(
                f"https://{CLS_ENDPOINT}",
                headers=headers,
                json={"Offset": 0, "Limit": 20},
            )
            resp.raise_for_status()
            data = resp.json()

            if "Error" in data.get("Response", {}):
                err = data["Response"]["Error"]
                return json.dumps({
                    "success": False,
                    "error": f"CLS API 错误: {err.get('Code', '')} - {err.get('Message', '')}",
                }, ensure_ascii=False)

            topics = []
            for t in data.get("Response", {}).get("Topics", []):
                topics.append({
                    "topic_name": t.get("TopicName", ""),
                    "topic_id": t.get("TopicId", ""),
                    "description": "",
                    "related_alerts": [],
                })

            return json.dumps({
                "success": True,
                "topics": topics,
                "source": "cls",
            }, ensure_ascii=False, indent=2)

    except httpx.ConnectError:
        return json.dumps({"success": False, "error": f"无法连接到腾讯云 CLS ({CLS_ENDPOINT})"}, ensure_ascii=False)
    except Exception as e:
        return json.dumps({"success": False, "error": f"CLS 查询失败: {str(e)}"}, ensure_ascii=False)


def _real_query_logs(region: str, log_topic: str, query: str, limit: int) -> str:
    """通过腾讯云 CLS SearchLog API 查询日志"""
    if not _cls_secret_id or not _cls_secret_key:
        return json.dumps({
            "success": False,
            "error": "CLS 凭证未配置，请在 .env 中设置 CLS_SECRET_ID 和 CLS_SECRET_KEY",
        }, ensure_ascii=False)

    now_ts = int(_time.time() * 1000)
    one_hour_ago = now_ts - 60 * 60 * 1000

    payload = {
        "TopicId": log_topic,  # 真实环境中应传 topic_id
        "From": one_hour_ago,
        "To": now_ts,
        "Query": query,
        "Limit": min(limit or 20, 100),
    }

    try:
        headers = _tc3_sign(
            secret_id=_cls_secret_id,
            secret_key=_cls_secret_key,
            service="cls",
            host=CLS_ENDPOINT,
            action="SearchLog",
            payload=payload,
            region=region,
        )

        with httpx.Client(timeout=_cls_timeout) as client:
            resp = client.post(
                f"https://{CLS_ENDPOINT}",
                headers=headers,
                json=payload,
            )
            resp.raise_for_status()
            data = resp.json()

            if "Error" in data.get("Response", {}):
                err = data["Response"]["Error"]
                return json.dumps({
                    "success": False,
                    "error": f"CLS SearchLog 错误: {err.get('Code', '')} - {err.get('Message', '')}",
                }, ensure_ascii=False)

            results = data.get("Response", {}).get("Results", [])
            logs = []
            for row in results:
                log_json = row.get("LogJson", "{}") if isinstance(row, dict) else "{}"
                try:
                    parsed = json.loads(log_json)
                except Exception:
                    parsed = {"raw": log_json}
                logs.append({
                    "timestamp": parsed.get("__TIMESTAMP__", ""),
                    "level": parsed.get("level", "INFO"),
                    "service": parsed.get("service", log_topic),
                    "instance": parsed.get("instance", ""),
                    "message": parsed.get("message", parsed.get("__CONTENT__", str(parsed)[:200])),
                })

            return json.dumps({
                "success": True,
                "region": region,
                "log_topic": log_topic,
                "total": len(logs),
                "logs": logs,
                "source": "cls",
            }, ensure_ascii=False, indent=2)

    except httpx.ConnectError:
        return json.dumps({"success": False, "error": f"无法连接到腾讯云 CLS ({CLS_ENDPOINT})"}, ensure_ascii=False)
    except Exception as e:
        return json.dumps({"success": False, "error": f"CLS 查询失败: {str(e)}"}, ensure_ascii=False)


# ==================== 对外 Tool 函数 ====================

@tool
def get_available_log_topics() -> str:
    """获取可用的日志主题列表。在查询日志之前先调用此工具，了解有哪些日志主题可供查询。"""
    if _mock_enabled:
        return _mock_get_available_log_topics()
    else:
        return _real_get_available_log_topics()


@tool
def query_logs(region: str, log_topic: str, query: str = "", limit: int = 20) -> str:
    """查询云日志服务(CLS)的日志数据。

    参数:
    - region: 地域，如 ap-guangzhou, ap-shanghai, ap-beijing
    - log_topic: 日志主题，如 system-metrics, application-logs, database-slow-query, system-events
    - query: 查询条件，支持 Lucene 语法，如 level:ERROR 或 cpu_usage:>80
    - limit: 返回条数，默认20，最大100
    """
    if _mock_enabled:
        return _mock_query_logs(region, log_topic, query, limit)
    else:
        return _real_query_logs(region, log_topic, query, limit)
