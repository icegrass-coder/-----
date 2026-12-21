import json
import os
from tarfile import data_filter
import requests
from dotenv import load_dotenv
from urllib3.util import url

import  uuid

load_dotenv()

UNID_APP_ID = os.getenv("DINGDING_ID")
UNID_APP_SECRET = os.getenv("DINGDING_SECRET")


def get_acctoken():

    url = "https://api.dingtalk.com/v1.0/oauth2/accessToken"

    header = {
        "Content-Type":"application/json"

    }

    json_data = {
        "appKey" : UNID_APP_ID,
        "appSecret" : UNID_APP_SECRET
           }

    return requests.post(url=url,json=json_data,headers=header).json()


def get_unid(userid,accessToken):

    url = "https://oapi.dingtalk.com/topapi/v2/user/get"

    header = {
        "Content-Type":"application/x-www-form-urlencoded;charset=utf-8"
        
    }

    data = {
        "userid":userid,
        "access_token":accessToken
    }

    return requests.post(url=url,data=data,headers=header).json()



def creat_task(unionId,accessToken):

    url = f'https://api.dingtalk.com/v1.0/todo/users/{unionId}/tasks'
    
    header = {
        "x-acs-dingtalk-access-token":accessToken,
        "Content-Type":"application/json"
    }


    data = {
  "subject" : "接入钉钉待办2",
  "description" : "应用可以调用该接口发起一个钉钉待办任务",
  "detailUrl" : {
    "appUrl" : "https://www.dingtalk.com",
    "pcUrl" : "https://www.dingtalk.com"
  }}
    res = requests.post(url=url,headers=header,json=data)


    return res




if __name__ =="__main__":
    accessToken = get_acctoken().get("accessToken")

    unid = get_unid("01374841151421446344",accessToken).get("result").get("unionid")


    res = creat_task(unid,accessToken)

    print(res.status_code)

    print(res.json())