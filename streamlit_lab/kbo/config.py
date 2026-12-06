"""설정은 .env로 바꿉니다. 키 값은 출력하거나 저장하지 않습니다."""
import os
from pathlib import Path
from dataclasses import dataclass
from dotenv import load_dotenv, dotenv_values

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / '.env')
# 환경에 빈 문자열이 주입된 경우에도 사용자가 .env에 쓴 연락처를 적용합니다.
if not os.getenv('WIKI_CONTACT'):
    contact = dotenv_values(ROOT / '.env').get('WIKI_CONTACT')
    if contact:
        os.environ['WIKI_CONTACT'] = contact

@dataclass(frozen=True)
class Settings:
    csv_path: Path = Path(os.getenv('PLAYERS_CSV', str(ROOT / 'data/players.csv')))
    db_path: Path = Path(os.getenv('CHROMA_PATH', str(ROOT / 'chroma_db')))
    cache_path: Path = ROOT / 'data/grid_cache.json'
    collection_cache: Path = ROOT / 'data/collection_cache.json'
    chunk_size: int = int(os.getenv('CHUNK_SIZE', '1000'))
    chunk_overlap: int = int(os.getenv('CHUNK_OVERLAP', '200'))
    top_k: int = int(os.getenv('TOP_K', '4'))
    embedding_backend: str = os.getenv('EMBEDDING_BACKEND', 'local')
    embedding_model: str = os.getenv('EMBEDDING_MODEL', 'text-embedding-3-small')
    model: str = os.getenv('LLM_MODEL', 'gpt-5.4-nano')

    def __post_init__(self):
        if not 0 <= self.chunk_overlap < self.chunk_size:
            raise ValueError('청크 크기는 중복 길이보다 커야 합니다.')
        if not 1 <= self.top_k <= 20:
            raise ValueError('TOP_K는 1~20이어야 합니다.')
        if self.embedding_backend not in ('local', 'openai'):
            raise ValueError('EMBEDDING_BACKEND는 local 또는 openai입니다.')

def get_model():
    """환경 변수의 OpenAI API 설정을 사용합니다."""
    from langchain_openai import ChatOpenAI
    key = os.getenv('OPENAI_API_KEY')
    if not key:
        return None
    base_url = os.getenv('LLM_BASE_URL') or None
    return ChatOpenAI(model=Settings().model, api_key=key, base_url=base_url,
                      temperature=0, timeout=45, max_retries=2)
