"""step8의 검색 → 후보 → 본문 흐름에 LLM 선별·호출 제한·캐시를 붙입니다."""
import html
import json
import os
import re
import time
import hashlib
from datetime import datetime, timezone
from pathlib import Path
import requests
from .prompts import SEARCH_PROMPT, SELECT_PROMPT, fill

class CollectionError(RuntimeError):
    pass

def parse_json(content):
    content = str(content).strip()
    content = re.sub(r'^```(?:json)?\s*|\s*```$','',content)
    return json.loads(content)

class WikiClient:
    API_URL = 'https://ko.wikipedia.org/w/api.php'
    def __init__(self):
        contact = os.getenv('WIKI_CONTACT','').strip()
        self.user_agent = f'KBOAgain/1.0 ({contact}) python-requests' if contact else 'KBOAgain/1.0 python-requests'
        try:
            self.user_agent.encode('ascii')
        except UnicodeEncodeError:
            raise CollectionError('WIKI_CONTACT는 영문 이메일 또는 URL을 사용하세요.') from None
        self.last_request=0
        self.interval=0.5 if contact else 6.1

    def request(self,params):
        # 세션 여러 개가 동시에 호출해도 공용 호출 간격을 유지합니다.
        import threading
        lock = getattr(WikiClient,'_lock',None)
        if lock is None:
            WikiClient._lock=threading.Lock()
        for attempt in range(3):
            with WikiClient._lock:
                last=getattr(WikiClient,'_last',0)
                time.sleep(max(0,self.interval-(time.monotonic()-last)))
                try:
                    response=requests.get(self.API_URL,params=dict(params,format='json',formatversion=2),
                                          headers={'User-Agent':self.user_agent},timeout=20)
                except requests.RequestException:
                    if attempt==2:
                        raise CollectionError('위키백과 연결 실패: 네트워크를 확인하세요.') from None
                    response=None
                finally:
                    WikiClient._last=time.monotonic()
            if response is None:
                time.sleep(2**attempt); continue
            if response.status_code in (429,500,502,503,504):
                raw=response.headers.get('Retry-After','')
                delay=float(raw) if raw.isdigit() else 2**attempt
                if delay>30:
                    raise CollectionError('외부 서버가 긴 대기를 요청했습니다. 잠시 후 다시 시도하세요.')
                time.sleep(delay); continue
            if response.status_code!=200:
                raise CollectionError(f'위키백과 요청 실패(HTTP {response.status_code}).')
            data=response.json()
            if 'error' in data:
                raise CollectionError('위키백과 API가 요청을 거부했습니다.')
            return data
        raise CollectionError('위키백과 일시 오류가 계속됩니다. 잠시 후 다시 시도하세요.')

    def search(self,query,limit=5):
        data=self.request({'action':'query','list':'search','srsearch':query,'srlimit':limit})
        return [{'page_id':x['pageid'],'title':x['title'],
                 'snippet':html.unescape(re.sub('<[^>]+>','',x.get('snippet','')))}
                for x in data.get('query',{}).get('search',[])]

    def fetch_page(self,title):
        data=self.request({'action':'query','prop':'extracts|info','titles':title,
                           'explaintext':1,'inprop':'url','redirects':1})
        page=data['query']['pages'][0]
        if page.get('missing'):
            return None
        return {'page_id':page['pageid'],'title':page['title'],
                'url':page['fullurl'],'text':page.get('extract','')}

class DocumentCollector:
    def __init__(self,repo,store,model,client=None,cache_path=None):
        self.repo,self.store,self.model=repo,store,model
        self.client=client or WikiClient()
        self.cache_path=Path(cache_path or store.settings.collection_cache)

    def collect_title(self,pid,title):
        """사용자가 동명이인을 확인해 고른 문서를 수집합니다. LLM 선별과 구분합니다."""
        if pid not in self.repo.players:
            raise CollectionError('존재하지 않는 선수 ID입니다.')
        doc=self.client.fetch_page(title)
        if not doc or not doc['text'].strip():
            raise CollectionError('본문이 있는 위키백과 문서를 찾지 못했습니다.')
        doc=dict(doc,query='사용자 직접 선택: '+title,
                 collected_at=datetime.now(timezone.utc).isoformat(),
                 license='CC BY-SA (위키백과 원문 역사/이용약관 확인)')
        count=self.store.index_documents(pid,[doc])
        return {'title':doc['title'],'url':doc['url'],'characters':len(doc['text']),
                'chunks':count,'selection_mode':'사용자 직접 선택'}

    def collect(self,pid,question,refresh=False):
        cache=json.loads(self.cache_path.read_text(encoding='utf-8')) if self.cache_path.exists() else {}
        # 같은 질문이라도 LLM의 검색어가 조금씩 달라질 수 있어 질문 자체도 캐시합니다.
        question_token='question:'+hashlib.sha256((pid+'\0'+question.strip()).encode()).hexdigest()
        saved=cache.get(question_token,{})
        previous=saved.get('queries')
        if not refresh and isinstance(previous,list) and previous:
            tokens=[hashlib.sha256((pid+'\0'+query).encode()).hexdigest() for query in previous]
            if all(token in cache and isinstance(cache[token].get('documents'),list) for token in tokens):
                for token in tokens:self.store.index_documents(pid,cache[token]['documents'])
                return {'queries':previous,'cached':len(tokens),'documents':0}
        if self.model is None:
            raise CollectionError('외부 문서 자동 수집에는 LLM API 키가 필요합니다.')
        name=self.repo.players[pid][0]['name']
        raw=parse_json(self.model.invoke(fill(SEARCH_PROMPT,{'player':name,'question':question})).content)
        queries=raw.get('queries')
        if not isinstance(queries,list) or any(not isinstance(q,str) for q in queries):
            raise CollectionError('검색어 JSON 형식이 올바르지 않습니다.')
        queries=list(dict.fromkeys([name+' 야구 선수']+[q.strip()[:150] for q in queries if q.strip()]))[:3]
        stats={'queries':queries,'cached':0,'documents':0}
        for query in queries:
            token=hashlib.sha256((pid+'\0'+query).encode()).hexdigest()
            if not refresh and token in cache:
                # 캐시에는 본문도 보존하므로 DB를 지운 뒤에도 재색인할 수 있습니다.
                self.store.index_documents(pid,cache[token]['documents'])
                stats['cached']+=1; continue
            candidates=self.client.search(query)
            picked=parse_json(self.model.invoke(fill(SELECT_PROMPT,{
                'player':name,'question':question,'candidates':candidates})).content) if candidates else {'page_ids':[]}
            ids=picked.get('page_ids',[])
            if not isinstance(ids,list) or any(type(i) is not int for i in ids):
                raise CollectionError('후보 선별 JSON 형식이 올바르지 않습니다.')
            ids=set(ids[:3])
            # 선수 자체 문서는 LLM의 제외 판단보다 우선합니다. 동명이인은 제외합니다.
            own=[c for c in candidates if c['title'] in (name+' (야구 선수)',name+' (야구인)') or
                 (c['title']==name and ('야구' in c['snippet'] or 'KBO' in c['snippet']))]
            if query==name+' 야구 선수' and not own:
                exact=self.client.fetch_page(name+' (야구 선수)')
                if exact:
                    own=[dict(exact,snippet='야구 선수')]
                    candidates+=own
            ids.update(c['page_id'] for c in own)
            documents=[]
            for candidate in candidates:
                if candidate['page_id'] not in ids:
                    continue
                doc=candidate if 'text' in candidate else self.client.fetch_page(candidate['title'])
                if doc and doc['text'].strip():
                    doc=dict(doc,query=query,collected_at=datetime.now(timezone.utc).isoformat(),
                             license='CC BY-SA (위키백과 원문 역사/이용약관 확인)')
                    documents.append(doc)
            self.store.index_documents(pid,documents)
            cache[token]={'player_id':pid,'query':query,'documents':documents}
            self.cache_path.parent.mkdir(parents=True,exist_ok=True)
            temporary=self.cache_path.with_suffix('.tmp')
            temporary.write_text(json.dumps(cache,ensure_ascii=False,indent=2),encoding='utf-8')
            temporary.replace(self.cache_path)
            stats['documents']+=len(documents)
        cache[question_token]={'player_id':pid,'queries':queries}
        temporary=self.cache_path.with_suffix('.tmp')
        temporary.write_text(json.dumps(cache,ensure_ascii=False,indent=2),encoding='utf-8')
        temporary.replace(self.cache_path)
        return stats
