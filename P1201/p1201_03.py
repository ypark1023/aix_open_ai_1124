import os
import sys
import time
from dotenv import load_dotenv
from openai import OpenAI
from pydantic import BaseModel, Field


# .env에서 API 키 불러오기
load_dotenv()
api_key = os.getenv("open_ai_key")
client = OpenAI(api_key=api_key)


##################
## pydantic 구조화된 답변 받기

class Activity(BaseModel):
    """활동 정보 모델 구조화"""
    title: str = Field(description="활동 이름")
    duration: int = Field(ge=5, le=30, description="활동 소요 시간(분)")
    material: list[str] = Field(description="준비물 목록")
    steps: list[str] = Field(
        min_length=2,
        max_length=4,
        description="순서대로 수행할 2~4개의 활동 단계")
    safety_notes: str = Field(description="활동 안전 주의사항")


class LessonPlan(BaseModel):
    """학습 모델 구조화"""
    grade: str = Field(description="학습 학년")
    topic: str = Field(description="학습 주제")
    objective: str = Field(description="학습 목표")
    activities: list[Activity] = Field(
        min_length=2,
        max_length=2,
        description="2개의 활동으로 구성된 학습 계획")
    exit_ticket: str = Field(description="학습 종료 후 확인 질문")


##################
## moderation 체크: 부적절한 입력 내용 있는지 확인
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



##################
## 데이터 입력 - 모더레이션 체크 포함
def read_safe_request(prompt: str) -> str:
    """사용자 입력을 받아 모더레이션 체크 후 안전한 입력만 반환"""
    while True:
        user_input = input(prompt).strip()
        if not user_input:
            raise ValueError("입력값이 비어있음, 다시 입력 바람")

        if is_flagged(user_input):
            # raise ValueError("부적절한 입력값, 다시 입력 바람")
            # raise SystemExit(0)
            raise SystemExit("부적절한 입력값, 프로그램 종료")
        
        return user_input


##################
## 모델 요청
try:
    first_request = read_safe_request(
        "첫번째 학년과 수업 주제를 입력 (예: 2학년, 비눗방울 수업) >>")

    print('첫 번째 입력내용 안전검사 완료')


except Exception as e:
    raise RuntimeError(f"API 요청 중 오류 발생: {e}") from e

##################

# 캐시 : 검색에서 고정 접두사
# 기업의 정책, 업무지침, 매뉴얼 등 고정
CACHE_POLICY_LINE = ("""
    학습 목표와 활동은 직접 연결하고, 학생이 관찰 가능한 행동으로 목표를 작성합니다.
    활동은 도입, 탐구, 공유, 정리의 흐름을 따르며 학습자 수준과 수업 시간을 고려합니다.
    준비물은 학교에서 쉽게 구할 수 있는 것으로 제한하고 개인정보, 저작권, 신체 안전을 함께 점검합니다.
    교사는 결과를 그대로 사용하지 않고 학급 상황에 맞게 검토합니다.
    """
)

# CACHE_REFERENCE_LINE = ""
# for index in range(1,26):
#     CACHE_REFERENCE_LINE += f'공통설계기준: {index:02d}:{CACHE_POLICY_LINE}'
CACHE_REFERENCE_LINE = "\n".join(
f"공통설계기준 {index:02d}: {CACHE_POLICY_LINE}"
for index in range(1, 26)
)

DEVELOPER_GUIDE = """
    당신은 학교 수업 설계 전문가입니다.
    반드시 LessonPlan 스키마를 따르고 정확히 두 개의 활동을 작성합니다.
    각 활동은 5분 이상 30분 이하이며, 전체 활동 시간은 가능하면 45분 이내로 구성합니다.
    입력과 관련 없는 정보를 임의로 만들지 말고 교육적으로 안전한 대안을 제시합니다.
    공통 수업 설계 참고 자료는 앞선 system 메시지를 따릅니다.
    """.strip()

CACHE_KEY = 'lesson_plan_v1'    # 임의로 지정



##################
## api 전달할 데이터 구성

def build_cached_input(user_input: str) -> list[dict[str,object]]:
    """사용자 입력과 고정 접두사, 참고자료를 합쳐서 API 전달용 데이터 구성"""

    return [
        {"type": "message", "role": "system", "content": CACHE_REFERENCE_LINE},
        {"type": "message", "role": "developer", "content": DEVELOPER_GUIDE},
        {"type": "message", "role": "user", "content": user_input},
    ]


def create_lesson_plan(user_input: str, previous_id: str | None = None) -> LessonPlan:
    """사용자 입력을 기반으로 학습 계획을 생성하고 구조화된 LessonPlan 객체를 반환"""

    request_options = {
        "model": "gpt-5.6",
        "instructions": "당신은 학교 수업 설계 전문가입니다. 입력된 학년과 주제에 맞는 학습 계획을 작성하세요.",
        "text_format": LessonPlan,
        "input": build_cached_input(user_input),
        "max_output_tokens": 1000,
        "prompt_cache_key": CACHE_KEY,
    }

    if previous_id is not None:
        request_options["previous_response_id"] = previous_id

    try:
        response = client.responses.parse(**request_options)
        lesson_plan = response.output_parsed

        if lesson_plan is None:
            raise RuntimeError("응답에서 구조화된 학습 계획을 찾지 못했습니다.")

    except Exception as e:
        raise RuntimeError(f"API 요청 중 오류 발생: {e}") from e

    return lesson_plan



###################
def print_lesson_plan(lesson_plan: LessonPlan) -> None:
    """LessonPlan 객체를 보기 좋게 출력"""
    print("\n=== 학습 계획 ===")
    # print(f"라벨: {label}")
    print(f"학년: {lesson_plan.grade}")
    print(f"주제: {lesson_plan.topic}")
    print(f"목표: {lesson_plan.objective}\n")

    for idx, activity in enumerate(lesson_plan.activities, start=1):
        print(f"--- 활동 {idx} ---")
        print(f"제목: {activity.title}")
        print(f"소요 시간: {activity.duration}분")
        print(f"준비물: {', '.join(activity.material)}")
        print("단계:")
        for step_idx, step in enumerate(activity.steps, start=1):
            print(f"  {step_idx}. {step}")
        print(f"안전 주의사항: {activity.safety_notes}\n")

    print(f"학습 종료 후 확인 질문: {lesson_plan.exit_ticket}\n")


###################
def get_cached_metrics(response) -> tuple[str, object]:
    """응답에서 캐시 관련 메트릭을 추출"""

    input_details = getattr(response.usage, "input_token_details", None)
    if input_details is None:
        raise RuntimeError("응답에서 input_token_details를 찾지 못했습니다.")

    cached_tokens = getattr(input_details, "cached_tokens", 0) or 0
    cached_write_tokens = getattr(input_details, "cached_write_tokens", 0) or 0
    return cached_tokens, cached_write_tokens


##################
try:
    lesson_plan = create_lesson_plan(first_request)
    print_lesson_plan(lesson_plan)

except Exception as e:
    raise RuntimeError(f"학습 계획 생성 중 오류 발생: {e}") from e


first_cached_tokens, first_cache_write_tokens = get_cached_metrics(lesson_plan)

print()
print('[ 첫번째 요청 캐시 사용량 ]')
print(f'캐시 읽기 토큰 : {first_cached_tokens}')
print(f'캐시 쓰기 토큰 : {first_cache_write_tokens}')


###################
# 두 번째 요청 보내기
try:
    second_request = read_safe_request(
        "두 번째 학년과 수업 주제를 입력 (예: 3학년, 로봇 만들기) >>")

    print('두 번째 입력내용 안전검사 완료')

    lesson_plan_2 = create_lesson_plan(second_request, previous_id=lesson_plan.response_id)
    print_lesson_plan(lesson_plan_2)

except Exception as e:
    raise RuntimeError(f"두 번째 학습 계획 생성 중 오류 발생: {e}") from e


# 화면 출력
second_cached_tokens, second_cache_write_tokens = get_cached_metrics(lesson_plan_2)

print()
print('[ 두번째 요청 캐시 사용량 ]')
print(f'캐시 읽기 토큰 : {second_cached_tokens}')
print(f'캐시 쓰기 토큰 : {second_cache_write_tokens}')