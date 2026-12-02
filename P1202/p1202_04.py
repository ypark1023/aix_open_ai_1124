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
당신은 문서 사진을 분석하는 시각 정보 분석가입니다.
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
# - 나뭇결이 보이는 갈색 탁자 위에 흰색 또는 미색 종이 한 장이 비스듬히 놓여 있습니다.
# - 종이는 여러 군데 구겨지고 굴곡진 상태이며, 검은색 영문과 숫자가 인쇄되어 있습니다.
# - 상단에는 다음 문구가 선명하게 보입니다.
#   - “EPIC STEAKHOUSE”
#   - “369 THE EMBARCADERO”
#   - “SAN FRANCISCO, CA 94105”
#   - “RECEIPT”
# - 주문 내역과 표시 금액은 다음과 같습니다.
#   - 2 FILET MIGNON — $98.00
#   - 1 RIB EYE — $52.00
#   - 1 CAESAR SALAD — $14.50
#   - 1 CREAMED SPINACH — $11.00
#   - 1 BAKED POTATO — $9.50
# - 하단에는 다음 금액이 인쇄되어 있습니다.
#   - SUBTOTAL — $185.00
#   - TAX — 17.02
#   - TIP — $75.00
#   - TOTAL — $277.02
# - 품목 금액의 합은 소계 $185.00과 일치하며, 소계·세금·팁의 합도 총액 $277.02와 일치합니다.
# - 날짜, 시간, 결제 수단, 카드 정보, 주문번호, 직원명은 사진에 보이지 않습니다.

# [가능성 높은 해석]
# 1. **샌프란시스코의 스테이크 전문점 식사 계산서를 나타낸 사진**
#    - **가능성: 높음**
#    - **시각적 근거:** 상단에 업장명으로 보이는 “EPIC STEAKHOUSE”와 샌프란시스코 주소가 기재되어 있고, 필레미뇽·립아이·시저샐러드 등 스테이크하우스의 전형적인 메뉴가 나열되어 있습니다. 모든 금액 계산도 서로 일치합니다.
#    - **다른 해석일 수 있는 이유:** 사진만으로 해당 종이가 실제 업장에서 발행된 원본인지, 동일 내용을 재현해 만든 출력물인지는 확인할 수 없습니다.

# 2. **스테이크 세 접시를 중심으로 한 2~3인 규모의 주문**
#    - **가능성: 중간**
#    - **시각적 근거:** 필레미뇽 2개와 립아이 1개가 주문되어 있어 육류 메인 메뉴는 총 3인분으로 보입니다. 샐러드와 크림드 시금치, 구운 감자는 함께 나누는 곁들임 메뉴였을 가능성이 있습니다.
#    - **다른 해석일 수 있는 이유:** 실제 식사 인원은 적혀 있지 않으며, 한 사람이 여러 메뉴를 주문했거나 일부 메뉴가 포장용이었을 수도 있습니다.

# 3. **결제가 반영된 최종 영수증 또는 이를 모사한 연출용 문서**
#    - **가능성: 중간**
#    - **시각적 근거:** 팁 $75.00이 이미 인쇄되어 있고, 세금과 팁까지 포함한 최종 총액이 표시되어 있어 결제 완료 후의 영수증처럼 구성되어 있습니다.
#    - **다른 해석일 수 있는 이유:** 일반적인 최종 카드 영수증에서 흔히 보이는 날짜·시간·결제 승인 정보·카드 끝자리 등이 없고 전체 형식이 매우 단순합니다. 따라서 실제 POS 영수증이 아니라 사진 촬영을 위해 재구성한 문서일 가능성도 배제할 수 없습니다.

# [추가 확인]
# - 종이의 위아래 전체 가장자리와 뒷면까지 보이는 사진이 있습니까?
# - 날짜, 시간, 결제 수단, 주문번호 등이 인쇄된 다른 부분이나 별도의 카드 전표가 있습니까?
# - 인쇄 질감과 종이 재질을 확인할 수 있는 근접 사진이 있습니까?
# - 촬영 장소의 메뉴판, 식당 내부·외부 간판 또는 원본 사진의 촬영 위치 정보가 있으면 실제 업장과의 관련성을 더 좁힐 수 있습니다.

# [추론 수준]
# medium

# [이미지 세부 수준]
# high

# [소요 시간]
# 17.24초

# [추론 토큰]
# 420










# [분석 결과]
# [관찰 사실]
# - 갈색 목재 표면 위에 세로로 긴 흰색 영수증이 놓여 있으며, 왼쪽 아래에서 손으로 잡고 있다.
# - 목재 표면에는 긁힘과 작은 흰색 흔적들이 보인다.
# - 영수증 상단에는 비행 중인 새를 형상화한 검은 그림이 있다.
# - 그림 아래에 **“sentimental note”**, **“stationery”**라는 영문이 인쇄되어 있다.
# - 결제 수단으로 보이는 항목에 **“계좌이체”**가 적혀 있다.
# - 공급가액은 **910**, VAT는 **90**으로 표시되어 있다.
# - 승인 일시는 **2025-04-30 20:57:29**로 인쇄되어 있다.
# - 구매 품목은 **“마스킹테이프”**이며, 가격 1,000원, 수량 1개, 금액 1,000원으로 표시되어 있다.
# - 할인액은 0원, 합계는 1,000원이다.
# - 승인번호와 가맹점명·대표자명·사업자번호·전화번호 항목에는 식별 가능한 내용이 보이지 않는다.
# - 주소란에는 **“부산광역시 수영구 남천바다로9번길”**까지 읽히며, 이후 상세 번지나 건물 정보는 확인되지 않는다.
# - 하단에는 **“For stories waiting to be written”**과 **“쓰여지기를 기다리는 이야기들을 위해”**라는 문구가 인쇄되어 있다.

# [가능성 높은 해석]

# 1. **독립 문구점 또는 문구 브랜드의 구매 영수증**
#    1. 가능성: **높음**
#    2. 시각적 근거: 상단에 “stationery”라고 명시되어 있고, 실제 구매 품목도 마스킹테이프이다. 새 그림과 감성적인 문구, 자체 디자인 영수증은 소규모 문구·라이프스타일 매장에서 흔히 사용하는 구성이다.
#    3. 다른 해석일 수 있는 이유: “sentimental note”가 실제 상호가 아니라 행사명이나 제품 브랜드일 가능성도 있으며, 카페나 복합문화공간에서 문구류를 함께 판매했을 수도 있다.

# 2. **계좌이체 결제 후 발급된 간이 거래내역 또는 매장용 출력물**
#    1. 가능성: **높음**
#    2. 시각적 근거: 결제 방식에 “계좌이체”가 표시되고 승인번호는 비어 있다. 가맹점명과 사업자번호 등 일반 카드전표의 주요 정보도 인쇄되지 않아 카드 승인 영수증보다는 매장 POS에서 출력한 간이 내역에 가까워 보인다.
#    3. 다른 해석일 수 있는 이유: 사용하는 POS 양식이나 출력 설정 때문에 일부 사업자 정보가 생략된 정식 영수증일 수도 있다.

# 3. **부산 수영구 남천동·광안리 인근 매장에서 발행된 영수증**
#    1. 가능성: **중간**
#    2. 시각적 근거: 주소란에 “부산광역시 수영구 남천바다로9번길”이 직접 인쇄되어 있어 발행처가 해당 도로 주변일 가능성이 크다.
#    3. 다른 해석일 수 있는 이유: 상세 주소가 없고 가맹점명이 비어 있어 정확한 매장이나 건물은 특정할 수 없다. 또한 사진이 촬영된 장소가 영수증 발행 장소와 같다고 볼 근거는 없다.

# [추가 확인]
# - 영수증 뒷면이나 상단·하단 전체에 상호명, 도장, QR 코드가 있는지 확인한 사진이 있나요?
# - 매장 외관, 출입문 간판, 진열대 또는 쇼핑백·포장지 사진이 있으면 “sentimental note”가 실제 상호인지 브랜드명인지 더 좁힐 수 있습니다.
# - 주소의 상세 번지까지 나온 다른 영수증이나 결제내역이 있나요?

# [추론 수준]
# medium

# [이미지 세부 수준]
# high

# [소요 시간]
# 15.39초

# [추론 토큰]
# 402