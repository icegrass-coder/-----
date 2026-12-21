"""第二课：用机器人私聊中取得的 UserId 查询本人 UnionId。"""
from get_access_token import DingError, get_access_token, post_json


def get_union_id(user_id, token):
    if not user_id:
        raise DingError("缺少 UserId，请先私聊机器人发送 我的ID。")
    # 旧版 API 用 params 将凭证放入查询字符串。userid 属于 JSON 请求体。
    data = post_json(
        "查询用户", "https://oapi.dingtalk.com/topapi/v2/user/get",
        params={"access_token": token},
        json={"userid": user_id},
    )
    union_id = (data.get("result") or {}).get("unionid")
    if not union_id:
        raise DingError("未返回 unionid，请检查用户 ID、通讯录权限和可见范围。")
    return union_id


if __name__ == "__main__":
    try:
        user_id = input("请输入你自己的 UserId（私聊机器人发送 我的ID 获取）：").strip()
        token, _ = get_access_token()
        print("UnionId =", get_union_id(user_id, token))
    except DingError as error:
        raise SystemExit(str(error))
