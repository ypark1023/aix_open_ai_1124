import os
from pathlib import Path
from dotenv import load_dotenv
from openai import OpenAI
import openai
from module import add, minus
import time

# 데이터 분석 프로젝트 기획에 따른 단계별 추천 프로그램 구현
# [데이터분석 프로젝트 아이디어], [아이디어 기획의도], [아이디어 4P 분석], [아이디어 실행방안]

#.env 파일 불러오기
load_dotenv()
open_ai_key = os.getenv('open_ai_key')
# print('OpenAI Key: ',open_ai_key)


# open ai 클라이언트 연결
client = OpenAI(api_key=open_ai_key)

# 시작하는 시간
started_at = time.perf_counter()

message = input('기획하고픈 프로젝트 아이템 입력: ').strip()
m_arr = message.split(',')

if len(m_arr) < 1:
    print('1개 이상 입력 필수')
else: 
    try:
        print('API 연결을 시작합니다.')

        response = client.responses.create(
            model='gpt-5.6',
            instructions="""
                당신은 20년차 기획자입니다.
                데이터 분석을 기반으로 웹 서비스를 개발하고자 할 때 단계별 추천 프로그램 구현해주세요.
                단계는 각각 [데이터분석 프로젝트 아이디어], [아이디어 기획의도], [아이디어 4P 분석], [아이디어 실행방안]입니다.
                """,
            input=f'{message}으로 아이디어 제안해주세요',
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