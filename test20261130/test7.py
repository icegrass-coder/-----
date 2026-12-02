# ============================================================
# test7.py —— test6 的「规范版」对照
#
# 和 test6 的四个关键区别：
#   1. 工具用 @tool 装饰：函数名 + 类型注解 + docstring 自动变成"工具说明书"
#      （test6 是手打一段 tools 字符串塞进 prompt）
#   2. 用 model.bind_tools() 让模型原生返回 tool_calls
#      （test6 是自己写 JSON 格式约束 + JsonOutputParser 手工解析）
#   3. 工具结果用 ToolMessage 回传，并带 tool_call_id
#      （test6 用的是 HumanMessage，属于简化模拟）
#   4. get_weather 是真的联网查询（Open-Meteo，免费且无需 API key）
#
# 但"模型只做决策、代码负责执行"这个本质和 test6 完全一样。
# ============================================================

import requests

# @tool：把普通 Python 函数包装成 LangChain 工具
from langchain_core.tools import tool

# HumanMessage：用户消息；ToolMessage：工具执行结果（必须带 tool_call_id）
from langchain_core.messages import HumanMessage, ToolMessage

from langchain_ollama import ChatOllama

# 两个公开接口：都是免费、免 API key（Open-Meteo 系列的公益服务）
GEO_URL = "https://geocoding-api.open-meteo.com/v1/search"   # 城市名 → 经纬度
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"      # 经纬度 → 实时天气

# WMO 标准天气代码 → 中文描述（API 返回的是数字代码，只列常用的）
WEATHER_CODE = {
    0: "晴", 1: "大致晴朗", 2: "局部多云", 3: "阴",
    45: "雾", 48: "雾凇",
    51: "小毛毛雨", 53: "毛毛雨", 55: "大毛毛雨",
    61: "小雨", 63: "中雨", 65: "大雨",
    71: "小雪", 73: "中雪", 75: "大雪",
    80: "阵雨", 81: "强阵雨", 82: "暴雨",
    95: "雷暴", 96: "雷暴伴小冰雹", 99: "雷暴伴大冰雹",
}


# ============================================================
# 模块一：真实工具（@tool 装饰器）
# 装饰之后 get_weather 不再是普通函数，而是一个 BaseTool 对象：
#   - get_weather.name        -> "get_weather"
#   - get_weather.description  -> docstring 的内容
#   - get_weather.args_schema  -> 由类型注解 city: str 自动生成的参数 schema
# 这三样会被 bind_tools 自动发给模型，取代 test6 里手写的 tools 字符串
# ============================================================
@tool
def get_weather(city: str) -> str:
    """查询指定城市的实时天气。

    Args:
        city: 城市中文名，例如"北京"、"上海"。
    """
    # 第一步：城市名 → 经纬度（Open-Meteo 的 geocoding 接口）
    geo = requests.get(
        GEO_URL,
        params={"name": city, "count": 1, "language": "zh", "format": "json"},
        timeout=15,
    ).json()
    if not geo.get("results"):
        return f"未找到城市：{city}"
    loc = geo["results"][0]

    # 第二步：经纬度 → 当前天气（真实网络请求）
    data = requests.get(
        FORECAST_URL,
        params={
            "latitude": loc["latitude"],
            "longitude": loc["longitude"],
            "current": "temperature_2m,relative_humidity_2m,weather_code,wind_speed_10m",
            "timezone": "auto",
        },
        timeout=15,
    ).json()
    cur = data["current"]
    desc = WEATHER_CODE.get(cur["weather_code"], f"天气代码{cur['weather_code']}")

    # 返回给模型的是一段结构化文字，模型据此组织自然语言回复
    return (
        f"{loc['name']}（{loc.get('country', '')}）当前天气：{desc}，"
        f"气温 {cur['temperature_2m']}°C，"
        f"相对湿度 {cur['relative_humidity_2m']}%，"
        f"风速 {cur['wind_speed_10m']} km/h，"
        f"观测时间 {cur['time']}"
    )


# ============================================================
# 模块二：模型 + 绑定工具
# bind_tools 会把工具的 name / description / 参数 schema 一起发给 Ollama，
# 模型如果支持 function calling，就会返回结构化的 tool_calls
# ============================================================
model = ChatOllama(model="qwen3.5:4b", base_url="http://127.0.0.1:11434")
model_with_tools = model.bind_tools([get_weather])


# ============================================================
# 模块三：第一轮 —— 模型决定要不要调工具、调哪个、参数填什么
# ============================================================
messages = [HumanMessage(content="北京现在天气怎么样？")]

ai_msg = model_with_tools.invoke(messages)

print("① 模型的决策 tool_calls：", ai_msg.tool_calls)
print("   （注意：这里只有'调用意图'，天气还没查，模型自己也还不知道）")

# 把模型的这条回复也放进对话（后续 ToolMessage 要对应它的 tool_call_id）
messages.append(ai_msg)


# ============================================================
# 模块四：外部代码真正执行工具（这一步才联网）
# test6 是 if/elif 手写分支；这里因为 tool_calls 是标准结构，可以循环处理
# ============================================================
for call in ai_msg.tool_calls:
    print(f"② 准备执行：{call['name']}，参数 {call['args']}")

    content = get_weather.invoke(call["args"])   # ← 真正发起 HTTP 请求
    print(f"③ 工具返回：{content}")

    # ToolMessage 必须带 tool_call_id，模型靠它把结果和上面的调用对上
    messages.append(ToolMessage(content=str(content), tool_call_id=call["id"]))


# ============================================================
# 模块五：第二轮 —— 把工具结果交给模型，生成给用户的自然语言回答
# ============================================================
final_msg = model_with_tools.invoke(messages)

print("④ 最终回复：", final_msg.content)
