import os
from pathlib import Path
from dotenv import load_dotenv

#.env 파일 불러오기
load_dotenv()
open_ai_key = os.getenv('open_ai_key')
print('OpenAI Key: ',open_ai_key)


