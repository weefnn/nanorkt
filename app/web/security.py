"""
Web API 安全工具。

提供 API 访问控制与配置脱敏/清洗逻辑，避免未授权访问和密码泄露。
"""

from __future__ import annotations

import hmac
import ipaddress
import os
from copy import deepcopy
from typing import Any, Dict

from fastapi import HTTPException, Request


MASKED_PASSWORD = "******"


def _is_loopback_host(host: str | None) -> bool:
    """判断请求来源是否为本机回环地址。"""
    if not host:
        return False

    normalized = host.strip()
    if normalized in {"localhost", "127.0.0.1", "::1", "testclient"}:
        return True

    try:
        return ipaddress.ip_address(normalized).is_loopback
    except ValueError:
        return False


def ensure_api_access(request: Request) -> None:
    """
    API 访问控制：
    - 回环地址默认允许（便于本机维护）；
    - 非回环地址必须携带管理员 token。
    """
    client_host = request.client.host if request.client else None
    if _is_loopback_host(client_host):
        return

    expected_token = os.getenv("NANORKT_ADMIN_TOKEN", "").strip()
    if not expected_token:
        raise HTTPException(
            status_code=403,
            detail="远程访问已禁用：请先设置 NANORKT_ADMIN_TOKEN",
        )

    provided_token = (
        request.headers.get("X-Admin-Token")
        or request.query_params.get("token")
        or ""
    )
    if not provided_token or not hmac.compare_digest(provided_token, expected_token):
        raise HTTPException(status_code=403, detail="管理员令牌无效")


def mask_config_secrets(config_dict: Dict[str, Any]) -> Dict[str, Any]:
    """返回脱敏后的配置副本，避免向前端下发明文密码。"""
    masked = deepcopy(config_dict)
    ntrip = masked.get("ntrip")
    if isinstance(ntrip, dict):
        password = ntrip.get("password")
        if isinstance(password, str) and password:
            ntrip["password"] = MASKED_PASSWORD
    return masked


def sanitize_config_update(update: Dict[str, Any]) -> Dict[str, Any]:
    """
    清洗配置更新：
    - 空密码不覆盖已有密码；
    - 脱敏占位符不回写到配置文件。
    """
    sanitized = deepcopy(update)
    ntrip = sanitized.get("ntrip")
    if isinstance(ntrip, dict):
        password = ntrip.get("password")
        if password is None:
            ntrip.pop("password", None)
        elif isinstance(password, str) and password.strip() in {"", MASKED_PASSWORD}:
            ntrip.pop("password", None)
    return sanitized
