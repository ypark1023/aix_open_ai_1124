import os
import time
import base64
from pathlib import Path
from urllib.parse import urlparse

from dotenv import load_dotenv
from openai import OpenAI


# 현재 파이썬 파일이 있는 폴더
LAB_DIR = Path(__file__).resolve().parent

# .env 파일에서 API 키 불러오기
load_dotenv()
api_key = os.getenv("open_ai_key")
print(api_key)

if not api_key:
    raise RuntimeError(
        ".env 파일에서 open_ai_key를 찾을 수 없습니다. "
        "예: open_ai_key=발급받은_API_키"
    )

client = OpenAI(api_key=api_key)
print(client)


# 모델 및 입력 설정
MODEL = "gpt-5.6"
ALLOWED_EFFORTS = {"low", "medium", "high"}
ALLOWED_DETAILS = {"auto", "low", "high", "original"}
MAX_IMAGE_BYTES = 10 * 1024 * 1024  # 10MB


SYSTEM_INSTRUCTIONS = (
    "당신은 중고등학교 과학 관찰 활동을 돕는 조교입니다. "
    "이미지에서 보이지 않는 내용이나 사람의 신원, 감정, 건강 상태 같은 "
    "민감한 속성을 추측하지 않습니다."
)

ANALYSIS_PROMPT = """
이미지를 다음 형식으로 분석해 주세요.

[관찰 사실]
- 화면에서 직접 확인되는 대상, 색상, 모양, 위치, 상태만 작성합니다.

[가능한 해석]
- 관찰 사실에 근거한 해석만 작성하고 확정적인 표현을 피합니다.

[추가 확인]
- 더 정확한 판단에 필요한 정보나 촬영 조건을 질문으로 작성합니다.

흐리거나 가려져 확인할 수 없는 내용은 '확인 어려움'이라고 표시해 주세요.
""".strip()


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


def extract_reasoning_tokens(response) -> int:
    """응답에서 추론 토큰 수를 가져옵니다."""
    usage = getattr(response, "usage", None)
    output_details = getattr(usage, "output_tokens_details", None)
    return getattr(output_details, "reasoning_tokens", 0) or 0


def analyze_image(
    image_source: str,
    effort: str,
    detail: str,
) -> tuple[str, float, int]:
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

    elapsed = time.perf_counter() - started_at

    if response.status != "completed":
        incomplete_details = getattr(response, "incomplete_details", None)
        reason = getattr(incomplete_details, "reason", "알 수 없음")
        raise RuntimeError(f"응답이 완료되지 않았습니다. 원인: {reason}")

    result_text = response.output_text.strip()
    reasoning_tokens = extract_reasoning_tokens(response)

    return result_text, elapsed, reasoning_tokens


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