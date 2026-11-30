import os
from pathlib import Path
from dotenv import load_dotenv
from openai import OpenAI
import openai
from module import add, minus
import time

# 모듈 연결
# add()
# minus()
# module.add()
# module.minus()


#.env 파일 불러오기
load_dotenv()
open_ai_key = os.getenv('open_ai_key')
print('OpenAI Key: ',open_ai_key)


# open ai 클라이언트 연결
client = OpenAI(api_key=open_ai_key)

# 시작하는 시간
started_at = time.perf_counter()

message = input('냉장고 속 재료 입력(2개 이상 쉼표 구분): ').strip()
m_arr = message.split(',')

if len(m_arr) < 2:
    print('2개 이상 입력 필수')
else: 
    try:
        print('API 연결을 시작합니다.')

        response = client.responses.create(
            model='gpt-5.6',
            instructions="""
                당신은 20년차 요리사입니다.
                냉장고 속 재료를 활용해서 집에서 간단하게 따라할 수 있는 레시피를 제안해주세요.
                
                """,
            input=f'{message}으로 레시피 제안해주세요',
            max_output_tokens=1000,
        )
        # API 응답 텍스트 추출
        result = response.output_text.strip()

        if not result:
            raise RuntimeError('api 응답에 표시할 텍스트 없음')
        print('-' * 40)
        print(result)
    
    except openai.APIConnectionError as error:
        print(f'api 연결에러 확인 요망: {error}')

    except openai.RateLimitError as error:
        print(f'api 요청한도 확인 요망: {error}')

    except openai.APIError as error:
        print(f'api 요청 실패: {error}')


# 끝나는 시간
finished_at = time.perf_counter()

# 소요시간 계산
print(f'답변 소요 시간: {finished_at-started_at:.2f}초')