"""투타·출신 고교·1라운드 지명 원문을 ID에 연결합니다. 추정값은 넣지 않습니다."""
import argparse,hashlib,json,re
from collections import defaultdict
from pathlib import Path
from bs4 import BeautifulSoup
from collect_enrichment import expanded_rows,clean,NAME_ALIASES
from kbo.config import ROOT
from kbo.data import PlayerRepository
from kbo.teams import franchise
from sync_kbo_history import RAW,PREFIX,write_csv

FIELDS=['player_id','attribute','value','source_url','proof_path','source_sha256','evidence']


def handed_values(text,attribute):
    # 공식 프로필의 우언/우사(오른손 언더/사이드암)도 투구 손은 우투입니다.
    pattern=r'[좌우양](?:투|언|사)' if attribute=='throws' else r'[좌우양]타'
    return {value[0]+'투' if attribute=='throws' else value for value in re.findall(pattern,text)}


def school_name(value,aliases=None):
    """명시된 고/고등학교만 정규화합니다. 대학·중학교를 고교로 바꾸지 않습니다."""
    value=re.sub(r'\s+','',value)
    if value in ('샌디에이고','시카고'):return None
    if aliases and value in aliases:
        # 약칭 → 옛 교명 → 현재 교명처럼 두 단계인 경우도 끝까지 확인합니다.
        seen=set()
        while value in aliases and value not in seen:
            seen.add(value);value=aliases[value]
        return value
    if not re.fullmatch(r'[가-힣A-Za-z0-9]+(?:고등학교|고)',value):return None
    return value if value.endswith('고등학교') else value[:-1]+'고등학교'


def first_round(text):
    # '1차 지명'이나 '11라운드'를 '1라운드'로 오인하지 않습니다.
    return bool(re.search(r'(?<!\d)1\s*라운드',text))


def draft_entries(parsed):
    year=re.match(r'(\d{4})년',parsed['title'])
    if not year:return
    soup=BeautifulSoup(parsed['text'],'html.parser')
    for sup in soup.select('sup'):sup.decompose()
    for table in soup.select('table.wikitable'):
        grid=expanded_rows(table)
        if not grid:continue
        headers=[clean(c) for c in grid[0]]
        if not re.search(r'라운드|지명\s*순위',headers[0]):continue
        for row in grid[1:]:
            texts=[clean(c) for c in row]
            if not re.fullmatch(r'\d+(?:\s*라운드)?',texts[0]):continue
            round_number=int(re.search(r'\d+',texts[0])[0])
            for index,cell in enumerate(texts[1:],1):
                m=re.match(r'([가-힣]+)\s*\(\s*([^,()]+)\s*,',cell)
                if m and index<len(headers):
                    position=cell[m.end():].split(')')[0]
                    yield int(year[1]),round_number,headers[index],m[1],m[2].strip(),position


def same_school(first,second):
    first=first.removesuffix('고등학교');second=second.removesuffix('고등학교')
    return first==second or first.endswith(second) or second.endswith(first)


def verified_school_aliases():
    """실제로 저장한 API 리다이렉트만 사용하고 동음이의 학교는 합치지 않습니다."""
    aliases={};proofs=[];ambiguous=set()
    paths=sorted((ROOT/'data/school_sources').glob('aliases_*.json'))
    redirects=[]
    for path in paths:
        query=json.loads(path.read_text(encoding='utf-8'))['query']
        ambiguous.update(p['title'] for p in query['pages'] if 'disambiguation' in p.get('pageprops',{}))
        redirects.extend(query.get('redirects',[]))
    for link in redirects:
        if link['to'] in ambiguous:
            ambiguous.add(link['from'])
            normalized=school_name(link['from'])
            if normalized:ambiguous.add(normalized)
    for path in paths:
        raw=path.read_bytes();query=json.loads(raw)['query']
        for link in query.get('redirects',[]):
            target=link['to']
            if target in ambiguous or not re.fullmatch(r'[가-힣A-Za-z0-9]+고등학교(?: \([가-힣]+\))?',target):continue
            alias=link['from'];normalized=school_name(alias)
            aliases[alias]=target
            if normalized:aliases[normalized]=target
            proofs.append({'alias':alias,'school':target,'proof_path':str(path.relative_to(ROOT)),
                           'sha256':hashlib.sha256(raw).hexdigest(),'source_url':'https://ko.wikipedia.org/w/api.php'})
    return aliases,proofs,ambiguous


def draft_school_details(parsed):
    """같은 원문의 출신학교별 명단이 약칭의 지역을 명시하면 그 학교명을 사용합니다."""
    found=defaultdict(set)
    for li in BeautifulSoup(parsed.get('text',''),'html.parser').select('li'):
        text=clean(li);school=re.match(r'^([가-힣A-Za-z0-9]+고등학교)\s*[-–]',text)
        if not school:continue
        for item in re.finditer(r'([가-힣]+)\s*\(([^()]*)\)',text[school.end():]):
            round_match=re.search(r'(\d+)\s*라운드',item[2])
            if not round_match:continue
            team=item[2].split(',')[0].split('-')[-1].strip()
            found[item[1],franchise(team),int(round_match[1])].add(school[1])
    return found


def bind_draft(repo,year,team,name,school=None,position='',known_schools=None):
    name=NAME_ALIASES.get(name,name);candidates=[]
    for pid,rows in repo.players.items():
        if not any(name in (r['name'],r.get('original_name')) for r in rows):continue
        births={int(r['birth_date'][:4]) for r in rows if r.get('birth_date')}
        if births and (len(births)!=1 or year-next(iter(births))<17):continue
        groups={'Pitcher'} if '투수' in position and not any(w in position for w in ('포수','내야','외야')) else {'Hitter'} if position and '투수' not in position else {'Pitcher','Hitter'}
        if not groups&{r['position_group'] for r in rows}:continue
        known=(known_schools or {}).get(pid,set())
        if school and known and not any(same_school(school,value) for value in known):continue
        # 기존 프로 선수를 같은 이름의 신인에 붙이지 않습니다. 긴 미출장 공백은 미확인으로 둡니다.
        debut=min(int(r['season']) for r in rows)
        if year<=debut<=year+6 and franchise(team) in {franchise(r['team']) for r in rows}:candidates.append(pid)
    return candidates[0] if len(candidates)==1 else None


def collect(draft_cache=None,output=ROOT/'data',repo=None):
    repo=repo or PlayerRepository();output=Path(output);proofs=output/'trait_sources';proofs.mkdir(parents=True,exist_ok=True)
    facts={};sources={};unmatched=[]
    # 원문의 학교 링크로 확인한 약칭만 통합합니다(예: 광주일고 → 광주제일고등학교).
    cache=Path(draft_cache) if draft_cache else proofs
    alias_options=defaultdict(set);alias_proofs=[]
    for path in sorted(cache.glob('*.json')):
        parsed=json.loads(path.read_text(encoding='utf-8')).get('parse',{})
        for link in BeautifulSoup(parsed.get('text',''),'html.parser').select('a[title]'):
            title=link['title'];alias=re.sub(r'\s+','',clean(link))
            if re.fullmatch(r'[가-힣A-Za-z0-9]+고등학교',title):
                alias_options[alias].add(title)
                alias_proofs.append({'alias':alias,'school':title,'source_url':'https://ko.wikipedia.org/w/index.php?oldid='+str(parsed.get('revid'))})
    aliases={a:next(iter(v)) for a,v in alias_options.items() if len(v)==1}
    api_aliases,api_alias_proofs,ambiguous_schools=verified_school_aliases()
    aliases.update(api_aliases)
    def add(pid,attribute,value,url,path,digest,evidence):
        facts.setdefault((pid,attribute,value),dict(zip(FIELDS,[pid,attribute,value,url,path,digest,evidence])))
    profile_path=ROOT/'data/enrichment_sources/profiles.json';raw=profile_path.read_bytes();digest=hashlib.sha256(raw).hexdigest()
    url=RAW+PREFIX+'players.json';proof_path='data/enrichment_sources/profiles.json'
    sources[digest]={'source_url':url,'sha256':digest,'proof_path':proof_path,'type':'KBO 공식 프로필 공개 보관본'}
    for uid,profile in json.loads(raw.decode('utf-8-sig')).items():
        pid='KBO-'+uid
        if pid not in repo.players or str(profile.get('playerId'))!=uid:continue
        for attribute in ('throws','bats'):
            values=handed_values(profile.get('position',''),attribute)
            if len(values)==1:add(pid,attribute,next(iter(values)),url,proof_path,digest,profile['position'])
        found_school=False
        for part in profile.get('career','').split('-'):
            school=school_name(re.sub(r'\([^)]*\)','',part).strip(),aliases)
            if school:
                add(pid,'high_school',school,url,proof_path,digest,profile['career']);found_school=True
            elif found_school:break  # 대학/프로 경력 이후의 도시·구단명을 학교로 읽지 않습니다.
    known_schools=defaultdict(set)
    for pid,attribute,value in facts:
        if attribute=='high_school':known_schools[pid].add(value)
    # 기존에 확보한 선수 문서도 KBO 원문 링크의 고정 playerId가 일치할 때만 연결합니다.
    for path in sorted((ROOT/'data/enrichment_sources').glob('player_*.json')):
        raw=path.read_bytes();parsed=json.loads(raw).get('parse',{});text=parsed.get('text','')
        ids={'KBO-'+uid for uid in re.findall(r'playerId=(\d+)',text,re.I)}&set(repo.players)
        if len(ids)!=1:continue
        pid=next(iter(ids));name=NAME_ALIASES.get(parsed.get('title','').split(' (')[0],parsed.get('title','').split(' (')[0])
        if not any(name in (r['name'],r.get('original_name')) for r in repo.players[pid]):continue
        digest=hashlib.sha256(raw).hexdigest();url='https://ko.wikipedia.org/w/index.php?oldid='+str(parsed['revid']);rel=str(path.relative_to(ROOT))
        sources[digest]={'source_url':url,'sha256':digest,'proof_path':rel,'type':'위키백과 선수 문서 / CC BY-SA'}
        soup=BeautifulSoup(text,'html.parser')
        for tr in soup.select('table.infobox tr'):
            th=tr.find('th');td=tr.find('td')
            if not th or not td:continue
            title=clean(th);value=clean(td)
            if '투구' in title and '타석' in title:
                for attribute in ('throws','bats'):
                    values=handed_values(value,attribute)
                    if len(values)==1:add(pid,attribute,next(iter(values)),url,rel,digest,value)
            if '드래프트' in title and first_round(value):add(pid,'draft_round','1',url,rel,digest,value)
    draft_claims=defaultdict(set)
    for path in sorted(cache.glob('*.json')):
        raw=path.read_bytes();parsed=json.loads(raw).get('parse',{})
        if '신인 드래프트' not in parsed.get('title',''):continue
        digest=hashlib.sha256(raw).hexdigest();target=proofs/(digest+'.json');target.write_bytes(raw);rel=str(target.relative_to(ROOT)) if target.is_relative_to(ROOT) else str(target)
        url='https://ko.wikipedia.org/w/index.php?oldid='+str(parsed['revid']);sources[digest]={'source_url':url,'sha256':digest,'proof_path':rel,'title':parsed['title'],'type':'위키백과 신인 드래프트 / CC BY-SA'}
        school_details=draft_school_details(parsed)
        for year,round_number,team,name,school,position in draft_entries(parsed):
            normalized_school=school_name(school,aliases)
            detailed=school_details.get((name,franchise(team),round_number),set())
            if len(detailed)==1:
                detailed_school=school_name(next(iter(detailed)),aliases)
                if detailed_school and normalized_school and same_school(normalized_school,detailed_school):normalized_school=detailed_school
            pid=bind_draft(repo,year,team,name,normalized_school,position,known_schools)
            if not pid:
                unmatched.append({'year':year,'round':round_number,'name':name,'team':team,'reason':'선수 ID·구단·첫 시즌·확인된 생년/고교/유형이 일치하지 않거나 동명이인 미확인'});continue
            evidence=f'{year}년 {team} {round_number}라운드 {name} ({school})'
            draft_claims[pid].add((year,franchise(team)))
            if round_number==1:add(pid,'draft_round','1',url,rel,digest,evidence)
            school=normalized_school
            if school and known_schools.get(pid):
                # 공식 프로필의 긴 학교명을 우선해 같은 학교 약칭이 두 조건이 되지 않게 합니다.
                school=next((value for value in sorted(known_schools[pid]) if same_school(school,value)),school)
            if school:add(pid,'high_school',school,url,rel,digest,evidence)
    # 서로 다른 신인 지명 이력이 한 ID에 연결되면 동명이인 가능성이 있습니다.
    # 프로필로 확인되지 않은 드래프트 유래 값은 하나를 임의로 고르지 않고 보류합니다.
    ambiguous_drafts={pid for pid,claims in draft_claims.items() if len(claims)>1}
    held=[r for (pid,_,_),r in facts.items() if pid in ambiguous_drafts and r['proof_path'].startswith('data/trait_sources/')]
    for row in held:facts.pop((row['player_id'],row['attribute'],row['value']))
    # 투타 원문끼리 충돌하면 유리한 값 하나를 골라 쓰지 않습니다. 고교는 전학 이력을 허용합니다.
    values=defaultdict(set)
    for pid,attribute,value in facts:values[pid,attribute].add(value)
    conflicts=[{'player_id':pid,'attribute':a,'values':sorted(v)} for (pid,a),v in values.items() if a in ('throws','bats') and len(v)>1]
    blocked={(r['player_id'],r['attribute']) for r in conflicts}
    result=[row for (pid,a,_),row in sorted(facts.items()) if (pid,a) not in blocked]
    write_csv(output/'player_traits.csv',result,FIELDS)
    counts={a:len({r['player_id'] for r in result if r['attribute']==a}) for a in ('throws','bats','high_school','draft_round')}
    alias_proofs=list({(r['alias'],r['school']):r for r in alias_proofs if r['alias'] in aliases}.values())
    manifest={'rows':len(result),'players':len({r['player_id'] for r in result}),'counts':counts,'sources':list(sources.values()),'school_aliases':alias_proofs+api_alias_proofs,'ambiguous_school_names':sorted(ambiguous_schools),'ambiguous_draft_claims_held':held,'conflicts_excluded':conflicts,'unmatched_draft_entries':unmatched,'scope':'공식 프로필 공개 보관본·고정 리비전 선수 문서·2000–2026 드래프트 명단. 학교 약칭·교명 변경은 저장된 원문으로 정규화. 서로 다른 지명 이력이 한 ID에 연결된 경우 보류. 1차 지명과 1라운드 구별. 미확인 속성은 추정하지 않음.'}
    (output/'player_traits_manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    return manifest


def fetch_drafts(cache):
    """공개 API를 기존 호출 제한/재시도 정책으로 읽고 원문을 저장합니다."""
    from datetime import datetime
    from dotenv import load_dotenv
    from kbo.collector import WikiClient
    load_dotenv(ROOT/'.env');client=WikiClient();cache=Path(cache);cache.mkdir(parents=True,exist_ok=True)
    titles=[f'{y}년 {league} 신인 드래프트' for y in range(2000,datetime.now().year+1) for league in ('KBO 리그','한국프로야구')]
    found=set()
    for start in range(0,len(titles),40):
        payload=client.request({'action':'query','titles':'|'.join(titles[start:start+40]),'redirects':1})
        found.update(p['title'] for p in payload['query']['pages'] if not p.get('missing'))
    for title in sorted(found):
        payload=client.request({'action':'parse','page':title,'prop':'text|revid'})
        (cache/(title+'.json')).write_text(json.dumps(payload,ensure_ascii=False),encoding='utf-8')


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--draft-cache',type=Path);parser.add_argument('--fetch',action='store_true');args=parser.parse_args()
    if args.fetch:
        args.draft_cache=args.draft_cache or ROOT/'data/trait_sources';fetch_drafts(args.draft_cache)
    result=collect(args.draft_cache)
    print(json.dumps({'rows':result['rows'],'players':result['players'],'counts':result['counts']},ensure_ascii=False))
