"""KBO 공개 수비 표의 실제 포지션별 G를 수집합니다. 로그인·우회 없이 일반 폼을 사용합니다."""
import argparse,csv,gzip,hashlib,json,re,threading,time
from concurrent.futures import ThreadPoolExecutor,as_completed
from datetime import datetime,timezone
from pathlib import Path
import requests
from bs4 import BeautifulSoup
from kbo.config import ROOT

URL='https://www.koreabaseball.com/Record/Player/Defense/Basic.aspx'
PREFIX='ctl00$ctl00$ctl00$cphContents$cphContents$cphContents$'
POSITIONS={'투수','포수','1루수','2루수','3루수','유격수','좌익수','중견수','우익수'}
FIELDS=['player_id','name','season','team','position','games','source_url','proof_path','source_sha256']
_lock=threading.Lock();_last=0


def form_data(raw):
    soup=BeautifulSoup(raw,'html.parser')
    data={x['name']:x.get('value','') for x in soup.select('input[name]') if x.get('type')=='hidden'}
    for select in soup.select('select[name]'):
        option=select.select_one('option[selected]') or select.select_one('option')
        data[select['name']]=option.get('value','')
    return data


def parse_page(raw,year,page):
    soup=BeautifulSoup(raw,'html.parser');form=form_data(raw)
    if form.get(PREFIX+'ddlSeason$ddlSeason')!=str(year) or form.get(PREFIX+'hfPage')!=str(page):
        raise ValueError('수비 표의 시즌/페이지가 요청과 다릅니다.')
    if form.get(PREFIX+'ddlSeries$ddlSeries')!='0' or form.get(PREFIX+'ddlTeam$ddlTeam') or form.get(PREFIX+'ddlPos$ddlPos'):
        raise ValueError('정규시즌·전체 구단·전체 포지션 표가 아닙니다.')
    rows=[]
    for tr in soup.select('table tbody tr'):
        link=tr.select_one('a[href*="playerId="]')
        if not link:continue
        uid=re.search(r'playerId=(\d+)',link['href']);pos=tr.select_one('td[data-id=POS_SC]');games=tr.select_one('td[data-id=GAME_CN]')
        if not uid or pos is None or games is None:raise ValueError('선수ID/포지션/G 열 누락')
        position=pos.get_text(strip=True);value=games.get_text(strip=True).replace(',','')
        if position not in POSITIONS or not value.isdigit():raise ValueError('포지션 또는 출장 경기 수 이상값')
        rows.append({'player_id':'KBO-'+uid[1],'name':link.get_text(strip=True),'season':str(year),
                     'team':tr.find_all('td')[2].get_text(strip=True),'position':position,'games':int(value),'source_url':URL})
    if not rows:raise ValueError('수비 기록이 없는 응답입니다.')
    return rows


class Client:
    def __init__(self,interval=.8):
        self.session=requests.Session();self.session.headers.update({'User-Agent':'Allkbo/1.0 (+https://github.com/bo818od/ai_pjt_2_kboagain)','Referer':URL});self.interval=interval

    def request(self,data=None):
        global _last
        for attempt in range(3):
            with _lock:
                time.sleep(max(0,self.interval-(time.monotonic()-_last)));_last=time.monotonic()
            try:
                r=self.session.get(URL,timeout=30) if data is None else self.session.post(URL,data=data,timeout=30)
                if r.status_code in (429,500,502,503,504):
                    retry=r.headers.get('Retry-After','');delay=float(retry) if retry.isdigit() else 2**attempt
                    if delay>30:raise ValueError('서버의 긴 대기 요청으로 수집을 중단합니다.')
                    time.sleep(delay);continue
                r.raise_for_status()
                if b'GAME_CN' not in r.content:raise ValueError('정상적인 수비 표가 아닌 서버 응답입니다.')
                return r.content
            except (requests.RequestException,ValueError):
                if attempt==2:raise
                time.sleep(2**attempt)
        raise ValueError('제한된 재시도 후에도 수비 표를 받지 못했습니다.')

    def post(self,raw,target,changes=None):
        data=form_data(raw);data.update(changes or {});data.update(__EVENTTARGET=target,__EVENTARGUMENT='')
        return self.request(data)


def collect_year(year,output,interval):
    folder=output/'fielding_sources'/str(year);folder.mkdir(parents=True,exist_ok=True)
    checkpoint=folder/'index.json'
    if checkpoint.exists():
        saved=json.loads(checkpoint.read_text(encoding='utf-8'))
        if saved.get('complete') and all((output/p['proof_path']).exists() for p in saved['pages']):return saved
    recovered=recover_saved(year,output)
    if recovered:return recovered
    client=Client(interval);first=client.request()
    if form_data(first).get(PREFIX+'ddlSeason$ddlSeason')!=str(year):first=client.post(first,PREFIX+'ddlSeason$ddlSeason',{PREFIX+'ddlSeason$ddlSeason':str(year)})
    parse_page(first,year,1)
    last_raw=client.post(first,PREFIX+'ucPager$btnLast');last=int(form_data(last_raw)[PREFIX+'hfPage'])
    if not 1<=last<=200:raise ValueError('수비 페이지 수 이상값')
    pages=[];all_rows=[]
    def save(raw,page):
        rows=parse_page(raw,year,page);packed=gzip.compress(raw,mtime=0);path=folder/f'{page:03}.html.gz';path.write_bytes(packed)
        proof=str(path.relative_to(output));digest=hashlib.sha256(packed).hexdigest()
        for row in rows:row.update(proof_path='data/'+proof,source_sha256=digest)
        pages.append({'page':page,'rows':len(rows),'proof_path':proof,'sha256':digest});all_rows.extend(rows)
    save(first,1)
    raw=first
    for page in range(2,last):
        soup=BeautifulSoup(raw,'html.parser')
        link=next((a for a in soup.select('a[href*="__doPostBack"]') if a.get_text(strip=True)==str(page)),None)
        if link is None:link=soup.select_one('a[id$=ucPager_btnNext]')
        if link is None:raise ValueError('다음 페이지 링크가 없습니다.')
        match=re.search(r"__doPostBack\('([^']+)'",link['href'])
        if not match:raise ValueError('페이지 이동 대상이 잘못됐습니다.')
        raw=client.post(raw,match[1]);save(raw,page)
    if last>1:save(last_raw,last)
    if len(pages)!=last or {p['page'] for p in pages}!=set(range(1,last+1)):raise ValueError('페이지 누락')
    return finish_year(year,output,pages,all_rows)


def finish_year(year,output,pages,all_rows):
    # 원본 표는 동률 순위의 페이지 경계에서 같은 행을 반복합니다. 한 번만 보존합니다.
    seen={};duplicates=0
    for row in all_rows:
        key=(row['player_id'],row['position'])
        previous=seen.get(key)
        if previous:
            if any(str(previous[k])!=str(row[k]) for k in ('games','team','name')):
                raise ValueError(f'{year}년 선수/포지션 원자료 충돌: {key}')
            duplicates+=1
        else:seen[key]=row
    result={'season':year,'complete':True,'page_count':len(pages),'rows':list(seen.values()),'pages':pages,
            'identical_page_duplicates':duplicates,'collected_at':datetime.now(timezone.utc).isoformat()}
    (output/'fielding_sources'/str(year)/'index.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'year':year,'pages':len(pages),'rows':len(seen),'duplicates':duplicates,'status':'complete'},ensure_ascii=False),flush=True)
    return result


def recover_saved(year,output):
    """마지막 페이지까지 받은 원문이 있으면 네트워크 재요청 없이 검증해 복구합니다."""
    files=sorted((output/'fielding_sources'/str(year)).glob('*.html.gz'))
    if not files:return None
    numbers=[int(p.name.split('.')[0]) for p in files]
    if numbers!=list(range(1,max(numbers)+1)):return None
    last=BeautifulSoup(gzip.decompress(files[-1].read_bytes()),'html.parser')
    numeric=[int(a.get_text(strip=True)) for a in last.select('a[id*="ucPager_btnNo"]') if a.get_text(strip=True).isdigit()]
    if not numeric or max(numeric)!=numbers[-1] or last.select_one('a[id$=ucPager_btnNext]'):return None
    pages=[];rows=[]
    for page,path in zip(numbers,files):
        packed=path.read_bytes();records=parse_page(gzip.decompress(packed),year,page)
        proof=str(path.relative_to(output));digest=hashlib.sha256(packed).hexdigest()
        for row in records:row.update(proof_path='data/'+proof,source_sha256=digest)
        pages.append({'page':page,'rows':len(records),'proof_path':proof,'sha256':digest});rows.extend(records)
    return finish_year(year,output,pages,rows)


def collect(years,output=ROOT/'data',workers=2,interval=.8):
    output=Path(output);results=[];errors=[]
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures={pool.submit(collect_year,year,output,interval):year for year in years}
        for future in as_completed(futures):
            try:results.append(future.result())
            except Exception as exc:
                error={'year':futures[future],'error':str(exc)};errors.append(error);print(json.dumps(error,ensure_ascii=False),flush=True)
    rows=[r for result in sorted(results,key=lambda r:r['season']) for r in result['rows']]
    csv_path=output/'fielding_games.csv'
    with csv_path.open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=FIELDS,lineterminator='\n');writer.writeheader();writer.writerows(rows)
    manifest={'source_url':URL,'scope':'KBO 정규시즌 포지션별 수비 출장 경기 수(G). 타격 G·선발 GS·수비이닝을 대신 사용하지 않음.',
              'requested_years':years,'complete_years':sorted(r['season'] for r in results),'errors':errors,
              'rows':len(rows),'players':len({r['player_id'] for r in rows}),'csv_sha256':hashlib.sha256(csv_path.read_bytes()).hexdigest(),
              'pages':sum(len(r['pages']) for r in results),'collected_at':datetime.now(timezone.utc).isoformat(),
              'request_interval_seconds':interval,'max_workers':workers,'seasons':[{'year':r['season'],'page_count':r['page_count'],'rows':len(r['rows'])} for r in sorted(results,key=lambda r:r['season'])]}
    (output/'fielding_manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({k:v for k,v in manifest.items() if k!='seasons'},ensure_ascii=False),flush=True)
    return manifest


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--start',type=int,default=2001);parser.add_argument('--end',type=int,default=2026);parser.add_argument('--workers',type=int,choices=[1,2],default=2);parser.add_argument('--interval',type=float,default=.8)
    args=parser.parse_args();result=collect(list(range(args.start,args.end+1)),workers=args.workers,interval=max(.8,args.interval));raise SystemExit(1 if result['errors'] else 0)
