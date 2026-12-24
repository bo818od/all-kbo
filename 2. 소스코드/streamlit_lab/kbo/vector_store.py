"""선수 메타데이터와 선수별 외부 문서를 Chroma 컬렉션으로 분리합니다."""
import hashlib
from .config import Settings

class VectorStore:
    def __init__(self, settings=None):
        import chromadb
        self.settings = settings or Settings()
        self.client = chromadb.PersistentClient(path=str(self.settings.db_path))
        # 백엔드가 다른 벡터를 섞지 않도록 컬렉션 이름에 모델 구분을 넣습니다.
        identity = self.settings.embedding_backend + ':' + (
            self.settings.embedding_model if self.settings.embedding_backend=='openai' else 'char-hash-v1')
        self.suffix = hashlib.sha256(identity.encode()).hexdigest()[:10]
        self.meta = self.client.get_or_create_collection('player_meta_'+self.suffix,
                                                        metadata={'hnsw:space':'cosine'})

    def embed(self, texts):
        if self.settings.embedding_backend == 'openai':
            import os
            from langchain_openai import OpenAIEmbeddings
            key = os.getenv('OPENAI_API_KEY')
            if not key:
                raise ValueError('의미 임베딩에는 OPENAI_API_KEY가 필요합니다.')
            base = os.getenv('LLM_BASE_URL') or None
            return OpenAIEmbeddings(model=self.settings.embedding_model,api_key=key,
                                    base_url=base).embed_documents(texts)
        # API 키가 없는 경우: 다운로드 없는 문자 n-gram 벡터. 의미 임베딩과 구분해 안내합니다.
        from sklearn.feature_extraction.text import HashingVectorizer
        return HashingVectorizer(analyzer='char',ngram_range=(2,4),n_features=1024,
                                 alternate_sign=False,norm='l2').transform(texts).toarray().tolist()

    def external(self, pid):
        token = hashlib.sha256(pid.encode()).hexdigest()[:20]
        return self.client.get_or_create_collection('player_docs_'+token+'_'+self.suffix,
                                                    metadata={'hnsw:space':'cosine'})

    def index_players(self, repo):
        ids = sorted(repo.players)
        for start in range(0,len(ids),64):
            batch = ids[start:start+64]
            texts = [repo.text(pid) for pid in batch]
            self.meta.upsert(ids=batch,documents=texts,embeddings=self.embed(texts),
                             metadatas=[{'player_id':pid,'name':repo.players[pid][0]['name'],
                                         'source_type':'선수 메타데이터','url':'data/players.csv'} for pid in batch])
        # CSV에서 삭제된 선수의 오래된 기록도 남기지 않습니다.
        stale = set(self.meta.get()['ids']) - set(ids)
        if stale:
            self.meta.delete(ids=list(stale))
        return self.meta.count()

    def metadata_source(self, pid):
        result = self.meta.get(ids=[pid],include=['documents','metadatas'])
        if not result['ids']:
            raise ValueError('선수 메타데이터 색인이 없습니다. index_data.py를 실행하세요.')
        m = result['metadatas'][0]
        return {'id':pid,'player_id':pid,'title':m['name']+' 선수 CSV 기록',
                'source_type':m['source_type'],'url':m['url'],'text':result['documents'][0]}

    def chunks(self, text):
        size, overlap = self.settings.chunk_size,self.settings.chunk_overlap
        for i in range(0,len(text),size-overlap):
            yield text[i:i+size]
            if i+size >= len(text):
                break

    def index_documents(self, pid, documents):
        col = self.external(pid)
        for doc in documents:
            docid = str(doc['page_id'])
            parts = [x for x in self.chunks(doc['text']) if x.strip()]
            if not parts:
                continue
            prefix = pid+':'+docid+':'
            ids = [prefix+str(i) for i in range(len(parts))]
            metadata = {k:str(doc.get(k,'')) for k in ('title','url','query','collected_at','license')}
            metadata.update(player_id=pid,document_id=docid,source_type='위키백과')
            col.upsert(ids=ids,documents=parts,embeddings=self.embed(parts),metadatas=[metadata]*len(parts))
            stale = [i for i in col.get(where={'document_id':docid})['ids'] if i not in ids]
            if stale:
                col.delete(ids=stale)
        return col.count()

    def retrieve(self, pid, question):
        # 메타데이터는 유사도와 관계없이 항상 첫 근거로 넣습니다.
        sources = [self.metadata_source(pid)]
        col = self.external(pid)
        if col.count():
            result = col.query(query_embeddings=self.embed([question]),
                               n_results=min(self.settings.top_k,col.count()),
                               where={'player_id':pid},include=['documents','metadatas'])
            seen = set()
            for ident,text,meta in zip(result['ids'][0],result['documents'][0],result['metadatas'][0]):
                digest = hashlib.sha256(text.encode()).hexdigest()
                if digest in seen:
                    continue
                seen.add(digest)
                sources.append(dict(meta,id=ident,text=text))
        return sources
