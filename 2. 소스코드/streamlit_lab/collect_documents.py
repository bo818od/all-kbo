"""외부 문서 검색·선별·수집·색인을 UI 없이 실행합니다."""
import argparse
import json
from kbo.config import get_model
from kbo.data import PlayerRepository
from kbo.vector_store import VectorStore
from kbo.collector import DocumentCollector

def main():
    parser=argparse.ArgumentParser(); parser.add_argument('player_id'); parser.add_argument('question',nargs='?',default='선수 배경')
    parser.add_argument('--title',help='동명이인 확인 후 직접 선택한 위키 제목 (LLM 키 불필요)')
    parser.add_argument('--refresh',action='store_true'); args=parser.parse_args()
    repo=PlayerRepository()
    if args.player_id not in repo.players:
        parser.error('존재하지 않는 player_id입니다.')
    collector=DocumentCollector(repo,VectorStore(),get_model())
    result=collector.collect_title(args.player_id,args.title) if args.title else collector.collect(args.player_id,args.question,args.refresh)
    print(json.dumps(result,ensure_ascii=False,indent=2))

if __name__=='__main__':
    main()
