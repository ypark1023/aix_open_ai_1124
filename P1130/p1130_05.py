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

ingredients = input('해외 여행지 입력>> ').strip()
arr = ingredients.split(',')

if len(arr) < 1:
    print('1개 이상 입력 필수')
else: 
    try:
        print('API 연결을 시작합니다.')
        # response
        stream = client.responses.create(
            model='gpt-5.6',
            instructions="""
                당신은 20년차 여행 전문가입니다.
                여행지에 해당되는 관광 코스와 일정을 설계해주세요.
                [여행지], [여행코스], [여행지 설명], [여행 일정]을 제안해주세요
                """,
            input=f'목적지 {ingredients}으로 아이디어 제안해주세요',
            max_output_tokens=1000,
            stream=True,
        )

        # stream 이벤트 필드 사용
        for event in stream:
            if event.type == 'response.output_text.delta':
                if first_delta_at is None :
                    first_delta_at = time.perf_counter()
                pieces.append(event.delta)
                print(event.delta, end='', flush=True)
            elif event.type == 'response.completed':
                completed_response = event.response

            
        # # API 응답 텍스트 추출
        # result = stream.output_text.strip()

        # if not result:
        #     raise RuntimeError('api 응답에 표시할 텍스트 없음')
        # print('-' * 40)
        # print(result)
    
    except openai.APIConnectionError as error:
        print(f'api 연결에러 확인 요망: {error}')

    except openai.RateLimitError as error:
        print(f'api 요청한도 확인 요망: {error}')

    except openai.APIError as error:
        print(f'api 요청 실패: {error}')


# 끝나는 시간
finished_at = time.perf_counter()

# 완료정보 받지 못햇을 때 에러
if completed_response is None:
    raise RuntimeError('response.completed 이벤트를 받지 못함')


# pieces에 lsit 저장된 정보 1개 text 파일로 저장
full_text = ''.join(pieces)

if not full_text.strip():
        raise RuntimeError('수집한 데이터 없음')


print()
print(f'최초 응답 소요 시간: {first_delta_at-started_at:.2f}초')
print(f'전체 응답 소요 시간: {finished_at-started_at:.2f}초')
