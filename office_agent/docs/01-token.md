# 获取企业内部应用 AccessToken

[钉钉原文](https://open.dingtalk.com/document/development/obtain-orgapp-token) · [本地实现](../get_access_token.py) · [四课运行步骤](../README.md)

应用凭证用于后续查询用户、创建待办。应用对具体业务的访问权限仍需单独检查。

## 请求

```http
POST https://api.dingtalk.com/v1.0/oauth2/accessToken
Content-Type: application/json

{"appKey":"<Client ID>","appSecret":"<Client Secret>"}
```

| 必填字符串 | 本地配置 | Python 中的值 |
|---|---|---|
| appKey | DINGDING_ID | app_key |
| appSecret | DINGDING_SECRET | app_secret |

在 get_access_token 中找到 json=。它将字典传给 post_json 的 **kwargs，再传给 requests.post。requests 自动编码请求体并设置 JSON 类型。timeout=(4, 12) 分别限制连接和读取等待时间。

## 响应

```json
{"accessToken":"<已隐藏>","expireIn":7200}
```

response.json() 把响应解码为字典。accessToken 是后续请求使用的字符串，expireIn 是有效秒数，按实际返回值读取。脚本将两者作为元组返回，不落盘。教学版每次独立操作重新获取，后续再增加到期前刷新和缓存。

## 排错

配置缺失先检查同目录 .env。HTTP 失败先核对错误码和应用凭证是否匹配。网络超时、非 JSON 响应或缺字段时停止后续步骤。调试只分享步骤、HTTP 状态和错误码。

本机实测成功，有效期为 7200 秒。测试覆盖模拟 HTTP 403，具体错误码以官方页面及实际返回为准。
