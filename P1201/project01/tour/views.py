import logging
import os
from pathlib import Path

from dotenv import load_dotenv
from django.http import JsonResponse
from django.shortcuts import redirect, render
from openai import OpenAI, OpenAIError
from pydantic import BaseModel, Field, ValidationError


logger = logging.getLogger(__name__)


# --------------------------------------------------
# 환경 변수와 OpenAI 클라이언트
# --------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent.parent
env_file = BASE_DIR / ".env"

load_dotenv(env_file)
api_key = os.getenv("open_ai_key")

# 클라이언트는 파일 상단에서 한 번만 생성합니다.
openai_client = OpenAI(api_key=api_key) if api_key else None


def get_openai_client():
    if openai_client is None:
        raise RuntimeError(f".env에서 OpenAI API 키를 찾지 못했습니다: {env_file}")
    return openai_client


# --------------------------------------------------
# 구조화된 여행 계획 응답 모델
# --------------------------------------------------

class TravelPartner(BaseModel):
    relationship: str = Field(description="입력된 여행 동반자와의 관계")
    preferences: list[str] = Field(
        min_length=1,
        max_length=3,
        description="동반자 유형을 고려한 여행 제안 사항. 실제 선호라고 단정하지 않음",
    )
    exit_ticket: str = Field(description="여행 계획을 구체화하기 위한 확인 질문")


class TravelPlan(BaseModel):
    theme: str = Field(description="여행 테마")
    duration: str = Field(description="여행 기간")
    transportation: str = Field(description="주요 교통편")
    itinerary: list[str] = Field(
        min_length=2,
        max_length=4,
        description="날짜별 여행 일정과 방문 순서",
    )
    travel_schedule: list[str] = Field(
        min_length=2,
        max_length=4,
        description="장소 사이 이동 스케줄",
    )
    dining_places: list[str] = Field(
        min_length=1,
        max_length=3,
        description="식사 장소 또는 지역 음식 추천",
    )
    accommodation: str = Field(description="숙소 추천")
    partner: list[TravelPartner] = Field(
        min_length=1,
        max_length=1,
        description="입력된 여행 동반자 정보와 고려사항",
    )


# --------------------------------------------------
# 고정 지침과 프롬프트 캐시 설정
# --------------------------------------------------

CACHE_POLICY_LINE = """
여행 기간은 별도 입력이 없으면 1박 2일로 계획합니다.
동행자는 사용자가 입력한 목적지와 동반자 유형만 반영합니다.
출발지, 예산, 날짜, 개인 취향은 입력되지 않았다면 임의로 사실처럼 만들지 않습니다.
기차와 대중교통을 우선 고려하고, 실제 이동 시간을 감안해 무리하지 않는 동선을 제안합니다.
운영 시간, 휴무일, 가격, 예약 가능 여부처럼 변할 수 있는 정보는 확인이 필요하다고 안내합니다.
동반자의 구체적인 선호가 입력되지 않았다면 일반적인 고려사항으로 제안하고 실제 취향처럼 단정하지 않습니다.
"""

CACHE_REFERENCE_LINE = "\n".join(
    f"국내 여행 설계 기준 {index:02d}: {CACHE_POLICY_LINE}"
    for index in range(1, 26)
)

DEVELOPER_GUIDE = """
당신은 국내 여행 코스를 설계하는 여행 전문가입니다.
사용자 입력에는 여행지와 여행 파트너 유형이 포함됩니다.
별도 입력이 없으므로 여행 기간은 1박 2일, 교통편은 기차와 대중교통을 기준으로 계획합니다.
출발지, 날짜, 예산, 개인 취향을 임의로 지어내지 말고 필요한 가정은 밝혀주세요.
itinerary에는 1일 차와 2일 차의 방문 순서를 작성하세요.
travel_schedule에는 장소 사이 이동 방법과 예상 소요 시간을 작성하되, 확인되지 않은 열차 출발 시각은 만들어내지 마세요.
맛집과 숙소는 추천 이유를 간단히 설명하고, 운영 정보나 가격은 방문 전에 확인하도록 안내하세요.
동반자 선호가 입력되지 않았다면 preferences에는 동반자 유형을 고려한 제안을 작성하세요.
모든 답변은 한국어로 작성하고 반드시 TravelPlan 구조를 따르세요.
앞선 system 메시지의 국내 여행 설계 기준을 따르세요.
""".strip()

CACHE_KEY = "travel_plan_v1"


# --------------------------------------------------
# 모더레이션
# --------------------------------------------------

def is_flagged(text: str) -> bool:
    moderation = get_openai_client().moderations.create(
        model="omni-moderation-latest",
        input=text,
    )
    return moderation.results[0].flagged


# --------------------------------------------------
# 여행 페이지
# --------------------------------------------------

def tour(request):

    # GET: 결과 페이지 렌더링
    if request.method == "GET":
        destination = request.GET.get("destination", "").strip()
        partner = request.GET.get("partner", "").strip()

        if not destination:
            return redirect("home")

        return render(
            request,
            "tour.html",
            {
                "destination": destination,
                "partner": partner or "미지정",
            },
        )

    # POST: AJAX 요청으로 여행 계획 생성
    if request.method == "POST":
        destination = request.POST.get("destination", "").strip()
        partner = request.POST.get("partner", "").strip() or "미지정"

        if not destination:
            return JsonResponse(
                {"error": "여행지를 입력해주세요."},
                status=400,
            )

        user_input = (
            f"여행지: {destination}\n"
            f"여행 파트너: {partner}"
        )

        try:
            if is_flagged(user_input):
                return JsonResponse(
                    {"error": "입력 내용을 확인해 주세요."},
                    status=400,
                )

            response = get_openai_client().responses.parse(
                model="gpt-5.6",
                instructions=DEVELOPER_GUIDE,
                text_format=TravelPlan,
                input=[
                    {
                        "type": "message",
                        "role": "system",
                        "content": CACHE_REFERENCE_LINE,
                    },
                    {
                        "type": "message",
                        "role": "user",
                        "content": user_input,
                    },
                ],
                max_output_tokens=3000,
                prompt_cache_key=CACHE_KEY,
            )

            travel_plan = response.output_parsed

            if travel_plan is None:
                return JsonResponse(
                    {"error": "구조화된 여행 계획을 받지 못했습니다."},
                    status=502,
                )

            # 현재 tour.html의 네 영역에 표시할 문자열을 만듭니다.
            schedule_lines = [
                f"여행 테마: {travel_plan.theme}",
                f"여행 기간: {travel_plan.duration}",
                f"교통편: {travel_plan.transportation}",
                "",
                "이동 스케줄:",
            ]
            schedule_lines.extend(
                f"- {item}" for item in travel_plan.travel_schedule
            )

            for travel_partner in travel_plan.partner:
                schedule_lines.extend([
                    "",
                    f"여행 파트너: {travel_partner.relationship}",
                    f"여행 고려사항: {', '.join(travel_partner.preferences)}",
                    f"추가 확인 질문: {travel_partner.exit_ticket}",
                ])

            schedule_text = "\n".join(schedule_lines)

            places_text = "\n".join(
                f"{index}. {place}"
                for index, place in enumerate(travel_plan.itinerary, start=1)
            )

            foods_text = "\n".join(travel_plan.dining_places)

            # 전체 구조화 결과도 보내되, 기존 JS가 쓰는 네 키도 포함합니다.
            payload = travel_plan.model_dump()
            payload.update({
                "schedule": schedule_text,
                "places": places_text,
                "hotels": travel_plan.accommodation,
                "foods": foods_text,
            })

            return JsonResponse(
                payload,
                json_dumps_params={"ensure_ascii": False},
            )

        except ValidationError:
            logger.exception("TravelPlan 구조화 응답 파싱 실패")
            return JsonResponse(
                {"error": "AI 응답을 여행 계획 형식으로 변환하지 못했습니다."},
                status=502,
            )

        except OpenAIError:
            logger.exception("OpenAI API 요청 실패")
            return JsonResponse(
                {"error": "여행 일정 생성 요청에 실패했습니다."},
                status=502,
            )

        except Exception:
            logger.exception("여행 일정 처리 실패")
            return JsonResponse(
                {"error": "여행 일정 처리 중 오류가 발생했습니다."},
                status=500,
            )

    return JsonResponse(
        {"error": "지원하지 않는 요청입니다."},
        status=405,
    )