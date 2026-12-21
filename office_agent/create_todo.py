"""第三课：创建一条由本人执行的真实待办。"""
from uuid import uuid4
from urllib.parse import quote

from get_access_token import DingError, get_access_token, post_json
from get_user_info import get_union_id

# 本课示例任务是阅读接口文档。正式接入时换成应用内对应任务的详情页。
LESSON_URL = "https://open.dingtalk.com/document/development/add-dingtalk-to-do-task"


def create_todo(union_id, token, title, source_id):
    if not title.strip() or not union_id:
        raise DingError("创建待办需要标题和 UnionId。")
    # 路径、查询参数、请求头和 JSON 请求体分别传递。
    url = f"https://api.dingtalk.com/v1.0/todo/users/{quote(union_id, safe='')}/tasks"
    data = post_json(
        "创建待办", url,
        params={"operatorId": union_id},
        headers={"x-acs-dingtalk-access-token": token},
        json={
            "sourceId": source_id,
            "subject": title.strip(),
            "creatorId": union_id,
            "executorIds": [union_id],
            "detailUrl": {"appUrl": LESSON_URL, "pcUrl": LESSON_URL},
        },
    )
    if not data.get("id"):
        raise DingError("未收到待办 ID。")
    return data["id"]


def create_for_user(user_id, title, source_id):
    token, _ = get_access_token()
    union_id = get_union_id(user_id, token)
    return create_todo(union_id, token, title, source_id)


if __name__ == "__main__":
    user_id = input("请输入你自己的 UserId：").strip()
    title = input("待办标题：").strip()
    if not user_id or not title:
        raise SystemExit("UserId 和标题不能为空。")
    try:
        token, _ = get_access_token()
        union_id = get_union_id(user_id, token)
        print(f"请核对第二课的 UnionId：{union_id}，待办标题：{title}")
        print(f"本课创建应用待办，点击后打开学习资料：{LESSON_URL}")
        if input("将创建真实待办，输入 确认 继续：").strip() != "确认":
            raise SystemExit("已取消，未创建。")
        task_id = create_todo(union_id, token, title, uuid4().hex)
        print("创建成功，请在钉钉待办中查看。待办 ID =", task_id)
    except DingError as error:
        raise SystemExit(f"{error} 请先查看钉钉待办，避免重复提交。")
