"""고정 player_id로 upsert합니다. 재실행해도 메타데이터 건수는 증가하지 않습니다."""
from kbo.data import PlayerRepository
from kbo.vector_store import VectorStore
from validate_data import validate

def main():
    import argparse
    parser=argparse.ArgumentParser();parser.add_argument('--allow-small',action='store_true',help='100명 기준 미달을 명시하고 확보한 공식 기록만 색인')
    args=parser.parse_args()
    result=validate(min_players=0 if args.allow_small else 100)
    if not result['ok']:
        raise SystemExit('데이터 오류: 먼저 python validate_data.py를 실행하세요.')
    if args.allow_small:
        print('주의: 100명 요구사항은 충족한 것으로 처리하지 않습니다.')
    repo=PlayerRepository(); store=VectorStore()
    print(f'CSV 선수 {len(repo.players)}명 / Chroma 메타데이터 {store.index_players(repo)}건')

if __name__=='__main__':
    main()
