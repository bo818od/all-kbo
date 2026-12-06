"""상단 링크는 세션을 새로 열지 않고 현재 탭을 바꿔 진행 중인 빙고를 보존합니다."""
import streamlit as st
from streamlit.components.v2 import component
JS='''export default function({setTriggerValue}) {
// 나중에 렌더링되는 메인 '풀자' 링크도 문서 이벤트 위임으로 처리합니다.
const handler=e=>{const link=e.target.closest('[data-allkbo-nav]');if(!link)return;e.preventDefault();setTriggerValue('navigate',{action:link.dataset.allkboNav,id:Date.now()});};
document.addEventListener('click',handler);
return ()=>document.removeEventListener('click',handler);
}'''
def navigation_event():
    result=component('allkbo_navigation',js=JS)(key='allkbo_navigation',on_navigate_change=lambda:None)
    event=result.navigate
    if event and event.get('id')!=st.session_state.get('last_navigation_event'):
        st.session_state['last_navigation_event']=event['id'];return event.get('action')
    return None
