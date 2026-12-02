# 여행지 검색
# 여행지 입력하면 [여행 테마], [여행 기간], [교통편], [여행 일정 및 순서], [이동 스케줄], [식사 장소], [숙소]
# Pydantic 모델을 사용하여 여행 계획을 생성하고, 캐시를 활용하여 효율적인 API 호출, 모더레이션도 포함
#------------------------


import os
import sys
import time
from dotenv import load_dotenv
from openai import OpenAI
from pydantic import BaseModel, Field

# OpenAI API 키를 .env 파일에서 불러오기
load_dotenv()
api_key = os.getenv("open_ai_key")
client = OpenAI(api_key=api_key)

#------------------------
## pydantic 구조화된 답변 받기


class TravelPartner(BaseModel):
    """여행 동반자 모델 구조화"""
    relationship: str = Field(description="동반자와의 관계")
    preferences: list[str] = Field(
        min_length=1,
        max_length=3,
        description="동반자의 여행 선호 사항"
    )
    exit_ticket: str = Field(description="여행 추천 후 확인 질문")


class TravelPlan(BaseModel):
    """여행 계획 모델 구조화"""
    theme: str = Field(description="여행 테마")
    duration: str = Field(description="여행 기간")
    transportation: str = Field(description="교통편")
    itinerary: list[str] = Field(
        min_length=2,
        max_length=4,
        description="여행 일정 및 순서"
    )
    travel_schedule: list[str] = Field(
        min_length=2,
        max_length=4,
        description="이동 스케줄"
    )
    dining_places: list[str] = Field(
        min_length=1,
        max_length=3,
        description="식사 장소"
    )
    accommodation: str = Field(description="숙소")
    partner: list[TravelPartner] = Field(description="여행 동반자 정보")


#------------------------
## moderation 체크

def is_flagged(text: str) -> bool:
    """텍스트가 부적절한지 여부를 판단"""
    request_options = {
        "model": "omni-moderation-latest",
        "input": text,
    }
    try:
        moderation_response = client.moderations.create(**request_options)
        flagged = moderation_response.results[0].flagged    
    except Exception as e:
        raise RuntimeError(f"모더레이션 요청 중 오류 발생: {e}") from e

    return moderation_response.results[0].flagged



#------------------------
## 질문 입력 - 모더레이션 체크 포함

def read_safe_request(prompt: str) -> str:
    """사용자 입력을 받아 모더레이션 체크 후 안전한 입력만 반환"""
    while True:
        user_input = input(prompt).strip()
        if not user_input:
            raise ValueError("입력값이 비어있음, 다시 입력 바람")

        if is_flagged(user_input):
            raise ValueError("부적절한 입력값, 다시 입력 바람")
        
        return user_input


#------------------------
## 모델 요청 - 첫 번째 질문

try: 
    first_request = read_safe_request(
        "첫번째 여행지와 여행 동반자 정보를 입력 (예: 제주도, 친구) >>")

    print('첫 번째 입력내용 안전검사 완료')

except Exception as e:
    raise RuntimeError(f"API 요청 중 오류 발생: {e}") from e


#------------------------
# 캐시 : 검색에서 고정 접두사
# 정책, 업무지침, 매뉴얼 등 고정 사항
CACHE_POLICY_LINE = """
여행 일정은 입력된 여행 기간, 동행자, 출발지, 교통수단, 예산과 선호를 우선 반영합니다.
하루 이동 동선은 불필요한 왕복을 줄이고, 실제 이동 시간과 식사·휴식 시간을 고려해 구성합니다.
일정은 무리하게 채우지 말고, 이동 지연이나 현장 대기를 고려한 여유 시간을 둡니다.
운영 시간, 휴무일, 요금, 예약 가능 여부처럼 바뀔 수 있는 정보는 확정된 사실처럼 단정하지 않습니다.
정보가 부족하면 필요한 가정을 밝혀 제안하고, 날씨나 휴관에 대비한 대체 일정을 함께 고려합니다.
"""

CACHE_REFERENCE_LINE = "\n".join(
    f"국내 여행 설계 기준 {index:02d}: {CACHE_POLICY_LINE}"
    for index in range(1, 26)
)

DEVELOPER_GUIDE = """
당신은 국내 여행 코스를 설계하는 여행 전문가입니다.
입력된 여행지, 기간, 출발지, 동행자, 교통수단, 예산과 선호를 바탕으로 일정을 작성합니다.
여행 정보가 일부 빠져 있어도 계획을 제안하되, 필요한 가정은 답변에 밝혀주세요.
여행지별 방문 순서와 이동 경로를 제안하고, 이동 시간과 식사·휴식 시간을 고려하세요.
맛집과 숙소는 추천 이유를 간단히 설명하고, 가격이나 운영 정보가 바뀔 수 있다면 확인이 필요하다고 안내하세요.
답변은 여행 개요, 날짜별 일정, 이동 경로, 식사 추천, 숙소 추천, 확인할 사항과 대체 일정으로 구성합니다.
국내 여행 설계 참고 자료는 앞선 system 메시지를 따릅니다.
""".strip()

CACHE_KEY = 'travel_plan_v1'    # 임의로 지정



#------------------------
## 모델 요청 - 첫 번째 질문

def build_cached_request(user_input: str) -> list[dict]:
    """사용자 입력과 고정 접두사, 참고자료를 합쳐서 API 전달용 데이터 구성"""
    return [
        {"type": "message", "role": "system", "content": CACHE_REFERENCE_LINE},
        {"type": "message", "role": "developer", "content": DEVELOPER_GUIDE},
        {"type": "message", "role": "user", "content": user_input},
    ]


def create_travel_plan(user_input: str) -> tuple[TravelPlan, object]:
    """여행 계획과 API 응답 객체를 반환합니다."""

    request_options = {
        "model": "gpt-5.6",
        "instructions": DEVELOPER_GUIDE,
        "text_format": TravelPlan,
        "input": build_cached_request(user_input),
        "max_output_tokens": 2000,
        "prompt_cache_key": CACHE_KEY,
    }

    try:
        # create()가 아니라 parse()를 사용합니다.
        # stream=True는 제거합니다.
        response = client.responses.parse(**request_options)
        travel_plan = response.output_parsed

        if travel_plan is None:
            raise RuntimeError("API 응답에서 TravelPlan 객체를 추출하지 못했습니다.")

        return travel_plan, response

    except Exception as e:
        raise RuntimeError(f"API 요청 중 오류 발생: {e}") from e


#------------------------
## 데이터 출력 형식

def print_travel_plan(travel_plan: TravelPlan) -> None:
    """TravelPlan 객체를 보기 좋게 출력"""
    print("\n=== 여행 계획 ===")
    print(f"여행 테마: {travel_plan.theme}")
    print(f"여행 기간: {travel_plan.duration}")
    print(f"교통편: {travel_plan.transportation}")
    print("여행 일정 및 순서:")
    for day, activity in enumerate(travel_plan.itinerary, start=1):
        print(f"  Day {day}: {activity}")
    print("이동 스케줄:")
    for schedule in travel_plan.travel_schedule:
        print(f"  - {schedule}")
    print("식사 장소:")
    for place in travel_plan.dining_places:
        print(f"  - {place}")
    print(f"숙소: {travel_plan.accommodation}")
    print("여행 동반자 정보:")
    for partner in travel_plan.partner:
        print(f"  관계: {partner.relationship}")
        print(f"  선호 사항: {', '.join(partner.preferences)}")
        print(f"  확인 질문: {partner.exit_ticket}")


#------------------------
## 캐시 관련 메트릭 출력

def get_cached_metrics(response) -> tuple[int, int]:
    """응답에서 캐시 관련 메트릭을 추출합니다."""

    usage = getattr(response, "usage", None)
    input_details = getattr(usage, "input_tokens_details", None)

    if input_details is None:
        raise RuntimeError("응답에서 input_tokens_details를 찾지 못했습니다.")

    cached_tokens = getattr(input_details, "cached_tokens", 0) or 0
    cache_write_tokens = getattr(input_details, "cache_write_tokens", 0) or 0

    return cached_tokens, cache_write_tokens

#------------------------
## 프로그램 작동

try:
    travel_plan_1, response_1 = create_travel_plan(first_request)
    print_travel_plan(travel_plan_1)

except Exception as e:
    raise RuntimeError(f"첫 번째 여행 계획 생성 중 오류 발생: {e}") from e


first_cached_tokens, first_cache_write_tokens = get_cached_metrics(response_1)

print()
print('[ 첫 번째 요청 캐시 사용량 ]')
print(f"  캐시 토큰 수: {first_cached_tokens}")
print(f"  캐시 기록 토큰 수: {first_cache_write_tokens}")


#------------------------
## 두 번째 질문 보내기
try:
    second_request = read_safe_request(
        "두번째 여행지와 여행 동반자 정보를 입력 (예: 부산, 가족) >>")

    print('두 번째 입력내용 안전검사 완료')

    second_travel_plan, response_2 = create_travel_plan(second_request)
    print_travel_plan(second_travel_plan)

except Exception as e:
    raise RuntimeError(f"두 번째 여행 계획 생성 중 오류 발생: {e}") from e

second_cached_tokens, second_cache_write_tokens = get_cached_metrics(response_2)

print()
print('[ 두 번째 요청 캐시 사용량 ]')
print(f"  캐시 토큰 수: {second_cached_tokens}")
print(f"  캐시 기록 토큰 수: {second_cache_write_tokens}")

