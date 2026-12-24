"""모든 칸의 정답 및 9명 서로 다른 정답의 존재를 확인한 뒤 Grid를 반환합니다."""
import json
import random
from dataclasses import dataclass, field
from .data import fingerprint, number, innings_outs

CACHE_VERSION=23
DIFFICULTY_MIN_CANDIDATES={'쉬움':20,'보통':10,'어려움':5}
# None은 상한이 없다는 뜻입니다. 각 칸은 쉬움 20명·보통 10명·어려움 5명 이상입니다.
DIFFICULTY_MAX_CANDIDATES={'쉬움':None,'보통':None,'어려움':None}


def candidate_range_label(difficulty):
    minimum=DIFFICULTY_MIN_CANDIDATES[difficulty];maximum=DIFFICULTY_MAX_CANDIDATES[difficulty]
    return f'{minimum}명 이상' if maximum is None else f'{minimum}명 이상 {maximum}명 이하'


def condition_catalog(repo):
    from collections import Counter
    from .teams import current_order,ancestors
    from .career import career_data
    rows=[{'id':'team:'+team,'kind':'franchise','value':team,'family':'team:'+team,
           'label':team+' 소속 경험','ancestors':list(ancestors(team))} for team in current_order()]
    # 한 조건에는 한 구단만 묻습니다. 같은 구단은 동일 family라 행/열 전체에서 한 번만 나옵니다.
    columns=[]
    # 난이도별 후보 수 범위를 만족하는 교집합을 찾도록 여러 통산 기준을 준비합니다.
    for metric,bounds in [('HR',[20,50,100,200,300,400]),('H',[100,300,500,1000,1500,2000,2500]),
                         ('RBI',[50,100,300,500,1000,1500]),('SB',[20,50,100,150,200,300,400,500]),
                         ('W',[10,30,50,100,150,200]),('SV',[10,30,50,100,200,300]),
                         ('HLD',[10,30,50,100,150,200]),('SO',[100,300,500,1000,1500,2000]),
                         ('IP',[100,300,500,1000,1500,2000]),('G',[100,300,500,1000,1500,2000])]:
        for value in bounds:
            columns.append({'id':f'career:{metric}:{value}','kind':'career_stat','metric':metric,'op':'ge','value':value,'family':'career:'+metric,'label':f'통산 {metric} {value} 이상'})
    for value in [.250,.260,.270,.280,.290,.300,.310,.320]:
        columns.append({'id':f'career:AVG:{value:.3f}','kind':'career_stat','metric':'AVG','op':'ge','value':value,
                        'family':'career:AVG','label':f'통산 타율 {value:.3f} 이상'})
    for value in [.400,.500,.550,.600,.650,.700,.750,.800]:
        columns.append({'id':f'career:WPCT:{value:.3f}','kind':'career_stat','metric':'WPCT','op':'ge','value':value,
                        'family':'career:WPCT','label':f'통산 승률 {value:.3f} 이상'})
    for award,bounds in [('MVP',[1,2]),('신인상',[1]),('골든글러브',[1,3,5,7])]:
        for value in bounds:
            label='신인왕 수상' if award=='신인상' else award+f' {value}회 이상'
            columns.append({'id':f'award:{award}:{value}','kind':'award','value':award,'minimum':value,'op':'ge','family':'award:'+award,'label':label})
    from .allstar import years
    data=career_data(repo)
    from .dominant_position import POSITION_GROUPS
    for position in POSITION_GROUPS:
        if position not in data.dominant_positions.values():continue
        columns.append({'id':'dominant_position:'+position,'kind':'dominant_position','value':position,
                        'family':'dominant_position','label':position})
    for event,bounds in [('all',[1,3,5,7,10]),('mvp',[1,2])]:
        for minimum in bounds:
            if sum(len(years(data,pid,event))>=minimum for pid in repo.players)<1:continue
            label=f'올스타 선정·참여 · 확보 명단 {minimum}회 이상' if event=='all' else f'올스타전 MVP {minimum}회 이상'
            columns.append({'id':f'allstar:{event}:{minimum}','kind':'allstar','value':event,'minimum':minimum,'op':'ge','family':'allstar:'+event,'label':label})
    counts=Counter(int(day[:4]) for day in birth_dates(repo,career_data(repo)).values())
    # 빙고에서는 특정 출생연도 대신 10년 단위 조건만 사용합니다.
    for decade in sorted({year//10*10 for year in counts}):
        if sum(count for year,count in counts.items() if year//10*10==decade)>=1:
            columns.append({'id':f'birth_decade:{decade}','kind':'birth_decade','value':decade,'family':'birth','label':f'{decade}년대생'})
    # 확인된 투타 속성만 출제합니다. 고교와 지명 원자료는 별도로 보존합니다.
    from .traits import TRAIT_LABELS,condition_values
    for attribute in TRAIT_LABELS:
        # 고교·지명 기록은 데이터에 보존하지만 빙고 문제에는 사용하지 않습니다.
        if attribute in ('high_school','draft_round'):continue
        counts=Counter(value for pid in repo.players for value in condition_values(repo,data,pid,attribute))
        for value,count in sorted(counts.items()):
            if count<1:continue
            label=value
            label=('투수 '+value) if attribute=='throws' else ('타자 '+value) if attribute=='bats' else label
            family='trait:handedness' if attribute in ('throws','bats','bats_throws') else 'trait:'+attribute
            columns.append({'id':f'trait:{attribute}:{value}','kind':'trait','attribute':attribute,'value':value,'family':family,'label':label})
    return rows,columns


def birth_dates(repo,data):
    # 서로 다른 생일이 연결되거나 날짜가 없는 선수는 출생 조건에 사용하지 않습니다.
    if not hasattr(data,'_grid_birth_dates'):
        known={pid:{r['birth_date'] for r in rows if r.get('birth_date')} for pid,rows in repo.players.items()}
        data._grid_birth_dates={pid:next(iter(dates)) for pid,dates in known.items() if len(dates)==1}
    return data._grid_birth_dates


def matches(row,condition):
    if condition['kind']!='stat':
        return row[condition['kind']]==condition['value']
    # 투수의 HR은 피홈런입니다. 타자의 홈런 조건으로 잘못 정답 처리하지 않습니다.
    metric=condition['metric']
    if metric in ('HR','H','RBI','SB','AVG') and row['position_group']!='Hitter':return False
    if metric in ('W','SV','HLD','IP','ERA') and row['position_group']!='Pitcher':return False
    raw=row.get(condition['metric'])
    value=innings_outs(raw) if condition['metric']=='IP' else number(raw)
    bound=innings_outs(str(condition['value'])) if condition['metric']=='IP' else condition['value']
    return value is not None and (value>=bound if condition['op']=='ge' else value<=bound)

def player_matches(repo,pid,condition,data=None):
    from .career import career_data
    from .data import innings_outs
    from .teams import franchise
    data=data or career_data(repo);kind=condition['kind']
    if kind=='franchise':return condition['value'] in data.franchises(pid)
    if kind=='franchise_all':return set(condition['value'])<=data.franchises(pid)
    if kind=='trait':
        from .traits import condition_values
        return condition['value'] in condition_values(repo,data,pid,condition['attribute'])
    if kind=='award':
        count=sum(a['award']==condition['value'] for a in data.awards[pid])
        return 0<count<=condition['maximum'] if condition.get('op')=='le' else count>=condition.get('minimum',1)
    if kind=='allstar':
        from .allstar import years
        count=len(years(data,pid,condition['value']))
        return 0<count<=condition['maximum'] if condition.get('op')=='le' else count>=condition.get('minimum',1)
    if kind=='position':return data.has_position(pid,condition['value'])
    if kind=='dominant_position':return data.dominant_positions.get(pid)==condition['value']
    if kind in ('birth_year','birth_decade'):
        day=birth_dates(repo,data).get(pid)
        if not day:return False
        year=int(day[:4])
        return (year if kind=='birth_year' else year//10*10)==condition['value']
    if kind=='career_stat':
        metric=condition['metric'];group=repo.primary_group(pid)
        # 투수가 타석에 섰던 기록이 있어도 빙고의 타격 조건 정답으로 사용하지 않습니다.
        if metric in ('HR','H','RBI','SB','AVG') and group!='Hitter':return False
        if metric in ('W','WPCT','SV','HLD','SO','IP') and group!='Pitcher':return False
        record=data.totals.get((pid,'Hitter')) if metric=='AVG' else data.record(pid)
        if record is None:return False
        if metric=='AVG':
            # 반올림된 시즌 타율의 평균 대신 정확한 통산 안타/타수를 비교합니다.
            from fractions import Fraction
            if not record.get('AB') or record.get('H') in ('',None):return False
            ab=int(record['AB']);hits=int(record['H']);bound=Fraction(str(condition['value']))
            return ab>0 and (hits*bound.denominator<=ab*bound.numerator if condition.get('op')=='le' else hits*bound.denominator>=ab*bound.numerator)
        if metric=='WPCT':
            from fractions import Fraction
            if record.get('W') in ('',None) or record.get('L') in ('',None):return False
            wins=int(record['W']);losses=int(record['L']);bound=Fraction(str(condition['value']))
            return wins+losses>0 and (wins*bound.denominator<=(wins+losses)*bound.numerator if condition.get('op')=='le' else wins*bound.denominator>=(wins+losses)*bound.numerator)
        if condition.get('op')=='le':
            # 하한만으로는 이하를 증명할 수 없습니다. 정확한 통산 값이 있는 선수만 인정합니다.
            raw=record.get(metric)
            value=innings_outs(raw) if metric=='IP' else number(raw)
            bound=innings_outs(str(condition['value'])) if metric=='IP' else condition['value']
            return value is not None and value<=bound
        value=record['lower_bounds'].get(metric)
        bound=innings_outs(str(condition['value'])) if metric=='IP' else condition['value']
        # 누락된 값이 있어도 확보한 하한이 이미 이상 조건을 충족할 때만 정답입니다.
        return value is not None and value>=bound
    return any(matches(row,condition) for row in repo.players[pid])


def pair_key(first,second):
    return '|'.join(sorted((first,second)))


def build_cache(repo,path=None):
    from itertools import combinations
    from .career import data_hash,career_data
    rows,cols=condition_catalog(repo);conditions=rows+cols;cells={};data=career_data(repo)
    sets={c['id']:{pid for pid in repo.players if player_matches(repo,pid,c,data)} for c in conditions}
    # 팀×팀, 기록×기록, 출생연도×수상 등 어느 축으로 배치해도 같은 원자료를 사용합니다.
    for first,second in combinations(conditions,2):
        if first['family']!=second['family']:
            cells[pair_key(first['id'],second['id'])]=sorted(sets[first['id']]&sets[second['id']])
    result={'version':CACHE_VERSION,'unique_players':len(repo.players),'csv_sha256':fingerprint(repo.path),
            'data_sha256':data_hash(repo),'rows':rows,'columns':cols,'conditions':conditions,'cells':cells}
    if path:
        # 이하 조건은 후보가 많으므로 기계용 캐시의 공백을 줄여 저장 용량을 아낍니다.
        path.parent.mkdir(parents=True,exist_ok=True);temp=path.with_suffix('.tmp');temp.write_text(json.dumps(result,ensure_ascii=False,separators=(',',':')),encoding='utf-8');temp.replace(path)
    return result


def load_cache(repo,path):
    from .career import data_hash
    from pathlib import Path
    from .config import ROOT
    path=Path(path)
    # Windows 줄바꿈 등으로 재색인이 필요해도 Git에서 관리하는 기본 캐시는 덮어쓰지 않습니다.
    runtime=path.with_name('grid_cache.runtime.json') if path.resolve()==(ROOT/'data/grid_cache.json').resolve() else path
    digest=data_hash(repo)
    for candidate in dict.fromkeys((runtime,path)):
        try:
            data=json.loads(candidate.read_text(encoding='utf-8'))
            if data['version']==CACHE_VERSION and data['data_sha256']==digest:return data
        except (OSError,ValueError,KeyError):pass
    return build_cache(repo,runtime)


def distinct_solution(cells):
    """후보가 적은 칸부터 배정하는 백트래킹으로 9명의 서로 다른 답을 찾습니다."""
    order=sorted(cells,key=lambda k:len(cells[k]))
    assigned={}
    def visit(index,used):
        if index==len(order):
            return True
        key=order[index]
        for pid in cells[key]:
            if pid not in used:
                assigned[key]=pid
                if visit(index+1,used|{pid}):
                    return True
        assigned.pop(key,None)
        return False
    return dict(assigned) if visit(0,set()) else None

def generate_grid(cache,difficulty='어려움',seed=None,style='통산·수상'):
    if difficulty not in DIFFICULTY_MAX_CANDIDATES:raise ValueError('난이도를 확인하세요.')
    if style not in ('통산·수상','구단·통산·수상·출생','팀 × 기록','팀·포지션 × 기록','통산·수상·포지션','랜덤'):
        raise ValueError('조건 유형을 확인하세요.')
    rng=random.Random(seed);minimum=DIFFICULTY_MIN_CANDIDATES[difficulty];maximum=DIFFICULTY_MAX_CANDIDATES[difficulty]
    conditions={c['id']:c for c in cache['conditions'] if c['kind'] not in ('position','latest_position','current_position','franchise_all','birth_year') and c.get('attribute') not in ('high_school','draft_round')}
    neighbors={key:set() for key in conditions}
    for key,players in cache['cells'].items():
        # 기록의 수치 조건은 '이상', 여기서는 두 조건의 실제 정답 교집합 크기를 제한합니다.
        if minimum<=len(players) and (maximum is None or len(players)<=maximum):
            first,second=key.split('|')
            if first in conditions and second in conditions:
                neighbors[first].add(second);neighbors[second].add(first)
    def category(c):
        if c['kind']=='allstar':return 'award'
        if c['kind'].startswith('birth_'):return 'birth'
        if c['kind']=='trait':return 'handedness'
        if c['kind'].startswith('franchise'):return 'franchise'
        return c['kind']
    pool={kind:[key for key,c in conditions.items() if category(c)==kind and len(neighbors[key])>=3]
          for kind in ('franchise','career_stat','award','birth','handedness','dominant_position')}
    # 조건 종류를 섞은 뒤 위치까지 섞어 행/열이 특정 종류로 고정되지 않게 합니다.
    templates=[['franchise','franchise','career_stat','career_stat','award','handedness'],
               ['franchise','franchise','career_stat','award','handedness','birth'],
               ['franchise','franchise','career_stat','career_stat','award','dominant_position'],
               ['franchise','franchise','career_stat','career_stat','handedness','dominant_position'],
               ['franchise','franchise','career_stat','award','handedness','dominant_position']]
    order=[0,3,1,4,2,5]
    for attempt in range(120):
        template=list(rng.choice(templates));rng.shuffle(template)
        placed={};families=set();visited=0
        def available(slot):
            opposite=[key for index,key in placed.items() if (index<3)!=(slot<3)]
            return [key for key in pool[template[slot]] if conditions[key]['family'] not in families
                    and all(key in neighbors[other] for other in opposite)]
        def visit(depth):
            nonlocal visited
            visited+=1
            if visited>2000:return None
            if depth==6:
                rows=[conditions[placed[i]] for i in range(3)];cols=[conditions[placed[i]] for i in range(3,6)]
                cells={f'{i},{j}':cache['cells'][pair_key(r['id'],c['id'])] for i,r in enumerate(rows) for j,c in enumerate(cols)}
                solution=distinct_solution(cells)
                if solution:return rows,cols,cells,solution
                return None
            slot=order[depth];choices=available(slot);rng.shuffle(choices)
            opposite=[key for index,key in placed.items() if (index<3)!=(slot<3)]
            if opposite:
                # 후보가 적은 조합부터 탐색하며 난이도 하한·상한을 완화하지 않습니다.
                choices.sort(key=lambda key:rng.random()*sum(len(cache['cells'][pair_key(key,other)]) for other in opposite))
            # 후보 수 기준을 지키는 조합 중에서는 대체로 투타 조합을 먼저 시도합니다.
            if template[slot]=='handedness' and rng.random()<.75:
                choices.sort(key=lambda key:conditions[key].get('attribute')!='bats_throws')
            for key in choices:
                family=conditions[key]['family'];placed[slot]=key;families.add(family)
                if all(available(index) for index in order[depth+1:]):
                    result=visit(depth+1)
                    if result:return result
                families.remove(family);placed.pop(slot)
            return None
        result=visit(0)
        if result:
            rows,cols,cells,solution=result;kinds={c['kind'] for c in rows+cols}
            label='·'.join(name for kind,name in [('franchise','구단'),('career_stat','통산'),('award','수상'),('allstar','올스타'),('birth','출생'),('trait','투타'),('dominant_position','포지션')]
                           if kind in kinds or (kind=='birth' and any(k.startswith('birth_') for k in kinds)) or (kind=='franchise' and 'franchise_all' in kinds))
            return {'version':CACHE_VERSION,'rows':rows,'columns':cols,'candidates':cells,'difficulty':difficulty,
                    'style':label,'solution':solution,'minimum_candidates':minimum,'maximum_candidates':maximum,'csv_sha256':cache['csv_sha256'],'data_sha256':cache['data_sha256']}
    raise ValueError(f'모든 칸의 후보가 {candidate_range_label(difficulty)}이며 서로 다른 정답 9명을 갖는 문제를 만들 수 없습니다.')

@dataclass
class GridGame:
    grid: dict
    answers: dict = field(default_factory=dict)
    earned: dict = field(default_factory=dict)
    mistakes: int = 0
    hints: set = field(default_factory=set)

    @property
    def guesses_used(self):
        return len(self.answers)+self.mistakes

    @property
    def guess_limit(self):
        # None은 횟수 제한이 없음을 뜻합니다. 이전 호출 코드와의 호환용 속성입니다.
        return None

    @property
    def guesses_left(self):
        return None

    @property
    def finished(self):
        return len(self.answers)==9

    @property
    def score(self):
        return sum(self.earned.values())-10*self.mistakes-10*len(self.hints)

    def submit(self,repo,row,col,pid):
        key=f'{row},{col}'
        if row not in range(3) or col not in range(3):
            return False,'칸 위치를 확인하세요.'
        if key in self.answers:
            return False,'이미 맞힌 칸입니다.'
        if self.finished:
            return False,'이미 9칸을 완성했습니다. 새 크보빙고를 시작하세요.'
        if pid in self.answers.values():
            return False,'한 선수는 한 번만 사용할 수 있습니다.'
        if fingerprint(repo.path)!=self.grid['csv_sha256']:
            raise ValueError('CSV가 변경되었습니다. 새 게임을 시작하세요.')
        from .career import data_hash
        if self.grid['data_sha256']!=data_hash(repo):raise ValueError('통산/수상 자료가 변경되었습니다. 새 게임을 시작하세요.')
        # 캐시 정답 목록을 신뢰하지 않고 현재 시즌·수상 원자료에서 다시 판정합니다.
        if pid not in repo.players or not (player_matches(repo,pid,self.grid['rows'][row]) and player_matches(repo,pid,self.grid['columns'][col])):
            self.mistakes+=1
            return False,'조건에 맞는 원자료가 없습니다. (-10점)'
        self.answers[key]=pid
        multiplier={'쉬움':1,'보통':1.5,'어려움':2}[self.grid['difficulty']]
        rarity=max(1,len(self.grid['candidates'][key]))
        self.earned[key]=round(multiplier*(100+100/rarity))
        return True,f"정답! {repo.players[pid][0]['name']} · 통산/수상/전신 구단 기록 검증 완료"

    def hint(self,row,col,repo):
        from collections import Counter
        key=f'{row},{col}'
        if key in self.answers:return '이미 맞힌 칸입니다.'
        candidates=self.grid['candidates'].get(key,[])
        if not candidates:return '해당 조건에 맞는 선수가 없습니다.'
        counts=Counter(repo.players[pid][0]['name'] for pid in candidates);used=set(self.answers.values());names=[]
        for pid in candidates:
            name=repo.players[pid][0]['name']
            if counts[name]>1:name+=f' [{pid}]'
            if pid in used:name+=' (이미 사용)'
            names.append(name)
        self.hints.add(key)
        return f"정답 후보 {len(candidates)}명: "+', '.join(names)+'\n이미 사용한 선수는 다시 제출할 수 없습니다. 힌트 -10점, 같은 칸은 한 번만 차감합니다.'
