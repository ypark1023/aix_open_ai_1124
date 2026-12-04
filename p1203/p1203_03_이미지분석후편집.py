# 이미지분석 - 이미지를 업로드 해서 어떤 이미지인지 분석하는 프로그램 구현
import os
import time
from pathlib import Path
from dotenv import load_dotenv
import openai
from openai import OpenAI

import base64
from urllib.parse import urlparse

# 이미지생성관련 ----------------------------------
import base64
import binascii
from io import BytesIO  #메모리에서 이미지를 체크할수 있는 라이브러리/파일다운로드
from PIL import Image,UnidentifiedImageError # 이미지 열기,크기 체크 / 인식오류처리

# 1. 파일 불러오기
LAB_DIR = Path(__file__).resolve().parent
load_dotenv()
api_key = os.getenv('open_ai_key')

# 2. client생성
client = OpenAI(api_key=api_key)

#----------------------------------------------
# 3. 모델 속성설정
# 입력받은 과학수업 사진
INPUT_IMAGE_PATH = LAB_DIR / 'science_class.jpg'

OUTPUT_DIR = Path(__file__).resolve().parent # C:\workspace\aix_openai\p1203\outputs
model2 = 'gpt-image-2'
image_size = '1536x1024'
EXPECTED_SIZE = (1536,1024)  # 생성된 이미지 사이즈 확인
image_quality = 'medium'     # 이미지 생성 품질
base_image_path = OUTPUT_DIR/'outputs'/'image_science.png'  # 이미지 저장경로 및 파일이름

poster_prompt = '''
중학교 봄 과학 축제 포스터에 사용할 글자가 없는 가로형 배경 일러스트.
밝은 아이보리 배경, 파란 격자무늬 모서리, 망원경, 행성 모형,
현미경, 새싹이 자라는 친환경 실험 장치가 조화롭게 배치되어 있다.
깔끔한 평면 벡터와 부드러운 3차원 질감을 결합하고,
위쪽에는 나중에 제목을 넣을 넓고 깨끗한 여백을 남긴다.
오른쪽 아래에는 나중에 새 요소를 추가할 수 있도록 단순한 빈 공간을 남긴다.
글자, 숫자, 학교 로고, 워터마크, 사람 얼굴은 넣지 않는다.
'''.strip()

#--------------------------------------------
# Open AI 에서 이미지전달파일은 Base64코드로 넘어옴, 실제 png파일 변환
def decode_png(image_base64:str|None,expected_size:tuple[int,int]) -> bytes:
    if not image_base64:
        raise ValueError('이미지가 없습니다. 확인하시기 바랍니다.')

    # 이미지 변환
    try:
        # 파이썬에서 제공하는 b64decode 사용
        # base64코드를 이미지로 변환 / validate=True : 검증확인
        # 파일로 저장하기 전 단계
        image_bytes = base64.b64decode(image_base64, validate=True)
    except Exception as e:
        print(f'에러코드 : {e}')    

    # 이미지 확인
    try:
        with Image.open(BytesIO(image_bytes)) as image: 
            image.load()
            if image.format != 'PNG':
                raise ValueError('반환된 이미지가 PNG 형식이 아닙니다.')
            if image.size != expected_size: # 이미지 크기 확인
                raise ValueError(f'반환 이미지 크기가 다릅니다. :{image.size}')
    except Exception as e:
        print(f'에러코드 : {e}')    

    return image_bytes


# 이미지 생성해달라고 모델전달 / 이미지 저장한 위치 전달
def generate_poster() -> Path:
    started_at = time.perf_counter() # 시작시간
    # 원본 사진을 이용한 이미지 편집 요청
    with open(INPUT_IMAGE_PATH, 'rb') as image_file:
        result = client.images.edit(
            model=model2,
            image=image_file,
            prompt=poster_prompt,
            size=image_size,
            quality=image_quality,
            output_format='png'
        )

    # result 이미지코드를 분리
    image_item = result.data[0] if result.data else None
    # if result.data:
    #     image_item = result.data[0]
    # else:
    #     image_item = None    

    # image_item에서 base64코드를 분리
    image_base64 = getattr(image_item,'b64_json',None)
    # result받은 base64코드값,(1536,1024)
    image_bytes = decode_png(image_base64,EXPECTED_SIZE)

    # 파일저장 
    # 폴더생성 - 상위폴더가 없으면 그것도 생성, 폴더가 존재하면 에러를 내지 말고 스킵 
    OUTPUT_DIR.mkdir(parents=True,exist_ok=True)
    base_image_path.write_bytes(image_bytes)  # 파일저장(outputs/'image_science.png')
    finished_at = time.perf_counter() - started_at


    # 출력화면
    print(f'생성파일 : {base_image_path.resolve()}')
    print(f'이미지 크기 : {image_size}')
    print(f'생성 품질 : {image_quality}')
    print(f'소요시간 : {finished_at}')

    return base_image_path  # 이미지 저장위치 리턴 Path


#----------------------------------------------
# 이미지 분석
# 모델 전달설정
model = 'gpt-5.6'
allowed_efforts = {'low','medium','high'} # 이미지품질
allowed_details = {'auto','low','high','original'} # 이미지분석난이도
max_image_bytes = 10*1024*1024  # 업로드 이미지 크기 10MB 

system_instructions = (
    "당신은 중고등학교 과학 관찰 활동을 돕는 조교입니다. "
    "이미지에서 보이지 않는 내용이나 사람의 신원, 감정, 건강 상태 같은 "
    "민감한 속성을 추측하지 않습니다."
)

analysis_prompt = '''
이미지를 다음 형식으로 분석해 주세요.
[관찰 사실]
- 화면에서 직접 확인되는 대상, 색상, 모양, 위치, 상태만 작성합니다.
[가능한 해석]
- 관찰 사실에 근거한 해석만 작성하고 확정적인 표현을 피합니다.

흐리거나 가려져 확인할 수 없는 내용은 '확인 어려움'이라고 표시해 주세요.
'''.strip()

#----------------------------------------------
# 사용자 입력 체크
def validate_options(effort:str,detail:str) -> tuple[str,str]:
    normalized_effort = effort.strip().lower() # 'low','medium','high'   LOW
    normalized_detail = detail.strip().lower()

    if normalized_effort not in allowed_efforts:
        raise ValueError("'low','medium','high'중에 선택해 주세요. ")
    if normalized_detail not in allowed_details:
        raise ValueError("'auto','low','high','original' 중에 선택해 주세요. ")

    return normalized_effort, normalized_detail 

#-------------------------------------------------------------------

# api응답 추론 토큰 사용량 체크
def extract_reasoning_token(response:object) -> int:
    usage = getattr(response,'usage',None)  # api전체 사용량
    output_details = getattr(usage,'output_tokens_details',None) # 출력토큰 정보
    return getattr(output_details,'reasoning_tokens',0) or 0     # 추론에 사용된 토큰정보

#-------------------------------------------------------------------

# open ai 이미지 분석 전달
def analyze_image(image_source:str,effort:str,detail:str) -> tuple[str,float,int]:
    effort,detail = validate_options(effort,detail) # 입력정보체크
    started_at = time.perf_counter() # 시작시간

    # 모델정보전달 - open ai전달
    response = client.responses.create(
        model = model,
        reasoning={'effort':effort},   # 추론수준 - 정밀하게 추론할지
        instructions = system_instructions,
        input = [
            {
                'role':'user',
                'content':[
                    {'type': 'input_text','text':analysis_prompt},
                    {
                        'type':'input_image',
                        'image_url':image_source,
                        'detail':detail,            # 이미지분석 난이도
                    },
                ],
            }
        ],
        # 실습이미지에 대한 응답을 서버측 대화상태로 보관하지 않음.
        store = False
    )

    # 종료시간 - 시작시간 
    elapsed = time.perf_counter() - started_at    

    # 정상종료가 되지 않았으면 에러처리
    if response.status != 'completed':
        details = getattr(response,'incomplete_details',None)
        reason = getattr(details,'reason','모름')
        raise RuntimeError(f'응답이 완료되지 않았습니다.:{reason}')

    # 정상적인 결과
    result_text = response.output_text.strip()

    # 추론에 사용된 토큰 수
    reasoning_tokens = extract_reasoning_token(response)
    return result_text,elapsed,reasoning_tokens   # 추론결과,경과시간,토큰수


#----------------------------------------------------------
# 입력정보 : url 체크
def validate_web_url(image_url:str) -> str:
    cleaned_url = image_url.strip()    # 공백제거
    if any(charactor.isspace() for charactor in cleaned_url): # 공백확인
        raise ValueError('URL에는 공백을 포함할 수 없습니다.')

    parsed = urlparse(cleaned_url)  # urlparse : url 파싱하는 함수

    if parsed.scheme not in {'http','https'} or not parsed.netloc:
        raise ValueError('http,https로 시작하는 URL주소를 입력하세요.')

    return cleaned_url

#---------------------------------------------------
# 입력정보 : 로컬이미지 경로 체크
def resolve_local_path(raw_path:str) -> Path:
    cleaned_path = raw_path.strip().strip("")

    candidate = Path(cleaned_path).expanduser() # 실제 경로로 변환
    if not candidate.is_absolute(): # 절대경로인지 확인
        candidate = LAB_DIR / candidate
    return candidate.resolve()  # 절대경로로 변환해서 return

#-----------------------------------------------------------
# 이미지 파일 형식 체크
def detect_image_mime(image_bytes):
    # 파일 확장자가 제대로 되어 있는지 확인 jpg,png.webp 3가지
    # endwith('.jpg') -> .png
    if image_bytes.startswith(b"\xff\xd8\xff"):  # jpg:byte코드 시작
        return 'image/jpg'
    if image_bytes.startwith(b"\x89PNG\r\n\x1a\n"): # png
        return 'image/png'
    if (
        len(image_bytes) >=12
        and image_bytes.startwith(b"RIFF")
        and image_bytes[8:12] == b"WEBP"
    ):
        return 'image/webp'

    raise ValueError ('실제 형식이 jpg,png,webp가 아닙니다. 제대로 된 이미지를 등록해 주세요.')

#------------------------------------------------------------------
# Base64 파일변환 / open ai로 전달할 data변환해야 함.
def to_data_url(image_path:Path) -> str:
    image_size = image_path.stat().st_size   # 파일용량확인
    if image_size == 0:
        raise ValueError('빈 이미지 입니다.')
    if image_size > max_image_bytes:         # 10MB
        raise ValueError('최대 이미지 크기는 10MB입니다.')

    # 이미지 파일 바이너리 데이터 읽음
    image_byte = image_path.read_bytes()
    # 이미지 형식이 맞는지 확인 - jpg,png,webp
    mime_type = detect_image_mime(image_byte)
    # base64 인코딩
    encoded = base64.b64encode(image_byte).decode('ascii')

    # data:image/png;base64,didfaldfiejldfladfadf....
    return f'data:{mime_type};base64,{encoded}'

#---------------------------------------------------------
# 프로그램 시작
def main() -> None:
    try:
        mode = input('입력방식을 선택하세요.(url/file): ').strip().lower()
        effort = input(
            '추론수정을 선택하세요.(low/medium/high, 기본 medium): ').strip().lower()
        detail = input(
            '세부수준을 선택하세요.(auto/low/high/original, 기본 high): ').strip().lower()
        effort = effort or 'medium'
        detail = detail or 'high'

        # 이미지 링크 입력 / url 또는 file
        if mode == 'url':
            # http,https인지 확인, location 포함되어 있는지 확인
            image_source = validate_web_url(input('이미지 url입력 : '))
        elif mode == 'file':
            # 상대경로이면 절대경로로 변경, jpg,png,webp인지 체크
            image_path = resolve_local_path(input('로컬 이미지 경로입력 : '))
            # base64 변경
            image_source = to_data_url(image_path)
        else:
            raise ValueError('입력방식은 url 또는 file 만 가능합니다.')    

        # 모델 전달 - openai 데이터 전달 / 분석결과,경과시간,사용토큰수
        result,elapsed,reasoning_tokens = analyze_image(
            image_source = image_source,
            effort = effort,
            detail = detail,
        )

        # 출력부분 
        print()
        print('[ 분석결과 ]')
        print(result)

        

        # 추가--------------------------------------
        return result

    except Exception as e:
        print(f'에러코드 : {e}')

# 현재파일에서 시작하면 처음으로 main() 함수를 바로 시작해 줌.
# 실행한 위치의 이름이 __main__이면 main() 실행함.
if __name__ == '__main__':
    result =  main()

    # 포스터 생성을 위한 poster_prompt
    poster_prompt = '''
    {result} 분석결과를 참조만 하세요.
    
    중학교 봄 과학 축제 포스터에 사용할 글자가 없는 가로형 배경 일러스트.
    밝은 아이보리 배경, 파란 격자무늬 모서리, 망원경, 행성 모형,
    현미경, 새싹이 자라는 친환경 실험 장치가 조화롭게 배치되어 있다.
    깔끔한 평면 벡터와 부드러운 3차원 질감을 결합하고,
    위쪽에는 나중에 제목을 넣을 넓고 깨끗한 여백을 남긴다.
    오른쪽 아래에는 나중에 새 요소를 추가할 수 있도록 단순한 빈 공간을 남긴다.
    글자, 숫자, 학교 로고, 워터마크, 사람 얼굴은 넣지 않는다.
    '''.strip()
    generate_poster() # 프로그램 실행










#---------------------------------------------



