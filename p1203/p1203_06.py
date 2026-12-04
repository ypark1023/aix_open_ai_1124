# 음성파일을 올리면 음성을 text문자로 변환 저장
import os
import time
from pathlib import Path
from dotenv import load_dotenv
import openai
from openai import OpenAI,OpenAIError
#----------------------------------
import wave     # wav파일 정보확인
import json

# 1. 변수지정
LAB_DIR = Path(__file__).resolve().parent
BASE_DIR = LAB_DIR.parent
INPUT_PATH = LAB_DIR/'input'/'meeting_sample.wav'   # 음성파일위치
OUTPUT_DIR = LAB_DIR/'outputs'
BASELINE_PATH = OUTPUT_DIR/'base.txt'    # 음성파일을 txt파일저장
SEGMENTS_PATH = OUTPUT_DIR /"t_segments.json"

# 음성파일 25mb
MAX_AUDIO_BYTES = 25_000_000
SUPPORTED_SUFFIXES = {'.mp3','.mp4','.mpeg','.mpga','.m4a','.wav','.webm'}


#-------------------------------------------------------------
# Whisper 프롬프트에는 지시문이 아니라 실제 발화의 올바른 표기를 제공합니다.
# 음성에 대한 힌트를 제공해서 더 정확하게 텍스트로 변환되도록 해줌.
TERM_HINT = (
    "그린 스쿨 과학 축제, 2학년, 3학년, GPT Image 2, Responses API, "
    "미디어실, 김서연 선생님, 개인정보가 포함된 파일은 공유하지 않습니다."
)


#-------------------------------------------------------------
# 2. 파일불러오기/openAI 연결
def create_client() -> OpenAI:
    load_dotenv(BASE_DIR/'.env')
    api_key = os.getenv('open_ai_key')
    return OpenAI(api_key=api_key)
#-------------------------------------------------------------

#음성파일체크 - 지원형식,크기,정보반환
def vaildate_audio_file() -> dict[str,int|float]:
    if not INPUT_PATH.is_file():
        raise FileNotFoundError('파일이 존재하지 않습니다.')

    suffix = INPUT_PATH.suffix.lower()   # 파일확장자를 가져옴.  aaa.wav -> wav

    # 파일확장자 체크
    if suffix not in SUPPORTED_SUFFIXES:
        raise ValueError('지원되는 오디오가 아닙니다.')
    size_bytes = INPUT_PATH.stat().st_size  # 파일속성 - 파일크기
    
    # 음성파일 크기체크
    if size_bytes > MAX_AUDIO_BYTES:
        raise ValueError('오디오 파일은 25mb 이하여야 합니다.')

    # 음성파일 확인
    metadata:dict[str,int|float] = {'size_bytes':size_bytes}
    if suffix == '.wav':
        try:
            # 오디오 정보 추출
            with wave.open(str(INPUT_PATH),'rb') as wav_file:
                frame_rate = wav_file.getframerate()   # 초당샘플링 44,100hz
                frame_count = wav_file.getnframes()    # 전체프레임 수
                channels = wav_file.getnchannels()     # 오디오 채널수
                sample_width = wav_file.getsampwidth() # 샘플당 바이트 수
        except Exception as e:
            print('에러코드 : {e}')  

        if frame_rate<=0 or frame_count<=0 or channels<=0 or sample_width<=0:
            raise ValueError('wav파일 정보가 올바르지 않습니다.')

        metadata.update(
            {    # 5,292,000 / 44,100 = 녹음길이 120초
                'duration_seconds':frame_count/frame_rate,  # 녹음길이
                'frame_rate':frame_rate,
                'channels':channels,
                'sample_width':sample_width
            }
        ) 
        return metadata   

#-----------------------------------------------------
# 모델전달 - 음성파일 txt저장
def transcribe_baseline() -> str:
    metadata = vaildate_audio_file()  # 음성파일 정보 가져오기
    client = create_client()          # client 생성
    started_at = time.perf_counter()  # 시작시간
    with INPUT_PATH.open('rb') as audio_file:
        # open ai 전달  client.reponses.create()
        transcription = client.audio.transcriptions.create(
            model='whisper-1', # 음성인식모델
            file=audio_file,
            language='ko',
            prompt=TERM_HINT, # 힌트문장이 추가됨.
            response_format="verbose_json",
            timestamp_granularities=["segment"], # 음성을 구간별 분리
        )
        # 음성파일 글자 가져옴
        transcript_text = ( getattr(transcription,'text','')or '').strip()
        if not transcript_text:
            raise ValueError('기본 전사(음성파일txt변환) 텍스트가 없습니다.')
        
        #-------------------------------------------

        # 오류 문장의 원음 위치를 찾을 수 있도록 유효한 구간만 저장합니다.
        segment_rows: list[dict[str, float | str]] = []
        for segment in (getattr(transcription, "segments", None) or []):
            start = getattr(segment, "start", None)
            end = getattr(segment, "end", None)
            text = (getattr(segment, "text", "") or "").strip()

            # 검증하는 단계
            if not isinstance(start, (int, float)) or not isinstance(end, (int, float)):
                continue
            if start < 0 or end < start or not text:
                continue

            # 리스트타입 - dict형태
            segment_rows.append(
                {
                    "start": round(float(start), 3),
                    "end": round(float(end), 3),
                    "text": text,
                }
            )
        #-------------------------------------------
        
        # 상위폴더가 없으면 생성, 폴더가 존재해도 에러처리 하지 말고 skip
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        BASELINE_PATH.write_text(transcript_text,encoding='utf-8') # 글자저장

        SEGMENTS_PATH.write_text(
            # json타입으로 변경 / ensure_ascii: ascii문자 그대로 저장 / indent:줄바꿈 2줄 
            json.dumps(segment_rows, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

        finished_at = time.perf_counter() - started_at # 종료시간

        # 출력
        print(f"파일크기 : {metadata['size_bytes']}")
        if 'duration_seconds' in metadata:
            print(f"녹음길이 : {metadata['duration_seconds']:.2f} 초")
        print(f"기본전사글자 : {transcript_text}")
        print(f"저장파일 : {BASELINE_PATH.resolve()}") 
        print(f"소요시간 : {finished_at:.2f} 초")
    return transcript_text      # 음성파일 변환글자 리턴      

#----------------------------------------------------------------------
# 실행
if __name__ == '__main__':
    try:
        transcribe_baseline()
    except Exception as e:
        print(f'에러코드 : {e}')    

