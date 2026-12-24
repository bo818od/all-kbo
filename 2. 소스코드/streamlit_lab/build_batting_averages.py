"""실제 KBO CSV의 안타·타수를 합산한 통산 타율을 별도 파일로 출력합니다."""
import json
from kbo.config import ROOT
from kbo.data import PlayerRepository,fingerprint
from kbo.career import career_data
from sync_kbo_history import write_csv


def main():
    repo=PlayerRepository();data=career_data(repo);rows=[]
    for (pid,group),record in data.totals.items():
        if group!='Hitter' or record.get('H') in ('',None) or not record.get('AB') or int(record['AB'])<=0:continue
        # 시즌별 타율의 평균을 내지 않고, 정확히 합산 가능한 안타/타수를 나눕니다.
        rows.append({'player_id':pid,'name':record['name'],'team':record['team'],'first_season':record['first_season'],
                     'last_season':record['last_season'],'H':record['H'],'AB':record['AB'],
                     'AVG':f"{int(record['H'])/int(record['AB']):.3f}",
                     'source_urls':' | '.join(record['sources'])})
    rows.sort(key=lambda r:r['player_id'])
    write_csv(ROOT/'data/batting_career_averages.csv',rows,['player_id','name','team','first_season','last_season','H','AB','AVG','source_urls'])
    report={'rows':len(rows),'minimum_at_bats':None,'csv_sha256':fingerprint(repo.path),
            'calculation':'통산 안타 합계 / 통산 타수 합계. 타수 제한 없음. 빙고 조건은 반올림 전 비율로 판정',
            'missing':'안타/타수 누락 또는 범위가 불명확한 이적 시즌은 추정하지 않고 제외',
            'scope':'확보된 KBO 정규시즌 원기록 기준'}
    (ROOT/'data/batting_averages_manifest.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False))

if __name__=='__main__':main()
