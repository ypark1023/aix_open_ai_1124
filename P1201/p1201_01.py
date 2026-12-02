import os
import time
from dotenv import load_dotenv
from openai import OpenAI

# .env에서 API 키 불러오기
load_dotenv()
api_key = os.getenv("open_ai_key")

if not api_key:
    raise RuntimeError(".env 파일에서 open_ai_key를 찾을 수 없습니다.")

# API 키를 화면에 출력하지 마세요.
client = OpenAI(api_key=api_key)

ASSISTANT_INSTRUCTIONS = """
    당신은 요리 전문가입니다.
    입력된 재료에 맞는 요리를 추천하고, 다음 항목을 알려주세요.
    [요리 제목], [요리 순서],  [조리 시간], [조리 방법], [대체 재료]
    """


def stream_turn(user_input: str, previous_id: str | None = None):
    """한 번의 요청을 스트리밍하고 완료된 응답과 시간을 반환합니다."""
    if not user_input.strip():
        raise ValueError("재료를 입력해 주세요.")

    request_options = {
        "model": "gpt-5.6",
        "instructions": ASSISTANT_INSTRUCTIONS,
        "input": user_input,
        "max_output_tokens": 600,
        "stream": True,
    }

    if previous_id is not None:
        request_options["previous_response_id"] = previous_id

    started_at = time.perf_counter()
    first_delta_at = None
    completed_response = None
    pieces = []

    try:
        stream = client.responses.create(**request_options)

        for event in stream:
            if event.type == "response.output_text.delta":
                if first_delta_at is None:
                    first_delta_at = time.perf_counter()

                pieces.append(event.delta)
                print(event.delta, end="", flush=True)

            elif event.type == "response.completed":
                completed_response = event.response

            elif event.type == "error":
                raise RuntimeError(f"스트리밍 오류: {event}")

    except Exception as e:
        raise RuntimeError(f"API 요청 중 오류가 발생했습니다: {e}") from e

    finished_at = time.perf_counter()

    if completed_response is None:
        raise RuntimeError("response.completed 이벤트를 받지 못했습니다.")

    text = "".join(pieces)
    time_to_first_token = (
        first_delta_at - started_at if first_delta_at is not None else None
    )
    elapsed = finished_at - started_at

    return completed_response, text, time_to_first_token, elapsed


# 첫 번째 질문
ingredients = input("냉장고 속 재료 입력 >> ").strip()

print("\n첫 번째 답변:")
first_response, first_text, first_ttft, first_elapsed = stream_turn(ingredients)
print()

# 두 번째 질문
follow_up = input("\n추가 재료 입력 >> ").strip()

print("\n두 번째 답변:")
second_response, second_text, second_ttft, second_elapsed = stream_turn(
    follow_up,
    previous_id=first_response.id,
)
print()

# 결과 요약
all_text = first_text + second_text

print("-" * 40)
print(f"전체 글자수: {len(all_text)}")
print(f"첫 번째 응답 ID: {first_response.id}")
print(f"두 번째 응답 ID: {second_response.id}")

if first_ttft is not None:
    print(f"첫 번째 답변 첫 토큰까지: {first_ttft:.2f}초")
print(f"첫 번째 답변 전체 시간: {first_elapsed:.2f}초")

if second_ttft is not None:
    print(f"두 번째 답변 첫 토큰까지: {second_ttft:.2f}초")
print(f"두 번째 답변 전체 시간: {second_elapsed:.2f}초")