"""조건 검색과 선수 비교는 실제 CSV 행에 조건을 적용합니다."""
import re
from .data import LABELS, HITTER_STATS, PITCHER_STATS, number, innings_outs
from .query_router import mentioned_metrics

class QueryError(ValueError):
    pass

def season_in(question):
    years = re.findall(r'(?<!\d)((?:19|20)\d{2})(?:년|시즌)?',question)
    if len(set(years)) > 1:
        raise QueryError('한 번에 한 시즌만 지정하세요. 시즌별 결과를 따로 비교할 수 있습니다.')
    return years[0] if years else None

def rows_for(repo,pid,question):
    year = season_in(question)
    return [r for r in repo.players[pid] if r['position_group']==repo.primary_group(pid) and (not year or r['season']==year)]

def unsupported_aggregation(question):
    # '평균자책점'은 지표 이름이지만 '통산 평균자책점'은 별도 집계 요청입니다.
    return bool(re.search(r'통산|합계|최고|최다|순위|위인가|몇\s*위',question) or
                ('평균' in question and '평균자책점' not in question))

def stat_answer(repo,pid,question):
    if re.search(r'생년월일|생일|년생|출생',question):
        dates={r.get('birth_date') for r in repo.players[pid] if r.get('birth_date')}
        value=next(iter(dates)) if len(dates)==1 else '확인된 생년월일이 없습니다.'
        source=dict(repo.source(pid))
        if len(dates)==1:
            row=next(r for r in repo.players[pid] if r.get('birth_date'))
            source['url']=row.get('birth_source_url') or source.get('url','')
        return repo.players[pid][0]['name']+' · '+value+' [근거 1]',[source]
    if re.search(r'최다\s*(?:투구\s*이닝|승리|승수|패배|패수|이닝|승|패)|(?:승리|승수|패배|패수|이닝|승|패)\s*순위',question):
        result=search_players(repo,question)
        if result and all('rank' in r for r in result):
            from .career import career_data
            sources=[career_data(repo).evidence(r['player_id']) if r['season']=='통산' else repo.source(r['player_id']) for r in result]
            lines=[f"{r['rank']}위 {r['name']} · {r['season']} · {r['ranking_metric']}: {r['ranking_value']} [근거 {i}]" for i,r in enumerate(result,1)]
            return '확보 데이터 기준 순위입니다.\n'+'\n'.join(lines),sources
    if re.search(r'[좌우양][투타]',question) and not mentioned_metrics(question):
        from .career import career_data
        data=career_data(repo);known=data.traits[pid]
        throws=' · '.join(sorted(known['throws'])) or '미확인';bats=' · '.join(sorted(known['bats'])) or '미확인'
        return f"{repo.players[pid][0]['name']} · 투구 손 {throws} · 타석 {bats} [근거 1]",[data.evidence(pid)]
    if '올스타' in question:
        from .career import career_data
        from .allstar import records,event_label
        data=career_data(repo);event='mvp' if re.search(r'MVP|미스터',question,re.I) else 'all'
        selected=records(data,pid,event,season_in(question))
        answer='\n'.join(r['season']+' '+event_label(r['event'])+' · '+r['team']+' · '+r['source_url']+' [근거 1]' for r in sorted(selected,key=lambda r:-int(r['season'])))
        return answer or '확보한 올스타 자료가 없습니다. 미선정·미수상을 뜻하지 않습니다. [근거 1]',[data.evidence(pid)]
    if re.search(r'수상|골든글러브|골글|신인왕|신인상|MVP',question,re.I):
        from .career import career_data
        data=career_data(repo);year=season_in(question);awards=[a for a in data.awards[pid] if not year or a['season']==year]
        requested='신인상' if re.search(r'신인왕|신인상',question) else '골든글러브' if re.search(r'골든글러브|골글',question) else 'MVP' if re.search(r'MVP',question,re.I) else None
        if requested:awards=[a for a in awards if a['award']==requested]
        answer='\n'.join(a['season']+' '+a['award']+' '+a['position']+' [근거 1]' for a in awards) or '확보한 수상 자료가 없습니다. 미수상을 뜻하지 않습니다. [근거 1]'
        return answer,[data.evidence(pid)]
    rows = rows_for(repo,pid,question)
    if not rows:
        return '요청한 시즌은 CSV에서 확인되지 않습니다.',[repo.source(pid)]
    if '통산' in question:
        if season_in(question):return '통산은 전체 확보 시즌 집계입니다. 단일 시즌과 통산 조건을 나누어 질문하세요.',[repo.source(pid)]
        from .career import career_data
        data=career_data(repo);record=data.record(pid);metrics=mentioned_metrics(question) or list(HITTER_STATS if repo.primary_group(pid)=='Hitter' else PITCHER_STATS)
        parts=[]
        for key in metrics:
            value=record.get(key)
            if not value and key in record['lower_bounds']:
                known=record['lower_bounds'][key]
                value=(f'{known//3}.{known%3}' if key=='IP' else str(known))+' 이상 확인 (누락 시즌 있음)'
            parts.append(key+': '+(value or '자료 없음'))
        return record['name']+' · 통산 '+record['first_season']+'–'+record['last_season']+' — '+', '.join(parts)+' [근거 1]',[data.evidence(pid)]
    # 최댓값·순위 등 지원하지 않는 계산을 단순 행 출력으로 가장하지 않습니다.
    if unsupported_aggregation(question):
        return '통산·집계·순위 질문은 지원하지 않습니다. 선수와 단일 시즌 지표를 지정하세요.',[repo.source(pid)]
    stats = mentioned_metrics(question)
    allowed = HITTER_STATS if rows[0]['position_group']=='Hitter' else PITCHER_STATS
    if not stats and not re.search(r'기록|성적',question):
        return '요청 지표를 확인할 수 없습니다. 홈런, 타율, ERA 등의 열 이름을 지정하세요.',[repo.source(pid)]
    stats = stats or list(allowed)
    lines = []
    for r in rows:
        values = ', '.join(f'{s}: {r.get(s) or "자료 없음"}' for s in stats)
        lines.append(f"{r['name']} · {r['season']} · {r['team']} — {values} [근거 1]")
    return '\n\n'.join(lines),[repo.source(pid)]

def compare_players(repo,first,second,question='기록 비교'):
    sources = [repo.source(first),repo.source(second)]
    if first==second:
        return '서로 다른 선수 2명을 선택하세요.',sources
    a,b = repo.players[first][0],repo.players[second][0]
    if repo.primary_group(first) != repo.primary_group(second):
        return '타자와 투수는 지표 체계가 달라 직접 우열 비교하지 않습니다. 같은 유형의 선수를 선택하세요.',sources
    if '통산' in question:
        from .career import career_data
        first_answer,first_sources=stat_answer(repo,first,question);second_answer,second_sources=stat_answer(repo,second,question)
        return first_answer+'\n\n'+second_answer.replace('[근거 1]','[근거 2]'),first_sources+second_sources
    if unsupported_aggregation(question):
        return '집계·순위 비교는 지원하지 않습니다. 시즌 지표 또는 통산을 지정하세요.',sources
    rows_a,rows_b = rows_for(repo,first,question),rows_for(repo,second,question)
    if not rows_a or not rows_b:
        return '요청 시즌이 두 선수 모두의 CSV에 존재하지 않습니다.',sources
    metrics = mentioned_metrics(question) or list(HITTER_STATS if repo.primary_group(first)=='Hitter' else PITCHER_STATS)
    lines = ['CSV의 시즌별 원기록을 나란히 제시합니다. 누락값은 0으로 취급하지 않습니다.']
    for i,rows in enumerate((rows_a,rows_b),1):
        for row in rows:
            values = ', '.join(f'{m}: {row.get(m) or "자료 없음"}' for m in metrics)
            lines.append(f"{row['name']} · {row['season']} · {row['team']} — {values} [근거 {i}]")
    return '\n\n'.join(lines),sources

def _legacy_search_players(repo,question,team_override=None):
    """해석 가능한 조건만 실행합니다. 남은 조건을 버리고 결과를 내지 않습니다."""
    original = question.strip()
    if not original:
        return []
    if re.search(r'또는|혹은|\bOR\b|아닌|제외|미만이\s*아닌',original,re.I):
        raise QueryError('현재 조건 검색은 AND 조건만 지원합니다. 제외/OR 조건은 나눠 입력하세요.')
    q = original
    conditions = []
    years = re.findall(r'((?:19|20)\d{2})\s*(?:년|시즌)?',q)
    if years:
        if len(set(years))>1:
            raise QueryError('검색 시즌은 한 번에 하나만 지정하세요.')
        conditions.append(('season',years[0]))
        q = re.sub(r'(?:19|20)\d{2}\s*(?:년|시즌)?',' ',q)
    teams = sorted({r['team'] for r in repo.rows},key=len,reverse=True)
    team_aliases = {'기아':'KIA','엘지':'LG','케이티':'KT','엔씨':'NC','에스에스지':'SSG','키움':'키움'}
    found_teams = []
    for label in teams+list(team_aliases):
        pattern=re.escape(label)
        if re.fullmatch(r'[A-Za-z]+',label):pattern=r'(?<![A-Za-z])'+pattern+r'(?![A-Za-z])'
        if re.search(pattern,q,re.I):
            found_teams.append(team_aliases.get(label,label))
            q = re.sub(pattern,' ',q,flags=re.I)
    if len(set(found_teams))>1:
        raise QueryError('팀은 하나만 지정하세요.')
    if found_teams:
        conditions.append(('team',found_teams[0]))
    for label,group in [('타자','Hitter'),('투수','Pitcher')]:
        if label in q:
            conditions.append(('position_group',group)); q=q.replace(label,' ')
    filters = []
    aliases = dict(LABELS)
    aliases.update({'승':'W','패':'L','경기수':'G','탈삼진':'SO'})
    aliases.update({s:s for s in set(HITTER_STATS+PITCHER_STATS)})
    alias_pattern = '|'.join(re.escape(x) for x in sorted(aliases,key=len,reverse=True))
    ops = r'(이상|이하|초과|미만|>=|<=|>|<|=)'
    # '홈런 30개 이상'과 '30홈런 이상' 두 어순을 지원합니다.
    patterns = [rf'({alias_pattern})\s*(\d+(?:\.\d+)?|\.\d+)\s*(?:개|점|승|패|경기|이닝)?\s*{ops}',
                rf'(\d+(?:\.\d+)?|\.\d+)\s*({alias_pattern})\s*{ops}']
    for index,pattern in enumerate(patterns):
        def consume(match):
            key,raw,op = match.groups() if index==0 else (match[2],match[1],match[3])
            metric = next(v for k,v in aliases.items() if k.lower()==key.lower())
            val = innings_outs(raw) if metric=='IP' else float(raw)
            filters.append((metric,val,op))
            return ' '
        q = re.sub(pattern,consume,q,flags=re.I)
    # '타율 3할 이상'은 명시적인 수치 조건으로 변환해 재처리합니다.
    if re.search(r'\d+할',q):
        converted = re.sub(r'(\d)할',lambda m:str(int(m[1])/10),original)
        return _legacy_search_players(repo,converted,team_override)
    for name in sorted({r['name'] for r in repo.rows},key=len,reverse=True):
        if name in q:
            conditions.append(('name',name)); q=q.replace(name,' ')
    q = re.sub(r'찾아\s*줘|찾아주세요|보여\s*줘|보여주세요|알려\s*줘|선수|소속|시즌|기록|그리고|이면서|중에서|중|인|의|명단|검색|조건|가|을|를|은|는|와|과|,|\s+','',q)
    if q:
        raise QueryError('알 수 없는 단어: '+' / '.join(tokenize_query(q)))
    if not (conditions or filters):
        raise QueryError('팀·유형·지표·숫자·비교 또는 수상/포지션 조건을 지정하세요.')
    compare = {'이상':lambda a,b:a>=b,'>=':lambda a,b:a>=b,'이하':lambda a,b:a<=b,'<=':lambda a,b:a<=b,
               '초과':lambda a,b:a>b,'>':lambda a,b:a>b,'미만':lambda a,b:a<b,'<':lambda a,b:a<b,'=':lambda a,b:a==b}
    results=[]
    for row in repo.rows:
        if any(row[k].lower()!=v.lower() for k,v in conditions):
            continue
        ok=True
        for metric,val,op in filters:
            # 투수의 피홈런·피안타를 타자의 홈런·안타 조건으로 찾지 않습니다.
            if metric in ('HR','H','RBI','SB','AVG','OBP','SLG','OPS','HBP','SF','IBB') and row['position_group']!='Hitter':
                ok=False;break
            if metric in ('W','L','SV','HLD','IP','ERA','WHIP','ER') and row['position_group']!='Pitcher':
                ok=False;break
            raw=row.get(metric)
            x=innings_outs(raw) if metric=='IP' else number(raw)
            if x is None or not compare[op](x,val):
                ok=False; break
        if ok:
            results.append(row)
    return results


def tokenize_query(question):
    """조사/단위가 붙어 있어도 사전 지표·숫자·비교연산자를 각각 분리합니다."""
    from .teams import ALIASES,CURRENT_TEAMS
    vocabulary=sorted(set(ALIASES)|set(CURRENT_TEAMS)|set(LABELS)|set(HITTER_STATS+PITCHER_STATS)|{'좌투','우투','양투','좌타','우타','양타','골든글러브','신인왕','신인상','MVP','통산','포수','내야수','외야수','유격수','1루수','2루수','3루수','지명타자','투수','타자','이상','이하','초과','미만','개','회','점','승','패','경기','이닝','년','시즌','할','년생','출생','생일','생년월일','최다','순위','상위','승리','패배','패수','투구이닝','탈삼진'},key=len,reverse=True)
    pattern='|'.join(re.escape(w) for w in vocabulary)+r'|>=|<=|[><=]|\d+(?:\.\d+)?|[가-힣A-Za-z]+|[^\s]'
    return re.findall(pattern,question,re.I)


def _search_condition_players(repo,question,deduplicate_history=True):
    from .career import career_data
    from .teams import franchise,ancestors,ALIASES,CURRENT_TEAMS
    original=question.strip()
    if not original:return []
    if re.search(r'또는|혹은|\bOR\b|아닌|제외|미만이\s*아닌',original,re.I):
        raise QueryError('조건은 AND만 지원합니다. OR·제외 조건은 나누어 검색하세요.')
    if '통산' in original and re.search(r'(?:19|20)\d{2}',original):raise QueryError('통산은 전체 확보 시즌 집계입니다. 시즌 조건과 나누어 검색하세요.')
    q=original.replace('골글','골든글러브').replace('미스터 올스타','올스타전 MVP')
    q=re.sub(r'(내야|외야|유격)(?!수)',r'\1수',q)
    q=re.sub(r'([123])루(?!수|타)',r'\1루수',q)
    q=re.sub(r'(\d+)\s*\+',r'\1 이상',q)
    if '탈삼진' in q:
        if '타자' in q:raise QueryError('탈삼진은 투수 지표입니다. 타자의 삼진과 구분하세요.')
        if '투수' not in q:q='투수 '+q
    data=career_data(repo);career='통산' in q;q=q.replace('통산',' ')
    from .traits import condition_values
    hand_filters=[]
    combined=re.findall(r'([좌우양]투)\s*([좌우양]타)',q)
    if combined:
        hand_filters.extend(('bats_throws',throw+bat) for throw,bat in combined)
        q=re.sub(r'[좌우양]투\s*[좌우양]타',' ',q)
    for attribute,pattern in [('throws',r'[좌우양]투'),('bats',r'[좌우양]타')]:
        hand_filters.extend((attribute,value) for value in re.findall(pattern,q));q=re.sub(pattern,' ',q)
    if hand_filters:
        q=re.sub(r'찾아\s*줘|찾아주세요|보여\s*줘|보여주세요|알려\s*줘|인(?=\s|선수)|하는',' ',q)
    allstar_event=None;allstar_count=1;allstar_year=season_in(original)
    if '올스타' in q:
        from .allstar import years as allstar_years
        allstar_event='mvp' if re.search(r'올스타(?:전)?\s*MVP',q,re.I) else 'all'
        q=re.sub(r'올스타(?:전)?(?:\s*MVP)?',' ',q,flags=re.I)
        count=re.search(r'(\d+)\s*회\s*이상',q)
        if count:allstar_count=int(count[1]);q=q[:count.start()]+' '+q[count.end():]
        q=re.sub(r'선정된|선정|참여한|참여|출전한|출전|경험이\s*있는|수상한|수상자|수상|받은',' ',q)
    chosen_position=None;chosen_award=None
    for position in ['지명타자','유격수','1루수','2루수','3루수','포수','내야수','외야수']:
        if position in q:
            if chosen_position:raise QueryError('세부 포지션은 하나만 지정하세요.')
            chosen_position=position;q=q.replace(position,' ')
    for label,award in [('골든글러브','골든글러브'),('신인왕','신인상'),('신인상','신인상'),('MVP','MVP')]:
        if re.search(re.escape(label),q,re.I):
            if chosen_award:raise QueryError('수상 조건은 하나만 지정하세요.')
            chosen_award=award;q=re.sub(re.escape(label),' ',q,flags=re.I)
    award_count=1
    if chosen_award:
        m=re.search(r'(\d+)\s*회\s*이상',q)
        if m:award_count=int(m[1]);q=q[:m.start()]+' '+q[m.end():]
        q=re.sub(r'수상한|수상자|수상|받은',' ',q)
    # 전신 구단을 현재 구단으로 바꾸되 원문 시즌/팀명은 수정하지 않습니다.
    selected_teams=set();team_mentions=0
    for label in sorted(set(ALIASES)|{r['team'] for r in repo.rows},key=len,reverse=True):
        label_pattern=re.escape(label).replace(r'\ ',r'\s*')
        if re.fullmatch(r'[A-Za-z]+',label):label_pattern=r'(?<![A-Za-z])'+label_pattern+r'(?![A-Za-z])'
        if re.search(label_pattern,q,re.I):
            team=franchise(ALIASES.get(label,label))
            selected_teams.add(team);team_mentions+=1
            q=re.sub(label_pattern,' ',q,flags=re.I)
    # 여러 팀은 같은 시즌이 아니라 선수의 전체 소속 경험에서 모두 충족해야 합니다.
    experience_request=team_mentions>1 or bool(re.search(r'뛰었던|뛴|거친|거쳤던|활동한|활동했던|소속이었던|경력|경험',q))
    if selected_teams:
        q=re.sub(r'뛰었던|뛰었었던|뛴|뛰는|거쳤던|거친|활동했던|활동한|소속이었던|경력이\s*있는|경험이\s*있는|모두|전부|둘\s*다|에서|구단|팀|과|와',' ',q)
        q=re.sub(r'찾아\s*줘|찾아주세요|보여\s*줘|보여주세요|알려\s*줘|명단|검색|조건',' ',q)
        q=re.sub(r'(?<![가-힣])(?:을|를|은|는|의|가)(?![가-힣])',' ',q)
    def finish_history(result):
        if hand_filters:
            result=[dict(row,bats_throws=' · '.join(sorted(condition_values(repo,data,row['player_id'],'bats_throws')))) for row in result]
        if allstar_event:
            result=[dict(row,allstar_count=len(allstar_years(data,row['player_id'],allstar_event,allstar_year)),
                         allstar_years=' · '.join(sorted(allstar_years(data,row['player_id'],allstar_event,allstar_year),reverse=True))) for row in result]
        if not selected_teams or not experience_request:return result
        if deduplicate_history:
            unique={}
            for row in sorted(result,key=lambda r:r['season'],reverse=True):unique.setdefault(row['player_id'],row)
            result=list(unique.values())
        from .catalog import team_order
        ranks={team:i for i,team in enumerate(team_order(repo))}
        order=lambda team:ranks.get(team,len(ranks))
        matched=' · '.join(sorted(selected_teams,key=order))
        return [dict(row,matched_teams=matched,team_history=' · '.join(sorted(data.franchises(row['player_id']),key=order))) for row in result]
    # 통산 검색에서는 별도의 집계 행을 엄격 숫자 파서에 전달합니다.
    class View:pass
    view=View();view.rows=[]
    for pid,rs in repo.players.items():
        if any(value not in condition_values(repo,data,pid,attribute) for attribute,value in hand_filters):continue
        if hand_filters and '투수' in q and repo.primary_group(pid)!='Pitcher':continue
        if hand_filters and '타자' in q and repo.primary_group(pid)!='Hitter':continue
        if allstar_event and len(allstar_years(data,pid,allstar_event,allstar_year))<allstar_count:continue
        if not selected_teams<=data.franchises(pid):continue
        if chosen_position and not data.has_position(pid,chosen_position):continue
        if chosen_award and sum(a['award']==chosen_award for a in data.awards[pid])<award_count:continue
        if career:
            record=dict(data.record(pid));record['season']='0'
            # 정확한 통산 합계만 숫자 비교에 사용합니다. 별도 확인 하한은 빙고의 이상 조건에만 사용합니다.
            view.rows.append(record)
        else:
            view.rows.extend(r for r in rs if (not selected_teams or franchise(r['team']) in selected_teams)
                             and (not hand_filters or r['position_group']==repo.primary_group(pid)))
    q=re.sub(r'야구\s*선수들?|선수들?',' ',q)
    if not q.strip():
        selected=view.rows
        if chosen_award or chosen_position or allstar_event or hand_filters:
            selected=list({r['player_id']:r for r in sorted(selected,key=lambda r:r['season'])}.values())
        return finish_history([dict(r,season='통산') for r in selected] if career else selected)
    if not view.rows:return []
    result=_legacy_search_players(view,q)
    if career:
        result=[dict(r,season='통산') for r in result]
    elif allstar_event or (hand_filters and deduplicate_history):
        result=list({r['player_id']:r for r in sorted(result,key=lambda r:r['season'])}.values())
    return finish_history(result)


def search_players(repo,question):
    """출생연도와 순위를 먼저 분리한 뒤 기존의 엄격한 조건 검색을 재사용합니다."""
    from datetime import date
    from .rankings import rank_pitchers
    q=question.strip()
    if not q:return []
    birth_year=None
    birth_pattern=r'(?<!\d)(\d{4}|\d{2})\s*(?:년생|년\s*출생)'
    births=list(re.finditer(birth_pattern,q))
    if len(births)>1:raise QueryError('출생연도는 하나만 지정하세요.')
    if births:
        raw=int(births[0][1]);birth_year=raw if len(births[0][1])==4 else (2000+raw if raw<=date.today().year%100 else 1900+raw)
        if not 1900<=birth_year<=date.today().year:raise QueryError('출생연도를 확인하세요.')
        q=q[:births[0].start()]+' '+q[births[0].end():]
    q=re.sub(r'야구\s*선수','선수',q)
    rank_metric=None;limit=None
    rank_match=re.search(r'최다\s*(투구\s*이닝|승리|승수|패배|패수|이닝|승|패)|(?<![가-힣])(투구\s*이닝|승리|승수|패배|패수|이닝|승|패)\s*(?:순위|많은)',q)
    if rank_match:
        raw=next(g for g in rank_match.groups() if g)
        rank_metric='IP' if '이닝' in raw else 'L' if '패' in raw else 'W'
        limit=10 if '순위' in q else 1
        q=q[:rank_match.start()]+' '+q[rank_match.end():]
        top=re.search(r'상위\s*(\d+)\s*(?:명|위)?',q)
        if top:
            limit=int(top[1])
            if not 1<=limit<=100:raise QueryError('상위 인원은 1~100명으로 지정하세요.')
            q=q[:top.start()]+' '+q[top.end():]
        q=re.sub(r'순위|가장|많은|순으로',' ',q)
        if '타자' in q:raise QueryError('승·패·투구 이닝 순위는 투수 지표입니다.')
        if '투수' not in q:q+=' 투수'
        # 연도가 없는 최다 질문은 통산 기준으로 고정합니다.
        if not season_in(q) and '통산' not in q:q='통산 '+q
    results=_search_condition_players(repo,q if q.strip() else '선수',deduplicate_history=rank_metric is None)
    if birth_year is not None:
        dates={pid:{r.get('birth_date','') for r in rows if r.get('birth_date')} for pid,rows in repo.players.items()}
        known={pid:next(iter(values)) for pid,values in dates.items() if len(values)==1}
        results=[dict(r,birth_date=known[r['player_id']]) for r in results if known.get(r['player_id'],'').startswith(str(birth_year)+'-')]
    if rank_metric:
        results=rank_pitchers(results,rank_metric,limit)
    elif birth_year is not None:
        # 생년 검색은 선수를 한 번씩 보여 주고 그 선수의 최신 일치 시즌을 붙입니다.
        unique={}
        for row in sorted(results,key=lambda r:r['season'],reverse=True):unique.setdefault(row['player_id'],row)
        results=list(unique.values())
    return results
