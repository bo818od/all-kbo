"""KBO 승·패 원기록을 유지하고 시즌·통산 승률을 저장합니다."""
import json
from kbo.config import ROOT
from kbo.data import load_rows,PlayerRepository,pitching_win_percentage,fingerprint
from kbo.career import career_data
from sync_kbo_history import write_csv


def main():
    raw=load_rows();fields=list(raw[0])
    if 'WPCT' not in fields:fields.append('WPCT')
    for row in raw:
        if row['position_group']!='Pitcher':row['WPCT']='';continue
        value=pitching_win_percentage(row.get('W'),row.get('L'))
        row['WPCT']=f'{value:.3f}' if value is not None else ''
    write_csv(ROOT/'data/players.csv',raw,fields)
    repo=PlayerRepository();data=career_data(repo);records=[]
    for row in repo.rows:
        if row['position_group']=='Pitcher' and row.get('WPCT'):records.append(dict(row,scope='시즌'))
    for (pid,group),row in data.totals.items():
        if group=='Pitcher' and row.get('WPCT'):
            records.append(dict(row,season='통산',scope='통산',source_url=' | '.join(row['sources'])))
    write_csv(ROOT/'data/pitching_win_percentages.csv',records,['player_id','name','season','team','scope','W','L','WPCT','source_url'])
    report={'rows':len(records),'season_rows':sum(r['scope']=='시즌' for r in records),'career_rows':sum(r['scope']=='통산' for r in records),
            'formula':'W / (W + L)','zero_decisions':'미확인(빈칸), 0 또는 1로 추정하지 않음',
            'career':'정확히 합산 가능한 통산 승과 패로 계산. 시즌 승률 평균 사용 안 함','csv_sha256':fingerprint(repo.path)}
    (ROOT/'data/pitching_win_percentages_manifest.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False))

if __name__=='__main__':main()
