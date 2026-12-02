import os
import time
import base64
from pathlib import Path
from urllib.parse import urlparse

from dotenv import load_dotenv
from openai import OpenAI

############################################

# 현재 파이썬 파일이 있는 폴더
LAB_DIR = Path(__file__).resolve().parent

# .env 파일에서 API 키 불러오기
load_dotenv()
api_key = os.getenv("open_ai_key")

if not api_key:
    raise RuntimeError(
        ".env 파일에서 open_ai_key를 찾을 수 없습니다. "
    )

client = OpenAI(api_key=api_key)


############################################

# 모델 및 입력 설정
MODEL = "gpt-5.6"
ALLOWED_EFFORTS = {"low", "medium", "high"}
ALLOWED_DETAILS = {"auto", "low", "high", "original"}
MAX_IMAGE_BYTES = 10 * 1024 * 1024  # 10MB

SYSTEM_INSTRUCTIONS = """
당신은 여행지와 문화유산 사진을 분석하는 시각 정보 분석가입니다.
사진에서 확인되는 건축 양식, 구조물, 주변 환경, 안내문 등의 단서를 바탕으로
가능성 높은 해석을 제시합니다.

관찰한 사실과 추론한 해석을 구분합니다.
근거가 있는 추론은 지나치게 회피하지 말고, 가능성이 높은 순서대로 설명합니다.
다만 사진만으로 장소명, 인물의 신원, 정확한 연대 등을 확정할 수 없다면
사실처럼 단정하지 않습니다.
"""


ANALYSIS_PROMPT = """
사진을 분석하고 다음 형식으로 답해 주세요.

[관찰 사실]
- 사진에서 직접 확인되는 대상, 색상, 모양, 위치, 상태를 적습니다.
- 글자가 흐리거나 대상이 가려진 경우에만 해당 부분을 '확인 어려움'으로 표시합니다.

[가능성 높은 해석]
- 관찰 사실과 일반적인 건축·문화 지식을 바탕으로 가능한 해석을 제시합니다.
- 가능성이 높은 순서대로 최대 3개까지 제시합니다.
- 각 해석마다 다음을 적습니다.
  1. 가능성: 높음 / 중간 / 낮음
  2. 그렇게 판단한 시각적 근거
  3. 다른 해석일 수 있는 이유
- 근거가 약하더라도 유력한 추론이 있다면 제시하되, 확정된 사실처럼 말하지 않습니다.
- 단순히 '확인 어려움'이라고 끝내지 말고, 사진에서 추론할 수 있는 범위까지 설명합니다.

[추가 확인]
- 장소나 대상의 정체를 더 좁히는 데 도움이 되는 촬영 정보나 사진을 질문합니다.

사진에서 읽을 수 없는 글자나 보이지 않는 세부 사항은 만들어내지 마세요.
""".strip()


############################################
def validate_options(effort: str, detail: str) -> tuple[str, str]:
    """추론 수준과 이미지 세부 수준을 검사합니다."""

    normalized_effort = effort.strip().lower()
    normalized_detail = detail.strip().lower()

    if normalized_effort not in ALLOWED_EFFORTS:
        raise ValueError("추론 수준은 low, medium, high 중에서 선택")

    if normalized_detail not in ALLOWED_DETAILS:
        raise ValueError(
            "이미지 세부 수준은 auto, low, high, original 중에서 선택"
        )
    return normalized_effort, normalized_detail


def extract_reasoning_tokens(response) -> int:
    """응답에서 추론 토큰 수를 가져옵니다."""
    usage = getattr(response, 'usage', None)
    output_details = getattr(usage, 'output_tokens_details', None)
    return getattr(output_details, 'reasoning_tokens', 0) or 0



############################################
# 이미지 분석
def analyze_image(image_source: str, effort : str, detail : str,) -> tuple[str,float,int]:
    """이미지를 OpenAI API에 보내 분석합니다."""
    effort, detail = validate_options(effort, detail)
    started_at = time.perf_counter()

    response = client.responses.create(
        model=MODEL,
        reasoning={"effort": effort},
        instructions=SYSTEM_INSTRUCTIONS,
        input=[
            {
                "role": "user",
                "content": [
                    {
                        "type": "input_text",
                        "text": ANALYSIS_PROMPT,
                    },
                    {
                        "type": "input_image",
                        "image_url": image_source,
                        "detail": detail,
                    },
                ],
            }
        ],
        store=False,

    )    

    elapsed = time.perf_counter()-started_at

    if response.status != 'completed':
        incomplete_datails = getattr(response, 'incomplete_details', None)
        reason = getattr(incomplete_datails, 'reason', '알 수 없음')
        raise RuntimeError(f'응답이 완료되지 않았음, 원인: {reason}')

    result_text = response.output_text.strip()
    reasoning_tokens = extract_reasoning_tokens(response)

    return result_text, elapsed, reasoning_tokens


############################################
# url 형식 검사

def validate_web_url(image_url:str) -> str:
    """입력한 URL의 기본 형식을 검사합니다."""
    cleaned_url = image_url.strip()

    if not cleaned_url:
        raise ValueError('이미지 URL 입력 바람')

    if any(character.isspace() for character in cleaned_url):
        raise ValueError("URL에는 공백을 포함할 수 없음")

    parsed = urlparse(cleaned_url)

    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("http 또는 https로 시작하는 이미지 URL을 입력 바람")

    return cleaned_url


############################################
# 파일 검사 / 상대 경로 -> 절대 경로
# 프로그램 파일이 있는 폴더를 기준으로 실제 위치를 찾고, 그곳에 파일이 존재하는지도 확인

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


############################################

def detect_image_mime(image_bytes: bytes) -> str:
    """파일 확장자 대신 실제 파일의 바이트 내용을 확인합니다."""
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
        raise ValueError("이미지 최대 크기는 10MB입니다.")

    image_bytes = image_path.read_bytes()
    mime_type = detect_image_mime(image_bytes)
    encoded = base64.b64encode(image_bytes).decode("ascii")

    return f"data:{mime_type};base64,{encoded}"



############################################
# 메인 명령

def main() -> None:
    try:
        mode = input("입력 방식을 선택하세요 (url/file): ").strip().lower()

        effort = input(
            "추론 수준을 선택하세요 (low/medium/high, 기본값 medium): "
        ).strip().lower() or "medium"

        detail = input(
            "이미지 세부 수준을 선택하세요 "
            "(auto/low/high/original, 기본값 high): "
        ).strip().lower() or "high"

        if mode == "url":
            image_source = validate_web_url(
                input("이미지 URL을 입력하세요: ")
            )

        elif mode == "file":
            image_path = resolve_local_path(
                input("로컬 이미지 경로를 입력하세요: ")
            )
            image_source = to_data_url(image_path)

        else:
            raise ValueError("입력 방식은 url 또는 file만 가능합니다.")

        result, elapsed, reasoning_tokens = analyze_image(
            image_source=image_source,
            effort=effort,
            detail=detail,
        )

        print("\n[분석 결과]")
        print(result)
        print("\n[추론 수준]")
        print(effort)
        print("\n[이미지 세부 수준]")
        print(detail)
        print("\n[소요 시간]")
        print(f"{elapsed:.2f}초")
        print("\n[추론 토큰]")
        print(reasoning_tokens)

    except Exception as error:
        print(f"\n오류: {error}")


if __name__ == "__main__":
    main()





# [분석 결과]
# [관찰 사실]
# - 화면 중앙에 밝은 회백색 석재로 만든 사각형 탑이 서 있습니다.
# - 넓고 여러 단으로 구성된 기단 위에 탑신이 놓여 있으며, 위로 갈수록 작아지는 지붕돌이 3층으로 확인됩니다.
# - 각 지붕돌은 모서리가 살짝 들린 형태이고, 아래쪽에는 층을 이룬 받침이 보입니다.
# - 최상부에는 여러 개의 원형·구형 부재가 수직으로 이어진 상륜부가 있습니다.
# - 석재 표면에는 변색, 얼룩, 마모 등 풍화 흔적이 보이며 일부 부재는 색조가 서로 다릅니다.
# - 탑 주변은 낮은 금속 난간으로 둘러싸여 있고, 기단 주변 바닥은 모래 또는 흙으로 덮여 있습니다.
# - 뒤쪽에는 회색 기와지붕과 붉은색 기둥을 갖춘 전통 목조건물이 ㄷ자 또는 회랑 형태로 배치되어 있습니다.
# - 난간 앞쪽에 비스듬히 설치된 안내판이 있으나, 글자는 해상도상 확인하기 어렵습니다.
# - 하늘은 맑고, 건물 뒤쪽으로 녹색 수목이 일부 보입니다.

# [가능성 높은 해석]
# 1. **통일신라 계통의 전형적인 삼층석탑**
#    - **가능성: 높음**
#    - **시각적 근거:** 이중 또는 다단 기단, 사각형 탑신, 3개의 지붕돌, 체감식 비례와 층급받침은 한국 통일신라 석탑에서 널리 나타나는 구성입니다. 목조건축의 지붕 구조를 석재로 단순화한 형태도 이 계통의 특징과 잘 맞습니다.
#    - **다른 해석일 수 있는 이유:** 후대에 통일신라 양식을 모방하여 세운 석탑이거나, 원형을 수리·복원한 탑일 가능성도 있습니다. 사진만으로 석재 가공 시기와 원부재 여부는 판단하기 어렵습니다.

# 2. **경주 불국사의 삼층석탑, 이른바 ‘석가탑’일 가능성**
#    - **가능성: 높음**
#    - **시각적 근거:** 간결하고 균형 잡힌 삼층 구성, 비교적 높은 1층 탑신, 다단 기단과 상륜부의 모습이 불국사 삼층석탑과 매우 유사합니다. 탑 주변의 전통 회랑형 건물과 관람 통제 난간도 주요 사찰 문화유산의 배치 환경과 부합합니다.
#    - **다른 해석일 수 있는 이유:** 안내판의 글자를 읽을 수 없고, 불국사의 다른 대표 탑이나 주변 전각이 화면에 함께 잡히지 않았습니다. 유사한 양식의 삼층석탑이 여러 사찰과 유적지에 있어 장소를 사진만으로 확정할 수는 없습니다.

# 3. **원래의 고대 석탑을 상당 부분 보수하거나 복원한 문화재**
#    - **가능성: 중간**
#    - **시각적 근거:** 부재별 색조와 풍화 정도가 조금씩 다르고, 상륜부가 비교적 온전하게 갖추어져 있습니다. 오래된 석탑은 해체 수리 과정에서 일부 석재나 상륜부가 보충되는 경우가 있습니다.
#    - **다른 해석일 수 있는 이유:** 색 차이는 햇빛과 그림자, 석재의 자연스러운 재질 차이 때문일 수도 있습니다. 사진만으로 어느 부분이 원형이고 어느 부분이 보수재인지 구분할 수 없습니다.

# [추가 확인]
# - 난간 앞 안내판을 글자가 선명하게 보이도록 가까이 촬영한 사진이 있나요?
# - 탑의 반대편이나 전체 사찰 배치가 보이는 넓은 사진, 특히 인근에 다른 석탑이 함께 있는지 확인할 수 있는 사진이 있나요?
# - 촬영 지역이나 사찰명, 사진의 위치 정보가 있다면 불국사 삼층석탑 여부를 더 정확히 좁힐 수 있습니다.

# [추론 수준]
# medium

# [이미지 세부 수준]
# high

# [소요 시간]
# 15.98초

# [추론 토큰]
# 468