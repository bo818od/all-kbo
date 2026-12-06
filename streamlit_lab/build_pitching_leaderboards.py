"""원기록을 유지하며 투수의 시즌·통산 승/패/이닝 순위를 별도 CSV로 저장합니다."""
import json
from kbo.config import ROOT
from kbo.data import PlayerRepository,fingerprint
from kbo.career import career_data
from kbo.rankings import rank_pitchers
from sync_kbo_history import write_csv


def main():
    repo=PlayerRepository();data=career_data(repo);rows=[]
    for metric in ('W','L','IP'):
        career=[dict(record,season='통산') for record in data.totals.values()]
        for scope in [career]+[[r for r in repo.rows if r['season']==year] for year in sorted({r['season'] for r in repo.rows})]:
            for row in rank_pitchers(scope,metric):
                rows.append(dict(row,source_url=' | '.join(row.get('sources',[])) or row.get('source_url','')))
    fields=['season','rank','player_id','name','team','position_group','ranking_metric','ranking_value','W','L','IP','ranking_scope','source_url']
    write_csv(ROOT/'data/pitching_leaderboards.csv',rows,fields)
    report={'rows':len(rows),'players':len({r['player_id'] for r in rows}),'csv_sha256':fingerprint(repo.path),
            'scope':'확보된 정규시즌 CSV와 정확히 합산 가능한 통산. 공식 리그 전체 역대 순위임을 보장하지 않음',
            'ties':'공동 순위: 1,2,2,4','missing':'미확인 수치 및 합계/분할이 불명확한 같은 시즌 다팀 행은 제외','innings':'아웃 수로 비교'}
    (ROOT/'data/pitching_leaderboards_manifest.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False))

if __name__=='__main__':main()
