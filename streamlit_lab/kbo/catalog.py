"""선수 목록·최신 시즌·사진·실제 타자 대 투수 기록을 화면에 제공합니다."""
import csv
import unicodedata
from .teams import franchise,current_order,ancestors
from pathlib import Path
from urllib.parse import urlsplit
from .config import ROOT


def read_optional_csv(path):
    path=Path(path)
    if not path.exists():
        return []
    with path.open(encoding='utf-8-sig',newline='') as file:
        return list(csv.DictReader(file))


def folded(text):
    return ''.join(unicodedata.normalize('NFKC',str(text)).casefold().split())


# 공식 사이트의 현재 10개 구단을 먼저 배치합니다. 과거 구단을 현재 구단으로 바꾸지는 않습니다.
CURRENT_TEAMS=('KT','삼성','KIA','LG','두산','SSG','롯데','NC','한화','키움')


def team_order(repo):
    # 저장소는 CSV 지문이 바뀔 때 새로 생성됩니다. 선수마다 전체 CSV를 재탐색하지 않습니다.
    cached=getattr(repo,'_team_order',None)
    if cached is not None:return list(cached)
    latest={}
    for row in repo.rows:
        label=franchise(row['team'])
        latest[label]=max(latest.get(label,0),int(row['season']))
    historical=[t for t in latest if t not in CURRENT_TEAMS]
    historical.sort(key=lambda t:-latest[t])
    ordered=current_order()+historical
    repo._team_order=tuple(ordered)
    return ordered


def season_records(repo,pid,group=None):
    """한 선수 아래 팀별 원기록을 보존하고, 최신 시즌·현재 구단 순서로 보여줍니다."""
    ranks={team:index for index,team in enumerate(team_order(repo))}
    return sorted([r for r in repo.players[pid] if r['position_group']==(group or repo.primary_group(pid))],
                  key=lambda row:(-int(row['season']),ranks[franchise(row['team'])]))


def player_debut_label(repo,pid):
    """확인된 데뷔연도가 없으면 첫 확보 시즌임을 명시해 데뷔를 추측하지 않습니다."""
    records=repo.players[pid]
    years={str(r.get('debut_year','')).strip() for r in records if str(r.get('debut_year','')).strip().isdigit()}
    if len(years)==1:return f'데뷔 {next(iter(years))}년'
    first=min(int(r['season']) for r in records)
    return f'첫 기록 {first}년'


def find_players(repo,query='',group='전체',team='전체',active_only=False):
    tokens=[folded(word) for word in query.split() if word.strip()]
    found=[]
    ranks={name:index for index,name in enumerate(team_order(repo))}
    latest_year=max((int(r['season']) for r in repo.rows),default=0)
    for pid,records in repo.players.items():
        ordered=season_records(repo,pid)
        latest=next((r for r in ordered if r['season']==ordered[0]['season'] and r['team']==r.get('current_team')),ordered[0])
        label='타자' if repo.primary_group(pid)=='Hitter' else '투수'
        # 실시간 엔트리를 추정하지 않고 최신 확보 시즌과 현재 10개 구단으로 범위를 한정합니다.
        current=int(latest['season'])==latest_year and latest['team'] in CURRENT_TEAMS
        if active_only and not current:continue
        searchable=folded(' '.join([pid,latest['name'],label]+[r['team'] for r in records]+[franchise(r['team']) for r in records]+[r.get('original_name','') for r in records]))
        if tokens and not all(token in searchable for token in tokens):continue
        if group!='전체' and label!=group:continue
        if team!='전체':
            if active_only and franchise(latest['team'])!=franchise(team):continue
            if not active_only and not any(franchise(r['team'])==franchise(team) for r in records):continue
        found.append({'player_id':pid,'name':latest['name'],'team':franchise(latest['team']),'original_team':latest['team'],
                      'position':label,'latest_season':latest['season'],'current':current,
                      'season_count':len({r['season'] for r in records}),
                      'appearances':float(latest.get('G') or 0)})
    # 가나다 대신 현재 구단 → 최근 시즌 → 출전 경기 수 순서입니다. 같은 이름도 ID로 구분합니다.
    return sorted(found,key=lambda row:(ranks.get(franchise(row['team']),ranks[franchise(row['team'])]),-int(row['latest_season']),-row['appearances'],row['player_id']))


class ProfileRepository:
    def __init__(self,path=None):
        self.profiles={r['player_id']:r for r in read_optional_csv(path or ROOT/'data/player_profiles.csv')}

    def get(self,pid):
        return self.profiles.get(pid,{})

    def photo(self,pid):
        p=self.get(pid)
        url=p.get('photo_url','')
        # 출처·이용조건이 확인되지 않은 사진은 화면에 내보내지 않습니다.
        if not (url.startswith('https://') and p.get('photo_license') and p.get('photo_source_url')):
            return None
        return p


class MatchupRepository:
    """상대전적은 시즌 성적에서 추정하지 않고 별도 원본 행으로만 계산합니다."""
    def __init__(self,path=None):
        self.rows=read_optional_csv(path or ROOT/'data/matchups.csv')

    def opponents(self,repo,pid,min_pa=10,season=None):
        if pid not in repo.players:
            return {'good':[],'bad':[],'eligible':0}
        hitter=repo.primary_group(pid)=='Hitter'
        own,other=('batter_id','pitcher_id') if hitter else ('pitcher_id','batter_id')
        groups={}
        for row in self.rows:
            if row.get(own)!=pid or (season and row.get('season')!=str(season)):
                continue
            if row.get('source_site')!='STATIZ' or urlsplit(row.get('source_url','')).hostname not in ('statiz.co.kr','www.statiz.co.kr'):
                continue
            opponent=row[other]
            if opponent not in repo.players:
                continue
            try:
                pa,ab,h=(int(row[key]) for key in ('PA','AB','H'))
                if not 0<=h<=ab<=pa:
                    continue
            except (ValueError,KeyError):
                continue
            item=groups.setdefault(opponent,{'player_id':opponent,'name':repo.players[opponent][0]['name'],
                       'PA':0,'AB':0,'H':0,'HR':0,'sources':set(),'seasons':set()})
            for key,value in [('PA',pa),('AB',ab),('H',h)]:
                item[key]+=value
            # HR 공란을 0으로 꾸미지 않습니다.
            if row.get('HR','').isdigit() and item['HR'] is not None:
                item['HR']+=int(row['HR'])
            else:
                item['HR']=None
            item['sources'].add(row['source_url']);item['seasons'].add(row['season'])
        eligible=[]
        for item in groups.values():
            if item['PA']>=min_pa and item['AB']>0:
                item['AVG']=item['H']/item['AB']
                item['sources']=sorted(item['sources']);item['seasons']=sorted(item['seasons'],reverse=True)
                eligible.append(item)
        ordered=sorted(eligible,key=lambda r:(r['AVG'] if hitter else -r['AVG'],r['PA']),reverse=True)
        # 두 그룹은 같은 선수를 중복 표시하지 않습니다. 후보가 1명뿐이면 양쪽으로 판단하지 않습니다.
        split=min(3,len(ordered)//2)
        return {'good':ordered[:split] if split else [],'bad':list(reversed(ordered[-split:])) if split else [],
                'eligible':len(ordered),'metric':'상대 타율' if hitter else '상대 피안타율'}
