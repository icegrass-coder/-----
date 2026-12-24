"""独立练习库，每次提交后重新查询，方便在 DB Browser 中刷新观察。"""
from storage import DB, Store, initialize


def demo(pause=False):
    path = DB.with_name("demo.sqlite3")
    initialize(path)
    store = Store(path, ("demo", "lesson9", "student"), "练习用户")
    for action, value in [("INSERT", "青竹47"), ("UPDATE", "星河88"), ("DELETE", None)]:
        if value:
            store.remember("项目代号", value)
        else:
            store.forget("项目代号")
        print(action, "→ SELECT", store.facts())
        if pause:
            input("刷新 demo.sqlite3 的 memories 表，回车继续…")


if __name__ == "__main__":
    demo(pause=True)
