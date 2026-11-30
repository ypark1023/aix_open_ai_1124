import os
from pathlib import Path
from dotenv import load_dotenv
from openai import OpenAI
import openai
from module import add, minus
import time

#.env 파일 불러오기
load_dotenv()
open_ai_key = os.getenv('open_ai_key')
# print('OpenAI Key: ',open_ai_key)

# open ai 클라이언트 연결
client = OpenAI(api_key=open_ai_key)

# 시작하는 시간
started_at = time.perf_counter()

# 실시간 스트리밍 하기 위한 변수 사용
# 스트리밍은 전체 답변이 완성될 때까지 기다리지 않고, 생성되는 텍스트를 순차적으로 전달받는 방식


first_delta_at = None
pieces = []      # pieces:list[str] = []   # 들어갈 타입 설명
completed_response = None


ASSISTANT_INSTRUCTIONS = (
    """당신은 요리 전문가입니다. 재료를 보고 [요리 제목], [요리 순서], [대체 재료]를 알려주세요"""
)



def creat_turn(user_input:str,previous_id:str|None):
    request_options:dict[str,object] = {
            'model':'gpt-5.6',
            'instructions':ASSISTANT_INSTRUCTIONS,
            'input':user_input,
            'max_output_tokens':600,
    }
    if previous_id is not None:
        request_options['previous_response_id'] = previous_id

    try:
        response = client.responses.create(**request_options)
    except Exception as e:
        print('에러 코드: ',e)

    if not response.out_text.strip():
        raise RuntimeError('응답 없음')
    
    return response