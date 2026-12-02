import os
import time
import base64
from pathlib import Path
from urllib.parse import urlparse

from dotenv import load_dotenv
from openai import OpenAI
from pydantic import BaseModel, Field


# --------------------------------------------------
# 기본 설정

LAB_DIR = Path(__file__).resolve().parent
MODEL = "gpt-5.6"

ALLOWED_EFFORTS = {"low", "medium", "high"}
ALLOWED_DETAILS = {"auto", "low", "high", "original"}
MAX_IMAGE_BYTES = 10 * 1024 * 1024  # 로컬 이미지 최대 크기: 10MB


# .env 파일에서 API 키 불러오기
load_dotenv()
api_key = os.getenv("open_ai_key")

if not api_key:
    raise RuntimeError(
        ".env 파일에서 open_ai_key를 찾을 수 없습니다."
    )

client = OpenAI(api_key=api_key)


# --------------------------------------------------
# Pydantic 레시피 응답 형식

class RecipeSuggestion(BaseModel):
    dish_name: str = Field(description="추천 요리 이름")
    visible_ingredients: list[str] = Field(
        description="사진에서 확인되는 재료"
    )
    uncertain_ingredients: list[str] = Field(
        description="정확히 구분하기 어려운 재료와 그 이유"
    )
    reason_for_recipe: str = Field(
        description="사진 속 재료를 함께 사용하기 적합한 이유"
    )
    extra_ingredients: list[str] = Field(
        description="요리에 추가로 필요한 재료나 양념"
    )
    steps: list[str] = Field(
        min_length=3,
        max_length=7,
        description="순서대로 따라 할 요리 단계"
    )
    cooking_time_minutes: int = Field(
        ge=5,
        le=180,
        description="예상 조리 시간(분)"
    )
    safety_notes: list[str] = Field(
        description="조리할 때 필요한 식품 안전 주의사항"
    )


class ImageCheck(BaseModel):
    is_food_related: bool = Field(
        description="사진이 음식, 식재료, 음료 또는 조리된 음식인지 여부"
    )
    explanation: str = Field(
        description="음식 사진인지 판단한 이유"
    )


def check_food_image(image_source: str, detail: str) -> ImageCheck:
    """사진이 음식이나 식재료 사진인지 확인합니다."""

    response = client.responses.parse(
        model=MODEL,
        instructions=(
            "사진에 음식, 식재료, 음료 또는 조리된 음식이 있는지 판단합니다. "
            "음식과 무관한 풍경, 사람, 문서, 물건 사진이면 음식 사진이 아니라고 판단합니다. "
            "판단이 불확실하면 음식 사진이 아니라고 판단합니다."
        ),
        input=[
            {
                "role": "user",
                "content": [
                    {
                        "type": "input_text",
                        "text": "이 사진은 음식 또는 식재료 사진인가요?",
                    },
                    {
                        "type": "input_image",
                        "image_url": image_source,
                        "detail": detail,
                    },
                ],
            }
        ],
        text_format=ImageCheck,
        store=False,
    )

    result = response.output_parsed

    if result is None:
        raise RuntimeError("사진 확인 결과를 받지 못했습니다.")

    return result


# --------------------------------------------------
# 모델 지시문과 레시피 요청

SYSTEM_INSTRUCTIONS = """
당신은 음식 재료 사진을 분석하고 실용적인 레시피를 제안하는 요리 조교입니다.
여러 장의 사진은 한 요리에 사용할 재료들을 나누어 촬영한 것으로 보고,
사진 전체의 재료를 종합해 레시피를 제안합니다.

사진에서 확인되는 재료와 추정한 재료를 구분합니다.
확실하지 않은 재료는 확정하지 않고, 그 이유를 설명합니다.
사진에 없는 재료를 이미 가지고 있다고 가정하지 않습니다.
""".strip()


RECIPE_PROMPT = """
아래 사진들은 한 번의 요리에 사용할 재료를 여러 장 촬영한 것입니다.
각 사진을 따로 분석하지 말고, 모든 사진의 재료를 종합해 레시피 한 가지를 추천해 주세요.

- 여러 사진에 반복해서 나온 재료는 하나로 합쳐 주세요.
- 사진에서 확인되는 재료와 정확히 알기 어려운 재료를 구분해 주세요.
- 확인이 어려운 재료가 있어도 분석을 멈추지 말고, 보이는 재료로 가능한 요리를 제안해 주세요.
- 추가로 필요한 재료와 양념은 별도로 표시해 주세요.
- 기본적으로 2인분 기준으로 작성해 주세요.
- 조리 순서는 초보자도 따라 할 수 있게 구체적으로 작성해 주세요.
- 사진만으로 재료의 신선도나 안전성을 확정하지 마세요.
""".strip()


# --------------------------------------------------
# 입력값 검사

def validate_options(effort: str, detail: str) -> tuple[str, str]:
    """추론 수준과 이미지 세부 수준을 검사합니다."""

    normalized_effort = effort.strip().lower()
    normalized_detail = detail.strip().lower()

    if normalized_effort not in ALLOWED_EFFORTS:
        raise ValueError("추론 수준은 low, medium, high 중에서 선택해 주세요.")

    if normalized_detail not in ALLOWED_DETAILS:
        raise ValueError(
            "이미지 세부 수준은 auto, low, high, original 중에서 선택해 주세요."
        )

    return normalized_effort, normalized_detail


def validate_web_url(image_url: str) -> str:
    """입력한 URL의 기본 형식을 검사합니다."""

    cleaned_url = image_url.strip()

    if not cleaned_url:
        raise ValueError("이미지 URL을 입력해 주세요.")

    if any(character.isspace() for character in cleaned_url):
        raise ValueError("URL에는 공백을 포함할 수 없습니다.")

    parsed = urlparse(cleaned_url)

    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("http 또는 https로 시작하는 이미지 URL을 입력해 주세요.")

    return cleaned_url


def resolve_local_path(raw_path: str) -> Path:
    """상대 경로를 절대 경로로 바꾸고 파일 존재 여부를 확인합니다."""

    cleaned_path = raw_path.strip().strip('"').strip("'")

    if not cleaned_path:
        raise ValueError("이미지 파일 경로를 입력해 주세요.")

    candidate = Path(cleaned_path).expanduser()

    if not candidate.is_absolute():
        candidate = LAB_DIR / candidate

    candidate = candidate.resolve()

    if not candidate.exists():
        raise FileNotFoundError(f"파일을 찾을 수 없습니다: {candidate}")

    if not candidate.is_file():
        raise ValueError(f"입력한 경로가 파일이 아닙니다: {candidate}")

    return candidate


# --------------------------------------------------
# 로컬 이미지 파일 처리

def detect_image_mime(image_bytes: bytes) -> str:
    """파일의 실제 바이트 내용을 확인해 이미지 형식을 판별합니다."""

    if image_bytes.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"

    if image_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"

    if (
        len(image_bytes) >= 12
        and image_bytes.startswith(b"RIFF")
        and image_bytes[8:12] == b"WEBP"
    ):
        return "image/webp"

    raise ValueError(
        "지원하지 않는 이미지 형식입니다. JPG, PNG, WebP 파일을 사용해 주세요."
    )


def to_data_url(image_path: Path) -> str:
    """로컬 이미지 파일을 Base64 데이터 URL로 변환합니다."""

    image_size = image_path.stat().st_size

    if image_size == 0:
        raise ValueError("이미지 파일이 비어 있습니다.")

    if image_size > MAX_IMAGE_BYTES:
        raise ValueError("로컬 이미지 최대 크기는 10MB입니다.")

    image_bytes = image_path.read_bytes()
    mime_type = detect_image_mime(image_bytes)
    encoded = base64.b64encode(image_bytes).decode("ascii")

    return f"data:{mime_type};base64,{encoded}"


# --------------------------------------------------
# 응답 정보 추출

def extract_reasoning_tokens(response) -> int:
    """응답에서 추론 토큰 수를 가져옵니다."""

    usage = getattr(response, "usage", None)
    output_details = getattr(usage, "output_tokens_details", None)
    return getattr(output_details, "reasoning_tokens", 0) or 0


# --------------------------------------------------
# 여러 이미지를 함께 분석해 레시피 만들기

def create_recipe(
    image_sources: list[str],
    effort: str,
    detail: str,
) -> tuple[RecipeSuggestion, float, int]:
    """여러 재료 사진을 함께 분석해 구조화된 레시피를 반환합니다."""

    effort, detail = validate_options(effort, detail)

    if not image_sources:
        raise ValueError("재료 사진을 하나 이상 입력해 주세요.")

    content = [
        {
            "type": "input_text",
            "text": RECIPE_PROMPT,
        }
    ]

    # 사진들을 같은 요청의 content에 모두 추가합니다.
    for image_source in image_sources:
        content.append(
            {
                "type": "input_image",
                "image_url": image_source,
                "detail": detail,
            }
        )

    started_at = time.perf_counter()

    response = client.responses.parse(
        model=MODEL,
        reasoning={"effort": effort},
        instructions=SYSTEM_INSTRUCTIONS,
        input=[
            {
                "role": "user",
                "content": content,
            }
        ],
        text_format=RecipeSuggestion,
        store=False,
    )

    elapsed = time.perf_counter() - started_at

    if response.status != "completed":
        incomplete_details = getattr(response, "incomplete_details", None)
        reason = getattr(incomplete_details, "reason", "알 수 없음")
        raise RuntimeError(f"응답이 완료되지 않았습니다. 원인: {reason}")

    recipe = response.output_parsed

    if recipe is None:
        raise RuntimeError("구조화된 레시피 응답을 받지 못했습니다.")

    reasoning_tokens = extract_reasoning_tokens(response)

    return recipe, elapsed, reasoning_tokens


# --------------------------------------------------
# 레시피 출력

def print_recipe(
    recipe: RecipeSuggestion,
    elapsed: float,
    reasoning_tokens: int,
    effort: str,
    detail: str,
) -> None:
    """레시피와 사용 정보를 화면에 출력합니다."""

    print("\n========== 추천 레시피 ==========")
    print(f"요리 이름: {recipe.dish_name}")
    print(f"예상 조리 시간: {recipe.cooking_time_minutes}분")

    print("\n[사진에서 확인되는 재료]")
    if recipe.visible_ingredients:
        for ingredient in recipe.visible_ingredients:
            print(f"- {ingredient}")
    else:
        print("- 확인된 재료가 없습니다.")

    print("\n[정확히 알기 어려운 재료]")
    if recipe.uncertain_ingredients:
        for ingredient in recipe.uncertain_ingredients:
            print(f"- {ingredient}")
    else:
        print("- 없습니다.")

    print("\n[이 레시피를 추천한 이유]")
    print(recipe.reason_for_recipe)

    print("\n[추가로 필요한 재료나 양념]")
    if recipe.extra_ingredients:
        for ingredient in recipe.extra_ingredients:
            print(f"- {ingredient}")
    else:
        print("- 별도로 필요한 재료가 없습니다.")

    print("\n[조리 순서]")
    for number, step in enumerate(recipe.steps, start=1):
        print(f"{number}. {step}")

    print("\n[안전 주의사항]")
    if recipe.safety_notes:
        for note in recipe.safety_notes:
            print(f"- {note}")
    else:
        print("- 별도 주의사항이 없습니다.")

    print("\n[요청 정보]")
    print(f"추론 수준: {effort}")
    print(f"이미지 세부 수준: {detail}")
    print(f"소요 시간: {elapsed:.2f}초")
    print(f"추론 토큰: {reasoning_tokens}")


# --------------------------------------------------
# 프로그램 시작

def main() -> None:
    try:
        mode = input("이미지 입력 방식을 선택하세요 (url/file): ").strip().lower()

        if mode not in {"url", "file"}:
            raise ValueError("입력 방식은 url 또는 file만 가능합니다.")

        effort = input(
            "추론 수준을 선택하세요 (low/medium/high, 기본값 medium): "
        ).strip().lower() or "medium"

        detail = input(
            "이미지 세부 수준을 선택하세요 "
            "(auto/low/high/original, 기본값 high): "
        ).strip().lower() or "high"

        # 입력한 사진들을 리스트에 모읍니다.
        image_sources = []

        while True:
            if mode == "url":
                raw_image = input(
                    "재료 사진 URL을 입력하세요 (입력 종료는 엔터): "
                ).strip()

                if not raw_image:
                    break

                image_source = validate_web_url(raw_image)

            else:
                raw_image = input(
                    "재료 사진 파일 경로를 입력하세요 (입력 종료는 엔터): "
                ).strip()

                if not raw_image:
                    break

                image_path = resolve_local_path(raw_image)
                image_source = to_data_url(image_path)

            # 레시피를 만들기 전에 사진 종류부터 검사
            check = check_food_image(image_source, detail)

            if check.is_food_related:
                image_sources.append(image_source)
                print(f"음식 사진으로 확인했습니다. ({len(image_sources)}장 등록)")
            else:
                print(f"음식 사진으로 확인되지 않았습니다: {check.explanation}")

                retry = input(
                    "다른 사진을 입력할까요? (y: 다시 입력 / n: 프로그램 종료): "
                ).strip().lower()

                if retry in {"y", "yes"}:
                    continue

                print("프로그램을 종료합니다.")
                return

        if not image_sources:
            raise ValueError("음식 또는 재료 사진을 하나 이상 입력해 주세요.")

        recipe, elapsed, reasoning_tokens = create_recipe(
            image_sources=image_sources,
            effort=effort,
            detail=detail,
        )

        print_recipe(
            recipe=recipe,
            elapsed=elapsed,
            reasoning_tokens=reasoning_tokens,
            effort=effort,
            detail=detail,
        )

    except Exception as error:
        print(f"\n오류: {error}")


if __name__ == "__main__":
    main()



# 이미지 입력 방식을 선택하세요 (url/file): url
# 추론 수준을 선택하세요 (low/medium/high, 기본값 medium): medium
# 이미지 세부 수준을 선택하세요 (auto/low/high/original, 기본값 high): high
# 재료 사진 URL을 입력하세요 (입력 종료는 엔터): https://encrypted-tbn0.gstatic.com/images?q=tbn:ANd9GcRUz08WaLaNL768vwJkZ6W7aKWVjdGUdTRhtKmdH5AHaxHqZmerO0__QphmpMQqBi-4rR4mLTDk10Ax6uYN8b2L8Gbwy85bDBje_0Jnrnqr-Q&s=10
# 음식 사진으로 확인했습니다. (1장 등록)
# 재료 사진 URL을 입력하세요 (입력 종료는 엔터): https://encrypted-tbn0.gstatic.com/images?q=tbn:ANd9GcRNAMfNoyq-s2vBnvH9Upt-0_M32MRvFtUn9k7t2usQrA&s=10
# 음식 사진으로 확인되지 않았습니다: 사진에는 음식이나 식재료가 아니라 여러 크기와 형태의 회색 돌멩이들이 있습니다.
# 다른 사진을 입력할까요? (y: 다시 입력 / n: 프로그램 종료): y
# 재료 사진 URL을 입력하세요 (입력 종료는 엔터): https://encrypted-tbn0.gstatic.com/images?q=tbn:ANd9GcQ_4Ewoc7rWsBxqbI_San9s2Z0mwXAdbyv_b4uok-HQ0w&s=10
# 음식 사진으로 확인했습니다. (2장 등록)
# 재료 사진 URL을 입력하세요 (입력 종료는 엔터): 

# ========== 추천 레시피 ==========
# 요리 이름: 감자 시금치 된장국 (2인분)
# 예상 조리 시간: 25분

# [사진에서 확인되는 재료]
# - 시금치
# - 감자

# [정확히 알기 어려운 재료]
# - 사진만으로 시금치와 감자의 정확한 품종, 실제 보유량, 신선도는 판단하기 어렵습니다.

# [이 레시피를 추천한 이유]
# 감자의 포슬한 식감과 시금치의 부드러운 잎을 함께 활용할 수 있고, 재료 손질과 조리법이 간단해 초보자도 만들기 좋은 국입니다.

# [추가로 필요한 재료나 양념]
# - 물 700ml
# - 된장 1.5큰술
# - 다진 마늘 1작은술
# - 국간장 1작은술(간을 보고 선택)
# - 대파 1/3대(선택)
# - 멸치·다시마 육수 재료 또는 코인 육수 1개(선택)
# - 소금 약간(필요한 경우)

# [조리 순서]
# 1. 감자 2개와 시금치 약 150g을 준비합니다. 감자는 흐르는 물에 씻어 껍질을 벗기고, 두께 5mm 정도의 반달 모양이나 한입 크기로 썹니다.
# 2. 시금치는 뿌리 끝과 상한 부분이 있다면 제거합니다. 잎과 줄기 사이에 흙이 남지 않도록 찬물에 2~3번 흔들어 씻은 뒤 물기를 뺍니다. 길면 2~3등분합니다.
# 3. 냄비에 물 700ml를 붓습니다. 육수 재료를 사용할 경우 제품 안내에 따라 먼저 육수를 만들고 건더기는 건져냅니다.
# 4. 국물이 끓기 시작하면 된장 1.5큰술을 체에 풀거나 국물에 잘 저어 완전히 풉니다.
# 5. 썰어 둔 감자를 넣고 중불에서 8~10분 끓입니다. 젓가락이 감자에 큰 저항 없이 들어가는지 확인합니다.
# 6. 다진 마늘 1작은술과 선택 재료인 송송 썬 대파를 넣고 1분간 더 끓입니다.
# 7. 시금치를 넣어 국물에 잠기도록 저은 뒤 1~2분만 끓입니다. 오래 끓이면 색과 식감이 떨어질 수 있습니다. 국간장이나 소금으로 간을 조금씩 맞춘 후 불을 끕니다.

# [안전 주의사항]
# - 사진만으로 재료의 신선도나 안전성을 확정할 수 없으므로, 무르거나 곰팡이가 생겼거나 이상한 냄새가 나는 부분은 사용하지 마세요.
# - 감자에 녹색으로 변한 부분이나 싹이 있다면 넉넉히 제거하고, 변색 범위가 넓거나 쓴맛이 나면 사용하지 마세요.
# - 시금치 뿌리와 잎 사이에는 흙이 남기 쉬우므로 여러 번 충분히 세척하세요.
# - 칼 사용 시 감자가 굴러가지 않도록 평평한 면을 먼저 만든 뒤 써세요.
# - 끓는 국물과 증기로 인한 화상에 주의하고, 남은 국은 빠르게 식혀 냉장 보관한 뒤 다시 먹을 때 충분히 가열하세요.

# [요청 정보]
# 추론 수준: medium
# 이미지 세부 수준: high
# 소요 시간: 10.25초
# 추론 토큰: 147