"""第一课：获取企业内部应用凭证。运行本文件只检查鉴权。"""
import re
from pathlib import Path

import requests
from dotenv import dotenv_values


class DingError(Exception):
    """只包含可展示的错误信息，不携带密钥、完整 URL 或响应正文。"""


def credentials():
    config = dotenv_values(Path(__file__).with_name(".env"), encoding="utf-8-sig")
    key, secret = config.get("DINGDING_ID"), config.get("DINGDING_SECRET")
    if not key or not secret:
        raise DingError("请检查 office_agent/.env 中的 DINGDING_ID 和 DINGDING_SECRET")
    return key, secret


def post_json(step, url, **kwargs):
    """三课共用的 HTTP 处理。既检查 HTTP 状态，也检查旧接口的 errcode。"""
    try:
        response = requests.post(url, timeout=(4, 12), allow_redirects=False, **kwargs)
    except requests.Timeout:
        raise DingError(f"{step}请求超时。") from None
    except requests.RequestException as exc:
        raise DingError(f"{step}网络请求失败（{type(exc).__name__}）。") from None
    try:
        data = response.json()
    except ValueError:
        raise DingError(f"{step}收到 HTTP {response.status_code}，响应无法解析为 JSON。") from None
    if not isinstance(data, dict):
        raise DingError(f"{step}响应格式异常。")
    if not 200 <= response.status_code < 300 or data.get("errcode", 0) not in (0, "0"):
        code = str(data.get("code", data.get("errcode", "unknown")))
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", code):
            code = "unknown"
        detail = f"{step}失败，HTTP {response.status_code}，错误码 {code}。"
        # 旧接口可能把真正的错误码包在 errmsg 内。只展示已识别的提示。
        message = str(data.get("errmsg", ""))
        if "subcode=60011," in message and "requiredScopes=[qyapi_get_member]" in message:
            detail += "子错误码 60011，请在钉钉开发者后台为当前应用开通 qyapi_get_member 权限。"
        raise DingError(detail)
    return data


def get_access_token():
    # 对照官方文档的请求体。json= 会将字典编码为 JSON，并设置 Content-Type。
    app_key, app_secret = credentials()
    data = post_json(
        "获取凭证", "https://api.dingtalk.com/v1.0/oauth2/accessToken",
        json={"appKey": app_key, "appSecret": app_secret},
    )
    if not data.get("accessToken") or not data.get("expireIn"):
        raise DingError("响应缺少 accessToken 或 expireIn。")
    return data["accessToken"], data["expireIn"]


if __name__ == "__main__":
    try:
        token, seconds = get_access_token()
        print(f"获取 AccessToken 成功，有效期 {seconds} 秒。凭证仅在内存中使用。")
    except DingError as error:
        raise SystemExit(str(error))
