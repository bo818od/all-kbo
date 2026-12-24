# -*- coding: utf-8 -*-
"""KBO 기록의 공개 보관본을 고정 커밋으로 내려받아 CSV에 추가합니다.

공식 사이트 직접 수집과 구별합니다. 출처 미확인 사용자 기록은 가져오지 않으며
통산/포스트시즌 표는 합치지 않습니다. 숫자·팀·이름은 확보한 시즌 JSON에서만 읽습니다.
"""
import argparse
import csv
import hashlib
import json
import math
import re
from collections import defaultdict
from datetime import datetime,timezone
from pathlib import Path
from urllib.parse import urlsplit
import requests
from kbo.config import ROOT
from kbo.data import HITTER_STATS,PITCHER_STATS,innings_outs

REPO='PsyproLEE/KBO_statics'
COMMIT='6e3c2ac50ea8cc3f6d206f736aaa6704e05ff1fa'
RAW=f'https://raw.githubusercontent.com/{REPO}/{COMMIT}/'
PREFIX='web/public/data/'
META=['source_site','source_url','snapshot_url','official_player_id','primary_group','original_name','quality_notes','current_team','collected_at']
RATES={'AVG','OBP','SLG','OPS','ERA','WHIP','WAR'}


def read_csv(path):
    with Path(path).open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))


def write_csv(path,rows,fields):
    path=Path(path);temp=path.with_suffix('.tmp')
    with temp.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields,lineterminator='\n');w.writeheader();w.writerows([{k:r.get(k,'') for k in fields} for r in rows])
    temp.replace(path)


def innings(value):
    """224 2/3이닝은 224.2 표기로 바꿉니다. 소수 224.666으로 만들지 않습니다."""
    value=str(value).strip().replace('⅓',' 1/3').replace('⅔',' 2/3')
    if re.fullmatch(r'[12]/3',value):return '0.'+value[0]
    match=re.fullmatch(r'(\d+)\s+([012])/3',value)
    if match:return match[1]+'.'+match[2]
    innings_outs(value)
    return value


def numeric(value,key):
    value=str(value).strip().replace(',','')
    if value in ('','-','--','None','null','∞','inf','NaN'):return ''
    if key=='IP':return innings(value)
    number=float(value)
    if not math.isfinite(number):return ''
    if number<0 and key!='WAR':raise ValueError('음수 '+key)
    if key not in RATES:
        if number!=int(number):raise ValueError('정수가 아닌 '+key)
        return str(int(number))
    return value


def primary_type(records,profile):
    position=profile.get('position','')
    if '투수' in position:return 'Pitcher'
    if any(word in position for word in ('내야수','외야수','포수')):return 'Hitter'
    year=max(r['season'] for r in records)
    latest=[r for r in records if r['season']==year]
    pitches=sum(innings_outs(r.get('IP','')) or 0 for r in latest if r['position_group']=='Pitcher')
    pa=sum(float(r.get('PA') or 0) for r in latest if r['position_group']=='Hitter')
    if pa<50 and any(r['position_group']=='Pitcher' for r in latest):return 'Pitcher'
    return 'Hitter' if any(r['position_group']=='Hitter' for r in latest) else 'Pitcher'


def download(cache,refresh=False):
    paths=['README.md',PREFIX+'meta.json',PREFIX+'players.json',PREFIX+'hitters.json',PREFIX+'pitchers.json']+[PREFIX+f'season/{year}.json' for year in range(1982,2026)]
    manifest=[]
    for path in paths:
        target=cache/path;target.parent.mkdir(parents=True,exist_ok=True)
        if refresh or not target.exists():
            response=requests.get(RAW+path,headers={'User-Agent':'AllOfKBO/1.0 data-import'},timeout=45)
            response.raise_for_status();target.write_bytes(response.content)
        manifest.append({'path':path,'url':RAW+path,'sha256':hashlib.sha256(target.read_bytes()).hexdigest(),'bytes':target.stat().st_size})
    return manifest


def build(cache,original=None):
    profiles=json.loads((cache/(PREFIX+'players.json')).read_text(encoding='utf-8-sig'))
    meta=json.loads((cache/(PREFIX+'meta.json')).read_text(encoding='utf-8-sig'))
    grouped=defaultdict(list);rejected=[];duplicates=0
    files=[(year,cache/(PREFIX+f'season/{year}.json')) for year in range(1982,2026)]
    current={'season':meta['season'],'hitters':json.loads((cache/(PREFIX+'hitters.json')).read_text(encoding='utf-8-sig')),
             'pitchers':json.loads((cache/(PREFIX+'pitchers.json')).read_text(encoding='utf-8-sig'))}
    datasets=[(year,json.loads(path.read_text(encoding='utf-8-sig')),PREFIX+f'season/{year}.json') for year,path in files]
    datasets.append((int(meta['season']),current,PREFIX+'hitters.json'))
    # 원본 CSV의 필드는 유지하고 원문 추적·역할 구분용 열만 추가합니다.
    fields=list(dict.fromkeys(['player_id','name','season','team','position_group','bats_throws','birth_date','debut_year','profile_url']+list(HITTER_STATS)+list(PITCHER_STATS)+META))
    for year,dataset,path in datasets:
        if int(dataset['season'])!=year:raise ValueError('JSON 시즌과 파일명이 다릅니다.')
        for group,key in [('Hitter','hitters'),('Pitcher','pitchers')]:
            for item in dataset[key]:
                uid=str(item.get('playerId',''));name=item.get('선수명','').strip();team=item.get('팀명','').strip()
                if not uid.isdigit() or not name or not team:
                    rejected.append({'year':year,'id':uid,'reason':'ID/이름/팀 누락'});continue
                row={k:'' for k in fields}
                row.update(player_id='KBO-'+uid,name=name,season=str(year),team=team,position_group=group,
                           official_player_id=uid,source_site='KBO 공개 미러',source_url=item.get('detailUrl',''),
                           snapshot_url=RAW+(PREFIX+('hitters.json' if group=='Hitter' else 'pitchers.json') if year==meta['season'] else path))
                try:
                    stats=HITTER_STATS if group=='Hitter' else PITCHER_STATS
                    for stat in stats:
                        if stat in item:row[stat]=numeric(item[stat],stat)
                    if group=='Hitter' and row.get('H') and row.get('AB') and int(row['H'])>int(row['AB']):raise ValueError('H>AB')
                    if group=='Hitter' and not row.get('OPS') and row.get('OBP') and row.get('SLG'):
                        row['OPS']=f"{float(row['OBP'])+float(row['SLG']):.3f}"
                        row['quality_notes']='OPS는 원본 OBP+SLG로 계산'
                    if group=='Pitcher' and row.get('WHIP') and float(row['WHIP'])==0 and (int(row.get('H') or 0)+int(row.get('BB') or 0))>0:
                        row['WHIP']='';row['quality_notes']='원본 WHIP=0이나 피안타/볼넷 존재: 값 미확인으로 제외'
                except ValueError as error:
                    rejected.append({'year':year,'id':uid,'reason':str(error)});continue
                profile=profiles.get(uid,{})
                row['profile_url']=row['source_url']
                birth=profile.get('birth','')
                match=re.fullmatch(r'(\d{4})년\s*(\d{2})월\s*(\d{2})일',birth)
                row['birth_date']='-'.join(match.groups()) if match else ''
                grouped[uid].append(row)
    types={uid:primary_type(rows,profiles.get(uid,{})) for uid,rows in grouped.items()}
    names={uid:profiles.get(uid,{}).get('name') or sorted(rows,key=lambda r:int(r['season']),reverse=True)[0]['name'] for uid,rows in grouped.items()}
    # 이름이나 소속팀이 아닌 공식 ID만 사용하므로 이적 전후에도 한 선수입니다.
    mapping={};links=[]
    merged={}
    for uid,rows in grouped.items():
        pid=mapping.get(uid,'KBO-'+uid)
        for row in rows:
            row['player_id']=pid;row['primary_group']=types[uid]
            if row['name']!=names[uid]:row['original_name']=row['name']
            row['name']=names[uid]
            key=(pid,row['season'],row['team'],row['position_group'])
            if key in merged:duplicates+=1
            merged[key]=row
    rows=sorted(merged.values(),key=lambda r:(r['player_id'],-int(r['season']),r['position_group'],r['team']))
    return rows,fields,profiles,mapping,links,rejected,duplicates


def sync(cache,output,refresh=False):
    cache=Path(cache);output=Path(output)
    output.mkdir(parents=True,exist_ok=True)
    manifest=download(cache,refresh)
    rows,fields,profiles,mapping,links,rejected,duplicates=build(cache)
    # 직접 확보한 원문이 있는 값은 보관본보다 우선합니다. 재수집해도 잃어버리지 않습니다.
    existing=read_csv(output/'players.csv') if (output/'players.csv').exists() else []
    official=[r for r in existing if r.get('source_site')=='KBO 공식 직접 확보']
    merged={(r['player_id'],r['season'],r['team'],r['position_group']):r for r in rows}
    for row in official:
        key=(row['player_id'],row['season'],row['team'],row['position_group'])
        base=merged.get(key,{})
        base.update({k:v for k,v in row.items() if v})
        merged[key]=base
    rows=sorted(merged.values(),key=lambda r:(r['player_id'],-int(r['season']),r['position_group'],r['team']))
    fields=list(dict.fromkeys(fields+[k for r in official for k in r]))
    # 저장 전에 ID/정수/기록 수치를 검사합니다. 실패 시 현재 파일을 교체하지 않습니다.
    temp=output/'players_candidate.csv';write_csv(temp,rows,fields)
    from validate_data import validate
    result=validate(temp)
    if not result['ok']:
        temp.unlink();raise ValueError('검증 실패: '+str(result['errors'][:10]))
    temp.replace(output/'players.csv')
    write_csv(output/'player_identity_links.csv',links,['official_player_id','player_id','name','method'])
    photo_path=output/'player_profiles.csv';existing_photos={r['player_id']:r for r in read_csv(photo_path)} if photo_path.exists() else {};old_photos={}
    photo_fields=['player_id','photo_url','photo_source_url','photo_license','photo_credit','statiz_url','birth_date','position','official_player_id','local_photo','current_team']
    present_ids={r['player_id'] for r in rows}
    # 추가로 확보한 은퇴 선수 사진·명시적 이용허락을 재수집 시에도 보존합니다.
    old_photos.update({pid:profile for pid,profile in existing_photos.items() if pid in present_ids})
    for uid,profile in profiles.items():
        pid=mapping.get(uid,'KBO-'+uid)
        if pid not in present_ids or not profile.get('photo'):continue
        if pid in old_photos and old_photos[pid].get('photo_license','').startswith('CC '):continue
        roles=profile.get('roles',[]);role='Pitcher' if '투수' in profile.get('position','') else 'Hitter'
        url=f'https://www.koreabaseball.com/Record/Player/{role}Detail/Basic.aspx?playerId={uid}'
        old_photos[pid]={'player_id':pid,'photo_url':profile['photo'],'photo_source_url':url,
                        'photo_license':'KBO·구단/이미지 제공처 권리 (외부 원문 참조)',
                        'photo_credit':'KBO 공식 프로필 · 공개 미러의 원문 이미지 URL','official_player_id':uid,
                        'birth_date':profile.get('birth',''),'position':profile.get('position',''),
                        'local_photo':existing_photos.get(pid,{}).get('local_photo',''),
                        'current_team':existing_photos.get(pid,{}).get('current_team','')}
    write_csv(photo_path,[r for pid,r in old_photos.items() if pid in present_ids],photo_fields)
    photo_manifest={'source':'KBO 공개 보관본의 공식 프로필 원문 이미지',
                    'total_profiles':len([pid for pid in old_photos if pid in present_ids]),
                    'cc_photo_references':sum(pid in present_ids and p.get('photo_license','').startswith('CC ') for pid,p in old_photos.items()),
                    'binary_photos_downloaded':any(r.get('local_photo') for r in old_photos.values()),'photo_binaries_downloaded':sum(bool(r.get('local_photo')) for r in old_photos.values()),
                    'note':'사진은 외부 원문 URL로 연결합니다. KBO/구단 사진에 CC 이용허락을 주장하지 않으며 이미지 서버 연결이 필요합니다.'}
    (output/'photo_manifest.json').write_text(json.dumps(photo_manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    report={'repository':REPO,'commit':COMMIT,'mode':'KBO 공개 보관본 수집 (공식 사이트 직접 수집 아님)',
            'collected_at':datetime.now(timezone.utc).isoformat(),'rows':len(rows),'unique_players':len(present_ids),
            'seasons':sorted({r['season'] for r in rows}),'unverified_user_rows_included':0,'identity_links':len(links),
            'photo_references':len([pid for pid in old_photos if pid in present_ids]),'photo_binaries_downloaded':sum(bool(r.get('local_photo')) for r in old_photos.values()),
            'duplicate_source_rows_collapsed':duplicates,'rejected_rows':rejected,
            'quality_note_rows':sum(bool(r.get('quality_notes')) for r in rows),'sources':manifest,
            'source_caveat':'원저장소가 KBO 홈페이지 수집본이라고 명시한 공개 JSON. 수집 당시 홈페이지와 전 행 대조한 것은 아님. 별도 라이선스 미명시로 원문·권리 확인 필요.'}
    (output/'history_collection.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    return {k:v for k,v in report.items() if k not in ('sources','rejected_rows')}|{'rejected_count':len(rejected)}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache',type=Path,default=Path.home()/'.cache/allofkbo'/COMMIT)
    parser.add_argument('--output',type=Path,default=ROOT/'data');parser.add_argument('--refresh',action='store_true')
    args=parser.parse_args();print(json.dumps(sync(args.cache,args.output,args.refresh),ensure_ascii=False,indent=2))
