"""시즌 기록으로 통산 개수·비율과 누락 여부를 별도 파일에 저장합니다."""
import json
from kbo.config import ROOT
from kbo.data import PlayerRepository,HITTER_STATS,PITCHER_STATS
from kbo.career import career_data
from sync_kbo_history import write_csv

def main():
    repo=PlayerRepository();data=career_data(repo);rows=[]
    fields=list(dict.fromkeys(['player_id','name','position_group','first_season','last_season','team']+list(HITTER_STATS)+list(PITCHER_STATS)+['missing_metrics','confirmed_lower_bounds','source_urls']))
    for record in data.totals.values():
        row=dict(record);row['missing_metrics']=json.dumps(row['missing'],ensure_ascii=False);row['confirmed_lower_bounds']=json.dumps(row['lower_bounds'],ensure_ascii=False);row['source_urls']=' | '.join(row['sources']);rows.append(row)
    write_csv(ROOT/'data/career_totals.csv',rows,fields)
    print(f'통산 {len(rows)}개 유형 기록 / {len(repo.players)}명 (누락은 빈칸·확인 하한 별도 보존)')
if __name__=='__main__':main()
