import os
import sys
import time
from dotenv import load_dotenv
from openai import OpenAI


# .env에서 API 키 불러오기
load_dotenv()
api_key = os.getenv("open_ai_key")

if not api_key:
    raise RuntimeError(".env 파일에서 open_ai_key를 찾을 수 없습니다.")

# 객체 요청
client = OpenAI(api_key=api_key)


ASSISTANT_INSTRUCTIONS = """
    당신은 여행 전문가입니다.
    부모님과 함께 갈 수 있는 경주 여행지 코스를 설계해주세요.

    [1박 2일 코스], [여행지 및 여행지 소개], [이동 경로]
    쉽게 읽을 수 있도록 일목요연하게, 짧게 요약해서 정리해주세요.
    """


def stream_turn(user_input: str, previous_id: str | None = None):
    """한 번의 요청을 스트리밍하고 응답과 처리 시간을 반환합니다."""

    if not user_input.strip():
        raise ValueError("여행지를 다시 입력 >>")

    request_options = {
        "model": "gpt-5.6",
        "instructions": ASSISTANT_INSTRUCTIONS,
        "input": user_input,
        "max_output_tokens": 1000,  # 토큰값 수정
        "stream": True,
    }

    if previous_id is not None:
        request_options["previous_response_id"] = previous_id

    started_at = time.perf_counter()
    first_delta_at = None
    completed_response = None
    failure_reason = None
    last_event_type = None
    pieces = []

    try:
        stream = client.responses.create(**request_options)

        # 스트림은 한 번만 순회
        for event in stream:
            last_event_type = event.type

            if event.type == "response.output_text.delta":
                if first_delta_at is None:
                    first_delta_at = time.perf_counter()

                pieces.append(event.delta)
                print(event.delta, end="", flush=True)

            elif event.type == "response.completed":
                completed_response = event.response

            elif event.type == "response.failed":
                failure_reason = (
                    getattr(event.response, "error", None) or event
                )
                break

            elif event.type == "response.incomplete":
                failure_reason = (
                    getattr(event.response, "incomplete_details", None) or event
                )
                break

            elif event.type == "error":
                failure_reason = getattr(event, "message", None) or event
                break

    except Exception as e:
        raise RuntimeError(f"API 요청 중 오류 발생: {e}") from e

    finished_at = time.perf_counter()

    if completed_response is None:
        raise RuntimeError(
            "완료 이벤트를 받지 못했습니다. "
            f"마지막 이벤트: {last_event_type!r}, "
            f"실패 정보: {failure_reason!r}"
        )

    text = "".join(pieces)
    time_to_first_token = (
        first_delta_at - started_at
        if first_delta_at is not None
        else None
    )
    elapsed = finished_at - started_at

    return completed_response, text, time_to_first_token, elapsed


# 첫 번째 질문
ingredients = input("여행지 입력 >> ").strip()

print("\n첫 번째 답변:")
first_response, first_text, first_ttft, first_elapsed = stream_turn(ingredients)
print()


# 두 번째 질문
follow_up = input("\n수정 내용 입력 >> ").strip()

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