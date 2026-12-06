"""조건별 후보는 한 번 계산하여 화면의 게임 생성 시간을 줄입니다."""
from kbo.config import Settings
from kbo.data import PlayerRepository
from kbo.grid import build_cache

def main():
    settings=Settings(); cache=build_cache(PlayerRepository(),settings.cache_path)
    print(f"Grid 후보 캐시: {len(cache['cells'])}개 조건 조합 → {settings.cache_path}")

if __name__=='__main__':
    main()
