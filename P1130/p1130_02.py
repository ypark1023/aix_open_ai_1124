import os
from pathlib import Path
from dotenv import load_dotenv
from openai import OpenAI
import openai

#.env 파일 불러오기
load_dotenv()
open_ai_key = os.getenv('open_ai_key')
print('OpenAI Key: ',open_ai_key)


# open ai 클라이언트 연결
client = OpenAI(api_key=open_ai_key)

message = input('탐색할 주식 종목: ')

try:
    print('API 연결을 시작합니다.')

    response = client.responses.create(
        model='gpt-5.6',
        instructions="""
            당신은 20년차 주식 전문가입니다.
            해당 주식 종목에 대해서 분석해주세요.
            [오늘 주가 현황], [향후 1개월 전망], [향후 1년 전망].
            """,
        input=f'{message}에 대해 분석해주세요',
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