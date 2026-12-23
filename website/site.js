const $=s=>document.querySelector(s), root=document.documentElement, reduce=matchMedia('(prefers-reduced-motion:reduce)')
let manual
try{manual=localStorage.tempoTheme}catch{}
function theme(){
 const dark=manual!=='light'
 root.classList.toggle('dark',dark)
 $('#theme').textContent=dark?'☀':'☾'
 $('#theme').ariaLabel='Switch to '+(dark?'light':'dark')+' mode'
}
theme()
$('#theme').onclick=()=>{manual=root.classList.contains('dark')?'light':'dark';try{localStorage.tempoTheme=manual}catch{}theme()}
const ua=navigator.userAgentData?.platform||navigator.userAgent
const os=/Android|iPhone|iPad|iPod/i.test(ua)||navigator.platform==='MacIntel'&&navigator.maxTouchPoints>1?'':/Windows/i.test(ua)?'windows':/Mac/i.test(ua)?'mac':/Linux|Ubuntu/i.test(ua)?'ubuntu':''
if(os){
 const card=$('#'+os),cta=card.querySelector('[download]'),btn=$('#primary')
 card.classList.add('match')
 if(cta){btn.href=cta.href;btn.download='';btn.textContent=cta.textContent}
 if(os==='windows'){ $('.platforms').href='#windows-setup'; $('.platforms').textContent='Windows installation steps and requirements ↓' }
 $('#osnote').textContent={windows:'Windows detected. Download the x64 installer for your account.',ubuntu:'Linux detected. This installer targets Ubuntu with GNOME.',mac:'One Mac download for Apple Silicon and Intel.'}[os]
}
const modal=$('dialog'),video=$('video')
for(const b of document.querySelectorAll('.watch,.screen'))b.onclick=()=>{modal.showModal();video.play().catch(()=>{})}
$('#close').onclick=()=>modal.close()
modal.onclose=()=>video.pause()
modal.onclick=e=>{if(e.target===modal)modal.close()}
const paths=Array.from({length:42},()=>{const p=document.createElementNS('http://www.w3.org/2000/svg','path');p.setAttribute('stroke','url(#line)');p.setAttribute('fill','none');p.setAttribute('opacity','.31');$('#waves').append(p);return p})
let prev=0
function wave(ms){
 if(ms-prev>48||!ms){
 prev=ms
 paths.forEach((p,i)=>{const t=i/41,s=32*Math.sin(ms/2600+t*3)
 p.setAttribute('d',`M-30 ${110+165*t+s} C180 ${105+235*t-s} 225 ${490-150*t+s} 720 440 S1190 ${90+285*t+s} 1470 ${245-136*t-s}`)})
 }
 if(!reduce.matches&&visible)requestAnimationFrame(wave)
}
let visible=false
new IntersectionObserver(([e])=>{visible=e.isIntersecting;if(visible)wave(0)}).observe($('.hero'))
reduce.onchange=()=>wave(0)
for(const h of [15,29,21,54,39,33,55,64,76,48,34,54,24,36,12]){const bar=document.createElement('i');bar.style.height=h+'px';$('.bars').append(bar)}
const reveal=new IntersectionObserver(entries=>entries.forEach(e=>{if(e.isIntersecting){reveal.unobserve(e.target);if(!reduce.matches)e.target.animate([{opacity:0,transform:'translateY(22px)'},{opacity:1,transform:'none'}],{duration:650,easing:'ease-out'})}}))
document.querySelectorAll('.wrap').forEach(el=>reveal.observe(el))

const dawn = $('.dawn')
let pendingDawn = false
function updateDawn() {
  pendingDawn = false
  const bounds = dawn.getBoundingClientRect()
  const height = document.documentElement.clientHeight
  const remaining = document.documentElement.scrollHeight - height - window.scrollY
  // A wide window can have a very short visible area at high zoom.
  const trigger = Math.min(bounds.height * .75, height * .6)
  if (remaining <= 8 || bounds.top <= height - trigger) {
    dawn.classList.add('risen')
  } else if (bounds.top >= height) {
    dawn.classList.remove('risen')
  }
}
function scheduleDawn() {
  if (pendingDawn) return
  pendingDawn = true
  setTimeout(updateDawn, 16)
}
for (const event of ['scroll', 'resize', 'pageshow', 'load']) {
  window.addEventListener(event, scheduleDawn, { passive: true })
}
if ('ResizeObserver' in window) new ResizeObserver(scheduleDawn).observe(document.body)
dawn.classList.add('ready')
scheduleDawn()

function openWindowsSetup(){
 if(location.hash==='#windows-setup') $('#windows-setup').open=true
}
window.addEventListener('hashchange',openWindowsSetup)
openWindowsSetup()

if(!reduce.matches && matchMedia('(pointer:fine)').matches){
 document.body.classList.add('pointer-active')
 document.addEventListener('pointermove',e=>{document.body.style.setProperty('--pointer-x',`${e.clientX}px`);document.body.style.setProperty('--pointer-y',`${e.clientY}px`)},{passive:true})
 document.querySelectorAll('.grid>*').forEach(card=>card.addEventListener('pointermove',e=>{const r=card.getBoundingClientRect();card.style.setProperty('--mx',`${e.clientX-r.left}px`);card.style.setProperty('--my',`${e.clientY-r.top}px`)}))
}
