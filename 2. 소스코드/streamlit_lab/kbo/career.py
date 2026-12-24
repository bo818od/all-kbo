"""통산은 개수/아웃 수를 합산합니다. 비율의 단순 평균과 누락값=0 처리는 하지 않습니다."""
from collections import defaultdict
from pathlib import Path
import csv,hashlib,json
from .config import ROOT
from .data import HITTER_STATS,PITCHER_STATS,innings_outs
from .teams import franchise

FILES=('awards.csv','positions.csv','career_overrides.csv','team_standings.json','season_supplements.csv','allstars.csv','player_traits.csv','player_traits_manifest.json','enrichment_sources/profiles.json','fielding_games.csv','fielding_manifest.json')

def read_csv(name):
    path=ROOT/'data'/name
    if not path.exists():return []
    with path.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))

def data_hash(repo):
    h=hashlib.sha256(repo.path.read_bytes())
    for name in FILES:
        p=ROOT/'data'/name
        h.update(name.encode());h.update(p.read_bytes() if p.exists() else b'')
    return h.hexdigest()

def metadata_stamp():
    return tuple((name,(ROOT/'data'/name).stat().st_mtime_ns,(ROOT/'data'/name).stat().st_size) for name in FILES if (ROOT/'data'/name).exists())

class CareerData:
    def __init__(self,repo):
        self.repo=repo;self.awards=defaultdict(list);self.positions=defaultdict(set);self.overrides=defaultdict(list);self.totals={};self.allstars=defaultdict(list)
        from .dominant_position import load_dominant_positions
        self.dominant_positions,self.dominant_position_sources=load_dominant_positions(repo)
        self.traits=defaultdict(lambda:defaultdict(set));self.trait_sources=defaultdict(list)
        manifest=ROOT/'data/player_traits_manifest.json'
        self.ambiguous_school_names=set(json.loads(manifest.read_text(encoding='utf-8')).get('ambiguous_school_names',[])) if manifest.exists() else set()
        for row in read_csv('player_traits.csv'):
            if row['player_id'] in repo.players:
                self.traits[row['player_id']][row['attribute']].add(row['value'])
                self.trait_sources[row['player_id']].append(row)
        for row in read_csv('allstars.csv'):
            if row['player_id'] in repo.players:self.allstars[row['player_id']].append(row)
        for row in read_csv('awards.csv'):
            if row['player_id'] in repo.players:self.awards[row['player_id']].append(row)
        for row in read_csv('positions.csv'):
            if row['player_id'] in repo.players:self.positions[row['player_id']].add(row['position'])
        for row in read_csv('career_overrides.csv'):
            if row['player_id'] in repo.players:self.overrides[row['player_id']].append(row)
        for pid,all_rows in repo.players.items():
            for group in {r['position_group'] for r in all_rows}:
                rows=[r for r in all_rows if r['position_group']==group]
                result={'player_id':pid,'name':rows[0]['name'],'season':'통산','team':' / '.join(dict.fromkeys(franchise(r['team']) for r in rows)),
                        'position_group':group,'first_season':min(r['season'] for r in rows),'last_season':max(r['season'] for r in rows),
                        'missing':{},'lower_bounds':{},'sources':sorted({url for r in rows for url in (r.get('source_url',''),r.get('supplement_source_url','')) if url})}
                for key in HITTER_STATS if group=='Hitter' else PITCHER_STATS:
                    if key in ('AVG','OBP','SLG','OPS','ERA','WHIP','WAR','WPCT'):continue
                    annual=defaultdict(list)
                    for row in rows:annual[row['season']].append(row)
                    total=0;missing=0
                    for year,parts in annual.items():
                        values=[part.get(key,'') for part in parts]
                        known=[innings_outs(v) if key=='IP' else int(float(v)) for v in values if v!='']
                        if len(parts)==1:
                            total+=known[0] if known else 0;missing+=not known
                        else:
                            # 합계/이적 전후 행의 범위가 겹칠 수 있어 함부로 더하지 않습니다.
                            # 가장 큰 확인값만 하한으로 쓰며 정확한 통산은 미확인으로 남깁니다.
                            total+=max(known,default=0);missing+=1
                            result.setdefault('ambiguous_seasons',set()).add(year)
                    result['lower_bounds'][key]=total
                    result[key]=(f'{total//3}.{total%3}' if key=='IP' else str(total)) if not missing else ''
                    if missing:result['missing'][key]=missing
                if group=='Hitter' and result.get('AB') and int(result['AB'])>0:
                    if result.get('H'):result['AVG']=f"{int(result['H'])/int(result['AB']):.3f}"
                    if all(result.get(k)!='' for k in ('H','2B','3B','HR')):
                        tb=int(result['H'])+int(result['2B'])+2*int(result['3B'])+3*int(result['HR'])
                        result['SLG']=f"{tb/int(result['AB']):.3f}"
                # 비율은 원자료의 분자/분모가 전부 있을 때만 계산합니다.
                if group=='Hitter' and all(result.get(k) not in ('',None) for k in ('H','BB','HBP','AB','SF')):
                    denominator=sum(int(result[k]) for k in ('AB','BB','HBP','SF'))
                    if denominator>0:
                        result['OBP']=f"{sum(int(result[k]) for k in ('H','BB','HBP'))/denominator:.3f}"
                        if result.get('SLG'):result['OPS']=f"{float(result['OBP'])+float(result['SLG']):.3f}"
                if group=='Pitcher':
                    from .data import pitching_win_percentage
                    win_pct=pitching_win_percentage(result.get('W'),result.get('L'))
                    result['WPCT']=f'{win_pct:.3f}' if win_pct is not None else ''
                if group=='Pitcher' and result.get('IP'):
                    outs=innings_outs(result['IP'])
                    if outs:
                        if result.get('ER') not in ('',None):result['ERA']=f"{int(result['ER'])*27/outs:.2f}"
                        if all(result.get(k) not in ('',None) for k in ('H','BB')):result['WHIP']=f"{(int(result['H'])+int(result['BB']))*3/outs:.3f}"
                # 외부 통산 도루는 출처가 제시한 합계/하한임을 보존합니다.
                for override in self.overrides[pid]:
                    if group!='Hitter':continue
                    metric=override['metric'];value=int(override['value'])
                    result['lower_bounds'][metric]=max(result['lower_bounds'].get(metric,0),value)
                    result.setdefault('external_metrics',{})[metric]=override
                    if override['qualifier']=='reported_total' and result['last_season']<'2026':
                        result[metric]=str(value);result['missing'].pop(metric,None)
                if 'ambiguous_seasons' in result:result['ambiguous_seasons']=sorted(result['ambiguous_seasons'])
                self.totals[(pid,group)]=result

    def record(self,pid,group=None):return self.totals[(pid,group or self.repo.primary_group(pid))]
    def franchises(self,pid):return {franchise(r['team']) for r in self.repo.players[pid]}
    def has_position(self,pid,position):
        known=self.positions[pid]
        if position=='투수':return self.repo.primary_group(pid)=='Pitcher'
        if position=='타자':return self.repo.primary_group(pid)=='Hitter'
        if position=='내야수':return bool(known&{'내야수','1루수','2루수','3루수','유격수'})
        return position in known
    def evidence(self,pid):
        record=self.record(pid)
        return {'id':pid+':career','player_id':pid,'title':record['name']+' 통산 집계·수상 근거','url':'data/career_totals.csv','source_type':'선수 통산 집계',
                'text':str({k:v for k,v in record.items() if k not in ('sources',)})+'\n수상: '+str(self.awards[pid])+'\n올스타: '+str(self.allstars[pid])+'\n투타/고교/지명: '+str(self.trait_sources[pid])}

def career_data(repo):
    stamp=metadata_stamp()
    if getattr(repo,'_career_stamp',None)!=stamp:
        repo._career_data=CareerData(repo);repo._career_stamp=stamp
    return repo._career_data
