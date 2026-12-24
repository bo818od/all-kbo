# Allkbo

KBO 선수의 시즌·통산 기록을 탐색하고, 두 조건을 모두 만족하는 선수로 3×3 빙고를 채우는 야구 기록 서비스입니다.

**기술 스택** Python · Streamlit · Pandas · LangChain · LangGraph · ChromaDB

## 주요 기능

| 기능 | 설명 |
| --- | --- |
| 구단과 선수 기록 | 구단 명단에서 선수의 시즌 기록, 통산 기록과 수상 이력을 확인합니다. |
| 조건 검색 | 구단 경력, 시즌, 기록의 기준값 등을 조합해 선수를 찾습니다. |
| 크보빙고 | 행과 열의 조건을 교차 검증하고, 같은 선수가 두 칸에 쓰이지 않도록 검사합니다. |
| 선수 해설 | 선택한 선수의 자료를 검색하고, 근거를 첨부한 해설을 선택 기능으로 제공합니다. |

## 로컬 실행

Python 3.11 이상과 Windows PowerShell 기준입니다. 저장소 루트에서 시작합니다.

```powershell
Set-Location -LiteralPath '2. 소스코드/streamlit_lab'
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -X utf8 -m streamlit run app.py --server.address 127.0.0.1 --server.port 8501
```

브라우저에서 [Allkbo](http://127.0.0.1:8501/)를 엽니다. 동봉된 데이터로 구단·선수 기록, 조건 검색, 빙고를 사용할 수 있습니다. 선수 해설을 생성하려면 `.env.example`을 참고해 로컬 `.env`에 OpenAI 키를 설정합니다.

팀 순위와 선수 기록은 저장소에 포함된 스냅샷 기준이며, 실시간 집계가 아닙니다. 데이터의 출처와 범위는 [데이터·기능 참고](../2.%20소스코드/streamlit_lab/README.md)에서 확인할 수 있습니다.

## 테스트

앱 폴더에서 실행합니다.

```powershell
.\.venv\Scripts\python.exe -X utf8 -m pytest -q
```

## 더 보기

[실행화면](../3.%20실행화면/README.md) · [기획설계](../4.%20기획설계/README.md) · [기능 소개 PDF](../5.%20발표자료/기능소개.pdf)
