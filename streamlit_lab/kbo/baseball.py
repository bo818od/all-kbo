"""야구공 이벤트의 스트라이크 횟수는 브라우저 세션별로 보관합니다."""
from dataclasses import dataclass
import random

@dataclass
class PitchCounter:
    strikes:int=0
    last_call:str=''
    strikeouts:int=0

    def catch(self,call=None):
        # 0 이상 1 미만 난수의 앞 70%를 스트라이크로 판정합니다.
        call=call or ('STRIKE' if random.random()<0.7 else 'BALL')
        if call not in ('STRIKE','BALL'):raise ValueError('투구 판정 오류')
        self.last_call=call
        if call=='STRIKE':
            self.strikes+=1
            if self.strikes==3:
                self.strikes=0;self.strikeouts+=1;self.last_call='StrikeOut'
        return self.last_call

# 고정된 화면 버튼을 숨겼다 무작위 위치에 보여 줍니다. 사용자 입력은 HTML에 넣지 않습니다.
BALL_JS=r'''
export default function(component) {
  const {parentElement, data, setTriggerValue} = component;
  const ball=parentElement.querySelector('#catch-ball');
  const callout=parentElement.querySelector('#pitch-call');
  callout.textContent=data.call ? `${data.call} · STRIKE ${data.strikes}/3` : '';
  callout.hidden=!data.call;
  if(data.point){const box=callout.getBoundingClientRect();callout.style.left=`${Math.max(8,Math.min(data.point.x-box.width/2,window.innerWidth-box.width-8))}px`;callout.style.top=`${Math.max(8,Math.min(data.point.y-box.height/2,window.innerHeight-box.height-8))}px`;}
  let timeout,hideTimeout;
  const schedule=()=>{timeout=setTimeout(()=>{
    const width=window.innerWidth, height=window.innerHeight;
    ball.style.left=`${12+Math.random()*Math.max(0,width-90)}px`;
    ball.style.top=`${Math.max(90, height*.35)+Math.random()*Math.max(0,height*.5-90)}px`;
    ball.hidden=false;
    hideTimeout=setTimeout(()=>{ball.hidden=true;schedule();},4500);
  },4500+Math.random()*6500);};
  ball.onclick=(event)=>{const r=ball.getBoundingClientRect();ball.hidden=true;clearTimeout(hideTimeout);setTriggerValue('caught',{id:Date.now(),x:event.clientX||r.x+r.width/2,y:event.clientY||r.y+r.height/2});};
  schedule();
  // 클릭 후 판정 문구는 기존 4.5초의 1/3인 1.5초만 표시합니다.
  const messageTimeout=setTimeout(()=>{callout.hidden=true;},1500);
  return ()=>{clearTimeout(timeout);clearTimeout(hideTimeout);clearTimeout(messageTimeout);};
}
'''


def render_baseball():
    import streamlit as st
    from streamlit.components.v2 import component
    counter=st.session_state.setdefault('pitch_counter',PitchCounter())
    # 현재 런타임에 등록합니다. 다른 테스트 런타임의 렌더러를 전역 캐시에 재사용하지 않습니다.
    def widget():
        # 이모지 전용 글꼴과 컬러 표시를 사용해 ⚾ 모양을 유지하고 공은 32px로 줄입니다.
        return component('allkbo_random_baseball',html='<button id="catch-ball" type="button" aria-label="야구공 잡기" hidden>⚾️</button><div id="pitch-call" role="status" hidden></div>',
            # 글자·여백·강조선을 절반으로 줄여 문구 상자를 작게 유지합니다.
            css='''#catch-ball{position:fixed;z-index:10010;background:transparent;border:0;font-family:'Apple Color Emoji','Segoe UI Emoji','Noto Color Emoji',emoji!important;font-variant-emoji:emoji;font-size:32px!important;cursor:pointer;padding:6px;line-height:1;width:44px;height:44px;min-width:44px;min-height:44px;box-sizing:border-box;border-radius:0;box-shadow:none}#catch-ball:hover{transform:rotate(18deg)}#pitch-call{max-width:calc(100vw - 16px);box-sizing:border-box;position:fixed;z-index:10011;left:16px;top:100px;background:#102A43;color:white;border-bottom:2px solid #E05248;padding:8px 12px;font:800 11px Pretendard,sans-serif;box-shadow:none;border-radius:0;pointer-events:none}''',js=BALL_JS)
    result=widget()(key='random_baseball',data={'call':counter.last_call,'strikes':counter.strikes,'point':st.session_state.get('last_ball_point')},on_caught_change=lambda:None)
    caught=result.caught
    if isinstance(caught,dict) and caught.get('id')!=st.session_state.get('last_ball_event'):
        st.session_state['last_ball_event']=caught['id']
        st.session_state['last_ball_point']={'x':max(0,float(caught.get('x',0))),'y':max(0,float(caught.get('y',0)))}
        counter.catch();st.rerun()
