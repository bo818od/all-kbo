# -*- coding: utf-8 -*-
"""공개 STATIZ HTML 표를 원형 CSV로 보존하는 수집기입니다.

robots.txt·HTTP 접근 거부 시 중단하며, JS 내부 API나 인증을 우회하지 않습니다.
라이브 사이트를 읽지 못한 환경에서는 표 구조를 확인했다고 가정하지 않습니다.
원형 CSV를 바로 서비스 숫자로 사용하지 말고 실제 ID/열을 확인해 import_statiz.py로 검증합니다.
"""
import argparse
import csv
import hashlib
import json
import time
from collections import deque
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin,urlsplit,urldefrag
from urllib.robotparser import RobotFileParser
import requests
from kbo.config import ROOT


class TablesAndLinks(HTMLParser):
    """원문 표의 문자열·셀 링크를 보존합니다. 모르는 열을 선수 기록으로 추정하지 않습니다."""
    def __init__(self):
        super().__init__();self.tables=[];self.links=[];self.depth=0;self.row=None;self.cell=None;self.table=None
    def handle_starttag(self,tag,attrs):
        attrs=dict(attrs)
        if tag=='a' and attrs.get('href'):
            self.links.append(attrs['href'])
            if self.cell is not None:
                self.cell['links'].append(attrs['href'])
        if tag=='table':
            self.depth+=1
            if self.depth==1:self.table=[]
        if self.depth==1:
            if tag=='tr':self.row=[]
            elif tag in ('td','th') and self.row is not None:self.cell={'text':[],'links':[],'colspan':attrs.get('colspan','1'),'rowspan':attrs.get('rowspan','1')}
    def handle_data(self,data):
        if self.cell is not None:self.cell['text'].append(data)
    def handle_endtag(self,tag):
        if self.depth==1:
            if tag in ('td','th') and self.cell is not None:
                self.cell['text']=' '.join(' '.join(self.cell['text']).split())
                self.row.append(self.cell);self.cell=None
            elif tag=='tr' and self.row is not None:
                if self.row:self.table.append(self.row)
                self.row=None
            elif tag=='table':
                if self.table:self.tables.append(self.table)
                self.table=None
        if tag=='table':self.depth=max(0,self.depth-1)


def allowed_url(url):
    parts=urlsplit(url)
    return parts.scheme=='https' and parts.hostname in ('statiz.co.kr','www.statiz.co.kr') and not parts.username


def collect(seed,output=None,max_pages=200,delay=1.5,session=None):
    if not allowed_url(seed):raise ValueError('STATIZ HTTPS URL만 사용할 수 있습니다.')
    if not 1<=max_pages<=2000 or delay<1:
        raise ValueError('max-pages는 1~2000, delay는 1초 이상이어야 합니다.')
    output=Path(output or ROOT/'data/statiz_raw');output.mkdir(parents=True,exist_ok=True)
    session=session or requests.Session();session.headers.update({'User-Agent':'AllOfKBO/1.0 educational-data-collector'})
    base=urlsplit(seed);robots_url=f'{base.scheme}://{base.netloc}/robots.txt'
    report={'source':seed,'status':'started','pages':0,'tables':0,'errors':[],
            'note':'발견한 공개 HTML 표만 저장합니다. 전체 선수/시즌 완전 수집이나 데이터 사용권을 보장하지 않습니다.'}
    try:
        response=session.get(robots_url,timeout=20)
        if response.status_code==404:
            rules=RobotFileParser();rules.parse([])
        elif response.status_code==200:
            rules=RobotFileParser();rules.parse(response.text.splitlines())
        else:
            raise RuntimeError(f'robots.txt HTTP {response.status_code}: 수집 중단')
        if not rules.can_fetch('AllOfKBO',seed):raise RuntimeError('robots.txt에서 수집을 허용하지 않습니다.')
        delay=max(delay,float(rules.crawl_delay('AllOfKBO') or rules.crawl_delay('*') or 0))
        queue=deque([seed]);seen=set()
        while queue and report['pages']<max_pages:
            url=queue.popleft()
            if url in seen or not allowed_url(url) or not rules.can_fetch('AllOfKBO',url):continue
            seen.add(url);time.sleep(delay)
            page=session.get(url,timeout=25,allow_redirects=False)
            if page.status_code in (401,403,429):raise RuntimeError(f'HTTP {page.status_code}: 접근 제한으로 수집 중단')
            if page.status_code!=200 or 'html' not in page.headers.get('Content-Type',''):continue
            parsed=TablesAndLinks();parsed.feed(page.text)
            digest=hashlib.sha256(url.encode()).hexdigest()[:20]
            for index,table in enumerate(parsed.tables):
                # 셀 링크·병합 정보를 JSON으로 함께 보존해 실제 선수 ID 연결에 사용합니다.
                stem=f'{digest}_{index}'
                with (output/(stem+'.csv')).open('w',encoding='utf-8-sig',newline='') as file:
                    csv.writer(file,lineterminator='\n').writerows([[cell['text'] for cell in row] for row in table])
                (output/(stem+'.json')).write_text(json.dumps({'source_url':url,'rows':table},ensure_ascii=False,indent=2),encoding='utf-8')
                report['tables']+=1
            report['pages']+=1
            for href in parsed.links:
                next_url=urldefrag(urljoin(url,href))[0]
                path=urlsplit(next_url).path.lower()
                if allowed_url(next_url) and not any(word in path for word in ('logout','login','register','delete','cart','payment')) and not path.endswith(('.jpg','.png','.gif','.css','.js','.pdf','.zip')):
                    if next_url not in seen and len(queue)<max_pages*10:queue.append(next_url)
        report['status']='complete' if not queue else 'page_limit'
    except (requests.RequestException,RuntimeError) as exc:
        report['status']='blocked';report['errors']=[type(exc).__name__+': '+(str(exc) if isinstance(exc,RuntimeError) else '네트워크/프록시 연결 실패')]
    (output/'collection_report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    return report


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seed',default='https://www.statiz.co.kr/')
    parser.add_argument('--max-pages',type=int,default=200);parser.add_argument('--delay',type=float,default=1.5)
    parser.add_argument('--output',type=Path)
    args=parser.parse_args();result=collect(args.seed,args.output,args.max_pages,args.delay)
    print(json.dumps(result,ensure_ascii=False,indent=2));raise SystemExit(1 if result['status']=='blocked' else 0)
